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

it("mientras se crea el cobro una silueta ocupa el lugar del QR", async () => {
  let contestar!: (r: unknown) => void;
  responder = (l) => (l.metodo === "POST" ? new Promise((r) => { contestar = r; }) : info());
  await abrir();
  await click(/^Pagar/);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Preparando tu QR");
  expect(document.querySelector(".hueso.qr-vacio")).toBeTruthy();
  expect(screen.queryByRole("button", { name: /^Pagar|Un momento/ })).toBeNull();
  await act(async () => { contestar(pago()); await new Promise((r) => setTimeout(r, 5)); });
  expect(screen.getByAltText(/QR/)).toBeTruthy();
  expect(document.querySelector(".hueso")).toBeNull();
});

it("si el cobro no se crea, regresa a las opciones con lo que ya había elegido", async () => {
  let contestar!: (r: unknown) => void;
  responder = (l) => (l.metodo === "POST" ? new Promise((r) => { contestar = r; }) : info());
  await abrir();
  fireEvent.click(screen.getByRole("radio", { name: /Toda la mesa/ }));
  await click(/^Pagar/);
  await act(async () => { contestar(new Response(JSON.stringify({ detail: "No se pudo generar el QR" }), { status: 502 })); await new Promise((r) => setTimeout(r, 5)); });
  expect(screen.getByText("No se pudo generar el QR")).toBeTruthy();
  expect((screen.getByRole("radio", { name: /Toda la mesa/ }) as HTMLInputElement).checked).toBe(true);
});

it("al mandarlo al banco dice que se está mandando", async () => {
  responder = (l) => (l.metodo === "POST" ? new Promise(() => {}) : info({ cobro_a_banco: true }));
  await abrir();
  fireEvent.change(screen.getByLabelText(/celular/i), { target: { value: "5512345678" } });
  await click(/Mandar.*banco/);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Mandando el cobro a tu banco");
  expect(document.querySelector(".hueso")).toBeTruthy();
  expect(document.querySelector(".qr-vacio")).toBeNull();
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

const cuatro = ["ana", "beto", "caro", "dani"].map((id) => ({ id, alias: id[0].toUpperCase() + id.slice(1), color: null, sin_telefono: false }));
const division = (cambios: object = {}) => ({ personas: 4, tomadas: 0, restantes: 4, cuota_centavos: 6000, acordada_por: "beto", respuestas: { beto: true }, ...cambios });

it("al proponer dividir, cada celular dice quién propone y cuánto le toca", async () => {
  const propuesta = sesion({ comensales: cuatro, division: division() });
  responder = (l) => (l.ruta.endsWith("/respuesta") ? propuesta : info({ mesa_autonoma: true, sesion: propuesta }));
  await abrir("/mesa/q1");
  const tarjeta = screen.getByRole("region", { name: "División por aceptar" });
  expect(tarjeta.textContent).toContain("Beto propone dividir entre 4: te tocan $60.00");
  await click("Aceptar y pagar");
  expect(llamadas.at(-1)).toMatchObject({ ruta: "/api/sesiones/s1/division/respuesta", cuerpo: { personas: 4, acepta: true } });
  expect((screen.getByRole("radio", { name: /Partes iguales/ }) as HTMLInputElement).checked).toBe(true);
});

it("quien prefiere pagar de otra forma no queda atorado", async () => {
  responder = (l) => (l.ruta.endsWith("/respuesta") ? sesion({ comensales: cuatro, division: division({ respuestas: { beto: true, ana: false } }) }) : info({ mesa_autonoma: true, sesion: sesion({ comensales: cuatro, division: division() }) }));
  await abrir();
  await click("Pagar de otra forma");
  expect(llamadas.at(-1)!.cuerpo).toEqual({ personas: 4, acepta: false });
  expect((screen.getByRole("radio", { name: /Lo mío/ }) as HTMLInputElement).checked).toBe(true);
});

it("no se le pide aceptar a quien ya respondió o ya pagó", async () => {
  responder = () => info({ mesa_autonoma: true, sesion: sesion({ comensales: cuatro, division: division({ respuestas: { ana: true, beto: true, caro: false } }) }) });
  await abrir();
  expect(screen.queryByRole("region", { name: "División por aceptar" })).toBeNull();
  expect(screen.getByText(/2 de 4 aceptaron · 1 paga de otra forma/)).toBeTruthy();
  await act(async () => FuenteFalsa.ultima().mandar("sesion.snapshot", sesion({
    version: 2, comensales: cuatro, division: division(),
    pagos: [{ id: "x", pagador_id: "ana", beneficiario_id: null, metodo: "efectivo", estado: "pagado", monto_consumo_centavos: 1, propina_centavos: 0 }],
  })));
  expect(screen.queryByRole("region", { name: "División por aceptar" })).toBeNull();
});

it("se propone a la mesa antes de pagar, si el restaurante lo usa", async () => {
  responder = () => info({ mesa_autonoma: true, sesion: sesion({ comensales: cuatro }) });
  await abrir();
  fireEvent.click(screen.getByRole("radio", { name: /Partes iguales/ }));
  await click("Más personas");
  await click("Proponer a la mesa");
  expect(llamadas.at(-1)).toMatchObject({ ruta: "/api/sesiones/s1/division", cuerpo: { personas: 2 } });
  cleanup();
  responder = () => info({ sesion: sesion({ comensales: cuatro }) });
  await abrir();
  fireEvent.click(screen.getByRole("radio", { name: /Partes iguales/ }));
  expect(screen.queryByRole("button", { name: "Proponer a la mesa" })).toBeNull();
});

it("avisa que la mesa quedó pagada", async () => {
  const cuenta = { ...sesion().cuenta, pagado_centavos: 24000, saldo_centavos: 0 };
  responder = () => info({ mesa_autonoma: true, sesion: sesion({ rondas: [], cuenta, pagada_en: "2026-12-30T20:00:00Z" }) });
  await abrir();
  expect(screen.getByText(/La mesa está pagada y tu mesero ya lo sabe/)).toBeTruthy();
});
