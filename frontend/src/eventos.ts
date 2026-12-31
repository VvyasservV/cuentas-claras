/** Los mismos tipos que publica backend/app/servicios/tiempo_real.py; una prueba compara las dos listas. */
export const TIPOS_EVENTO = [
  "sesion.snapshot",
  "sesion.actualizada",
  "sesion.abierta",
  "sesion.cerrada",
  "sesion.reabierta",
  "sesion.pago",
  "sesion.pagada",
  "sesion.cobro_pedido",
  "ronda.nueva",
  "ronda.actualizada",
  "item.cancelado",
  "menu.disponibilidad",
  "menu.actualizado",
  "menu.marca",
] as const;
export type TipoEvento = (typeof TIPOS_EVENTO)[number];

const SILENCIO_MS = 45_000; // el servidor manda un ping cada 20 s
const AVISAR_MS = 5_000; // un corte más corto se arregla solo y no hace falta decirlo
const ESPERA_MAX_MS = 15_000;

type Manejadores = {
  evento: (tipo: TipoEvento, datos: any) => void;
  /** `false` tras cinco segundos sin conexión; `true` en cuanto vuelve. */
  conexion: (conectado: boolean) => void;
  /** Ya no se pierde nada: el momento de leer el estado completo. Se repite en cada reconexión. */
  listo: () => void;
  /** El servidor rechazó la conexión. Puede ser un reinicio o que la sesión terminó. */
  sinSesion: () => void;
};

/**
 * EventSource reintenta los cortes de red, pero se rinde si recibe algo distinto de 200, como un 502
 * durante una actualización, y no se entera si la conexión queda muda. Aquí se cubren los dos casos.
 */
export function escuchar(ruta: string, m: Manejadores): () => void {
  let es: EventSource;
  let ultimo = "";
  let intentos = 0;
  let reintento: ReturnType<typeof setTimeout> | undefined;
  let corte: ReturnType<typeof setTimeout> | undefined;
  let silencio: ReturnType<typeof setTimeout> | undefined;

  const vigilar = () => {
    clearTimeout(silencio);
    silencio = setTimeout(() => {
      sinSenal();
      abrir();
    }, SILENCIO_MS);
  };
  const sinSenal = () => {
    corte ??= setTimeout(() => m.conexion(false), AVISAR_MS);
  };
  const conSenal = () => {
    clearTimeout(corte);
    corte = undefined;
    vigilar();
  };
  const cerrar = () => {
    [reintento, corte, silencio].forEach(clearTimeout);
    globalThis.removeEventListener?.("online", alVolverLaRed);
    es.close();
  };
  const abrir = () => {
    clearTimeout(reintento);
    reintento = undefined;
    es?.close();
    const fuente = new EventSource(ultimo ? `${ruta}?desde=${ultimo}` : ruta);
    es = fuente;
    vigilar();
    const oir = (tipo: string, f: (e: MessageEvent) => void) =>
      fuente.addEventListener(tipo, (e) => {
        if (fuente !== es) return; // llegó de una conexión que ya se cambió por otra
        if ((e as MessageEvent).lastEventId) ultimo = (e as MessageEvent).lastEventId;
        conSenal();
        f(e as MessageEvent);
      });
    oir("ping", () => {});
    oir("listo", () => {
      intentos = 0;
      m.conexion(true);
      m.listo();
    });
    oir("fin", () => {
      cerrar();
      m.sinSesion();
    });
    TIPOS_EVENTO.forEach((t) => oir(t, (e) => m.evento(t, JSON.parse(e.data))));
    fuente.onerror = () => {
      if (fuente !== es) return;
      sinSenal();
      if (fuente.readyState !== 2) return; // el navegador ya está reintentando
      m.sinSesion();
      const espera = Math.min(1000 * 2 ** intentos++, ESPERA_MAX_MS);
      reintento = setTimeout(abrir, espera * (1 + Math.random() * 0.3)); // sin que todas vuelvan a la vez
    };
  };
  const alVolverLaRed = () => {
    if (reintento) abrir();
  };
  globalThis.addEventListener?.("online", alVolverLaRed);
  abrir();
  return cerrar;
}

/** Junta lo que llega seguido y lo entrega una vez, sin repetidos. */
export function agrupar<T>(ms: number, entregar: (cosas: T[]) => void) {
  let cosas = new Set<T>();
  let t: ReturnType<typeof setTimeout> | undefined;
  return {
    agregar: (...nuevas: T[]) => {
      nuevas.forEach((n) => cosas.add(n));
      t ??= setTimeout(() => {
        const juntas = [...cosas];
        cosas = new Set();
        t = undefined;
        entregar(juntas);
      }, ms);
    },
    cancelar: () => {
      clearTimeout(t);
      t = undefined;
      cosas = new Set();
    },
  };
}

/** Repite `f` cada cierto tiempo y al volver a la pantalla, por si algo se quedó atrás. */
export function cadaTanto(ms: number, f: () => void): () => void {
  const alVerla = () => document.visibilityState === "visible" && f();
  const t = setInterval(alVerla, ms);
  document.addEventListener("visibilitychange", alVerla);
  return () => {
    clearInterval(t);
    document.removeEventListener("visibilitychange", alVerla);
  };
}
