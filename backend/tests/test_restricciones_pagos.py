"""La base de datos misma rechaza los pagos que no cuadran, aunque el código de Python se equivoque."""

import uuid

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app import db
from app.modelos import Categoria, Comensal, Item, Platillo, Porcion, SesionMesa, UsuarioStaff


@pytest_asyncio.fixture
async def base(datos):
    """Sesión abierta con dos comensales y un platillo de $300 a nombre de Ana."""
    r = datos["restaurante"]
    async with db.fabrica()() as s:
        sesion = SesionMesa(restaurante_id=r.id, mesa_id=datos["mesas"][0].id, estado="abierta", codigo_corto="A1B2")
        s.add(sesion)
        await s.flush()
        ana = Comensal(sesion_id=sesion.id, alias="Ana", color="#aa3355")
        luis = Comensal(sesion_id=sesion.id, alias="Luis", color="#3355aa")
        cat = Categoria(restaurante_id=r.id, nombre="Fuertes")
        s.add_all([ana, luis, cat])
        await s.flush()
        plat = Platillo(restaurante_id=r.id, categoria_id=cat.id, nombre="Mole", precio_centavos=30000)
        s.add(plat)
        await s.flush()
        item = Item(sesion_id=sesion.id, platillo_id=plat.id, nombre_snapshot="Mole", precio_unitario_centavos=30000, cantidad=1)
        s.add(item)
        await s.flush()
        porcion = Porcion(item_id=item.id, comensal_id=ana.id, partes=1, monto_centavos=30000)
        s.add(porcion)
        dueno = (await s.execute(select(UsuarioStaff).where(UsuarioStaff.rol == "dueno"))).scalar_one()
        await s.commit()
        return {
            "r": r.id, "sesion": sesion.id, "ana": ana.id, "luis": luis.id,
            "item": item.id, "porcion": porcion.id, "dueno": dueno.id,
        }


async def ejecutar(*sentencias: tuple[str, dict]) -> None:
    """Corre las sentencias en una transacción y hace commit (ahí saltan los triggers diferidos)."""
    async with db.fabrica()() as s:
        for sql, params in sentencias:
            await s.execute(text(sql), params)
        await s.commit()


def nuevo_pago(b, **cambios) -> tuple[str, dict]:
    p = {
        "id": uuid.uuid4(), "r": b["r"], "sesion": b["sesion"], "pagador": b["ana"], "beneficiario": None,
        "metodo": "codi", "opcion": "mis_platillos", "consumo": 30000, "propina": 0, "total": 30000,
        "sobrante": 0, "estado": "pendiente", "llave": f"llave-{uuid.uuid4()}", "hash": "a" * 64, "operacion": None,
    }
    p.update(cambios)
    sql = (
        "INSERT INTO pago (id, restaurante_id, sesion_id, pagador_id, beneficiario_id, metodo, opcion, "
        "monto_consumo_centavos, propina_centavos, total_centavos, sobrante_centavos, estado, "
        "idempotency_key, idempotency_hash, operacion_id) VALUES (:id, :r, :sesion, :pagador, :beneficiario, "
        ":metodo, :opcion, :consumo, :propina, :total, :sobrante, :estado, :llave, :hash, :operacion)"
    )
    return sql, p


def aplicacion(pago_id, porcion_id, monto) -> tuple[str, dict]:
    return (
        "INSERT INTO aplicacion_pago (pago_id, porcion_id, monto_centavos) VALUES (:p, :o, :m)",
        {"p": pago_id, "o": porcion_id, "m": monto},
    )


def movimiento(b, tipo, monto, **extra) -> tuple[str, dict]:
    p = {"id": uuid.uuid4(), "r": b["r"], "sesion": b["sesion"], "comensal": b["ana"], "tipo": tipo, "monto": monto,
         "referencia": None, "motivo": None, "staff": None}
    p.update(extra)
    return (
        "INSERT INTO movimiento_saldo (id, restaurante_id, sesion_id, comensal_id, tipo, monto_centavos, referencia, "
        "motivo, staff_id) VALUES (:id, :r, :sesion, :comensal, :tipo, :monto, :referencia, :motivo, :staff)",
        p,
    )


async def pago_pagado(b) -> uuid.UUID:
    sql, p = nuevo_pago(b, estado="pagado")
    await ejecutar((sql, p), aplicacion(p["id"], b["porcion"], 30000))
    return p["id"]


# --- cuadre del pago ---------------------------------------------------------------------------


async def test_pago_que_cuadra_con_sus_aplicaciones_entra(base):
    await pago_pagado(base)


async def test_pago_sin_aplicaciones_que_cubran_el_consumo_se_rechaza(base):
    sql, p = nuevo_pago(base)
    with pytest.raises(DBAPIError, match="no cuadra"):
        await ejecutar((sql, p), aplicacion(p["id"], base["porcion"], 10000))


async def test_el_sobrante_cuenta_para_el_cuadre(base):
    sql, p = nuevo_pago(base, consumo=40000, total=40000, sobrante=10000)
    await ejecutar((sql, p), aplicacion(p["id"], base["porcion"], 30000))


async def test_total_tiene_que_ser_consumo_mas_propina(base):
    sql, p = nuevo_pago(base, propina=3000, total=30000)
    with pytest.raises(DBAPIError, match="ck_pago_total"):
        await ejecutar((sql, p), aplicacion(p["id"], base["porcion"], 30000))


async def test_codi_sin_llave_de_idempotencia_se_rechaza(base):
    sql, p = nuevo_pago(base, llave=None, hash=None)
    with pytest.raises(DBAPIError, match="ck_pago_codi_llave"):
        await ejecutar((sql, p), aplicacion(p["id"], base["porcion"], 30000))


async def test_efectivo_necesita_operacion_y_nace_pagado(base):
    sql, p = nuevo_pago(base, metodo="efectivo", llave=None, hash=None, estado="pagado")
    with pytest.raises(DBAPIError, match="ck_pago_manual_operacion"):
        await ejecutar((sql, p), aplicacion(p["id"], base["porcion"], 30000))
    sql, p = nuevo_pago(base, metodo="efectivo", llave=None, hash=None, estado="pendiente", operacion="op-1")
    with pytest.raises(DBAPIError, match="ck_pago_manual_pagado"):
        await ejecutar((sql, p), aplicacion(p["id"], base["porcion"], 30000))


# --- pagos confirmados son inmutables ----------------------------------------------------------


async def test_pago_confirmado_no_cambia_de_estado_ni_monto(base):
    pid = await pago_pagado(base)
    with pytest.raises(DBAPIError, match="no se modifica"):
        await ejecutar(("UPDATE pago SET estado = 'cancelado' WHERE id = :id", {"id": pid}))
    with pytest.raises(DBAPIError, match="no se modifica"):
        await ejecutar(("UPDATE pago SET propina_centavos = 100, total_centavos = 30100 WHERE id = :id", {"id": pid}))


async def test_pago_confirmado_si_acepta_notas_de_revision(base):
    pid = await pago_pagado(base)
    await ejecutar(("UPDATE pago SET revisado_en = now(), clave_rastreo = 'ABC' WHERE id = :id", {"id": pid}))


async def test_pago_confirmado_no_se_borra(base):
    pid = await pago_pagado(base)
    with pytest.raises(DBAPIError, match="no se borra"):
        await ejecutar(("DELETE FROM pago WHERE id = :id", {"id": pid}))


async def test_aplicaciones_de_pago_confirmado_no_se_tocan(base):
    pid = await pago_pagado(base)
    with pytest.raises(DBAPIError, match="no se modifican"):
        await ejecutar(("UPDATE aplicacion_pago SET monto_centavos = 1 WHERE pago_id = :id", {"id": pid}))
    with pytest.raises(DBAPIError, match="no se modifican"):
        await ejecutar(("DELETE FROM aplicacion_pago WHERE pago_id = :id", {"id": pid}))


async def test_pago_pendiente_si_puede_vencer(base):
    sql, p = nuevo_pago(base)
    await ejecutar((sql, p), aplicacion(p["id"], base["porcion"], 30000))
    await ejecutar(("UPDATE pago SET estado = 'expirado' WHERE id = :id", {"id": p["id"]}))


# --- idempotencia y unicidad -------------------------------------------------------------------


async def test_llave_de_idempotencia_repetida_en_el_restaurante_se_rechaza(base):
    sql, p = nuevo_pago(base, llave="misma")
    await ejecutar((sql, p), aplicacion(p["id"], base["porcion"], 30000))
    await ejecutar(("UPDATE pago SET estado = 'expirado' WHERE id = :id", {"id": p["id"]}))
    sql, p = nuevo_pago(base, llave="misma")
    with pytest.raises(DBAPIError, match="uq_pago_idempotencia"):
        await ejecutar((sql, p), aplicacion(p["id"], base["porcion"], 30000))


async def test_operacion_manual_repetida_se_rechaza(base):
    sql, p = nuevo_pago(base, metodo="efectivo", llave=None, hash=None, estado="pagado", operacion="op-7",
                        consumo=15000, total=15000)
    await ejecutar((sql, p), aplicacion(p["id"], base["porcion"], 15000))
    sql, p = nuevo_pago(base, metodo="efectivo", llave=None, hash=None, estado="pagado", operacion="op-7",
                        consumo=15000, total=15000, pagador=base["luis"])
    with pytest.raises(DBAPIError, match="uq_pago_operacion"):
        await ejecutar((sql, p), aplicacion(p["id"], base["porcion"], 15000))


async def test_un_solo_cobro_activo_por_pagador(base):
    sql, p = nuevo_pago(base, consumo=10000, total=10000)
    await ejecutar((sql, p), aplicacion(p["id"], base["porcion"], 10000))
    sql, p = nuevo_pago(base, consumo=10000, total=10000, estado="creando_cobro")
    with pytest.raises(DBAPIError, match="uq_pago_activo_por_pagador"):
        await ejecutar((sql, p), aplicacion(p["id"], base["porcion"], 10000))


async def test_otro_pagador_si_puede_tener_su_cobro(base):
    sql, p = nuevo_pago(base, consumo=10000, total=10000)
    await ejecutar((sql, p), aplicacion(p["id"], base["porcion"], 10000))
    sql, p = nuevo_pago(base, consumo=10000, total=10000, pagador=base["luis"], beneficiario=base["ana"])
    await ejecutar((sql, p), aplicacion(p["id"], base["porcion"], 10000))


async def test_transaccion_de_pey_no_se_aplica_dos_veces(base):
    sql, p = nuevo_pago(base, consumo=10000, total=10000, pagador=base["luis"])
    await ejecutar((sql, p), aplicacion(p["id"], base["porcion"], 10000),
                   ("UPDATE pago SET pey_transaccion_id = 'TX9' WHERE id = :id", {"id": p["id"]}))
    sql, q = nuevo_pago(base, consumo=10000, total=10000)
    with pytest.raises(DBAPIError, match="pey_transaccion_id"):
        await ejecutar((sql, q), aplicacion(q["id"], base["porcion"], 10000),
                       ("UPDATE pago SET pey_transaccion_id = 'TX9' WHERE id = :id", {"id": q["id"]}))


async def test_incidencia_por_transaccion_es_unica(base):
    ins = ("INSERT INTO incidencia_cobro (id, restaurante_id, transaccion_id, payload) "
           "VALUES (:id, :r, 'TX-HUERFANA', '{}')")
    await ejecutar((ins, {"id": uuid.uuid4(), "r": base["r"]}))
    with pytest.raises(DBAPIError, match="transaccion_id"):
        await ejecutar((ins, {"id": uuid.uuid4(), "r": base["r"]}))


async def test_incidencia_no_se_resuelve_sin_quien_ni_evidencia(base):
    ins = ("INSERT INTO incidencia_cobro (id, restaurante_id, transaccion_id, payload, estado) "
           "VALUES (:id, :r, 'TX-2', '{}', 'resuelta')")
    with pytest.raises(DBAPIError, match="ck_incidencia_resuelta"):
        await ejecutar((ins, {"id": uuid.uuid4(), "r": base["r"]}))


# --- libro de saldo a favor --------------------------------------------------------------------


async def test_saldo_se_lleva_como_libro_y_cuadra(base):
    await ejecutar(movimiento(base, "excedente_pago", 10000), movimiento(base, "uso", -8000))
    await ejecutar(movimiento(base, "devolucion", -2000, referencia="dev-1", staff=base["dueno"]))
    async with db.fabrica()() as s:
        saldo = (await s.execute(text("SELECT sum(monto_centavos) FROM movimiento_saldo"))).scalar_one()
    assert saldo == 0


async def test_no_se_usa_mas_saldo_del_que_hay(base):
    await ejecutar(movimiento(base, "excedente_pago", 5000))
    with pytest.raises(DBAPIError, match="saldo a favor insuficiente"):
        await ejecutar(movimiento(base, "uso", -5001))


async def test_saldo_no_se_edita_ni_se_borra(base):
    sql, p = movimiento(base, "excedente_pago", 5000)
    await ejecutar((sql, p))
    with pytest.raises(DBAPIError, match="solo inserción"):
        await ejecutar(("UPDATE movimiento_saldo SET monto_centavos = 9000 WHERE id = :id", {"id": p["id"]}))
    with pytest.raises(DBAPIError, match="solo inserción"):
        await ejecutar(("DELETE FROM movimiento_saldo WHERE id = :id", {"id": p["id"]}))


async def test_signo_del_movimiento_depende_del_tipo(base):
    with pytest.raises(DBAPIError, match="ck_saldo_signo"):
        await ejecutar(movimiento(base, "excedente_pago", -100))
    with pytest.raises(DBAPIError, match="ck_saldo_signo"):
        await ejecutar(movimiento(base, "uso", 100))


async def test_devolucion_pide_referencia_y_staff_y_no_se_repite(base):
    await ejecutar(movimiento(base, "excedente_pago", 10000))
    with pytest.raises(DBAPIError, match="ck_saldo_devolucion"):
        await ejecutar(movimiento(base, "devolucion", -1000))
    await ejecutar(movimiento(base, "devolucion", -1000, referencia="dev-9", staff=base["dueno"]))
    with pytest.raises(DBAPIError, match="uq_saldo_devolucion_ref"):
        await ejecutar(movimiento(base, "devolucion", -1000, referencia="dev-9", staff=base["dueno"]))


async def test_ajuste_manual_pide_motivo_y_staff(base):
    with pytest.raises(DBAPIError, match="ck_saldo_ajuste"):
        await ejecutar(movimiento(base, "ajuste", 500, staff=base["dueno"]))
    await ejecutar(movimiento(base, "ajuste", 500, motivo="cortesía", staff=base["dueno"]))


# --- configuración ------------------------------------------------------------------------------


@pytest.mark.parametrize("segundos", [359, 3601])
async def test_vigencia_del_qr_fuera_de_rango_se_rechaza(base, segundos):
    with pytest.raises(DBAPIError, match="ck_restaurante_vigencia_qr"):
        await ejecutar(("UPDATE restaurante SET vigencia_qr_s = :s WHERE id = :r", {"s": segundos, "r": base["r"]}))


async def test_folios_se_asignan_solos_y_no_se_repiten(base):
    sql, p = nuevo_pago(base, consumo=10000, total=10000)
    await ejecutar((sql, p), aplicacion(p["id"], base["porcion"], 10000))
    sql, q = nuevo_pago(base, consumo=10000, total=10000, pagador=base["luis"])
    await ejecutar((sql, q), aplicacion(q["id"], base["porcion"], 10000))
    async with db.fabrica()() as s:
        folios = (await s.execute(text("SELECT folio FROM pago ORDER BY folio"))).scalars().all()
        sesion = (await s.execute(text("SELECT folio FROM sesion_mesa"))).scalar_one()
    assert len(set(folios)) == 2 and all(f > 0 for f in folios) and sesion > 0
