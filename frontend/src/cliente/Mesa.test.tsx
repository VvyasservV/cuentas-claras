// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { instalarDialogo } from "../pruebas/dialogo";
import { FuenteFalsa } from "../pruebas/fuente";
import { ProveedorAvisos } from "../ui/comun";

vi.mock("qrcode", () => ({ default: { toDataURL: async () => "data:image/png;base64,AA" } }));
import Mesa from "./Mesa";

const porcion = { id: "p1", comensal_id: "ana", partes: 1, monto_centavos: 24000, pagado_centavos: 0, reservado_centavos: 0 };
const sesion = (cambios: object = {}) => ({
  id: "s1", mesa: { id: "m1", numero: "7" }, estado: "cuenta_pedida", version: 1, yo: "ana", carrito: [], pagos: [], division: null, propuestas: [],
  comensales: [{ id: "ana", alias: "Ana", color: null, sin_telefono: false }],
  rondas: [{ id: "r1", numero: 1, estado: "listo", enviada_en: "", items: [{ id: "i1", platillo_id: "x", nombre: "Pizza", precio_unitario_centavos: 24000, cantidad: 1, importe_centavos: 24000, notas: "", cancelado: false, agregado_por: "ana", porciones: [porcion] }] }],
  cuenta: { consumo_centavos: 24000, pagado_centavos: 0, reservado_centavos: 0, saldo_centavos: 24000, saldo_a_favor: {}, por_comensal: { ana: { consumo_centavos: 24000, pagado_centavos: 0, pendiente_centavos: 24000 } } },
  ...cambios,
});
const info = (cambios: object = {}) => ({
  restaurante: { nombre: "Doña Lupe", pide_codigo: false }, marca: {}, mesa: { numero: "7" }, movida: false, cobro_a_banco: false, simulado: false,
  sesion: sesion(), sesion_activa: true, puede_abrir: true, menu: [], ...cambios,
});
const pago = (cambios: object = {}) => ({
  id: "pago1", folio: 31, estado: "pendiente", metodo: "codi", canal: "qr", monto_consumo_centavos: 24000, propina_centavos: 2400, total_centavos: 26400,
  sobrante_centavos: 0, expira_en: new Date(Date.now() + 600_000).toISOString(), pagado_en: null, motivo: null, qr_string: "codi", ...cambios,
});

type Llamada = { ruta: string; metodo: string; cuerpo: any; llave: string | null };
let llamadas: Llamada[];
let responder: (l: Llamada) => unknown;
const cobros = () => llamadas.filter((l) => l.metodo === "POST" && l.ruta.endsWith("/pagos"));

beforeEach(() => {
  instalarDialogo();
  FuenteFalsa.instalar();
  llamadas = [];
  vi.stubGlobal("IntersectionObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal("fetch", async (ruta: string, o: RequestInit = {}) => {
    const l = { ruta, metodo: o.method ?? "GET", cuerpo: o.body ? JSON.parse(String(o.body)) : null, llave: new Headers(o.headers).get("Idempotency-Key") };
    llamadas.push(l);
    const r = await responder(l);
    return r instanceof Response ? r : new Response(JSON.stringify(r));
  });
});
afterEach(cleanup);

async function abrir(ruta = "/mesa/q1/pagar") {
  history.pushState(null, "", ruta);
  render(<ProveedorAvisos><Mesa /></ProveedorAvisos>);
  await act(async () => { await new Promise((r) => setTimeout(r, 5)); });
}
const click = (nombre: string | RegExp) => act(async () => { fireEvent.click(screen.getByRole("button", { name: nombre })); await new Promise((r) => setTimeout(r, 5)); });

it("cada pantalla tiene su dirección, para que el botón de atrás funcione", async () => {
  responder = () => info();
  await abrir("/mesa/q1/carrito");
  expect(screen.getByRole("heading", { level: 1 }).textContent).toMatch(/cuenta|carrito/i);
  await click("Pagar mi parte");
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("¿Cómo quieres pagar?");
  expect(location.pathname).toBe("/mesa/q1/pagar");
  await act(async () => { history.back(); await new Promise((r) => setTimeout(r, 30)); });
  expect(screen.getByRole("heading", { level: 1 }).textContent).toMatch(/cuenta/i);
});

it("si no carga, se puede reintentar", async () => {
  let veces = 0;
  responder = () => (++veces === 1 ? new Response(JSON.stringify({ detail: "Ese QR no existe" }), { status: 404 }) : info());
  await abrir();
  expect(screen.getByText("Ese QR no existe")).toBeTruthy();
  await click("Reintentar");
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("¿Cómo quieres pagar?");
});

it("las formas de pagar son opciones nativas", async () => {
  responder = () => info();
  await abrir();
  const mio = screen.getByRole("radio", { name: /Lo mío/ }) as HTMLInputElement;
  expect([mio.tagName, mio.type, mio.checked]).toEqual(["INPUT", "radio", true]);
});

it("si se corta la red, el reintento usa la misma llave; si el servidor rechaza, otra", async () => {
  let respuesta: () => unknown = () => Promise.reject(new TypeError("red"));
  responder = (l) => (l.metodo === "POST" ? respuesta() : info());
  await abrir();
  await click(/^Pagar/);
  respuesta = () => new Response(JSON.stringify({ detail: "No se pudo generar el QR" }), { status: 502 });
  await click(/^Pagar/);
  respuesta = () => pago();
  await click(/^Pagar/);
  const [a, b, c] = cobros().map((x) => x.llave);
  expect(a).toBe(b);
  expect(c).not.toBe(b);
});

it("en el celular manda el cobro al banco y deja el QR a la mano", async () => {
  responder = (l) => (l.metodo === "POST" && l.ruta.endsWith("/pagos") ? pago({ canal: l.cuerpo.telefono ? "banco" : "qr", id: l.cuerpo.telefono ? "pago1" : "pago2" }) : l.ruta.endsWith("/cancelar") ? pago({ estado: "cancelado" }) : info({ cobro_a_banco: true }));
  await abrir();
  expect((screen.getByRole("radio", { name: /banco/ }) as HTMLInputElement).checked).toBe(true);
  expect(screen.getByRole("radio", { name: /QR/ })).toBeTruthy();
  fireEvent.change(screen.getByLabelText(/celular/i), { target: { value: "55 1234 5678" } });
  await click(/Mandar.*banco/);
  expect(cobros()[0].cuerpo.telefono).toBe("5512345678");
  expect(screen.getByRole("heading", { level: 1 }).textContent).toMatch(/app de tu banco/);
  expect(JSON.stringify({ ...localStorage })).not.toContain("5512345678");
  await click(/QR/);
  expect(cobros()[1].cuerpo.telefono).toBeUndefined();
  expect(screen.getByAltText(/QR/)).toBeTruthy();
});

it("al confirmar el banco hay salida y comprobante", async () => {
  responder = (l) => (l.ruta.endsWith("/pagos") ? pago() : l.ruta.endsWith("/pago1") ? pago({ estado: "pagado", pagado_en: "2026-12-30T20:00:00Z" }) : info());
  await abrir();
  await click(/^Pagar/);
  await act(async () => {
    FuenteFalsa.ultima().mandar("sesion.snapshot", sesion({ version: 2, pagos: [{ id: "pago1", pagador_id: "ana", beneficiario_id: null, metodo: "codi", estado: "pagado", monto_consumo_centavos: 24000, propina_centavos: 2400 }] }));
    await new Promise((r) => setTimeout(r, 5));
  });
  expect(screen.getByText("31")).toBeTruthy();
  expect(screen.getByRole("button", { name: "Guardar comprobante" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Ver la cuenta" })).toBeTruthy();
  await click("Pedir algo más");
  expect(screen.queryByText("31")).toBeNull();
});

it("avisa cuando el QR era de la mesa anterior", async () => {
  responder = () => info({ movida: true });
  await abrir("/mesa/q1");
  expect(screen.getByRole("status", { name: /cambio de mesa/i }).textContent).toContain("Tu mesa ahora es la 7");
});

it("el botón de simular solo sale en la demo", async () => {
  responder = (l) => (l.ruta.endsWith("/pagos") ? pago() : l.ruta.includes("/api/dev/") ? { resultado: "pagado" } : info({ simulado: true }));
  await abrir();
  await click(/^Pagar/);
  await click(/Simular/);
  expect(llamadas.at(-1)!.ruta).toBe("/api/dev/pagos/pago1/simular");
});
