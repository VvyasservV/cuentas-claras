import { useEffect, useRef } from "react";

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

/** Escucha un stream SSE; EventSource ya reintenta y manda Last-Event-ID solo. */
export function useEventos(ruta: string | null, manejar: (tipo: string, datos: any) => void) {
  const ref = useRef(manejar);
  ref.current = manejar;
  useEffect(() => {
    if (!ruta) return;
    const es = new EventSource(ruta, { withCredentials: true });
    // Se cierra solo si el servidor rechaza la reconexión; un corte de red se reintenta.
    es.onerror = () => {
      if (es.readyState === EventSource.CLOSED) avisarSinSesion();
    };
    const tipos = [
      "sesion.snapshot",
      "sesion.actualizada",
      "sesion.abierta",
      "sesion.cerrada",
      "ronda.nueva",
      "ronda.actualizada",
      "menu.disponibilidad",
      "menu.actualizado",
      "menu.marca",
      "pago.actualizado",
    ];
    const oyentes = tipos.map((t) => {
      const f = (e: MessageEvent) => ref.current(t, JSON.parse(e.data));
      es.addEventListener(t, f);
      return [t, f] as const;
    });
    return () => {
      oyentes.forEach(([t, f]) => es.removeEventListener(t, f));
      es.close();
    };
  }, [ruta]);
}
