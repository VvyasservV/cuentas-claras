import random
from dataclasses import replace

import pytest

from app.servicios.reparto import (
    ErrorReparto,
    Opcion,
    Porcion,
    aplicar_pago_tardio,
    importe,
    planear_pago,
    porciones_de_item,
    propina,
    repartir_proporcional,
    saldo_disponible,
    saldo_pendiente,
    validar_cambio_participantes,
    verificar_aplicaciones,
)


def mesa_4():
    """Mesa 4: Ana hamburguesa $180 (pagada), Beto pizza $240, guacamole $90 compartido entre los tres."""
    guac = porciones_de_item(9000, [("ana", 1), ("beto", 1), ("carlos", 1)])
    return [
        Porcion("p1", "hamburguesa", "ana", 18000, aplicado=18000),
        Porcion("p2", "pizza", "beto", 24000),
        Porcion("p3", "guac", "ana", guac["ana"]),
        Porcion("p4", "guac", "beto", guac["beto"]),
        Porcion("p5", "guac", "carlos", guac["carlos"]),
    ]


def aplicar(porciones, aplicaciones, reservar=False):
    campo = "reservado" if reservar else "aplicado"
    return [
        replace(p, **{campo: getattr(p, campo) + aplicaciones.get(p.id, 0)}) for p in porciones
    ]


# --- repartir_proporcional ---------------------------------------------------


def test_cien_entre_tres_da_lo_mismo_siempre():
    assert repartir_proporcional(10000, [("a", 1), ("b", 1), ("c", 1)]) == {"a": 3334, "b": 3333, "c": 3333}


def test_partes_desiguales():
    assert repartir_proporcional(9000, [("a", 2), ("b", 1)]) == {"a": 6000, "b": 3000}


def test_total_cero():
    assert repartir_proporcional(0, [("a", 1)]) == {"a": 0}


def test_sin_pesos_truena():
    with pytest.raises(ErrorReparto):
        repartir_proporcional(100, [("a", 0)])


def test_reparto_siempre_suma_exacto_y_no_rebasa_peso():
    rnd = random.Random(42)
    for _ in range(2000):
        pesos = [(i, rnd.randint(0, 50000)) for i in range(rnd.randint(1, 8))]
        if sum(p for _, p in pesos) == 0:
            continue
        total = rnd.randint(0, sum(p for _, p in pesos))
        r = repartir_proporcional(total, pesos)
        assert sum(r.values()) == total
        for clave, peso in pesos:
            assert 0 <= r[clave] <= peso  # nunca le asigna a nadie más que su capacidad


# --- consumo y asignación ----------------------------------------------------


def test_importe():
    assert importe(4500, 3) == 13500
    assert importe(4500, 3, cancelado=True) == 0
    with pytest.raises(ErrorReparto):
        importe(0, 1)


def test_item_necesita_participantes():
    with pytest.raises(ErrorReparto):
        porciones_de_item(100, [])
    with pytest.raises(ErrorReparto):
        porciones_de_item(100, [("a", 0)])


def test_no_se_puede_quitar_a_quien_ya_pago():
    with pytest.raises(ErrorReparto):
        validar_cambio_participantes(9000, [("beto", 1), ("carlos", 1)], {"ana": 3000})


def test_cambio_de_participantes_que_si_cabe():
    nuevas = validar_cambio_participantes(9000, [("ana", 1), ("beto", 2)], {"ana": 3000})
    assert nuevas == {"ana": 3000, "beto": 6000}


def test_porcion_no_acepta_mas_pagado_que_monto():
    with pytest.raises(ErrorReparto):
        Porcion("x", "i", "c", 100, aplicado=80, reservado=30)
    with pytest.raises(ErrorReparto):
        Porcion("x", "i", "c", 100.0)  # nada de floats


# --- opciones de pago --------------------------------------------------------


def test_mis_platillos():
    plan = planear_pago(mesa_4(), "beto", Opcion.MIS_PLATILLOS)
    assert plan.aplicaciones == {"p2": 24000, "p4": 3000}
    assert plan.consumo == 27000


def test_toda_la_cuenta():
    porciones = mesa_4()
    plan = planear_pago(porciones, "beto", "toda_la_cuenta")
    assert plan.consumo == saldo_disponible(porciones) == 33000


def test_dividir_saldo_pendiente_entre_los_que_faltan():
    porciones = mesa_4()  # $330 pendientes entre 3
    pagos = []
    for quien, faltan in (("beto", 3), ("carlos", 2), ("ana", 1)):
        plan = planear_pago(porciones, quien, Opcion.DIVIDIR, personas=faltan)
        pagos.append(plan.consumo)
        porciones = aplicar(porciones, plan.aplicaciones)
    assert pagos == [11000, 11000, 11000]
    assert saldo_pendiente(porciones) == 0


def test_dividir_con_residuo():
    porciones = [Porcion("p", "i", "a", 10000), Porcion("q", "i", "b", 0)]
    pagos = []
    for faltan in (3, 2, 1):
        plan = planear_pago(porciones, "b", Opcion.DIVIDIR, personas=faltan)
        pagos.append(plan.consumo)
        porciones = aplicar(porciones, plan.aplicaciones)
    assert pagos == [3334, 3333, 3333]


def test_dividir_primero_aplica_a_lo_mio():
    plan = planear_pago(mesa_4(), "carlos", Opcion.DIVIDIR, personas=3)
    assert plan.aplicaciones["p5"] == 3000  # su guacamole completo primero
    assert plan.consumo == 11000


def test_otra_cantidad():
    plan = planear_pago(mesa_4(), "carlos", Opcion.OTRA_CANTIDAD, monto=5000)
    assert plan.aplicaciones["p5"] == 3000
    assert plan.consumo == 5000


def test_otra_cantidad_no_rebasa_saldo():
    with pytest.raises(ErrorReparto):
        planear_pago(mesa_4(), "carlos", Opcion.OTRA_CANTIDAD, monto=33001)


def test_nada_que_pagar():
    porciones = [Porcion("p", "i", "a", 100, aplicado=100)]
    with pytest.raises(ErrorReparto):
        planear_pago(porciones, "a", Opcion.MIS_PLATILLOS)


# --- propina -----------------------------------------------------------------


def test_propina_ana():
    plan = planear_pago(
        [Porcion("p", "i", "ana", 18000)], "ana", Opcion.MIS_PLATILLOS, propina_porcentaje=10
    )
    assert (plan.consumo, plan.propina, plan.total) == (18000, 1800, 19800)


def test_propina_redondea_al_centavo():
    assert propina(3333, 15) == 500  # 499.95 -> 500
    assert propina(1000, monto=250) == 250
    with pytest.raises(ErrorReparto):
        propina(1000, 10, 100)


def test_propina_no_toca_porciones():
    porciones = mesa_4()
    plan = planear_pago(porciones, "beto", Opcion.MIS_PLATILLOS, propina_porcentaje=15)
    assert sum(plan.aplicaciones.values()) == plan.consumo


# --- concurrencia y webhooks -------------------------------------------------


def test_beto_toda_la_cuenta_y_carlos_su_guacamole_al_mismo_tiempo():
    porciones = mesa_4()
    plan_beto = planear_pago(porciones, "beto", Opcion.TODA_LA_CUENTA)
    plan_carlos = planear_pago(porciones, "carlos", Opcion.MIS_PLATILLOS)
    # Beto llega primero al candado y reserva.
    verificar_aplicaciones(porciones, plan_beto.aplicaciones)
    porciones = aplicar(porciones, plan_beto.aplicaciones, reservar=True)
    # Carlos ya no puede: su porción está reservada (la API responde 409).
    with pytest.raises(ErrorReparto):
        verificar_aplicaciones(porciones, plan_carlos.aplicaciones)
    assert saldo_disponible(porciones) == 0
    assert saldo_pendiente(porciones) == 33000  # reservado, todavía no pagado


def test_cobro_expirado_libera_reserva():
    porciones = mesa_4()
    plan = planear_pago(porciones, "beto", Opcion.MIS_PLATILLOS)
    reservadas = aplicar(porciones, plan.aplicaciones, reservar=True)
    liberadas = aplicar(reservadas, {k: -v for k, v in plan.aplicaciones.items()}, reservar=True)
    assert saldo_disponible(liberadas) == saldo_disponible(porciones)


def test_webhook_tardio_deja_saldo_a_favor():
    porciones = mesa_4()
    plan_carlos = planear_pago(porciones, "carlos", Opcion.MIS_PLATILLOS)  # $30, luego expira
    # Mientras, Beto pagó toda la cuenta.
    porciones = aplicar(porciones, planear_pago(porciones, "beto", Opcion.TODA_LA_CUENTA).aplicaciones)
    aplicadas, sobrante = aplicar_pago_tardio(porciones, plan_carlos.aplicaciones)
    assert aplicadas == {}
    assert sobrante == 3000


def test_simulacion_nunca_cobra_de_mas():
    """Pagos al azar en cualquier orden: lo cobrado nunca rebasa el consumo."""
    rnd = random.Random(7)
    comensales = ["a", "b", "c", "d"]
    for _ in range(300):
        porciones = []
        for i in range(rnd.randint(1, 6)):
            participantes = rnd.sample(comensales, rnd.randint(1, 4))
            imp = importe(rnd.randint(1, 50000), rnd.randint(1, 3))
            for c, monto in porciones_de_item(imp, [(c, rnd.randint(1, 3)) for c in sorted(participantes)]).items():
                porciones.append(Porcion(f"{i}-{c}", i, c, monto))
        consumo_total = sum(p.monto for p in porciones)
        cobrado = 0
        while saldo_disponible(porciones) > 0:
            opcion = rnd.choice(list(Opcion))
            quien = rnd.choice(comensales)
            try:
                plan = planear_pago(
                    porciones,
                    quien,
                    opcion,
                    personas=rnd.randint(1, 4),
                    monto=rnd.randint(1, saldo_disponible(porciones)),
                )
            except ErrorReparto:
                continue
            verificar_aplicaciones(porciones, plan.aplicaciones)
            porciones = aplicar(porciones, plan.aplicaciones)
            cobrado += plan.consumo
        assert cobrado == consumo_total
        assert all(p.aplicado == p.monto for p in porciones)


def test_tardio_pasa_a_otra_porcion_del_beneficiario_y_respeta_reservas():
    porciones = [
        Porcion("a1", "i1", "ana", 30000, aplicado=30000),  # la que el pago quería: ya la pagó otro
        Porcion("a2", "i2", "ana", 10000, reservado=4000),  # otra de Ana, con una reserva vigente de alguien
        Porcion("l1", "i3", "luis", 20000),  # de Luis: no se toca sin que nadie lo pida
    ]
    aplicadas, sobrante = aplicar_pago_tardio(porciones, {"a1": 30000}, beneficiario_id="ana")
    assert aplicadas == {"a2": 6000} and sobrante == 24000


def test_tardio_sin_beneficiario_no_busca_otras_porciones():
    porciones = [Porcion("a1", "i1", "ana", 30000, aplicado=30000), Porcion("a2", "i2", "ana", 10000)]
    assert aplicar_pago_tardio(porciones, {"a1": 30000}) == ({}, 30000)


def test_propina_mixta_se_reparte_exacta_entre_los_pagos():
    from app.servicios.reparto import repartir_propina

    # Consumo de $300 con 10%: $100 en efectivo y $200 con CoDi.
    assert repartir_propina(propina(30000, 10), [10000, 20000]) == [1000, 2000]
    partes = repartir_propina(1001, [3333, 3333, 3334])
    assert sum(partes) == 1001 and max(partes) - min(partes) <= 1
    with pytest.raises(ErrorReparto):
        repartir_propina(100, [0, 500])
