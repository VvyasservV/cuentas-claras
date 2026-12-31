import { useEffect, useRef, useState } from "react";
import { escuchar, type TipoEvento } from "./eventos";

export class ErrorApi extends Error {
  constructor(public estado: number, mensaje: string) {
    super(mensaje);
  }
}

/** Avisa que el servidor ya no reconoce la sesión (ver Negocio.tsx). */
export const SIN_SESION = "cc:sin-sesion";
const avisarSinSesion = () => window.dispatchEvent(new Event(SIN_SESION));

export async function api<T = unknown>(ruta: string, opciones: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...resto } = opciones;
  const r = await fetch(ruta, {
    credentials: "same-origin",
    ...resto,
    headers: { ...(json !== undefined ? { "Content-Type": "application/json" } : {}), ...headers },
    body: json !== undefined ? JSON.stringify(json) : resto.body,
  });
  if (r.status === 204) return undefined as T;
  const datos = await r.json().catch(() => ({}));
  if (!r.ok) {
    if (r.status === 401 && !ruta.startsWith("/api/auth/")) avisarSinSesion();
    const detalle = (datos as { detail?: unknown }).detail;
    const mensaje = typeof detalle === "string" ? detalle : Array.isArray(detalle) ? detalle.map((d) => d.msg).join(". ") : "Algo salió mal";
    throw new ErrorApi(r.status, mensaje.replace(/^Value error, /, ""));
  }
  return datos as T;
}

/** Escucha un stream del servidor. Devuelve si hay conexión; `listo` corre al conectar y al reconectar. */
export function useEventos(ruta: string | null, manejar: (tipo: TipoEvento, datos: any) => void, listo?: () => void): boolean {
  const [conectado, setConectado] = useState(true);
  const ref = useRef({ manejar, listo });
  ref.current = { manejar, listo };
  useEffect(() => {
    if (!ruta) return;
    const cerrar = escuchar(ruta, {
      evento: (tipo, datos) => ref.current.manejar(tipo, datos),
      listo: () => ref.current.listo?.(),
      conexion: setConectado,
      sinSesion: avisarSinSesion,
    });
    return () => {
      cerrar();
      setConectado(true);
    };
  }, [ruta]);
  return conectado;
}
