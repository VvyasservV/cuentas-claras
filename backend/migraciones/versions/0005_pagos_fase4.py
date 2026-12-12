"""Pagos fase 4: estados nuevos, pagador/beneficiario, montos explícitos, saldo a favor,
cobros no identificados y las restricciones que la base debe garantizar por sí sola.

Revision ID: 5a1c0f4e9b21
Revises: eb77f7039029
Create Date: 2026-12-12
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "5a1c0f4e9b21"
down_revision: Union[str, Sequence[str], None] = "eb77f7039029"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

METODOS = "'codi', 'efectivo', 'terminal', 'saldo'"
ESTADOS = "'creando_cobro', 'pendiente', 'pagado', 'expirado', 'fallido', 'cancelado', 'en_revision'"

# --- Triggers: reglas que cruzan filas o tablas y que un CHECK no puede expresar ---

TRIGGERS = """
-- Cada pago cuadra: monto_consumo = suma(aplicaciones) + sobrante. Se revisa al final de la
-- transacción (diferido) para poder reemplazar aplicaciones y sobrante en el mismo commit.
CREATE FUNCTION cc_pago_cuadra() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  pid uuid;
  esperado int;
  aplicado int;
BEGIN
  IF TG_TABLE_NAME = 'pago' THEN
    pid := NEW.id;
  ELSIF TG_OP = 'DELETE' THEN
    pid := OLD.pago_id;
  ELSE
    pid := NEW.pago_id;
  END IF;
  SELECT monto_consumo_centavos - sobrante_centavos INTO esperado FROM pago WHERE id = pid;
  IF esperado IS NULL THEN RETURN NULL; END IF;
  SELECT COALESCE(SUM(monto_centavos), 0) INTO aplicado FROM aplicacion_pago WHERE pago_id = pid;
  IF aplicado <> esperado THEN
    RAISE EXCEPTION 'pago % no cuadra: aplicaciones % + sobrante <> consumo (esperado %)', pid, aplicado, esperado
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NULL;
END $$;

CREATE CONSTRAINT TRIGGER tg_pago_cuadra AFTER INSERT OR UPDATE ON pago
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION cc_pago_cuadra();
CREATE CONSTRAINT TRIGGER tg_aplicacion_cuadra AFTER INSERT OR UPDATE OR DELETE ON aplicacion_pago
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION cc_pago_cuadra();

-- Un pago confirmado no se edita ni se borra: se corrige con devolución o ajuste.
CREATE FUNCTION cc_pago_confirmado_inmutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF OLD.estado = 'pagado' THEN
      RAISE EXCEPTION 'no se borra un pago confirmado (%)', OLD.id USING ERRCODE = 'restrict_violation';
    END IF;
    RETURN OLD;
  END IF;
  IF OLD.estado = 'pagado' AND (
       NEW.estado IS DISTINCT FROM OLD.estado
    OR NEW.monto_consumo_centavos IS DISTINCT FROM OLD.monto_consumo_centavos
    OR NEW.propina_centavos IS DISTINCT FROM OLD.propina_centavos
    OR NEW.total_centavos IS DISTINCT FROM OLD.total_centavos
    OR NEW.sobrante_centavos IS DISTINCT FROM OLD.sobrante_centavos
    OR NEW.sesion_id IS DISTINCT FROM OLD.sesion_id
    OR NEW.pagador_id IS DISTINCT FROM OLD.pagador_id
    OR NEW.metodo IS DISTINCT FROM OLD.metodo
    OR NEW.pey_transaccion_id IS DISTINCT FROM OLD.pey_transaccion_id
  ) THEN
    RAISE EXCEPTION 'un pago confirmado no se modifica (%)', OLD.id USING ERRCODE = 'restrict_violation';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER tg_pago_confirmado_inmutable BEFORE UPDATE OR DELETE ON pago
  FOR EACH ROW EXECUTE FUNCTION cc_pago_confirmado_inmutable();

-- Las aplicaciones de un pago confirmado tampoco se tocan.
CREATE FUNCTION cc_aplicacion_confirmada_inmutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM pago WHERE id = OLD.pago_id AND estado = 'pagado') THEN
    RAISE EXCEPTION 'las aplicaciones de un pago confirmado no se modifican (%)', OLD.pago_id
      USING ERRCODE = 'restrict_violation';
  END IF;
  IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER tg_aplicacion_confirmada_inmutable BEFORE UPDATE OR DELETE ON aplicacion_pago
  FOR EACH ROW EXECUTE FUNCTION cc_aplicacion_confirmada_inmutable();

-- El libro de saldo a favor es de solo inserción.
CREATE FUNCTION cc_saldo_solo_insercion() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'movimiento_saldo es de solo inserción; registra un movimiento compensatorio'
    USING ERRCODE = 'restrict_violation';
END $$;

CREATE TRIGGER tg_saldo_solo_insercion BEFORE UPDATE OR DELETE ON movimiento_saldo
  FOR EACH ROW EXECUTE FUNCTION cc_saldo_solo_insercion();

-- Y el saldo de cada comensal nunca queda negativo.
CREATE FUNCTION cc_saldo_no_negativo() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
  saldo int;
BEGIN
  SELECT COALESCE(SUM(monto_centavos), 0) INTO saldo
    FROM movimiento_saldo WHERE sesion_id = NEW.sesion_id AND comensal_id = NEW.comensal_id;
  IF saldo < 0 THEN
    RAISE EXCEPTION 'saldo a favor insuficiente: quedaría en % centavos', saldo USING ERRCODE = 'check_violation';
  END IF;
  RETURN NULL;
END $$;

CREATE CONSTRAINT TRIGGER tg_saldo_no_negativo AFTER INSERT ON movimiento_saldo
  DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION cc_saldo_no_negativo();
"""

QUITAR_TRIGGERS = """
DROP TRIGGER IF EXISTS tg_saldo_no_negativo ON movimiento_saldo;
DROP TRIGGER IF EXISTS tg_saldo_solo_insercion ON movimiento_saldo;
DROP TRIGGER IF EXISTS tg_aplicacion_confirmada_inmutable ON aplicacion_pago;
DROP TRIGGER IF EXISTS tg_pago_confirmado_inmutable ON pago;
DROP TRIGGER IF EXISTS tg_aplicacion_cuadra ON aplicacion_pago;
DROP TRIGGER IF EXISTS tg_pago_cuadra ON pago;
DROP FUNCTION IF EXISTS cc_saldo_no_negativo();
DROP FUNCTION IF EXISTS cc_saldo_solo_insercion();
DROP FUNCTION IF EXISTS cc_aplicacion_confirmada_inmutable();
DROP FUNCTION IF EXISTS cc_pago_confirmado_inmutable();
DROP FUNCTION IF EXISTS cc_pago_cuadra();
"""


def upgrade() -> None:
    op.execute("CREATE SEQUENCE folio_sesion_seq START 1")
    op.execute("CREATE SEQUENCE folio_pago_seq START 1")

    # --- restaurante y sesión ---
    op.add_column("restaurante", sa.Column("vigencia_qr_s", sa.Integer(), server_default="600", nullable=False))
    op.create_check_constraint("ck_restaurante_vigencia_qr", "restaurante", "vigencia_qr_s BETWEEN 360 AND 3600")
    op.add_column("sesion_mesa", sa.Column("folio", sa.BigInteger(), server_default=sa.text("nextval('folio_sesion_seq')"), nullable=False))
    op.add_column("sesion_mesa", sa.Column("requiere_ajuste", sa.Boolean(), server_default="false", nullable=False))
    op.create_unique_constraint("uq_sesion_mesa_folio", "sesion_mesa", ["folio"])

    # --- pago: nombres explícitos y pagador/beneficiario (se renombra, no se pierde nada) ---
    op.drop_constraint("ck_pago_montos", "pago", type_="check")
    op.drop_constraint("ck_pago_total", "pago", type_="check")
    op.drop_constraint("ck_pago_metodo", "pago", type_="check")
    op.drop_constraint("ck_pago_estado", "pago", type_="check")
    op.drop_constraint("pago_idempotency_key_key", "pago", type_="unique")
    op.alter_column("pago", "consumo_centavos", new_column_name="monto_consumo_centavos")
    op.alter_column("pago", "comensal_id", new_column_name="pagador_id")
    op.execute("ALTER TABLE pago RENAME CONSTRAINT pago_comensal_id_fkey TO pago_pagador_id_fkey")
    op.alter_column("pago", "estado", existing_type=sa.String(10), type_=sa.String(15), existing_nullable=False)
    op.alter_column("pago", "sobrante_centavos", server_default="0", existing_type=sa.Integer(), existing_nullable=False)

    op.add_column("pago", sa.Column("folio", sa.BigInteger(), server_default=sa.text("nextval('folio_pago_seq')"), nullable=False))
    op.add_column("pago", sa.Column("beneficiario_id", sa.UUID(), sa.ForeignKey("comensal.id", name="pago_beneficiario_id_fkey"), nullable=True))
    op.add_column("pago", sa.Column("idempotency_hash", sa.String(64), nullable=True))
    op.add_column("pago", sa.Column("operacion_id", sa.String(80), nullable=True))
    op.add_column("pago", sa.Column("referencia", sa.String(80), nullable=True))
    op.add_column("pago", sa.Column("motivo", sa.Text(), nullable=True))
    op.add_column("pago", sa.Column("resolucion", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("pago", sa.Column("revisado_en", sa.DateTime(timezone=True), nullable=True))
    # Pagos de antes de esta migración (solo pruebas locales) no tenían hash: lo rellenamos para cumplir la regla.
    op.execute("UPDATE pago SET idempotency_hash = repeat('0', 64) WHERE idempotency_key IS NOT NULL AND idempotency_hash IS NULL")

    op.create_check_constraint("ck_pago_metodo", "pago", f"metodo IN ({METODOS})")
    op.create_check_constraint("ck_pago_estado", "pago", f"estado IN ({ESTADOS})")
    op.create_check_constraint(
        "ck_pago_montos",
        "pago",
        "monto_consumo_centavos > 0 AND propina_centavos >= 0 AND sobrante_centavos >= 0 AND sobrante_centavos <= monto_consumo_centavos",
    )
    op.create_check_constraint("ck_pago_total", "pago", "total_centavos = monto_consumo_centavos + propina_centavos")
    op.create_check_constraint("ck_pago_codi_llave", "pago", "metodo <> 'codi' OR idempotency_key IS NOT NULL")
    op.create_check_constraint("ck_pago_manual_operacion", "pago", "metodo NOT IN ('efectivo', 'terminal') OR operacion_id IS NOT NULL")
    op.create_check_constraint("ck_pago_manual_pagado", "pago", "metodo NOT IN ('efectivo', 'terminal', 'saldo') OR estado = 'pagado'")
    op.create_check_constraint("ck_pago_llave_hash", "pago", "idempotency_key IS NULL OR idempotency_hash IS NOT NULL")
    op.create_unique_constraint("uq_pago_idempotencia", "pago", ["restaurante_id", "idempotency_key"])
    op.create_unique_constraint("uq_pago_operacion", "pago", ["restaurante_id", "operacion_id"])
    op.create_unique_constraint("uq_pago_folio", "pago", ["folio"])
    op.create_index(
        "uq_pago_activo_por_pagador",
        "pago",
        ["sesion_id", "pagador_id"],
        unique=True,
        postgresql_where=sa.text("estado IN ('creando_cobro', 'pendiente')"),
    )
    op.create_index("ix_pago_pendientes_vencen", "pago", ["expira_en"], postgresql_where=sa.text("estado = 'pendiente'"))

    # --- saldo a favor ---
    op.create_table(
        "movimiento_saldo",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("restaurante_id", sa.UUID(), sa.ForeignKey("restaurante.id"), nullable=False),
        sa.Column("sesion_id", sa.UUID(), sa.ForeignKey("sesion_mesa.id"), nullable=False),
        sa.Column("comensal_id", sa.UUID(), sa.ForeignKey("comensal.id"), nullable=False),
        sa.Column("tipo", sa.String(15), nullable=False),
        sa.Column("monto_centavos", sa.Integer(), nullable=False),
        sa.Column("pago_id", sa.UUID(), sa.ForeignKey("pago.id"), nullable=True),
        sa.Column("item_id", sa.UUID(), sa.ForeignKey("item.id"), nullable=True),
        sa.Column("origen_id", sa.UUID(), sa.ForeignKey("movimiento_saldo.id"), nullable=True),
        sa.Column("referencia", sa.String(80), nullable=True),
        sa.Column("motivo", sa.Text(), nullable=True),
        sa.Column("staff_id", sa.UUID(), sa.ForeignKey("usuario_staff.id"), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("tipo IN ('excedente_pago', 'cancelacion', 'uso', 'devolucion', 'ajuste')", name="ck_saldo_tipo"),
        sa.CheckConstraint(
            "(tipo IN ('excedente_pago', 'cancelacion') AND monto_centavos > 0) "
            "OR (tipo IN ('uso', 'devolucion') AND monto_centavos < 0) "
            "OR (tipo = 'ajuste' AND monto_centavos <> 0)",
            name="ck_saldo_signo",
        ),
        sa.CheckConstraint("tipo <> 'devolucion' OR (referencia IS NOT NULL AND staff_id IS NOT NULL)", name="ck_saldo_devolucion"),
        sa.CheckConstraint("tipo <> 'ajuste' OR (motivo IS NOT NULL AND staff_id IS NOT NULL)", name="ck_saldo_ajuste"),
    )
    op.create_index("ix_movimiento_saldo_restaurante_id", "movimiento_saldo", ["restaurante_id"])
    op.create_index("ix_saldo_sesion_comensal", "movimiento_saldo", ["sesion_id", "comensal_id"])
    op.create_index(
        "uq_saldo_devolucion_ref",
        "movimiento_saldo",
        ["restaurante_id", "referencia"],
        unique=True,
        postgresql_where=sa.text("tipo = 'devolucion'"),
    )

    # --- cobros no identificados ---
    op.create_table(
        "incidencia_cobro",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("restaurante_id", sa.UUID(), sa.ForeignKey("restaurante.id"), nullable=False),
        sa.Column("transaccion_id", sa.String(80), nullable=False, unique=True),
        sa.Column("pey_cobro_id", sa.String(80), nullable=True),
        sa.Column("monto_centavos", sa.Integer(), nullable=True),
        sa.Column("moneda", sa.String(3), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("estado", sa.String(10), server_default="abierta", nullable=False),
        sa.Column("sesion_id", sa.UUID(), sa.ForeignKey("sesion_mesa.id"), nullable=True),
        sa.Column("resolucion", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("resuelto_por", sa.UUID(), sa.ForeignKey("usuario_staff.id"), nullable=True),
        sa.Column("resuelto_en", sa.DateTime(timezone=True), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("estado IN ('abierta', 'resuelta', 'descartada')", name="ck_incidencia_estado"),
        sa.CheckConstraint("estado = 'abierta' OR (resuelto_por IS NOT NULL AND resolucion IS NOT NULL)", name="ck_incidencia_resuelta"),
    )
    op.create_index("ix_incidencia_cobro_restaurante_id", "incidencia_cobro", ["restaurante_id"])

    op.execute(TRIGGERS)


def downgrade() -> None:
    op.execute(QUITAR_TRIGGERS)
    op.drop_table("incidencia_cobro")
    op.drop_table("movimiento_saldo")

    op.drop_index("ix_pago_pendientes_vencen", table_name="pago")
    op.drop_index("uq_pago_activo_por_pagador", table_name="pago")
    for nombre in ("uq_pago_folio", "uq_pago_operacion", "uq_pago_idempotencia"):
        op.drop_constraint(nombre, "pago", type_="unique")
    for nombre in (
        "ck_pago_llave_hash",
        "ck_pago_manual_pagado",
        "ck_pago_manual_operacion",
        "ck_pago_codi_llave",
        "ck_pago_total",
        "ck_pago_montos",
        "ck_pago_estado",
        "ck_pago_metodo",
    ):
        op.drop_constraint(nombre, "pago", type_="check")
    for columna in ("revisado_en", "resolucion", "motivo", "referencia", "operacion_id", "idempotency_hash", "beneficiario_id", "folio"):
        op.drop_column("pago", columna)
    op.execute("ALTER TABLE pago RENAME CONSTRAINT pago_pagador_id_fkey TO pago_comensal_id_fkey")
    op.alter_column("pago", "pagador_id", new_column_name="comensal_id")
    op.alter_column("pago", "monto_consumo_centavos", new_column_name="consumo_centavos")
    op.alter_column("pago", "estado", existing_type=sa.String(15), type_=sa.String(10), existing_nullable=False)
    op.create_unique_constraint("pago_idempotency_key_key", "pago", ["idempotency_key"])
    op.create_check_constraint("ck_pago_metodo", "pago", "metodo IN ('codi', 'efectivo', 'terminal')")
    op.create_check_constraint("ck_pago_estado", "pago", "estado IN ('pendiente', 'pagado', 'expirado', 'fallido', 'cancelado')")
    op.create_check_constraint("ck_pago_montos", "pago", "consumo_centavos > 0 AND propina_centavos >= 0 AND sobrante_centavos >= 0")
    op.create_check_constraint("ck_pago_total", "pago", "total_centavos = consumo_centavos + propina_centavos")

    op.drop_constraint("uq_sesion_mesa_folio", "sesion_mesa", type_="unique")
    op.drop_column("sesion_mesa", "requiere_ajuste")
    op.drop_column("sesion_mesa", "folio")
    op.drop_constraint("ck_restaurante_vigencia_qr", "restaurante", type_="check")
    op.drop_column("restaurante", "vigencia_qr_s")
    op.execute("DROP SEQUENCE folio_pago_seq")
    op.execute("DROP SEQUENCE folio_sesion_seq")
