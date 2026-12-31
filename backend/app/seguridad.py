"""Tokens de comensal, contraseñas del personal y cookie firmada de staff."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

COOKIE_COMENSAL = "cc_comensal"
COOKIE_STAFF = "cc_staff"


def nuevo_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def codigo_corto() -> str:
    return f"{secrets.randbelow(10_000):04d}"


# --- contraseñas (scrypt de la librería estándar) ----------------------------

_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    sal = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=sal, n=_N, r=_R, p=_P)
    return f"scrypt${_N}${_R}${_P}${sal.hex()}${dk.hex()}"


def verificar_password(password: str, guardado: str) -> bool:
    try:
        _, n, r, p, sal, dk = guardado.split("$")
        calculado = hashlib.scrypt(password.encode(), salt=bytes.fromhex(sal), n=int(n), r=int(r), p=int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(calculado.hex(), dk)


# --- cookie de staff ---------------------------------------------------------


def _b64(datos: bytes) -> str:
    return base64.urlsafe_b64encode(datos).rstrip(b"=").decode()


def _de_b64(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


def firmar_staff(sesion_id: str, secret_key: str, horas: int) -> str:
    cuerpo = _b64(json.dumps({"sid": sesion_id, "exp": int(time.time()) + horas * 3600}).encode())
    firma = _b64(hmac.new(secret_key.encode(), cuerpo.encode(), hashlib.sha256).digest())
    return f"{cuerpo}.{firma}"


def leer_staff(valor: str, secret_key: str) -> str | None:
    try:
        cuerpo, firma = valor.split(".")
    except ValueError:
        return None
    esperada = _b64(hmac.new(secret_key.encode(), cuerpo.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(firma, esperada):
        return None
    try:
        datos = json.loads(_de_b64(cuerpo))
    except ValueError:
        return None
    if datos.get("exp", 0) < time.time():
        return None
    return datos.get("sid")
