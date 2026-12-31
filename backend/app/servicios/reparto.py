"""Motor de cuentas: cómo se reparte el consumo y a qué porciones se aplica cada pago.

Todo es puro (sin base de datos) y en centavos enteros. La capa de pagos le pasa
el estado de la mesa, este módulo decide los montos y la capa de pagos los guarda
dentro de una transacción con SELECT ... FOR UPDATE.

Tres capas:
- consumo: el importe de cada item (precio unitario x cantidad).
- asignación: la porción de cada item que le toca a cada comensal.
- pago: cuánto de cada porción ya se aplicó o está reservado.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Hashable, Mapping, Sequence

from app.dinero import pesos


class ErrorReparto(ValueError):
    """Una operación rompería las reglas del dinero."""


class Opcion(str, Enum):
    MIS_PLATILLOS = "mis_platillos"
    DIVIDIR = "dividir"
    TODA_LA_CUENTA = "toda_la_cuenta"
    OTRA_CANTIDAD = "otra_cantidad"


@dataclass(frozen=True)
class Porcion:
    id: Hashable
    item_id: Hashable
    comensal_id: Hashable
    monto: int
    aplicado: int = 0
    reservado: int = 0

    def __post_init__(self) -> None:
        for campo in ("monto", "aplicado", "reservado"):
            valor = getattr(self, campo)
            if not isinstance(valor, int) or isinstance(valor, bool) or valor < 0:
                raise ErrorReparto(f"{campo} debe ser un entero >= 0, llegó {valor!r}")
        if self.aplicado + self.reservado > self.monto:
            raise ErrorReparto(
                f"la porción {self.id} tiene más pagado/reservado ({self.aplicado + self.reservado}) "
                f"que su monto ({self.monto})"
            )

    @property
    def disponible(self) -> int:
        return self.monto - self.aplicado - self.reservado


@dataclass(frozen=True)
class PlanDePago:
    consumo: int
    propina: int
    aplicaciones: dict[Hashable, int]

    @property
    def total(self) -> int:
        return self.consumo + self.propina


def importe(precio_unitario: int, cantidad: int, cancelado: bool = False) -> int:
    if precio_unitario <= 0 or cantidad <= 0:
        raise ErrorReparto("precio y cantidad deben ser positivos")
    return 0 if cancelado else precio_unitario * cantidad


def repartir_proporcional(total: int, pesos: Sequence[tuple[Hashable, int]]) -> dict[Hashable, int]:
    """Reparte `total` centavos según `pesos` por mayor resto.

    Siempre suma exactamente `total`. Los empates se rompen por el orden en que
    vienen los pesos, así que el resultado es determinista.
    """
    if total < 0:
        raise ErrorReparto("no se puede repartir un total negativo")
    if any(p < 0 for _, p in pesos):
        raise ErrorReparto("los pesos no pueden ser negativos")
    suma = sum(p for _, p in pesos)
    if total == 0:
        return {clave: 0 for clave, _ in pesos}
    if suma == 0:
        raise ErrorReparto("no hay a quién repartirle")

    base = {clave: total * p // suma for clave, p in pesos}
    restos = [(total * p % suma, i, clave) for i, (clave, p) in enumerate(pesos)]
    faltan = total - sum(base.values())
    # Mayor resto primero; en empate gana el que va antes.
    for _, _, clave in sorted(restos, key=lambda r: (-r[0], r[1]))[:faltan]:
        base[clave] += 1
    return base


def porciones_de_item(importe_item: int, participantes: Sequence[tuple[Hashable, int]]) -> dict[Hashable, int]:
    """Cuánto le toca a cada comensal de un item según sus partes.

    `participantes` va ordenado (por id de comensal en la base) para que el
    residuo siempre caiga en el mismo lugar.
    """
    if not participantes:
        raise ErrorReparto("un item necesita al menos un participante")
    if any(partes <= 0 for _, partes in participantes):
        raise ErrorReparto("las partes deben ser positivas")
    return repartir_proporcional(importe_item, participantes)


def validar_cambio_participantes(
    importe_item: int,
    nuevos: Sequence[tuple[Hashable, int]],
    comprometido: Mapping[Hashable, int],
) -> dict[Hashable, int]:
    """Nuevas porciones de un item, si ninguna queda por debajo de lo ya comprometido.

    `comprometido` es aplicado + reservado por comensal en ese item.
    """
    nuevas = porciones_de_item(importe_item, nuevos)
    for comensal, monto in comprometido.items():
        if monto > nuevas.get(comensal, 0):
            raise ErrorReparto(
                f"el comensal {comensal} ya tiene {monto} pagado o reservado en este item; "
                f"no puede quedar con {nuevas.get(comensal, 0)}"
            )
    return nuevas


def saldo_disponible(porciones: Sequence[Porcion]) -> int:
    return sum(p.disponible for p in porciones)


def saldo_pendiente(porciones: Sequence[Porcion]) -> int:
    """Lo que falta por pagar en la mesa: disponible + reservado."""
    return sum(p.monto - p.aplicado for p in porciones)


def propina(consumo: int, porcentaje: int | None = None, monto: int | None = None) -> int:
    """Propina en centavos. Porcentaje entero (10 = 10%), redondeo al centavo más cercano."""
    if porcentaje is not None and monto is not None:
        raise ErrorReparto("propina por porcentaje o por monto, no ambas")
    if monto is not None:
        if monto < 0:
            raise ErrorReparto("la propina no puede ser negativa")
        return monto
    if porcentaje is None:
        return 0
    if not 0 <= porcentaje <= 100:
        raise ErrorReparto("porcentaje de propina fuera de rango")
    return (consumo * porcentaje + 50) // 100


def repartir_propina(propina_total: int, consumos: Sequence[int]) -> list[int]:
    """Propina de un pago mixto: se decide una vez sobre todo lo que la persona cubre
    y se reparte entre sus pagos en proporción a lo que cubre cada uno. Suma exacto."""
    if any(c <= 0 for c in consumos):
        raise ErrorReparto("cada pago debe cubrir algo de consumo")
    partes = repartir_proporcional(propina_total, list(enumerate(consumos)))
    return [partes[i] for i in range(len(consumos))]


def cuota(disponible: int, partes: int) -> int:
    """La siguiente parte de dividir `disponible` entre `partes`.

    Hacia arriba: pagando una tras otra, todas difieren a lo más un centavo y la última cierra exacto.
    """
    return -(-disponible // partes)


def _aplicar_monto(porciones: Sequence[Porcion], comensal_id: Hashable, monto: int) -> dict[Hashable, int]:
    """Aplica `monto` primero a las porciones del comensal y el resto proporcional."""
    aplicaciones: dict[Hashable, int] = {}
    restante = monto
    for p in porciones:
        if restante == 0:
            break
        if p.comensal_id == comensal_id and p.disponible > 0:
            parte = min(p.disponible, restante)
            aplicaciones[p.id] = parte
            restante -= parte
    if restante:
        otras = [(p.id, p.disponible) for p in porciones if p.comensal_id != comensal_id and p.disponible > 0]
        for pid, parte in repartir_proporcional(restante, otras).items():
            if parte:
                aplicaciones[pid] = parte
    return aplicaciones


def planear_pago(
    porciones: Sequence[Porcion],
    comensal_id: Hashable,
    opcion: Opcion | str,
    *,
    monto: int | None = None,
    personas: int | None = None,
    propina_porcentaje: int | None = None,
    propina_monto: int | None = None,
) -> PlanDePago:
    """Decide cuánto cobra un pago y a qué porciones se aplica.

    Solo usa lo disponible (no toca lo reservado por otros cobros pendientes).
    """
    opcion = Opcion(opcion)
    disponible = saldo_disponible(porciones)

    if opcion is Opcion.MIS_PLATILLOS:
        aplicaciones = {p.id: p.disponible for p in porciones if p.comensal_id == comensal_id and p.disponible > 0}
    elif opcion is Opcion.TODA_LA_CUENTA:
        aplicaciones = {p.id: p.disponible for p in porciones if p.disponible > 0}
    elif opcion is Opcion.DIVIDIR:
        if not personas or personas < 1:
            raise ErrorReparto("dividir necesita el número de personas que faltan")
        aplicaciones = _aplicar_monto(porciones, comensal_id, cuota(disponible, personas))
    else:  # OTRA_CANTIDAD
        if monto is None or monto <= 0:
            raise ErrorReparto("otra cantidad necesita un monto positivo")
        if monto > disponible:
            raise ErrorReparto(f"Lo más que se puede pagar ahora es {pesos(disponible)}")
        aplicaciones = _aplicar_monto(porciones, comensal_id, monto)

    consumo = sum(aplicaciones.values())
    if consumo == 0:
        raise ErrorReparto("no hay nada que pagar con esta opción")
    return PlanDePago(
        consumo=consumo,
        propina=propina(consumo, propina_porcentaje, propina_monto),
        aplicaciones=aplicaciones,
    )


def verificar_aplicaciones(porciones: Sequence[Porcion], aplicaciones: Mapping[Hashable, int]) -> None:
    """Revisa un plan contra el estado actual (bajo candado) antes de guardarlo.

    Si entre que se cotizó y se confirmó alguien más pagó, esto truena y la API
    responde 409 con el snapshot nuevo.
    """
    por_id = {p.id: p for p in porciones}
    for pid, monto in aplicaciones.items():
        p = por_id.get(pid)
        if p is None:
            raise ErrorReparto(f"la porción {pid} ya no existe")
        if monto <= 0:
            raise ErrorReparto("cada aplicación debe ser positiva")
        if monto > p.disponible:
            raise ErrorReparto(f"la porción {pid} solo tiene {p.disponible} disponible, se pidieron {monto}")


def aplicar_pago_tardio(
    porciones: Sequence[Porcion],
    aplicaciones: Mapping[Hashable, int],
    beneficiario_id: Hashable | None = None,
) -> tuple[dict[Hashable, int], int]:
    """Para dinero que llega cuando su reserva ya no cuenta (QR vencido, cancelado o fallido).

    El dinero ya entró, así que se acepta, pero sin pasar por encima de nadie:
    `porciones` trae lo aplicado y lo reservado por OTROS pagos, y solo se usa lo disponible.
    1. Primero las porciones que el pago quería cubrir, hasta lo que siga disponible.
    2. Lo que quede, a otras porciones disponibles del beneficiario.
    3. El resto es sobrante: saldo a favor del pagador.
    """
    libre = {p.id: p.disponible for p in porciones}
    aplicadas: dict[Hashable, int] = {}
    restante = 0
    for pid, monto in aplicaciones.items():
        if monto <= 0:
            raise ErrorReparto("cada aplicación debe ser positiva")
        cabe = min(monto, libre.get(pid, 0))
        if cabe:
            aplicadas[pid] = cabe
            libre[pid] -= cabe
        restante += monto - cabe
    if restante and beneficiario_id is not None:
        for p in porciones:
            if restante == 0:
                break
            if p.comensal_id == beneficiario_id and libre[p.id] > 0:
                cabe = min(libre[p.id], restante)
                aplicadas[p.id] = aplicadas.get(p.id, 0) + cabe
                libre[p.id] -= cabe
                restante -= cabe
    return aplicadas, restante
