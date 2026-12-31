import { useEffect, useRef, useState } from "react";
import { escuchar, type TipoEvento } from "./eventos";

export class ErrorApi extends Error {
  /** `incierto`: no hubo respuesta de la aplicación, así que el envío pudo haber llegado. */
  constructor(public estado: number, mensaje: string, public incierto = false) {
    super(mensaje);
  }
}

const LIMITE_MS = 10_000;
const REINTENTOS_MS = [400, 1200];
const esperar = (ms: number) => new Promise((ok) => setTimeout(ok, ms));

/** Avisa que el servidor ya no reconoce la sesión (ver Negocio.tsx). */
export const SIN_SESION = "cc:sin-sesion";
const avisarSinSesion = () => window.dispatchEvent(new Event(SIN_SESION));

type Opciones = RequestInit & { json?: unknown; limite?: number };

/** Las lecturas se reintentan solas; un envío nunca, porque pudo haber llegado. */
export async function api<T = unknown>(ruta: string, opciones: Opciones = {}): Promise<T> {
  const lectura = (opciones.method ?? "GET") === "GET";
  for (let i = 0; ; i++) {
    try {
      return await pedir<T>(ruta, opciones);
    } catch (e) {
      if (!lectura || !(e instanceof ErrorApi && e.incierto) || i >= REINTENTOS_MS.length) throw e;
      await esperar(REINTENTOS_MS[i]);
    }
  }
}

async function pedir<T>(ruta: string, opciones: Opciones): Promise<T> {
  const { json, headers, limite = LIMITE_MS, ...resto } = opciones;
  const corte = new AbortController();
  const reloj = setTimeout(() => corte.abort(), limite);
  let r: Response;
  let datos: unknown;
  try {
    r = await fetch(ruta, {
      credentials: "same-origin",
      ...resto,
      signal: corte.signal,
      headers: { ...(json !== undefined ? { "Content-Type": "application/json" } : {}), ...headers },
      body: json !== undefined ? JSON.stringify(json) : resto.body,
    });
    if (r.status === 204) return undefined as T;
    datos = await r.json().catch((e) => {
      if (r.ok) throw e;
      return {};
    });
  } catch {
    throw new ErrorApi(0, corte.signal.aborted ? "El servidor tardó demasiado. Intenta otra vez." : "Se perdió la conexión. Revisa tu internet e intenta otra vez.", true);
  } finally {
    clearTimeout(reloj);
  }
  if (!r.ok) {
    if (r.status === 401 && !ruta.startsWith("/api/auth/")) avisarSinSesion();
    const detalle = (datos as { detail?: unknown }).detail;
    if (typeof detalle === "string") throw new ErrorApi(r.status, detalle);
    if (Array.isArray(detalle)) {
      // Solo los mensajes escritos por nosotros están en español.
      const propios = detalle.map((d) => String(d.msg)).filter((m) => m.startsWith("Value error, ")).map((m) => m.slice(13));
      throw new ErrorApi(r.status, propios.join(". ") || "Revisa los datos e intenta otra vez.");
    }
    throw new ErrorApi(r.status, "Algo salió mal. Intenta otra vez.", r.status >= 500);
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
