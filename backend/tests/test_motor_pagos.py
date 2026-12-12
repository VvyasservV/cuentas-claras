"""Motor de reservas y aplicaciones bajo candado, con la regla de pagos tardíos (diseño v2, 3.3)."""

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select, text

from app import db
from app.modelos import Categoria, Comensal, Item, Pago, Platillo, Porcion, Ronda, SesionMesa
from app.servicios import pagos
from app.servicios.pagos import ErrorPago, Solicitud
from app.servicios.sesiones import Actor

SISTEMA = Actor("sistema")


@pytest_asyncio.fixture
async def mesa(datos):
    """Ana pidió un mole de $300 y Luis unos tacos de $200, ya enviados a cocina. Hay un postre en el carrito."""
    r = datos["restaurante"]
    async with db.fabrica()() as s:
        sesion = SesionMesa(restaurante_id=r.id, mesa_id=datos["mesas"][0].id, estado="abierta", codigo_corto="Z9Y8")
        s.add(sesion)
        await s.flush()
        ana = Comensal(sesion_id=sesion.id, alias="Ana", color="#aa3355")
        luis = Comensal(sesion_id=sesion.id, alias="Luis", color="#3355aa")
        cat = Categoria(restaurante_id=r.id, nombre="Platos")
        s.add_all([ana, luis, cat])
        await s.flush()
        ronda = Ronda(restaurante_id=r.id, sesion_id=sesion.id, numero=1, estado="nuevo")
        plat = Platillo(restaurante_id=r.id, categoria_id=cat.id, nombre="Plato", precio_centavos=100)
        s.add_all([ronda, plat])
        await s.flush()
        for comensal, precio, enviado in ((ana, 30000, True), (luis, 20000, True), (ana, 9900, False)):
            item = Item(sesion_id=sesion.id, ronda_id=ronda.id if enviado else None, platillo_id=plat.id,
                        nombre_snapshot="Plato", precio_unitario_centavos=precio, cantidad=1)
            s.add(item)
            await s.flush()
            s.add(Porcion(item_id=item.id, comensal_id=comensal.id, partes=1, monto_centavos=precio))
        await s.commit()
        return {"sesion": sesion.id, "ana": ana.id, "luis": luis.id}


async def reservar(m, solicitud, **kw):
    async with db.fabrica()() as s:
        pago, nuevo = await pagos.reservar(s, m["sesion"], solicitud, SISTEMA, **kw)
        await s.commit()
        return pago, nuevo


async def paso(funcion, *args, **kw):
    async with db.fabrica()() as s:
        resultado = await funcion(s, *args, **kw)
        await s.commit()
        return resultado


async def codi(m, quien, opcion="mis_platillos", **kw):
    pago, _ = await reservar(m, Solicitud("codi", opcion, m[quien], **kw), idempotency_key=str(uuid.uuid4()))
    return pago


async def con_qr(pago):
    return await paso(pagos.cobro_creado, pago.id, pey_cobro_id=f"IDC-{pago.id}", qr_string="qr", qr_image=None, vigencia_s=600)


async def efectivo(m, quien, opcion="mis_platillos", operacion=None, **kw):
    pago, _ = await reservar(m, Solicitud("efectivo", opcion, m[quien], **kw), operacion_id=operacion or str(uuid.uuid4()))
    return pago


async def saldo(m, quien):
    async with db.fabrica()() as s:
        return await pagos.saldo_a_favor(s, m["sesion"], m[quien])


async def sin_errores(m):
    async with db.fabrica()() as s:
        assert await pagos.revisar_invariantes(s, m["sesion"]) == []


# --- reservar ----------------------------------------------------------------------------------


async def test_codi_reserva_solo_lo_enviado_a_cocina(mesa):
    pago = await codi(mesa, "ana")
    assert pago.estado == "creando_cobro" and pago.monto_consumo_centavos == 30000  # el postre del carrito no cuenta
    await sin_errores(mesa)


async def test_propina_va_aparte_del_consumo(mesa):
    pago = await codi(mesa, "ana", propina_porcentaje=10)
    assert (pago.monto_consumo_centavos, pago.propina_centavos, pago.total_centavos) == (30000, 3000, 33000)


async def test_misma_llave_regresa_el_mismo_pago_y_otra_solicitud_es_422(mesa):
    llave = "llave-1"
    a, nuevo_a = await reservar(mesa, Solicitud("codi", "mis_platillos", mesa["ana"]), idempotency_key=llave)
    b, nuevo_b = await reservar(mesa, Solicitud("codi", "mis_platillos", mesa["ana"]), idempotency_key=llave)
    assert a.id == b.id and nuevo_a and not nuevo_b
    with pytest.raises(ErrorPago) as e:
        await reservar(mesa, Solicitud("codi", "toda_la_cuenta", mesa["ana"]), idempotency_key=llave)
    assert e.value.codigo == 422


async def test_codi_sin_llave_es_422(mesa):
    with pytest.raises(ErrorPago) as e:
        await reservar(mesa, Solicitud("codi", "mis_platillos", mesa["ana"]))
    assert e.value.codigo == 422


async def test_un_cobro_en_curso_por_pagador(mesa):
    await codi(mesa, "ana")
    with pytest.raises(ErrorPago, match="cobro en curso"):
        await codi(mesa, "ana", opcion="toda_la_cuenta")


async def test_otro_respeta_la_reserva_vigente(mesa):
    await con_qr(await codi(mesa, "ana"))
    luis = await codi(mesa, "luis", opcion="toda_la_cuenta")
    assert luis.monto_consumo_centavos == 20000
    await sin_errores(mesa)


async def test_dos_toda_la_cuenta_al_mismo_tiempo_solo_uno_reserva(mesa):
    resultados = await asyncio.gather(
        codi(mesa, "ana", opcion="toda_la_cuenta"), codi(mesa, "luis", opcion="toda_la_cuenta"), return_exceptions=True
    )
    ok = [r for r in resultados if isinstance(r, Pago)]
    errores = [r for r in resultados if isinstance(r, ErrorPago)]
    assert len(ok) == 1 and len(errores) == 1 and ok[0].monto_consumo_centavos == 50000
    await sin_errores(mesa)


async def test_reserva_vencida_por_tiempo_ya_no_aparta(mesa):
    ana = await con_qr(await codi(mesa, "ana"))
    async with db.fabrica()() as s:
        await s.execute(text("UPDATE pago SET expira_en = now() - interval '1 second' WHERE id = :id"), {"id": ana.id})
        await s.commit()
    luis = await codi(mesa, "luis", opcion="toda_la_cuenta")
    assert luis.monto_consumo_centavos == 50000


async def test_liberar_suelta_la_reserva(mesa):
    ana = await con_qr(await codi(mesa, "ana"))
    await paso(pagos.liberar, ana.id, "cancelado", "cambió a efectivo", SISTEMA)
    luis = await efectivo(mesa, "luis", opcion="toda_la_cuenta")
    assert luis.monto_consumo_centavos == 50000 and luis.estado == "pagado"
    await sin_errores(mesa)


async def test_no_se_libera_a_un_estado_invalido(mesa):
    ana = await codi(mesa, "ana")
    with pytest.raises(ErrorPago):
        await paso(pagos.liberar, ana.id, "expirado", "x", SISTEMA)  # sin QR no puede vencer


async def test_efectivo_con_operacion_repetida_no_duplica(mesa):
    a = await efectivo(mesa, "ana", operacion="op-1")
    b, nuevo = await reservar(mesa, Solicitud("efectivo", "mis_platillos", mesa["ana"]), operacion_id="op-1")
    assert a.id == b.id and not nuevo
    async with db.fabrica()() as s:
        assert len((await s.scalars(select(Pago))).all()) == 1


async def test_mesa_cerrada_no_acepta_pagos_nuevos(mesa):
    async with db.fabrica()() as s:
        await s.execute(text("UPDATE sesion_mesa SET estado = 'cerrada'"))
        await s.commit()
    with pytest.raises(ErrorPago, match="cerrada"):
        await efectivo(mesa, "ana")


# --- confirmar ---------------------------------------------------------------------------------


async def test_confirmar_a_tiempo_usa_sus_aplicaciones_y_es_idempotente(mesa):
    ana = await con_qr(await codi(mesa, "ana"))
    p1 = await paso(pagos.confirmar, ana.id, SISTEMA, pey_transaccion_id="TX1")
    p2 = await paso(pagos.confirmar, ana.id, SISTEMA, pey_transaccion_id="TX1")
    assert p1.estado == p2.estado == "pagado" and p1.sobrante_centavos == 0
    assert await saldo(mesa, "ana") == 0
    await sin_errores(mesa)


async def test_tardio_cuando_otro_ya_pago_todo_queda_como_saldo_a_favor(mesa):
    ana = await con_qr(await codi(mesa, "ana"))
    await paso(pagos.liberar, ana.id, "expirado", "venció", SISTEMA)
    await efectivo(mesa, "luis", opcion="toda_la_cuenta")
    tarde = await paso(pagos.confirmar, ana.id, SISTEMA, pey_transaccion_id="TX-ANA")
    assert tarde.estado == "pagado" and tarde.sobrante_centavos == 30000
    assert await saldo(mesa, "ana") == 30000
    await sin_errores(mesa)


async def test_tardio_no_toca_la_reserva_vigente_de_otro(mesa):
    ana = await con_qr(await codi(mesa, "ana"))
    await paso(pagos.liberar, ana.id, "expirado", "venció", SISTEMA)
    luis = await con_qr(await codi(mesa, "luis", opcion="toda_la_cuenta"))
    tarde = await paso(pagos.confirmar, ana.id, SISTEMA)
    assert tarde.sobrante_centavos == 30000
    luis_ok = await paso(pagos.confirmar, luis.id, SISTEMA)
    assert luis_ok.sobrante_centavos == 0  # la reserva de Luis quedó intacta
    await sin_errores(mesa)


async def test_tardio_parcial_aplica_lo_disponible_y_el_resto_es_saldo(mesa):
    ana = await con_qr(await codi(mesa, "ana", opcion="toda_la_cuenta"))
    await paso(pagos.liberar, ana.id, "expirado", "venció", SISTEMA)
    await efectivo(mesa, "luis")  # Luis pagó sus tacos de $200
    tarde = await paso(pagos.confirmar, ana.id, SISTEMA)
    assert tarde.sobrante_centavos == 20000 and await saldo(mesa, "ana") == 20000
    await sin_errores(mesa)


async def test_tardio_por_otro_no_se_pasa_a_porciones_ajenas(mesa):
    # Luis paga por Ana con CoDi; vence; Ana paga su mole en efectivo... y luego llega el pago de Luis.
    luis = await con_qr(await codi(mesa, "luis", beneficiario_id=mesa["ana"]))
    assert luis.monto_consumo_centavos == 30000
    await paso(pagos.liberar, luis.id, "expirado", "venció", SISTEMA)
    await efectivo(mesa, "ana")
    tarde = await paso(pagos.confirmar, luis.id, SISTEMA)
    # Ana ya no tiene nada disponible: no se pasa a los tacos de Luis sin que nadie lo pida.
    assert tarde.sobrante_centavos == 30000 and await saldo(mesa, "luis") == 30000
    await sin_errores(mesa)


async def test_pago_de_un_intento_fallido_entra_como_tardio(mesa):
    ana = await codi(mesa, "ana")
    await paso(pagos.liberar, ana.id, "fallido", "sin respuesta de pey", SISTEMA)
    tarde = await paso(pagos.confirmar, ana.id, SISTEMA)
    assert tarde.estado == "pagado" and tarde.sobrante_centavos == 0  # nadie había tomado su mole
    await sin_errores(mesa)


async def test_tardio_con_mesa_cerrada_marca_ajuste_y_no_reabre(mesa):
    ana = await con_qr(await codi(mesa, "ana"))
    await paso(pagos.liberar, ana.id, "expirado", "venció", SISTEMA)
    await efectivo(mesa, "luis", opcion="toda_la_cuenta")
    async with db.fabrica()() as s:
        await s.execute(text("UPDATE sesion_mesa SET estado = 'cerrada', cerrada_en = now()"))
        await s.commit()
    await paso(pagos.confirmar, ana.id, SISTEMA)
    async with db.fabrica()() as s:
        sesion = await s.get(SesionMesa, mesa["sesion"])
        assert sesion.estado == "cerrada" and sesion.requiere_ajuste is True
    assert await saldo(mesa, "ana") == 30000
    await sin_errores(mesa)


async def test_en_revision_no_se_confirma_solo(mesa):
    ana = await con_qr(await codi(mesa, "ana"))
    await paso(pagos.liberar, ana.id, "en_revision", "monto distinto", SISTEMA)
    with pytest.raises(ErrorPago, match="revisión"):
        await paso(pagos.confirmar, ana.id, SISTEMA)
