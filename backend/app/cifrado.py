"""Llaves de pey por restaurante, cifradas con Fernet. Las llaves nunca van en el repo."""

from __future__ import annotations

from cryptography.fernet import Fernet, MultiFernet


class Cifrador:
    def __init__(self, clave: str):
        llaves = [Fernet(k.strip().encode()) for k in clave.split(",") if k.strip()]
        self._f = MultiFernet(llaves) if llaves else None

    def cifrar(self, texto: str) -> str:
        if self._f is None:
            raise RuntimeError("Falta FERNET_KEY")
        return self._f.encrypt(texto.encode()).decode()

    def descifrar(self, token: str) -> str:
        if self._f is None:
            raise RuntimeError("Falta FERNET_KEY")
        return self._f.decrypt(token.encode()).decode()
