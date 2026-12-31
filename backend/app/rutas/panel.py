"""Panel del dueño: marca, impresora, menú, mesas, conexión con pey y bandeja de pagos por revisar."""

from __future__ import annotations

import secrets
import uuid

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app import db as base
from app.cifrado import Cifrador
from app.db import sesion_db
from app.dependencias import con_rol, staff_actual
from app.modelos import Auditoria, Categoria, Mesa, Pago, Platillo, Restaurante, UsuarioStaff
from app.servicios import conciliacion, marca as marcas, pagos, tiempo_real
from app.servicios.formas_pago import FormasPago, formas_de
from app.servicios.privacidad import Responsable, responsable_de

router = APIRouter(prefix="/api/panel", tags=["panel"])
dueno = con_rol("dueno")


async def _restaurante(db: AsyncSession, staff: UsuarioStaff, bloquear: bool = False) -> Restaurante:
    q = select(Restaurante).where(Restaurante.id == staff.restaurante_id)
    if bloquear:
        q = q.with_for_update()
    return await db.scalar(q)


def _auditar(db: AsyncSession, staff: UsuarioStaff, accion: str, antes=None, despues=None) -> None:
    db.add(Auditoria(restaurante_id=staff.restaurante_id, actor_tipo="staff", actor_id=staff.id, accion=accion, antes=antes, despues=despues))


# --- Configuración que lee todo el equipo (mesero, cocina, caja) ---


@router.get("/config")
async def ver_config(staff: UsuarioStaff = Depends(staff_actual), db: AsyncSession = Depends(sesion_db)):
    r = await _restaurante(db, staff)
    return {
        "restaurante": {"nombre": r.nombre, "slug": r.slug},
        "marca": marcas.marca_de(r.marca).publica(),
        "impresion": marcas.impresion_de(r.impresion).model_dump() | {"columnas": marcas.impresion_de(r.impresion).columnas},
        "ajustes": {
            "apertura_sesion": r.apertura_sesion,
            "comensal_puede_enviar": r.comensal_puede_enviar,
            "pide_codigo_sesion": r.pide_codigo_sesion,
            "dividir_por_acuerdo": r.dividir_por_acuerdo,
            "mesa_autonoma": r.mesa_autonoma,
            "max_unidades_ronda": r.max_unidades_ronda,
        },
    }


# --- Marca e impresora (solo el dueño) ---


@router.put("/marca")
async def guardar_marca(datos: marcas.Marca, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    r = await _restaurante(db, staff, bloquear=True)
    antes = r.marca
    r.marca = datos.model_dump(mode="json")
    _auditar(db, staff, "marca.actualizar", antes, r.marca)
    tiempo_real.publicar(db, r.id, tiempo_real.canal_menu(r.id), "menu.marca", datos.publica())
    await db.commit()
    return datos.publica()


@router.put("/impresion")
async def guardar_impresion(datos: marcas.Impresion, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    r = await _restaurante(db, staff, bloquear=True)
    r.impresion = datos.model_dump()
    _auditar(db, staff, "impresion.actualizar", None, r.impresion)
    await db.commit()
    return r.impresion | {"columnas": datos.columnas}


class Ajustes(BaseModel):
    apertura_sesion: str | None = None
    comensal_puede_enviar: bool | None = None
    pide_codigo_sesion: bool | None = None
    dividir_por_acuerdo: bool | None = None
    mesa_autonoma: bool | None = None
    max_unidades_ronda: int | None = Field(default=None, ge=1, le=1000)  # vacío = sin tope


@router.patch("/ajustes")
async def guardar_ajustes(datos: Ajustes, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    from app.modelos import APERTURAS

    r = await _restaurante(db, staff, bloquear=True)
    cambios = datos.model_dump(exclude_unset=True)
    if any(v is None for k, v in cambios.items() if k != "max_unidades_ronda"):
        raise HTTPException(422, "Falta un valor")
    if "apertura_sesion" in cambios and cambios["apertura_sesion"] not in APERTURAS:
        raise HTTPException(422, "Forma de abrir la mesa no válida")
    antes = {k: getattr(r, k) for k in cambios}
    for k, v in cambios.items():
        setattr(r, k, v)
    _auditar(db, staff, "ajustes.actualizar", antes, cambios)
    await db.commit()
    return cambios


# --- Menú ---


class NuevaCategoria(BaseModel):
    nombre: str = Field(min_length=1, max_length=80)
    orden: int = 0


class EditarCategoria(BaseModel):
    nombre: str | None = Field(default=None, min_length=1, max_length=80)
    orden: int | None = None
    activa: bool | None = None


class NuevoPlatillo(BaseModel):
    categoria_id: uuid.UUID
    nombre: str = Field(min_length=1, max_length=120)
    descripcion: str = Field(default="", max_length=500)
    precio_centavos: int = Field(gt=0, le=10_000_000)
    foto_url: marcas.UrlImagen | None = None
    orden: int = 0


class EditarPlatillo(BaseModel):
    categoria_id: uuid.UUID | None = None
    nombre: str | None = Field(default=None, min_length=1, max_length=120)
    descripcion: str | None = Field(default=None, max_length=500)
    precio_centavos: int | None = Field(default=None, gt=0, le=10_000_000)
    foto_url: marcas.UrlImagen | None = None
    orden: int | None = None
    disponible: bool | None = None
    archivado: bool | None = None


def _platillo(p: Platillo) -> dict:
    return {
        "id": str(p.id),
        "categoria_id": str(p.categoria_id),
        "nombre": p.nombre,
        "descripcion": p.descripcion,
        "precio_centavos": p.precio_centavos,
        "foto_url": p.foto_url,
        "disponible": p.disponible,
        "archivado": p.archivado,
        "orden": p.orden,
    }


async def _categoria(db: AsyncSession, staff: UsuarioStaff, categoria_id: uuid.UUID) -> Categoria:
    c = await db.get(Categoria, categoria_id)
    if c is None or c.restaurante_id != staff.restaurante_id:
        raise HTTPException(404, "Esa categoría no existe")
    return c


async def _platillo_de(db: AsyncSession, staff: UsuarioStaff, platillo_id: uuid.UUID) -> Platillo:
    p = await db.get(Platillo, platillo_id)
    if p is None or p.restaurante_id != staff.restaurante_id:
        raise HTTPException(404, "Ese platillo no existe")
    return p


@router.get("/menu")
async def ver_menu(staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    cats = await db.scalars(select(Categoria).where(Categoria.restaurante_id == staff.restaurante_id).order_by(Categoria.orden, Categoria.nombre))
    plats = await db.scalars(select(Platillo).where(Platillo.restaurante_id == staff.restaurante_id).order_by(Platillo.orden, Platillo.nombre))
    return {
        "categorias": [{"id": str(c.id), "nombre": c.nombre, "orden": c.orden, "activa": c.activa} for c in cats],
        "platillos": [_platillo(p) for p in plats],
    }


@router.post("/categorias", status_code=201)
async def crear_categoria(datos: NuevaCategoria, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    c = Categoria(restaurante_id=staff.restaurante_id, nombre=datos.nombre.strip(), orden=datos.orden)
    db.add(c)
    await db.commit()
    return {"id": str(c.id), "nombre": c.nombre, "orden": c.orden, "activa": c.activa}


@router.patch("/categorias/{categoria_id}")
async def editar_categoria(categoria_id: uuid.UUID, datos: EditarCategoria, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    c = await _categoria(db, staff, categoria_id)
    for k, v in datos.model_dump(exclude_none=True).items():
        setattr(c, k, v)
    await db.commit()
    return {"id": str(c.id), "nombre": c.nombre, "orden": c.orden, "activa": c.activa}


@router.post("/platillos", status_code=201)
async def crear_platillo(datos: NuevoPlatillo, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    await _categoria(db, staff, datos.categoria_id)
    p = Platillo(
        restaurante_id=staff.restaurante_id,
        categoria_id=datos.categoria_id,
        nombre=datos.nombre.strip(),
        descripcion=datos.descripcion.strip(),
        precio_centavos=datos.precio_centavos,
        foto_url=datos.foto_url,
        orden=datos.orden,
    )
    db.add(p)
    await db.commit()
    return _platillo(p)


@router.patch("/platillos/{platillo_id}")
async def editar_platillo(platillo_id: uuid.UUID, datos: EditarPlatillo, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    p = await _platillo_de(db, staff, platillo_id)
    cambios = datos.model_dump(exclude_unset=True, mode="json")
    if "categoria_id" in cambios and cambios["categoria_id"]:
        await _categoria(db, staff, uuid.UUID(cambios["categoria_id"]))
        cambios["categoria_id"] = uuid.UUID(cambios["categoria_id"])
    antes = {"precio_centavos": p.precio_centavos} if "precio_centavos" in cambios else None
    for k, v in cambios.items():
        if v is None and k not in ("foto_url",):
            continue
        setattr(p, k, v)
    if antes:
        # Los items ya pedidos guardan su precio; cambiarlo aquí solo afecta pedidos nuevos.
        _auditar(db, staff, "platillo.precio", antes, {"precio_centavos": p.precio_centavos, "platillo_id": str(p.id)})
    tiempo_real.publicar(db, staff.restaurante_id, tiempo_real.canal_menu(staff.restaurante_id), "menu.actualizado", {"platillo_id": str(p.id)})
    await db.commit()
    return _platillo(p)


# --- Mesas ---


class NuevaMesa(BaseModel):
    numero: str = Field(min_length=1, max_length=20)


@router.get("/mesas")
async def ver_mesas(staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    mesas = await db.scalars(select(Mesa).where(Mesa.restaurante_id == staff.restaurante_id).order_by(func.length(Mesa.numero), Mesa.numero))
    return [{"id": str(m.id), "numero": m.numero, "qr_token": m.qr_token, "activa": m.activa} for m in mesas]


@router.post("/mesas", status_code=201)
async def crear_mesa(datos: NuevaMesa, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    m = Mesa(restaurante_id=staff.restaurante_id, numero=datos.numero.strip(), qr_token=secrets.token_urlsafe(12))
    db.add(m)
    await db.commit()
    return {"id": str(m.id), "numero": m.numero, "qr_token": m.qr_token, "activa": m.activa}


@router.post("/mesas/{mesa_id}/nuevo-qr")
async def rotar_qr(mesa_id: uuid.UUID, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    """Por si alguien se llevó foto del QR: el viejo deja de funcionar."""
    m = await db.get(Mesa, mesa_id)
    if m is None or m.restaurante_id != staff.restaurante_id:
        raise HTTPException(404, "Esa mesa no existe")
    m.qr_token = secrets.token_urlsafe(12)
    _auditar(db, staff, "mesa.nuevo_qr", None, {"mesa_id": str(m.id)})
    await db.commit()
    return {"id": str(m.id), "numero": m.numero, "qr_token": m.qr_token, "activa": m.activa}


# --- Conexión con pey y bandeja de pagos por revisar ---


class ConexionPey(BaseModel):
    """Se guardan cifradas; nunca se regresan. Mandar solo lo que cambia."""

    api_key: str | None = Field(default=None, min_length=10, max_length=300)
    webhook_secret: str | None = Field(default=None, min_length=10, max_length=300)
    vigencia_qr_s: int | None = Field(default=None, ge=360, le=3600)
    cobro_a_banco: bool | None = None


def _estado_pey(r: Restaurante) -> dict:
    return {
        "conectado": bool(r.pey_api_key_cifrada),
        "webhook": bool(r.pey_webhook_secret_cifrado),
        "llave_rechazada": r.pey_llave_rechazada_en is not None,
        "webhook_url": f"/api/webhooks/pey/{r.id}",
        "vigencia_qr_s": r.vigencia_qr_s,
        "cobro_a_banco": r.cobro_a_banco,
    }


@router.get("/pey")
async def ver_pey(staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    return _estado_pey(await _restaurante(db, staff))


@router.put("/pey")
async def conectar_pey(datos: ConexionPey, request: Request, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    r = await _restaurante(db, staff, bloquear=True)
    cifrador = Cifrador(request.app.state.config.fernet_key)
    if datos.api_key:
        r.pey_api_key_cifrada = cifrador.cifrar(datos.api_key.strip())
        r.pey_llave_rechazada_en = None
        # Los cobros que esperaban una llave buena se consultan en la siguiente vuelta del barrido.
        await db.execute(update(Pago).where(Pago.restaurante_id == r.id, Pago.estado == "pendiente").values(proximo_intento_en=None))
    if datos.webhook_secret:
        r.pey_webhook_secret_cifrado = cifrador.cifrar(datos.webhook_secret.strip())
    if datos.vigencia_qr_s:
        r.vigencia_qr_s = datos.vigencia_qr_s
    if datos.cobro_a_banco is not None:
        r.cobro_a_banco = datos.cobro_a_banco
    # En auditoría solo queda qué cambió, nunca las llaves.
    _auditar(db, staff, "pey.conexion", despues={"api_key": bool(datos.api_key), "webhook_secret": bool(datos.webhook_secret), "vigencia_qr_s": datos.vigencia_qr_s, "cobro_a_banco": datos.cobro_a_banco})
    await db.commit()
    return _estado_pey(r)


@router.get("/formas-pago")
async def ver_formas_pago(staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    return formas_de((await _restaurante(db, staff)).formas_pago).model_dump()


@router.put("/formas-pago")
async def guardar_formas_pago(datos: FormasPago, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    r = await _restaurante(db, staff, bloquear=True)
    antes = formas_de(r.formas_pago).para_auditoria()
    r.formas_pago = datos.model_dump()
    _auditar(db, staff, "formas_pago.actualizar", antes, datos.para_auditoria())
    await db.commit()
    return r.formas_pago


@router.get("/privacidad")
async def ver_privacidad(staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    return responsable_de((await _restaurante(db, staff)).privacidad)


@router.put("/privacidad")
async def guardar_privacidad(datos: Responsable, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    r = await _restaurante(db, staff, bloquear=True)
    antes, r.privacidad = r.privacidad, datos.model_dump()
    # El domicilio puede ser la casa de alguien: en auditoría solo queda qué cambió.
    _auditar(db, staff, "privacidad.actualizar", None, {"cambio": [k for k, v in r.privacidad.items() if antes.get(k) != v]})
    await db.commit()
    return r.privacidad


class Resolucion(BaseModel):
    motivo: str = Field(min_length=3, max_length=500)


class ResolverIncidencia(Resolucion):
    estado: Literal["resuelta", "descartada"]
    referencia: str = Field(min_length=1, max_length=120)  # folio de devolución, ticket de soporte, etc.


class ResolverRevision(Resolucion):
    accion: Literal["confirmar", "cancelar"]


@router.get("/bandeja")
async def ver_bandeja(staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    return await conciliacion.bandeja(db, staff.restaurante_id)


@router.post("/incidencias/{incidencia_id}/resolver")
async def resolver_incidencia(incidencia_id: uuid.UUID, datos: ResolverIncidencia, request: Request, staff: UsuarioStaff = Depends(dueno)):
    inc = await conciliacion.resolver_incidencia(
        base.fabrica(), request.app.state.pey_de, staff.id, staff.restaurante_id, incidencia_id, datos.estado, datos.motivo, datos.referencia
    )
    return {"id": str(inc.id), "estado": inc.estado}


@router.post("/pagos/{pago_id}/resolver")
async def resolver_revision(pago_id: uuid.UUID, datos: ResolverRevision, request: Request, staff: UsuarioStaff = Depends(dueno)):
    pago = await conciliacion.resolver_revision(
        base.fabrica(), request.app.state.pey_de, staff.id, staff.restaurante_id, pago_id, datos.accion, datos.motivo
    )
    return pagos.resumen(pago)


@router.post("/sesiones/{sesion_id}/ajuste-revisado")
async def ajuste_revisado(sesion_id: uuid.UUID, datos: Resolucion, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    sesion = await conciliacion.ajuste_revisado(db, staff.id, staff.restaurante_id, sesion_id, datos.motivo)
    return {"id": str(sesion.id), "requiere_ajuste": sesion.requiere_ajuste}


class Devolucion(Resolucion):
    comensal_id: uuid.UUID
    monto_centavos: int = Field(gt=0)
    referencia: str = Field(min_length=1, max_length=80)  # folio del SPEI o recibo de efectivo


@router.post("/sesiones/{sesion_id}/devoluciones", status_code=201)
async def devolver(sesion_id: uuid.UUID, datos: Devolucion, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    """Solo el dueño devuelve dinero (decisión del 12 dic)."""
    mov = await pagos.devolver(db, staff.id, staff.restaurante_id, sesion_id, datos.comensal_id, datos.monto_centavos, datos.referencia, datos.motivo)
    await db.commit()
    return {"id": str(mov.id), "saldo_a_favor": await pagos.saldo_a_favor(db, sesion_id, datos.comensal_id)}


@router.post("/sesiones/{sesion_id}/conservar-credito")
async def conservar_credito(sesion_id: uuid.UUID, datos: Resolucion, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    saldos = await pagos.conservar_credito(db, staff.id, staff.restaurante_id, sesion_id, datos.motivo)
    await db.commit()
    return {"saldo_a_favor": saldos, "autorizado": True}
