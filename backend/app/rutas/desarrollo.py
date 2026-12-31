"""Solo con PEY_MODO=simulado: pagar un cobro sin banco, para probar y enseñar el flujo completo."""

from __future__ import annotations

import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app import db as base
from app.db import sesion_db
from app.dependencias import comensal_actual
from app.modelos import Comensal, Pago
from app.servicios import conciliacion

router = APIRouter(prefix="/api/dev", tags=["desarrollo"])


@router.post("/pagos/{pago_id}/simular")
async def simular(pago_id: uuid.UUID, request: Request, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    """Hace lo mismo que el webhook cuando el banco confirma."""
    pago = await db.get(Pago, pago_id)
    if yo is None or pago is None or pago.pagador_id != yo.id:
        raise HTTPException(404, "Ese pago no existe")
    pey_de = request.app.state.pey_de
    try:
        evento = pey_de(None).simular_pago(pago.pey_cobro_id)
    except KeyError:
        raise HTTPException(409, "El servidor se reinició y olvidó este cobro simulado; genera otro") from None
    restaurante_id = pago.restaurante_id
    await db.close()
    return {"resultado": await conciliacion.procesar_webhook(base.fabrica(), pey_de, restaurante_id, f"sim_{secrets.token_hex(8)}", evento)}
