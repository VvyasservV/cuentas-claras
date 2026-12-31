"""Recorta las respuestas de pey ya guardadas: sin CLABE ni banco de quien pagó.

No se puede deshacer: lo borrado no se recupera. La lista de campos es la de `servicios/evidencia.py`
al momento de escribirla. No cambia la estructura, así que la versión anterior sigue funcionando.

Revision ID: c41d7a90f2e6
Revises: b3f8d1620e5c
Create Date: 2026-12-31
"""

from typing import Sequence, Union

from alembic import op

revision: str = "c41d7a90f2e6"
down_revision: Union[str, Sequence[str], None] = "b3f8d1620e5c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CAMPOS = ("id", "transactionId", "codiQrId", "type", "status", "amount", "currency", "dateCreated", "datePaid")


def _dato(*rutas: str) -> str:
    """El primer valor que sea texto o número."""
    casos = " ".join(f"WHEN jsonb_typeof({r}) IN ('string', 'number') THEN {r}" for r in rutas)
    return f"CASE {casos} END"


def _recorte(x: str) -> str:
    pares = [f"'{c}', {_dato(f'{x}->' + repr(c))}" for c in CAMPOS]
    pares.append(f"'trackingKey', {_dato(f"{x}->'trackingKey'", f"{x}->'metadata'->'trackingKey'")}")
    pares.append(f"'pago_id', {_dato(f"{x}->'pago_id'", f"{x}->'metadata'->'externalMetadata'->'pago_id'", f"{x}->'metadata'->'pago_id'")}")
    return f"jsonb_strip_nulls(jsonb_build_object({', '.join(pares)}))"


def _dentro(tabla: str, clave: str) -> str:
    x = f"resolucion->'{clave}'"
    return (
        f"UPDATE {tabla} SET resolucion = resolucion || jsonb_build_object('{clave}', {_recorte(f'({x})')}) "
        f"WHERE jsonb_typeof({x}) = 'object'"
    )


LIMPIEZA = (
    f"UPDATE webhook_recibido SET payload = {_recorte('payload')}",
    f"UPDATE incidencia_cobro SET payload = {_recorte('payload')}",
    _dentro("pago", "transaccion"),
    _dentro("pago", "pey"),
    _dentro("incidencia_cobro", "pey"),
)


def upgrade() -> None:
    for orden in LIMPIEZA:
        op.execute(orden)


def downgrade() -> None:
    pass  # los datos borrados no vuelven, y la versión anterior no los necesita
