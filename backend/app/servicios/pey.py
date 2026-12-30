"""Cliente de la API de pey (CoDi QR, CoDi push y transacciones).

Reutilizado de Trama (ya probado con cobros reales). Referencia: https://docs.pey.mx
(base https://api.pey.mx, auth Bearer). Los montos entran como Decimal en pesos.
"""
from __future__ import annotations

import json
import logging
import secrets
import time
from decimal import Decimal
from typing import Any, Protocol

import httpx

log = logging.getLogger("cuentas.pey")


class PeyError(Exception):
    def __init__(self, mensaje: str, tipo: str = "UNKNOWN", request_id: str | None = None, status: int = 0):
        super().__init__(mensaje)
        self.tipo = tipo
        self.request_id = request_id
        self.status = status


def es_llave(e: Exception) -> bool:
    return isinstance(e, PeyError) and e.status in (401, 403)


def es_pasajero(e: Exception) -> bool:
    """Falla que puede quitarse sola: red, espera agotada, límite de llamadas o error interno de pey."""
    return not isinstance(e, PeyError) or e.status in (0, 408, 429) or e.status >= 500


class ClientePey(Protocol):
    async def crear_qr(self, monto: Decimal, concepto: str, num_ref: str, expiracion: int,
                       metadata: dict[str, str]) -> dict[str, Any]: ...

    async def crear_push(self, monto: Decimal, telefono: str, concepto: str, num_ref: str,
                         expiracion: int, metadata: dict[str, str]) -> dict[str, Any]: ...

    async def transaccion(self, transaction_id: str) -> dict[str, Any]: ...

    async def transacciones_qr(self, idc: str) -> list[dict[str, Any]]: ...


class PeyHttp:
    def __init__(self, api_key: str, base_url: str, bank_account_id: str = ""):
        if not api_key:
            raise RuntimeError("El restaurante no tiene API key de pey")
        self._bank = bank_account_id or None
        self._http = httpx.AsyncClient(
            base_url=base_url,
            timeout=httpx.Timeout(15.0, connect=5.0),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )

    async def cerrar(self) -> None:
        await self._http.aclose()

    async def _req(self, metodo: str, ruta: str, cuerpo: dict | None = None) -> dict[str, Any]:
        resp = await self._http.request(metodo, ruta, json=cuerpo)
        try:
            datos = resp.json()
        except ValueError:
            datos = {}
        if resp.status_code >= 400:
            err = datos.get("error", {}) if isinstance(datos, dict) else {}
            # Nunca se registra la API key; requestId es lo que pide soporte de pey
            log.warning("pey %s %s -> %s %s requestId=%s", metodo, ruta, resp.status_code,
                        err.get("type"), err.get("requestId"))
            raise PeyError(err.get("message", f"pey respondió {resp.status_code}"),
                           err.get("type", "UNKNOWN"), err.get("requestId"), resp.status_code)
        return datos

    def _base(self, monto: Decimal, concepto: str, num_ref: str, expiracion: int, metadata: dict) -> dict:
        cuerpo = {
            "amount": float(monto),
            "concept": concepto[:40],
            "numRef": num_ref,
            "expiration": max(expiracion, 360),
            "metadata": metadata,
        }
        if self._bank:
            cuerpo["bankAccountId"] = self._bank
        return cuerpo

    async def crear_qr(self, monto, concepto, num_ref, expiracion, metadata):
        cuerpo = self._base(monto, concepto, num_ref, expiracion, metadata)
        cuerpo["generateImage"] = True
        return await self._req("POST", "/codi/qr", cuerpo)

    async def crear_push(self, monto, telefono, concepto, num_ref, expiracion, metadata):
        cuerpo = self._base(monto, concepto, num_ref, expiracion, metadata)
        cuerpo["phoneNumber"] = telefono
        return await self._req("POST", "/codi/pn", cuerpo)

    async def transaccion(self, transaction_id):
        return await self._req("GET", f"/transaction/{transaction_id}")

    async def transacciones_qr(self, idc):
        datos = await self._req("GET", f"/transaction/codi/qr/{idc}")
        if isinstance(datos, list):
            return datos
        # La spec pagina con nextToken; el nombre de la lista puede variar entre versiones
        for clave in ("items", "transactions", "data", "results"):
            if isinstance(datos.get(clave), list):
                return datos[clave]
        return []


class PeySimulado:
    """Imita la API de pey en memoria para desarrollo y pruebas automáticas."""

    def __init__(self):
        self.cobros: dict[str, dict] = {}
        self.transacciones: dict[str, dict] = {}

    async def crear_qr(self, monto, concepto, num_ref, expiracion, metadata):
        idc = secrets.token_hex(5)
        self.cobros[idc] = {"tipo": "qr", "monto": monto, "metadata": metadata, "concepto": concepto, "num_ref": num_ref}
        qr = json.dumps({"TYP": 19, "v": {"DEV": "SIMULADO"}, "ic": {"IDC": idc, "MNT": float(monto)}})
        return {"id": idc, "qrString": qr, "qrImage": None}

    async def crear_push(self, monto, telefono, concepto, num_ref, expiracion, metadata):
        tx = _ulid()
        self.cobros[tx] = {"tipo": "push", "monto": monto, "metadata": metadata, "concepto": concepto, "num_ref": num_ref}
        self.transacciones[tx] = self._tx(tx, monto, metadata, "PENDING", "API_CODI_PN", tx)
        return {"transactionId": tx, "codiId": "".join(secrets.choice("0123456789") for _ in range(20))}

    def _tx(self, tx, monto, metadata, estado, payable_type, payable_id):
        return {
            "id": tx, "status": estado, "amount": float(monto), "currency": "MXN", "paymentMethod": "CODI",
            "payableType": payable_type, "payableId": payable_id,
            "dateCreated": int(time.time()), "datePaid": int(time.time()) if estado == "PAID" else None,
            "metadata": {
                "clabe": "002180700000000019", "bankCode": "40002", "trackingKey": f"SIM{secrets.token_hex(6).upper()}",
                "externalMetadata": {k: str(v) for k, v in metadata.items()},
            },
        }

    def simular_pago(self, pey_id: str) -> dict:
        """Marca el cobro como pagado y regresa el cuerpo del webhook que mandaría pey."""
        c = self.cobros[pey_id]
        if c["tipo"] == "qr":
            tx = _ulid()
            self.transacciones[tx] = self._tx(tx, c["monto"], c["metadata"], "PAID", "API_CODI_QR", pey_id)
            evento = {"type": "codi.qr.payment_received", "codiQrId": pey_id}
        else:
            tx = pey_id
            self.transacciones[tx]["status"] = "PAID"
            self.transacciones[tx]["datePaid"] = int(time.time())
            evento = {"type": "codi.pn.payment_received"}
        evento.update({
            "transactionId": tx, "amount": float(c["monto"]), "concept": c["concepto"], "numRef": c["num_ref"],
            "datePaid": int(time.time()), "apiKeyId": "simulado",
            "metadata": self.transacciones[tx]["metadata"],
        })
        return evento

    async def transaccion(self, transaction_id):
        if transaction_id not in self.transacciones:
            raise PeyError("Transaction not found", "NOT_FOUND", None, 404)
        return self.transacciones[transaction_id]

    async def transacciones_qr(self, idc):
        return [t for t in self.transacciones.values() if t["payableId"] == idc]


_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _ulid() -> str:
    return "".join(secrets.choice(_CROCKFORD) for _ in range(26))


def a_pesos(centavos: int) -> Decimal:
    return (Decimal(centavos) / 100).quantize(Decimal("0.01"))


def a_centavos(monto: float | str | Decimal) -> int:
    return int((Decimal(str(monto)) * 100).quantize(Decimal("1")))
