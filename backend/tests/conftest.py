import os
import secrets

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import text

from app import config, db
from app.main import crear_app
from app.modelos import Mesa, Restaurante, UsuarioStaff
from app.seguridad import hash_password

URL = os.environ.get("TEST_DATABASE_URL", "postgresql://postgres@localhost:5433/cuentas_test")
TABLAS = "limite_intentos, sesion_staff, imagen, incidencia_cobro, movimiento_saldo, webhook_recibido, aplicacion_pago, pago, auditoria, evento, porcion, item, ronda, comensal, sesion_mesa, platillo, categoria, mesa, usuario_staff, restaurante"


CLABE_SIMULADA = "002180700000000019"  # la manda PeySimulado; no es de nadie


async def cuentas_guardadas() -> list[str]:
    """Columnas de texto o JSON donde aparece la cuenta de quien pagó. Se revisa al terminar cada prueba."""
    async with db.fabrica()() as s:
        columnas = (await s.execute(text(
            "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = current_schema() "
            "AND data_type IN ('text', 'character varying', 'jsonb', 'json') ORDER BY 1, 2"
        ))).all()
        una = " UNION ALL ".join(f"SELECT '{t}.{c}' WHERE EXISTS (SELECT 1 FROM \"{t}\" WHERE CAST(\"{c}\" AS text) LIKE '%{CLABE_SIMULADA}%')" for t, c in columnas)
        return sorted((await s.execute(text(una))).scalars())


@pytest.fixture
def cfg():
    from cryptography.fernet import Fernet

    return config.Config(
        database_url=config._url_async(URL),
        secret_key="x" * 40,
        cookies_seguras=False,
        fernet_key=Fernet.generate_key().decode(),
        pey_modo="simulado",
    )


@pytest_asyncio.fixture
async def app(cfg):
    aplicacion = crear_app(cfg)
    db.iniciar(cfg.database_url)
    async with db.fabrica()() as s:
        await s.execute(text(f"TRUNCATE {TABLAS} RESTART IDENTITY CASCADE"))
        await s.commit()
    yield aplicacion
    await db.cerrar()  # alguna prueba cambia de base: se revisa la de siempre
    db.iniciar(cfg.database_url)
    guardadas = await cuentas_guardadas()
    await db.cerrar()
    assert guardadas == [], "quedó guardada la cuenta de quien pagó"


@pytest_asyncio.fixture
async def datos(app):
    """Restaurante con dos mesas y un mesero."""
    async with db.fabrica()() as s:
        r = Restaurante(nombre="Prueba", slug="prueba", apertura_sesion="cliente", pide_codigo_sesion=False)
        s.add(r)
        await s.flush()
        mesas = [Mesa(restaurante_id=r.id, numero=str(n), qr_token=secrets.token_urlsafe(8)) for n in (1, 2)]
        s.add_all(mesas)
        s.add(UsuarioStaff(restaurante_id=r.id, email="mesero@prueba.local", nombre="Mesero", password_hash=hash_password("clave-mesero"), rol="mesero"))
        s.add(UsuarioStaff(restaurante_id=r.id, email="dueno@prueba.local", nombre="Dueña", password_hash=hash_password("clave-dueno"), rol="dueno"))
        s.add(UsuarioStaff(restaurante_id=r.id, email="cocina@prueba.local", nombre="Cocina", password_hash=hash_password("clave-cocina"), rol="cocina"))
        await s.commit()
        return {"restaurante": r, "mesas": mesas}


def cliente(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://prueba")


@pytest_asyncio.fixture
async def mesero(app, datos):
    async with cliente(app) as c:
        r = await c.post("/api/auth/login", json={"email": "mesero@prueba.local", "password": "clave-mesero"})
        assert r.status_code == 200
        yield c


async def configurar(**campos):
    async with db.fabrica()() as s:
        r = (await s.execute(text("select id from restaurante"))).scalar_one()
        await s.execute(
            text("update restaurante set " + ", ".join(f"{k} = :{k}" for k in campos) + " where id = :id"),
            {**campos, "id": r},
        )
        await s.commit()


@pytest_asyncio.fixture
async def menu(datos):
    """Guacamole $90, pizza $240 y tacos $85."""
    from app.modelos import Categoria, Platillo

    r = datos["restaurante"]
    async with db.fabrica()() as s:
        c = Categoria(restaurante_id=r.id, nombre="Todo")
        s.add(c)
        await s.flush()
        platillos = {
            nombre: Platillo(restaurante_id=r.id, categoria_id=c.id, nombre=nombre, precio_centavos=precio)
            for nombre, precio in (("guacamole", 9000), ("pizza", 24000), ("tacos", 8500))
        }
        s.add_all(platillos.values())
        await s.commit()
        return {k: str(v.id) for k, v in platillos.items()}


@pytest_asyncio.fixture
async def cocina(app, datos):
    async with cliente(app) as c:
        r = await c.post("/api/auth/login", json={"email": "cocina@prueba.local", "password": "clave-cocina"})
        assert r.status_code == 200
        yield c


@pytest_asyncio.fixture
async def dueno(app, datos):
    async with cliente(app) as c:
        r = await c.post("/api/auth/login", json={"email": "dueno@prueba.local", "password": "clave-dueno"})
        assert r.status_code == 200
        yield c
