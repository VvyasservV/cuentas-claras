import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { agrupar, escuchar } from "./eventos";
import { FuenteFalsa } from "./pruebas/fuente";

let conexiones: boolean[];
let eventos: string[];
let listos: number;
let perdida: number;
const abrir = () =>
  escuchar("/api/x", {
    evento: (t) => eventos.push(t),
    conexion: (c) => conexiones.push(c),
    listo: () => listos++,
    sinSesion: () => perdida++,
  });

beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(Math, "random").mockReturnValue(0);
  FuenteFalsa.instalar();
  [conexiones, eventos, listos, perdida] = [[], [], 0, 0];
});
afterEach(() => vi.useRealTimers());

describe("escuchar", () => {
  it("entrega los eventos y avisa cuando ya se puede leer el estado", () => {
    abrir();
    const es = FuenteFalsa.ultima();
    es.abrir();
    es.mandar("ronda.nueva", {}, "7");
    expect([eventos, listos]).toEqual([["ronda.nueva"], 1]);
  });

  it("vuelve a conectar desde el último evento cuando el servidor contesta 502", () => {
    abrir();
    FuenteFalsa.ultima().abrir();
    FuenteFalsa.ultima().mandar("ronda.nueva", {}, "7");
    FuenteFalsa.ultima().cerrarse();
    expect(perdida).toBe(1); // se pregunta si la sesión sigue; un 502 no la cierra
    vi.advanceTimersByTime(1000);
    expect(FuenteFalsa.todas).toHaveLength(2);
    expect(FuenteFalsa.ultima().url).toBe("/api/x?desde=7");
    FuenteFalsa.ultima().abrir();
    expect(listos).toBe(2);
  });

  it("espera cada vez más, con un tope", () => {
    abrir();
    const esperas = [1000, 2000, 4000, 8000, 15000, 15000];
    esperas.forEach((ms, i) => {
      FuenteFalsa.ultima().cerrarse();
      vi.advanceTimersByTime(ms - 1);
      expect(FuenteFalsa.todas).toHaveLength(i + 1);
      vi.advanceTimersByTime(1);
      expect(FuenteFalsa.todas).toHaveLength(i + 2);
    });
  });

  it("solo dice que no hay conexión si dura más de cinco segundos", () => {
    abrir();
    FuenteFalsa.ultima().abrir();
    FuenteFalsa.ultima().fallar();
    vi.advanceTimersByTime(3000);
    FuenteFalsa.ultima().abrir();
    vi.advanceTimersByTime(10000);
    expect(conexiones).not.toContain(false);
    FuenteFalsa.ultima().fallar();
    vi.advanceTimersByTime(5000);
    expect(conexiones.at(-1)).toBe(false);
    FuenteFalsa.ultima().abrir();
    expect(conexiones.at(-1)).toBe(true);
  });

  it("si pasa demasiado tiempo en silencio, abre otra", () => {
    abrir();
    FuenteFalsa.ultima().abrir();
    vi.advanceTimersByTime(40000);
    FuenteFalsa.ultima().mandar("ping");
    vi.advanceTimersByTime(40000);
    expect(FuenteFalsa.todas).toHaveLength(1);
    vi.advanceTimersByTime(10000);
    expect(FuenteFalsa.todas).toHaveLength(2);
    expect(FuenteFalsa.todas[0].readyState).toBe(2);
  });

  it("no reconecta cuando el servidor termina o se cierra la pantalla", () => {
    abrir();
    FuenteFalsa.ultima().mandar("fin");
    const dejar = abrir();
    dejar();
    vi.advanceTimersByTime(120000);
    expect(FuenteFalsa.todas).toHaveLength(2);
    expect(perdida).toBe(1);
  });
});

it("agrupar junta lo que llega seguido en una sola llamada", () => {
  const vistos: string[][] = [];
  const g = agrupar<string>(300, (xs) => vistos.push(xs));
  g.agregar("a", "b");
  g.agregar("a");
  vi.advanceTimersByTime(299);
  expect(vistos).toEqual([]);
  vi.advanceTimersByTime(1);
  expect(vistos).toEqual([["a", "b"]]);
  g.agregar("c");
  g.cancelar();
  vi.advanceTimersByTime(1000);
  expect(vistos).toHaveLength(1);
});
