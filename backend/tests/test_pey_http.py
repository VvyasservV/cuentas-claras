"""Lo que contesta la API de pey, leído con el cliente real (sin salir a internet)."""

import httpx
import pytest

from app.servicios.pey import PeyError, PeyHttp, es_llave, es_pasajero


def pey(responder):
    cliente = PeyHttp("llave-de-prueba", "https://pey.prueba")
    cliente._http = httpx.AsyncClient(base_url="https://pey.prueba", transport=httpx.MockTransport(responder))
    return cliente


async def test_junta_todas_las_paginas_de_un_qr():
    pedidos = []

    def responder(r):
        pedidos.append(dict(r.url.params))
        pagina = int(r.url.params.get("nextToken", "0").removeprefix("p+/"))
        return httpx.Response(200, json={"items": [{"id": f"T{pagina}"}], "nextToken": f"p+/{pagina + 1}" if pagina < 2 else None})

    assert [t["id"] for t in await pey(responder).transacciones_qr("abc")] == ["T0", "T1", "T2"]
    assert pedidos == [{}, {"nextToken": "p+/1"}, {"nextToken": "p+/2"}]


async def test_un_qr_sin_pagos_es_una_lista_vacia():
    assert await pey(lambda r: httpx.Response(200, json={"items": [], "nextToken": None})).transacciones_qr("abc") == []


@pytest.mark.parametrize("cuerpo", [{"movimientos": []}, {"items": None}, {}, "hola", 3])
async def test_una_respuesta_desconocida_no_se_toma_como_sin_pagos(cuerpo):
    with pytest.raises(PeyError) as e:
        await pey(lambda r: httpx.Response(200, json=cuerpo)).transacciones_qr("abc")
    assert not es_llave(e.value) and not es_pasajero(e.value)


async def test_una_paginacion_que_no_termina_no_se_queda_colgada():
    vueltas = []

    def responder(r):
        vueltas.append(1)
        return httpx.Response(200, json={"items": [{"id": "T"}], "nextToken": f"t{len(vueltas)}"})

    with pytest.raises(PeyError):
        await pey(responder).transacciones_qr("abc")
    assert len(vueltas) <= 50
