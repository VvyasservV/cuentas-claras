"""Cambiar la llave que cifra las credenciales de pey sin perderlas."""

import dataclasses

import pytest
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select

import recifrar
from app import config, db
from app.cifrado import Cifrador
from app.modelos import Restaurante

A, B = (Fernet.generate_key().decode() for _ in range(2))


def test_la_primera_cifra_y_todas_descifran():
    viejo = Cifrador(A).cifrar("secreto")
    ambas = Cifrador(f"{B}, {A}")
    assert ambas.descifrar(viejo) == "secreto"
    nuevo = ambas.cifrar("secreto")
    assert Cifrador(B).descifrar(nuevo) == "secreto"
    with pytest.raises(InvalidToken):
        Cifrador(A).descifrar(nuevo)


async def test_rotacion_completa(datos):
    async with db.fabrica()() as s:
        r = await s.scalar(select(Restaurante))
        r.pey_api_key_cifrada, r.pey_webhook_secret_cifrado = Cifrador(A).cifrar("sk_live_x"), Cifrador(A).cifrar("whsec_x")
        s.add(Restaurante(nombre="Sin pey", slug="sin-pey"))
        await s.commit()
        assert await recifrar.recifrar(s, Cifrador(f"{B},{A}")) == 1
    async with db.fabrica()() as s:
        r = await s.scalar(select(Restaurante).where(Restaurante.slug == "prueba"))
        assert Cifrador(B).descifrar(r.pey_api_key_cifrada) == "sk_live_x"
        assert Cifrador(B).descifrar(r.pey_webhook_secret_cifrado) == "whsec_x"


async def test_si_una_no_se_puede_leer_no_cambia_ninguna(datos):
    async with db.fabrica()() as s:
        r = await s.scalar(select(Restaurante))
        r.pey_api_key_cifrada = original = Cifrador(A).cifrar("sk_live_x")
        s.add(Restaurante(nombre="Rota", slug="rota", pey_api_key_cifrada="basura"))
        await s.commit()
        with pytest.raises(InvalidToken):
            await recifrar.recifrar(s, Cifrador(f"{B},{A}"))
        await s.rollback()
        assert await s.scalar(select(Restaurante.pey_api_key_cifrada).where(Restaurante.slug == "prueba")) == original


def test_fernet_keys_tiene_prioridad_y_se_valida(cfg, monkeypatch):
    monkeypatch.setenv("FERNET_KEY", A)
    assert config.Config().fernet_key == A
    monkeypatch.setenv("FERNET_KEYS", f"{B},{A}")
    assert config.Config().fernet_key == f"{B},{A}"
    dataclasses.replace(cfg, fernet_key=f"{B},{A}").validar()
    with pytest.raises(RuntimeError):
        dataclasses.replace(cfg, fernet_key=f"{B},no-es-llave").validar()
