"""Webhook de pey. Cada restaurante registra en pey su propia URL y se verifica con su secreto."""

from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from standardwebhooks.webhooks import Webhook, WebhookVerificationError

from app import db as base
from app.cifrado import Cifrador
from app.cuerpos import leer
from app.modelos import Restaurante
from app.servicios import conciliacion

log = logging.getLogger("cuentas.webhooks")
MAX_BYTES = 65_536  # un evento de pey pesa unos cientos de bytes
router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


@router.post("/pey/{restaurante_id}")
async def webhook_pey(restaurante_id: uuid.UUID, request: Request):
    async with base.fabrica()() as db:
        restaurante = await db.get(Restaurante, restaurante_id)
    if restaurante is None or not restaurante.pey_webhook_secret_cifrado:
        raise HTTPException(404, "webhook no configurado")
    secreto = Cifrador(request.app.state.config.fernet_key).descifrar(restaurante.pey_webhook_secret_cifrado)
    cuerpo = await leer(request, MAX_BYTES)  # bytes crudos: la firma se calcula sobre esto
    headers = {k.lower(): v for k, v in request.headers.items()}
    try:
        evento = Webhook(secreto).verify(cuerpo, headers)
    except WebhookVerificationError:
        log.warning("webhook con firma inválida (restaurante %s)", restaurante_id)
        raise HTTPException(401, "firma inválida")
    try:
        resultado = await conciliacion.procesar_webhook(
            base.fabrica(), request.app.state.pey_de, restaurante_id, headers["webhook-id"], evento
        )
    except conciliacion.PeyNoConfirma as e:
        log.warning("webhook %s sin confirmar: %s", headers.get("webhook-id"), e)
        return JSONResponse({"ok": False}, status_code=503)  # pey reintenta
    return {"ok": True, "resultado": resultado}
