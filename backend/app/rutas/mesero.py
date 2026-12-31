"""Vista del mesero (/mesero): operar mesas sin depender del celular de los comensales."""

from __future__ import annotations

import uuid

from typing import Literal

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import db as base
from app.db import sesion_db
from app.dependencias import con_rol, desde_evento, respuesta_sse
from app.modelos import Mesa, Pago, SesionMesa, UsuarioStaff
from app.servicios import cobros, division, pagos, pedidos, personal, sesiones, solicitudes, tiempo_real

router = APIRouter(prefix="/api/mesero", tags=["mesero"])
mesero = con_rol("mesero", "dueno")


class NuevoComensal(BaseModel):
    alias: str = Field(min_length=1, max_length=40)


class Mover(BaseModel):
    mesa_id: uuid.UUID


class ItemMesero(BaseModel):
    platillo_id: uuid.UUID
    comensal_id: uuid.UUID
    cantidad: int = Field(default=1, ge=1, le=pedidos.MAX_CANTIDAD)
    notas: str = Field(default="", max_length=200)


class Participante(BaseModel):
    comensal_id: uuid.UUID
    partes: int = Field(default=1, ge=1, le=20)


class Cancelar(BaseModel):
    motivo: str = Field(min_length=1, max_length=500)


class CobroManual(BaseModel):
    """Efectivo, terminal, transferencia o saldo a favor. El monto lo recalcula el servidor según la opción."""

    metodo: Literal["efectivo", "terminal", "spei", "saldo"]
    opcion: Literal["mis_platillos", "dividir", "toda_la_cuenta", "otra_cantidad"]
    pagador_id: uuid.UUID
    beneficiario_id: uuid.UUID | None = None
    monto: int | None = Field(default=None, gt=0, le=pagos.MONTO_MAX)
    personas: int | None = Field(default=None, ge=1, le=50)
    propina_porcentaje: int | None = Field(default=None, ge=0, le=100)
    propina_monto: int | None = Field(default=None, ge=0, le=pagos.MONTO_MAX)
    referencia: str | None = Field(default=None, max_length=80)
    # Lo genera la pantalla del mesero una vez por cobro: si el botón se aprieta dos veces, no duplica.
    operacion_id: str = Field(min_length=8, max_length=80)


class CobrarAviso(BaseModel):
    total_centavos: int = Field(gt=0)  # lo que el mesero tiene en pantalla; si la cuenta cambió, no se cobra
    referencia: str | None = Field(default=None, max_length=80)


class Dividir(BaseModel):
    personas: int = Field(ge=1, le=50)


class Cerrar(BaseModel):
    motivo: str | None = Field(default=None, max_length=500)


@router.get("/mesas")
async def mesas(mesa: list[uuid.UUID] = Query(default=[]), staff: UsuarioStaff = Depends(mesero), db: AsyncSession = Depends(sesion_db)):
    """Todo el piso, o solo las mesas que se pidan. Mismas consultas con una mesa que con veinte."""
    consulta = (
        select(Mesa, SesionMesa)
        .outerjoin(SesionMesa, (SesionMesa.mesa_id == Mesa.id) & SesionMesa.estado.in_(sesiones.ACTIVAS))
        .where(Mesa.restaurante_id == staff.restaurante_id, Mesa.activa.is_(True))
        .order_by(Mesa.numero)
    )
    if mesa:
        consulta = consulta.where(Mesa.id.in_(mesa))
    filas = (await db.execute(consulta)).all()
    abiertas = [s for _, s in filas if s]
    quietas = await sesiones.minutos_sin_movimiento(db, [s.id for s in abiertas])
    estados = await sesiones.snapshots(db, abiertas, para_staff=True)
    return [
        {
            "id": str(m.id),
            "numero": m.numero,
            "estado": s.estado if s else "libre",
            "minutos_sin_movimiento": quietas.get(s.id) if s else None,
            "sesion": estados[s.id] if s else None,
        }
        for m, s in filas
    ]


@router.post("/mesas/{mesa_id}/abrir")
async def abrir(mesa_id: uuid.UUID, staff: UsuarioStaff = Depends(mesero), db: AsyncSession = Depends(sesion_db)):
    sesion = await sesiones.abrir_por_mesero(db, staff, mesa_id)
    return await sesiones.snapshot(db, sesion, para_staff=True)


@router.get("/sesiones/{sesion_id}")
async def ver(sesion_id: uuid.UUID, staff: UsuarioStaff = Depends(mesero), db: AsyncSession = Depends(sesion_db)):
    sesion = await db.scalar(select(SesionMesa).where(SesionMesa.id == sesion_id, SesionMesa.restaurante_id == staff.restaurante_id))
    if sesion is None:
        raise sesiones.ErrorSesion("Esta sesión no existe", 404)
    return await sesiones.snapshot(db, sesion, para_staff=True)


@router.post("/sesiones/{sesion_id}/comensales", status_code=201)
async def comensal(sesion_id: uuid.UUID, datos: NuevoComensal, staff: UsuarioStaff = Depends(mesero), db: AsyncSession = Depends(sesion_db)):
    c = await sesiones.comensal_sin_telefono(db, staff, sesion_id, datos.alias)
    return {"id": str(c.id), "alias": c.alias, "color": c.color, "sin_telefono": True}


@router.post("/sesiones/{sesion_id}/codigo")
async def nuevo_codigo(sesion_id: uuid.UUID, staff: UsuarioStaff = Depends(mesero), db: AsyncSession = Depends(sesion_db)):
    """Código nuevo para unirse; también quita el bloqueo por intentos fallidos."""
    return await sesiones.snapshot(db, await sesiones.nuevo_codigo(db, staff, sesion_id), para_staff=True)


@router.post("/sesiones/{sesion_id}/mover")
async def mover(sesion_id: uuid.UUID, datos: Mover, staff: UsuarioStaff = Depends(mesero), db: AsyncSession = Depends(sesion_db)):
    sesion = await sesiones.mover(db, staff, sesion_id, datos.mesa_id)
    return await sesiones.snapshot(db, sesion, para_staff=True)


@router.post("/sesiones/{sesion_id}/cerrar")
async def cerrar(sesion_id: uuid.UUID, datos: Cerrar, staff: UsuarioStaff = Depends(mesero), db: AsyncSession = Depends(sesion_db)):
    sesion = await sesiones.cerrar(db, staff, sesion_id, motivo=datos.motivo)
    return await sesiones.snapshot(db, sesion, para_staff=True)


@router.post("/sesiones/{sesion_id}/reabrir")
async def reabrir(sesion_id: uuid.UUID, datos: Cancelar, staff: UsuarioStaff = Depends(mesero), db: AsyncSession = Depends(sesion_db)):
    sesion = await sesiones.reabrir(db, staff, sesion_id, datos.motivo)
    return await sesiones.snapshot(db, sesion, para_staff=True)


async def _snapshot(db: AsyncSession, sesion_id: uuid.UUID) -> dict:
    sesion = await db.get(SesionMesa, sesion_id)
    await db.refresh(sesion)
    return await sesiones.snapshot(db, sesion, para_staff=True)


@router.post("/sesiones/{sesion_id}/items", status_code=201)
async def agregar_item(sesion_id: uuid.UUID, datos: ItemMesero, staff: UsuarioStaff = Depends(mesero), db: AsyncSession = Depends(sesion_db)):
    await pedidos.agregar(db, sesion_id, staff, datos.platillo_id, datos.cantidad, datos.notas, para_comensal_id=datos.comensal_id)
    return await _snapshot(db, sesion_id)


@router.delete("/sesiones/{sesion_id}/items/{item_id}")
async def quitar_item(sesion_id: uuid.UUID, item_id: uuid.UUID, staff: UsuarioStaff = Depends(mesero), db: AsyncSession = Depends(sesion_db)):
    await pedidos.quitar(db, sesion_id, staff, item_id)
    return await _snapshot(db, sesion_id)


@router.put("/sesiones/{sesion_id}/items/{item_id}/participantes")
async def compartir(sesion_id: uuid.UUID, item_id: uuid.UUID, datos: list[Participante], staff: UsuarioStaff = Depends(mesero), db: AsyncSession = Depends(sesion_db)):
    await pedidos.compartir(db, sesion_id, staff, item_id, [(p.comensal_id, p.partes) for p in datos])
    return await _snapshot(db, sesion_id)


@router.post("/sesiones/{sesion_id}/rondas", status_code=201)
async def enviar_ronda(sesion_id: uuid.UUID, staff: UsuarioStaff = Depends(mesero), db: AsyncSession = Depends(sesion_db), if_match: int | None = Header(default=None)):
    await pedidos.enviar_ronda(db, sesion_id, staff, if_match)
    return await _snapshot(db, sesion_id)


@router.post("/sesiones/{sesion_id}/pagos", status_code=201)
async def cobrar(sesion_id: uuid.UUID, datos: CobroManual, response: Response, staff: UsuarioStaff = Depends(mesero), db: AsyncSession = Depends(sesion_db)):
    solicitud = pagos.Solicitud(
        metodo=datos.metodo,
        opcion=datos.opcion,
        pagador_id=datos.pagador_id,
        beneficiario_id=datos.beneficiario_id,
        monto=datos.monto,
        personas=datos.personas,
        propina_porcentaje=datos.propina_porcentaje,
        propina_monto=datos.propina_monto,
    )
    pago, nuevo = await pagos.reservar(
        db, sesion_id, solicitud, sesiones.Actor("staff", staff.id),
        operacion_id=datos.operacion_id, referencia=datos.referencia, restaurante_id=staff.restaurante_id,
    )
    if nuevo:
        await sesiones.cambio(db, await db.get(SesionMesa, sesion_id), "sesion.pago")
    else:
        response.status_code = 200
    await db.commit()
    return {"nuevo": nuevo, "pago": pagos.resumen(pago), "sesion": await _snapshot(db, sesion_id)}


@router.post("/solicitudes/{solicitud_id}/cobrar", status_code=201)
async def cobrar_aviso(solicitud_id: uuid.UUID, datos: CobrarAviso, response: Response, staff: UsuarioStaff = Depends(mesero), db: AsyncSession = Depends(sesion_db)):
    pago, nuevo = await solicitudes.cobrar(db, staff, solicitud_id, datos.total_centavos, datos.referencia)
    if not nuevo:
        response.status_code = 200
    return {"nuevo": nuevo, "pago": pagos.resumen(pago), "sesion": await _snapshot(db, pago.sesion_id)}


@router.post("/solicitudes/{solicitud_id}/descartar")
async def descartar_aviso(solicitud_id: uuid.UUID, staff: UsuarioStaff = Depends(mesero), db: AsyncSession = Depends(sesion_db)):
    return await _snapshot(db, await solicitudes.descartar(db, staff, solicitud_id))


@router.post("/sesiones/{sesion_id}/division")
async def acordar_division(sesion_id: uuid.UUID, datos: Dividir, staff: UsuarioStaff = Depends(mesero), db: AsyncSession = Depends(sesion_db)):
    await division.acordar(db, sesion_id, datos.personas, sesiones.Actor("staff", staff.id), staff.restaurante_id)
    return await _snapshot(db, sesion_id)


@router.post("/pagos/{pago_id}/cancelar")
async def cancelar_qr(pago_id: uuid.UUID, datos: Cancelar, request: Request, staff: UsuarioStaff = Depends(mesero), db: AsyncSession = Depends(sesion_db)):
    """Cancela un QR CoDi pendiente; antes le pregunta a pey si ya se pagó."""
    pago = await db.get(Pago, pago_id)
    if pago is None or pago.restaurante_id != staff.restaurante_id:
        raise sesiones.ErrorSesion("Ese pago no existe", 404)
    await db.close()
    pago = await cobros.cancelar_codi(base.fabrica(), request.app.state.pey_de, pago_id, sesiones.Actor("staff", staff.id), datos.motivo)
    return pagos.resumen(pago)


@router.post("/rondas/{ronda_id}/entregar")
async def entregar(ronda_id: uuid.UUID, staff: UsuarioStaff = Depends(mesero), db: AsyncSession = Depends(sesion_db)):
    ronda = await pedidos.cambiar_estado_ronda(db, staff, ronda_id, "entregado")
    return {"id": str(ronda.id), "estado": ronda.estado}


@router.post("/items/{item_id}/cancelar")
async def cancelar(item_id: uuid.UUID, datos: Cancelar, staff: UsuarioStaff = Depends(mesero), db: AsyncSession = Depends(sesion_db)):
    item = await pedidos.cancelar_item(db, staff, item_id, datos.motivo)
    return await _snapshot(db, item.sesion_id)


@router.get("/eventos")
async def eventos(
    request: Request,
    staff: UsuarioStaff = Depends(mesero),
    db: AsyncSession = Depends(sesion_db),
    desde: int | None = Depends(desde_evento),
):
    # La sesión con la que se validó al personal quedaría abierta mientras viva el stream.
    await db.close()
    canales = personal.canales(staff.id, tiempo_real.canal_piso(staff.restaurante_id))
    return respuesta_sse(tiempo_real.stream(base.fabrica(), canales, desde, vigente=personal.sigue_vigente(request.state.sesion_staff)))
