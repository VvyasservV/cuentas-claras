"""Llaves de pey por restaurante, cifradas con Fernet (FERNET_KEY nunca va en el repo)."""

from __future__ import annotations

from cryptography.fernet import Fernet


class Cifrador:
    def __init__(self, clave: str):
        self._f = Fernet(clave.encode()) if clave else None

    def cifrar(self, texto: str) -> str:
        if self._f is None:
            raise RuntimeError("Falta FERNET_KEY")
        return self._f.encrypt(texto.encode()).decode()

    def descifrar(self, token: str) -> str:
        if self._f is None:
            raise RuntimeError("Falta FERNET_KEY")
        return self._f.decrypt(token.encode()).decode()
