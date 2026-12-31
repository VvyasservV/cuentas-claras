import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api, ErrorApi } from "./api";

const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status });
const sinRed = () => Promise.reject(new TypeError("Failed to fetch"));
beforeEach(() => {
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

async function resultado(p: Promise<unknown>) {
  const r = p.then((valor) => ({ valor, error: null }), (error: ErrorApi) => ({ valor: null, error }));
  await vi.runAllTimersAsync();
  return r;
}

it("una lectura se reintenta sola si se cae la red", async () => {
  const f = vi.fn().mockImplementationOnce(sinRed).mockResolvedValueOnce(json({ ok: 1 }));
  vi.stubGlobal("fetch", f);
  expect((await resultado(api("/api/x"))).valor).toEqual({ ok: 1 });
  expect(f).toHaveBeenCalledTimes(2);
});

it("un envío nunca se repite solo, y dice que no se sabe si llegó", async () => {
  const f = vi.fn(sinRed);
  vi.stubGlobal("fetch", f);
  const { error } = await resultado(api("/api/x", { method: "POST", json: {} }));
  expect(f).toHaveBeenCalledTimes(1);
  expect(error).toMatchObject({ estado: 0, incierto: true });
  expect(error!.message).toMatch(/conexión/);
});

it("deja de esperar a los 10 segundos", async () => {
  vi.stubGlobal("fetch", (_r: string, o: RequestInit) => new Promise((_, no) => o.signal!.addEventListener("abort", () => no(o.signal!.reason))));
  const p = resultado(api("/api/x", { method: "POST" }));
  expect((await p).error).toMatchObject({ estado: 0, incierto: true });
});

it("un rechazo del servidor sí es definitivo, y uno del proxy no", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => json({ detail: "Ya no hay tacos" }, 409)));
  expect((await resultado(api("/api/x", { method: "POST" }))).error).toMatchObject({ message: "Ya no hay tacos", incierto: false });
  vi.stubGlobal("fetch", vi.fn(async () => new Response("<html>", { status: 502 })));
  expect((await resultado(api("/api/x", { method: "POST" }))).error).toMatchObject({ estado: 502, incierto: true });
});

it("no enseña los errores de validación en inglés", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => json({ detail: [{ msg: "Input should be greater than 0" }] }, 422)));
  expect((await resultado(api("/api/x", { method: "POST" }))).error!.message).toMatch(/Revisa los datos/);
  vi.stubGlobal("fetch", vi.fn(async () => json({ detail: [{ msg: "Value error, Usa un color en formato #RRGGBB" }] }, 422)));
  expect((await resultado(api("/api/x", { method: "POST" }))).error!.message).toBe("Usa un color en formato #RRGGBB");
});
