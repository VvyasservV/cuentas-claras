"""Con qué se puede pagar en el restaurante, además de CoDi. Lo elige el dueño en Panel → Pagos."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field, field_validator

PESOS_CLABE = (3, 7, 1)


class Spei(BaseModel):
    """La cuenta que ve el comensal para transferir."""

    clabe: str = Field(max_length=40)
    banco: str = Field(min_length=1, max_length=40)
    titular: str = Field(min_length=1, max_length=80)

    @field_validator("clabe")
    @classmethod
    def _clabe(cls, valor: str) -> str:
        """El último dígito comprueba los otros 17, así que un número mal copiado se nota aquí."""
        clabe = re.sub(r"[\s-]", "", valor)
        if not re.fullmatch(r"[0-9]{18}", clabe):
            raise ValueError("La CLABE lleva 18 números")
        suma = sum(int(d) * PESOS_CLABE[i % 3] % 10 for i, d in enumerate(clabe[:17]))
        if (10 - suma % 10) % 10 != int(clabe[17]):
            raise ValueError("Esa CLABE no existe; revisa los números")
        return clabe


class FormasPago(BaseModel):
    efectivo: bool = True
    tarjeta: bool = True
    wallet: bool = True  # Apple Pay o Google Pay, acercando el celular a la terminal
    spei: Spei | None = None

    def ofrece(self, forma: str) -> bool:
        return bool(getattr(self, forma))

    def para_auditoria(self) -> dict[str, Any]:
        datos = self.model_dump()
        if self.spei:
            datos["spei"] = {"banco": self.spei.banco, "clabe_termina_en": self.spei.clabe[-4:]}
        return datos


def formas_de(guardadas: dict | None) -> FormasPago:
    return FormasPago(**(guardadas or {}))
