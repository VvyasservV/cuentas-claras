"""Qué se guarda de cada respuesta de pey.

pey manda también la CLABE y el banco de quien pagó. Se usa la respuesta completa mientras se aplica
el pago y se guarda solo esta lista: si pey agrega un campo, no entra hasta que alguien lo decida.
Con el `id` se le puede volver a preguntar por la transacción.
"""

from __future__ import annotations

from typing import Any

CAMPOS = ("id", "transactionId", "codiQrId", "type", "status", "amount", "currency", "dateCreated", "datePaid")
MAX_TEXTO = 120


def _dato(valor: Any) -> Any:
    """Solo textos y números: un objeto podría traer cualquier cosa adentro."""
    if isinstance(valor, str):
        return valor[:MAX_TEXTO]
    return valor if isinstance(valor, (int, float)) and not isinstance(valor, bool) else None


def _dict(valor: Any) -> dict[str, Any]:
    return valor if isinstance(valor, dict) else {}


def resumen(datos: Any) -> dict[str, Any] | None:
    """El recorte de una transacción o de un aviso. None si pey no mandó nada."""
    if datos is None:
        return None
    datos = _dict(datos)
    meta = _dict(datos.get("metadata"))
    externa = _dict(meta.get("externalMetadata"))
    corto = {c: datos.get(c) for c in CAMPOS}
    corto["trackingKey"] = datos.get("trackingKey") or meta.get("trackingKey")
    corto["pago_id"] = datos.get("pago_id") or externa.get("pago_id") or meta.get("pago_id")
    return {c: v for c, valor in corto.items() if (v := _dato(valor)) is not None}
