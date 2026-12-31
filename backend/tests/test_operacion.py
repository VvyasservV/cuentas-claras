"""Vigilar el servicio: si está listo, qué deja en los registros y la revisión diaria del dinero."""

import asyncio
import dataclasses
import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import text

from app import config, db
from app.servicios import conciliacion, marca, vigilancia
from app.registros import FormatoJson
from tests.conftest import URL, cliente
from tests.test_cobro_codi import mesa, pagar  # noqa: F401
from tests.test_cobro_mesero import mesero  # noqa: F401
from tests.test_saldo_y_cierre import efectivo

RAIZ = Path(__file__).resolve().parents[2]


@pytest.fixture
def lineas():
    """Lo que saldría por la consola del servidor, ya en JSON."""
    salida = []

    class Lista(logging.Handler):
        def emit(self, record):
            salida.append(json.loads(self.format(record)))

    h = Lista()
    h.setFormatter(FormatoJson())
    raiz = logging.getLogger("cuentas")
    antes = raiz.level
    raiz.addHandler(h)
    raiz.setLevel(logging.INFO)
    yield salida
    raiz.removeHandler(h)
    raiz.setLevel(antes)


# --- ¿está listo? ---


async def test_listo_mientras_el_barrido_da_vueltas(app):
    async with cliente(app) as c:
        r = await c.get("/api/salud/listo")
    assert r.status_code == 200 and r.json()["listo"] is True
    assert set(r.json()) == {"listo", "base", "esquema", "permisos", "barrido", "barrido_hace_s"}  # nada más se enseña


async def test_no_listo_si_el_barrido_se_detuvo(app):
    ahora = [0.0]
    app.state.pulso = vigilancia.Pulso(60, reloj=lambda: ahora[0])
    async with cliente(app) as c:
        ahora[0] = 299
        assert (await c.get("/api/salud/listo")).status_code == 200
        ahora[0] = 301
        r = await c.get("/api/salud/listo")
        assert r.status_code == 503 and r.json()["barrido"] is False and r.json()["barrido_hace_s"] == 301
        assert (await c.get("/api/salud")).status_code == 200  # vivo sí está: reiniciarlo no es la respuesta
        app.state.pulso.dio_vuelta()
        assert (await c.get("/api/salud/listo")).status_code == 200


async def test_una_vuelta_que_falla_no_cuenta(app, monkeypatch):
    ahora = [0.0]
    pulso = vigilancia.Pulso(1, reloj=lambda: ahora[0])

    async def falla(*_):
        raise RuntimeError("sin base")

    async def espera(_):
        ahora[0] += 200
        if ahora[0] > 700:
            raise asyncio.CancelledError

    monkeypatch.setattr(conciliacion, "barrer", falla)
    monkeypatch.setattr(conciliacion.asyncio, "sleep", espera)
    with pytest.raises(asyncio.CancelledError):
        await conciliacion.ciclo_barrido(db.fabrica, app.state.pey_de, 1, pulso)
    assert not pulso.bien


async def test_sin_barrido_configurado_no_se_exige(app):
    app.state.pulso = vigilancia.Pulso(0, reloj=lambda: 1e6)
    async with cliente(app) as c:
        assert (await c.get("/api/salud/listo")).status_code == 200


async def test_no_listo_si_faltan_migraciones(app):
    async def version(v):
        async with db.fabrica()() as s:
            antes = await s.scalar(text("select version_num from alembic_version"))
            await s.execute(text("update alembic_version set version_num = :v"), {"v": v})
            await s.commit()
            return antes

    actual = await version("7d2f0c9b48a1")
    try:
        async with cliente(app) as c:
            r = await c.get("/api/salud/listo")
            assert r.status_code == 503 and r.json()["esquema"] is False
            # Una versión que este código no conoce es más nueva: pasa durante un despliegue.
            await version("ffffffffffff")
            assert (await c.get("/api/salud/listo")).status_code == 200
    finally:
        await version(actual)


async def test_no_listo_sin_base(app):
    await db.cerrar()
    db.iniciar("postgresql+asyncpg://nadie@127.0.0.1:1/nada")
    async with cliente(app) as c:
        r = await c.get("/api/salud/listo")
    assert r.status_code == 503 and r.json()["base"] is False


# --- registros ---


async def test_cada_peticion_deja_una_linea_sin_el_token_de_la_mesa(app, datos, lineas):
    token = datos["mesas"][0].qr_token
    async with cliente(app) as c:
        r = await c.get(f"/api/mesas/{token}?celular=5512345678")
    peticion = [x for x in lineas if x["evento"] == "peticion"][-1]
    assert peticion["ruta"].endswith("/{qr_token}") and peticion["metodo"] == "GET" and peticion["estado"] == r.status_code
    assert peticion["peticion"] == r.headers["x-request-id"] and peticion["ms"] >= 0
    assert token not in json.dumps(lineas) and "5512345678" not in json.dumps(lineas)


async def test_una_ruta_desconocida_no_copia_la_direccion(app, lineas):
    async with cliente(app) as c:
        await c.get("/api/secreto-en-la-ruta")
    assert "secreto-en-la-ruta" not in json.dumps(lineas)


async def test_un_error_se_registra_con_su_peticion_y_sin_los_datos(app, datos, lineas):
    @app.get("/api/prueba-falla")
    async def falla():
        async with db.fabrica()() as s:
            await s.execute(text("insert into usuario_staff (id, email) values (gen_random_uuid(), :e)"), {"e": "ana@correo.mx"})

    app.router.routes.insert(0, app.router.routes.pop())
    async with cliente(app) as c:
        with pytest.raises(Exception):
            await c.get("/api/prueba-falla")
    error = [x for x in lineas if x["nivel"] == "ERROR"][-1]
    assert error["error"]["tipo"] == "IntegrityError" and error["error"]["donde"]
    assert error["peticion"] and "ana@correo.mx" not in json.dumps(lineas)


async def test_la_salud_no_llena_los_registros(app, lineas):
    async with cliente(app) as c:
        await c.get("/api/salud")
        await c.get("/api/salud/listo")
    assert lineas == []


# --- dinero y señales ---


async def test_la_revision_diaria_encuentra_un_pago_que_no_cuadra(mesa, mesero, lineas):  # noqa: F811
    await efectivo(mesero, mesa, "ana")
    assert await vigilancia.revisar_dinero(db.fabrica()) == (1, 0)
    async with db.fabrica()() as s:  # la base no deja escribir esto: se apagan sus reglas para simular el daño
        await s.execute(text("alter table pago disable trigger user"))
        await s.execute(text("update pago set monto_consumo_centavos = monto_consumo_centavos + 100, total_centavos = total_centavos + 100"))
        await s.execute(text("alter table pago enable trigger user"))
        await s.commit()
    assert await vigilancia.revisar_dinero(db.fabrica()) == (1, 1)
    aviso = [x for x in lineas if x["evento"] == "dinero_no_cuadra"][-1]
    assert aviso["nivel"] == "ERROR" and aviso["sesion"] == mesa["sesion"]


async def test_una_mesa_sin_movimiento_reciente_no_se_revisa_otra_vez(mesa, mesero):  # noqa: F811
    await efectivo(mesero, mesa, "ana")
    async with db.fabrica()() as s:
        await s.execute(text("update pago set creado_en = now() - interval '9 days', pagado_en = now() - interval '9 days'"))
        await s.commit()
    assert await vigilancia.revisar_dinero(db.fabrica()) == (0, 0)


async def test_las_senales_cuentan_lo_que_se_esta_atorando(mesa):  # noqa: F811
    assert (await pagar(mesa, "ana")).status_code == 201
    antes = await vigilancia.senales(db.fabrica())
    assert (antes["cobros_vencidos"], antes["en_revision"], antes["incidencias"], antes["webhooks_pendientes"]) == (0, 0, 0, 0)
    async with db.fabrica()() as s:
        await s.execute(text("update pago set expira_en = now() - interval '20 minutes'"))
        await s.commit()
    assert (await vigilancia.senales(db.fabrica()))["cobros_vencidos"] == 1


# --- configuración ---


def _codigo(carpeta: str, patron: str, menos: str = "") -> str:
    return "\n".join(p.read_text() for p in (RAIZ / carpeta).rglob(patron) if p.name != menos and ".test." not in p.name)


def test_toda_la_configuracion_hace_algo():
    codigo = _codigo("backend/app", "*.py", "config.py")
    sin_uso = [f.name for f in dataclasses.fields(config.Config) if not re.search(rf"\b{f.name}\b", codigo)]
    assert sin_uso == []


def test_todo_lo_que_se_ajusta_de_la_impresora_se_usa_al_imprimir():
    if not (RAIZ / "frontend/src").is_dir():
        pytest.skip("sin el código de la interfaz")
    codigo = _codigo("frontend/src/impresion", "*.ts") + _codigo("frontend/src/negocio", "*.tsx")
    assert [c for c in marca.Impresion.model_fields if len(re.findall(rf"\b{c}\b", codigo)) < 2] == []


def test_el_ejemplo_documenta_todas_las_variables():
    leidas = set(re.findall(r'environ(?:\.get\(|\[)"([A-Z_]+)"', _codigo("backend/app", "*.py") + (RAIZ / "backend/semilla.py").read_text()))
    ejemplo = set(re.findall(r"^#? ?([A-Z_]+)=", (RAIZ / "backend/.env.example").read_text(), re.M))
    assert leidas - ejemplo == set()


# --- migraciones ---


def test_dos_servidores_pueden_migrar_a_la_vez():
    """Cada quien arranca con la base vacía; el segundo espera al primero y no encuentra nada que hacer."""
    esquema = "prueba_migrar"
    entorno = {**os.environ, "DATABASE_URL": URL, "DB_SCHEMA": esquema}

    def sql(orden):
        import psycopg

        with psycopg.connect(URL, autocommit=True) as c:
            return c.execute(orden)

    sql(f"drop schema if exists {esquema} cascade")
    try:
        juntos = [subprocess.Popen([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=RAIZ / "backend", env=entorno, stderr=subprocess.PIPE, text=True) for _ in range(3)]
        for p in juntos:
            _, error = p.communicate(timeout=60)
            assert p.returncode == 0, error[-600:]
    finally:
        sql(f"drop schema if exists {esquema} cascade")


async def test_la_salud_avisa_si_a_la_app_le_faltan_permisos(app):
    async with db.fabrica()() as s:
        assert await vigilancia.permisos_completos(s) is True
        await s.execute(text("create role sin_folios"))
        await s.execute(text("do $$ begin execute format('grant usage on schema %I to sin_folios', current_schema()); "
                             "execute format('grant all on all tables in schema %I to sin_folios', current_schema()); end $$"))
        await s.execute(text("set local role sin_folios"))
        assert await vigilancia.permisos_completos(s) is False
        await s.rollback()


async def test_si_faltan_permisos_no_esta_listo(app, monkeypatch):
    async def faltan(_db):
        return False

    monkeypatch.setattr(vigilancia, "permisos_completos", faltan)
    async with cliente(app) as c:
        r = await c.get("/api/salud/listo")
    assert r.status_code == 503 and r.json()["permisos"] is False
