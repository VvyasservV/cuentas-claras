"""Lo que usa el comensal desde su celular (/mesa/:qr_token)."""

from __future__ import annotations

import re
import uuid

from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import db as base, seguridad
from app.db import sesion_db
from app.dependencias import comensal_actual, config, desde_evento, respuesta_sse
from app.modelos import Categoria, Comensal, Mesa, Pago, Platillo, SesionMesa
from app.servicios import cobros, division, limites, marca as marcas, pagos, pedidos, propuestas, sesiones, solicitudes
from app.servicios.formas_pago import formas_de
from app.servicios.privacidad import responsable_de

router = APIRouter(prefix="/api", tags=["cliente"])


class Participante(BaseModel):
    comensal_id: uuid.UUID
    partes: int = Field(default=1, ge=1, le=20)


class NuevoItem(BaseModel):
    platillo_id: uuid.UUID
    cantidad: int = Field(default=1, ge=1, le=pedidos.MAX_CANTIDAD)
    notas: str = Field(default="", max_length=200)
    # Opcional: para agregar un platillo ya compartido (o para otra persona) en una sola llamada.
    participantes: list[Participante] | None = Field(default=None, min_length=1, max_length=30)
    # Lo genera la pantalla una vez por alta: si el envío se repite, no se duplica el platillo.
    cliente_item_id: str | None = Field(default=None, min_length=8, max_length=80)


class EditarItem(BaseModel):
    cantidad: int | None = Field(default=None, ge=1, le=pedidos.MAX_CANTIDAD)
    notas: str | None = Field(default=None, max_length=200)


class Dividir(BaseModel):
    personas: int = Field(ge=1, le=50)


class RespuestaDivision(BaseModel):
    personas: int = Field(ge=1, le=50)  # el número que veía al responder
    acepta: bool


class PagoCodi(BaseModel):
    """Lo que elige el comensal. El monto final lo calcula el servidor al confirmar."""

    opcion: Literal["mis_platillos", "dividir", "toda_la_cuenta", "otra_cantidad"]
    beneficiario_id: uuid.UUID | None = None
    monto: int | None = Field(default=None, gt=0, le=pagos.MONTO_MAX)
    personas: int | None = Field(default=None, ge=1, le=50)
    propina_porcentaje: int | None = Field(default=None, ge=0, le=100)
    propina_monto: int | None = Field(default=None, ge=0, le=pagos.MONTO_MAX)
    # Si viene, el cobro llega como notificación al banco en vez de QR. Se revisa en `celular`, no
    # aquí, porque los errores de validación repiten lo que se mandó.
    telefono: str | None = Field(default=None, repr=False)

    def celular(self) -> str | None:
        if self.telefono is None:
            return None
        numero = re.sub(r"[\s()-]", "", self.telefono).removeprefix("+52")
        if not re.fullmatch(r"[0-9]{10}", numero):
            raise HTTPException(422, "Escribe los 10 dígitos de tu celular")
        return numero

    def solicitud(self, yo: Comensal) -> pagos.Solicitud:
        return pagos.Solicitud(
            metodo="codi", opcion=self.opcion, pagador_id=yo.id, beneficiario_id=self.beneficiario_id,
            monto=self.monto, personas=self.personas, propina_porcentaje=self.propina_porcentaje, propina_monto=self.propina_monto,
            canal="banco" if self.telefono else "qr",
        )


class CobroEnMesa(BaseModel):
    """Avisa al personal cómo quiere pagar. El total lo calcula el servidor."""

    forma: Literal["efectivo", "tarjeta", "wallet", "spei"]
    opcion: Literal["mis_platillos", "dividir", "toda_la_cuenta", "otra_cantidad"]
    monto: int | None = Field(default=None, gt=0, le=pagos.MONTO_MAX)
    personas: int | None = Field(default=None, ge=1, le=50)
    propina_porcentaje: int | None = Field(default=None, ge=0, le=100)


class Unirse(BaseModel):
    alias: str = Field(min_length=1, max_length=40)
    codigo: str | None = Field(default=None, max_length=4)


async def _menu(db: AsyncSession, restaurante_id: uuid.UUID) -> list[dict]:
    categorias = await db.scalars(
        select(Categoria).where(Categoria.restaurante_id == restaurante_id, Categoria.activa.is_(True)).order_by(Categoria.orden, Categoria.nombre)
    )
    platillos = await db.scalars(
        select(Platillo).where(Platillo.restaurante_id == restaurante_id, Platillo.archivado.is_(False)).order_by(Platillo.orden, Platillo.nombre)
    )
    por_categoria: dict[uuid.UUID, list[dict]] = {}
    for p in platillos:
        por_categoria.setdefault(p.categoria_id, []).append(
            {
                "id": str(p.id),
                "nombre": p.nombre,
                "descripcion": p.descripcion,
                "precio_centavos": p.precio_centavos,
                "foto_url": p.foto_url,
                "disponible": p.disponible,
            }
        )
    return [{"id": str(c.id), "nombre": c.nombre, "platillos": por_categoria.get(c.id, [])} for c in categorias]


@router.get("/mesas/{qr_token}")
async def ver_mesa(qr_token: str, request: Request, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    mesa, restaurante = await sesiones.mesa_por_qr(db, qr_token)
    sesion = await sesiones.sesion_activa(db, mesa.id)
    mio = yo if (yo and sesion and yo.sesion_id == sesion.id) else None
    movida = False
    if yo and not mio:
        otra = await db.get(SesionMesa, yo.sesion_id)
        if otra.estado in sesiones.ACTIVAS and otra.restaurante_id == restaurante.id and await sesiones.se_movio_de(db, otra, mesa.id):
            sesion, mio, movida, mesa = otra, yo, True, await db.get(Mesa, otra.mesa_id)
    return {
        "restaurante": {"nombre": restaurante.nombre, "pide_codigo": restaurante.pide_codigo_sesion},
        "marca": marcas.marca_de(restaurante.marca).publica(),
        "mesa": {"numero": mesa.numero},
        "movida": movida,
        "cobro_a_banco": restaurante.cobro_a_banco,
        "mesa_autonoma": restaurante.mesa_autonoma and restaurante.dividir_por_acuerdo,
        "formas": {
            "codi": bool(restaurante.pey_api_key_cifrada) or config(request).pey_modo == "simulado",
            **formas_de(restaurante.formas_pago).model_dump(),
        },
        "sesion": await sesiones.snapshot(db, sesion, yo=mio.id) if mio else None,
        "aviso": {"slug": restaurante.slug, "responsable": responsable_de(restaurante.privacidad)},
        "sesion_activa": sesion is not None,
        "puede_abrir": restaurante.apertura_sesion != "mesero",
        "menu": await _menu(db, restaurante.id),
    }


@router.post("/mesas/{qr_token}/unirse")
async def unirse(qr_token: str, datos: Unirse, request: Request, response: Response, db: AsyncSession = Depends(sesion_db)):
    sesion, comensal, token = await sesiones.unirse(db, qr_token, datos.alias, datos.codigo)
    response.set_cookie(
        seguridad.COOKIE_COMENSAL,
        token,
        httponly=True,
        secure=config(request).cookies_seguras,
        samesite="lax",
        max_age=12 * 3600,
    )
    return await sesiones.snapshot(db, sesion, yo=comensal.id)


async def _sesion_del_comensal(db: AsyncSession, sesion_id: uuid.UUID, yo: Comensal | None) -> SesionMesa:
    if yo is None or yo.sesion_id != sesion_id:
        raise HTTPException(403, "Únete a la mesa escaneando el QR")
    sesion = await db.get(SesionMesa, sesion_id)
    if sesion is None:
        raise HTTPException(404, "Esta sesión no existe")
    return sesion


@router.get("/sesiones/{sesion_id}")
async def ver_sesion(sesion_id: uuid.UUID, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    sesion = await _sesion_del_comensal(db, sesion_id, yo)
    return await sesiones.snapshot(db, sesion, yo=yo.id)


@router.post("/sesiones/{sesion_id}/pedir-cuenta")
async def pedir_cuenta(sesion_id: uuid.UUID, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    await _sesion_del_comensal(db, sesion_id, yo)
    sesion = await sesiones.pedir_cuenta(db, sesion_id)
    return await sesiones.snapshot(db, sesion, yo=yo.id)


@router.get("/sesiones/{sesion_id}/eventos")
async def eventos_sesion(
    sesion_id: uuid.UUID,
    db: AsyncSession = Depends(sesion_db),
    yo: Comensal | None = Depends(comensal_actual),
    desde: int | None = Depends(desde_evento),
):
    sesion = await _sesion_del_comensal(db, sesion_id, yo)
    await db.close()
    return respuesta_sse(sesiones.stream_de_mesa(base.fabrica(), sesion_id, sesion.restaurante_id, desde, yo.id))


def _yo(yo: Comensal | None) -> Comensal:
    if yo is None:
        raise HTTPException(403, "Únete a la mesa escaneando el QR")
    return yo


async def _responder(db: AsyncSession, sesion_id: uuid.UUID, yo: Comensal) -> dict:
    sesion = await db.get(SesionMesa, sesion_id)
    await db.refresh(sesion)
    return await sesiones.snapshot(db, sesion, yo=yo.id)


@router.post("/sesiones/{sesion_id}/items", status_code=201)
async def agregar_item(sesion_id: uuid.UUID, datos: NuevoItem, response: Response, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    _, nuevo = await pedidos.agregar(
        db, sesion_id, _yo(yo), datos.platillo_id, datos.cantidad, datos.notas,
        participantes=[(p.comensal_id, p.partes) for p in datos.participantes] if datos.participantes else None,
        cliente_item_id=datos.cliente_item_id,
    )
    if not nuevo:
        response.status_code = 200
    return await _responder(db, sesion_id, yo)


@router.patch("/sesiones/{sesion_id}/items/{item_id}")
async def editar_item(sesion_id: uuid.UUID, item_id: uuid.UUID, datos: EditarItem, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    await pedidos.editar(db, sesion_id, _yo(yo), item_id, datos.cantidad, datos.notas)
    return await _responder(db, sesion_id, yo)


@router.delete("/sesiones/{sesion_id}/items/{item_id}")
async def quitar_item(sesion_id: uuid.UUID, item_id: uuid.UUID, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    await pedidos.quitar(db, sesion_id, _yo(yo), item_id)
    return await _responder(db, sesion_id, yo)


@router.put("/sesiones/{sesion_id}/items/{item_id}/participantes")
async def compartir(sesion_id: uuid.UUID, item_id: uuid.UUID, datos: list[Participante], response: Response, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    """200 si se aplicó; 202 si alguien pagaría más y quedó como propuesta por aceptar."""
    if not await propuestas.repartir(db, sesion_id, _yo(yo), item_id, [(p.comensal_id, p.partes) for p in datos]):
        response.status_code = 202
    return await _responder(db, sesion_id, yo)


@router.post("/sesiones/{sesion_id}/propuestas/{propuesta_id}/aceptar")
async def aceptar_propuesta(sesion_id: uuid.UUID, propuesta_id: uuid.UUID, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    await propuestas.aceptar(db, sesion_id, _yo(yo), propuesta_id)
    return await _responder(db, sesion_id, yo)


@router.post("/sesiones/{sesion_id}/propuestas/{propuesta_id}/rechazar")
async def rechazar_propuesta(sesion_id: uuid.UUID, propuesta_id: uuid.UUID, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    await propuestas.rechazar(db, sesion_id, _yo(yo), propuesta_id)
    return await _responder(db, sesion_id, yo)


@router.post("/sesiones/{sesion_id}/division")
async def acordar_division(sesion_id: uuid.UUID, datos: Dividir, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    """Entre cuántos se divide lo que falta. Vale para toda la mesa."""
    await _sesion_del_comensal(db, sesion_id, yo)
    await division.acordar(db, sesion_id, datos.personas, sesiones.Actor("comensal", yo.id))
    return await _responder(db, sesion_id, yo)


@router.post("/sesiones/{sesion_id}/division/respuesta")
async def responder_division(sesion_id: uuid.UUID, datos: RespuestaDivision, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    await _sesion_del_comensal(db, sesion_id, yo)
    await division.responder(db, sesion_id, yo.id, datos.personas, datos.acepta)
    return await _responder(db, sesion_id, yo)


@router.post("/sesiones/{sesion_id}/rondas", status_code=201)
async def enviar_ronda(
    sesion_id: uuid.UUID,
    db: AsyncSession = Depends(sesion_db),
    yo: Comensal | None = Depends(comensal_actual),
    if_match: int | None = Header(default=None),
):
    await pedidos.enviar_ronda(db, sesion_id, _yo(yo), if_match)
    return await _responder(db, sesion_id, yo)


@router.post("/sesiones/{sesion_id}/pagos/cotizar")
async def cotizar(sesion_id: uuid.UUID, datos: PagoCodi, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    await _sesion_del_comensal(db, sesion_id, yo)
    return await cobros.cotizar(db, sesion_id, datos.solicitud(yo))


@router.post("/sesiones/{sesion_id}/pagos", status_code=201)
async def pagar_codi(
    sesion_id: uuid.UUID,
    datos: PagoCodi,
    request: Request,
    db: AsyncSession = Depends(sesion_db),
    yo: Comensal | None = Depends(comensal_actual),
    idempotency_key: str | None = Header(default=None, min_length=8, max_length=80),
):
    sesion = await _sesion_del_comensal(db, sesion_id, yo)
    if not idempotency_key:
        raise HTTPException(422, "Falta el encabezado Idempotency-Key")
    celular = datos.celular()
    if celular and not await pagos.ya_pedido(db, sesion.restaurante_id, idempotency_key):
        # Cada cobro es una notificación en el teléfono de alguien: que no sirva para molestar.
        llave = config(request).secret_key
        await limites.contar(db, limites.limite(llave, "banco", celular, 5, 15), limites.limite(llave, "banco-de", str(yo.id), 8, 15))
    await db.close()  # no se queda una conexión abierta mientras se espera a pey
    pago = await cobros.crear_codi(base.fabrica(), request.app.state.pey_de, sesion_id, datos.solicitud(yo), sesiones.Actor("comensal", yo.id), idempotency_key, celular)
    return pagos.resumen(pago, con_qr=True)


@router.post("/sesiones/{sesion_id}/cobro-en-mesa", status_code=201)
async def cobro_en_mesa(sesion_id: uuid.UUID, datos: CobroEnMesa, request: Request, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    await _sesion_del_comensal(db, sesion_id, yo)
    # Cada aviso suena en la pantalla del personal.
    await limites.contar(db, limites.limite(config(request).secret_key, "aviso-cobro", str(yo.id), 20, 15))
    await solicitudes.pedir(db, sesion_id, yo.id, datos.forma, datos.opcion, monto=datos.monto, personas=datos.personas, propina_porcentaje=datos.propina_porcentaje)
    return await _responder(db, sesion_id, yo)


@router.delete("/sesiones/{sesion_id}/cobro-en-mesa")
async def quitar_cobro_en_mesa(sesion_id: uuid.UUID, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    await _sesion_del_comensal(db, sesion_id, yo)
    await solicitudes.retirar(db, sesion_id, yo.id)
    return await _responder(db, sesion_id, yo)


async def _pago_mio(db: AsyncSession, sesion_id: uuid.UUID, pago_id: uuid.UUID, yo: Comensal | None) -> Pago:
    await _sesion_del_comensal(db, sesion_id, yo)
    pago = await db.get(Pago, pago_id)
    if pago is None or pago.sesion_id != sesion_id or pago.pagador_id != yo.id:
        raise HTTPException(404, "Ese pago no existe")
    return pago


@router.get("/sesiones/{sesion_id}/pagos/{pago_id}")
async def ver_pago(sesion_id: uuid.UUID, pago_id: uuid.UUID, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    return pagos.resumen(await _pago_mio(db, sesion_id, pago_id, yo), con_qr=True)


@router.post("/sesiones/{sesion_id}/pagos/{pago_id}/cancelar")
async def cancelar_pago(sesion_id: uuid.UUID, pago_id: uuid.UUID, request: Request, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    await _pago_mio(db, sesion_id, pago_id, yo)
    await db.close()
    pago = await cobros.cancelar_codi(base.fabrica(), request.app.state.pey_de, pago_id, sesiones.Actor("comensal", yo.id), "el comensal cambió de forma de pago")
    return pagos.resumen(pago)
