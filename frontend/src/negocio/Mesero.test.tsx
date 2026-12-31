// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FuenteFalsa } from "../pruebas/fuente";
import { ProveedorAvisos } from "../ui/comun";

vi.mock("./contexto", () => ({ useNegocio: () => ({ config: { ajustes: {}, marca: { textos: { palabra_mesa: "Mesa" }, propinas: [] }, impresion: {}, restaurante: { nombre: "X" } } }) }));
vi.mock("../ui/Preguntar", () => ({ usePreguntar: () => vi.fn() }));
import Mesero from "./Mesero";

const mesa = (cuenta: object = {}, cambios: object = {}) => ({
  id: "m7", numero: "7", estado: "cuenta_pedida", minutos_sin_movimiento: 0,
  sesion: {
    id: "s7", version: 1, estado: "cuenta_pedida", carrito: [], rondas: [], pagos: [], division: null, propuestas: [], pagada_en: "2026-12-30T20:00:00Z",
    comensales: [{ id: "beto", alias: "Beto", color: null, sin_telefono: false }],
    cuenta: { consumo_centavos: 50000, pagado_centavos: 50000, reservado_centavos: 0, saldo_centavos: 0, saldo_a_favor: {}, por_comensal: {}, ...cuenta },
    ...cambios,
  },
});
let mesas: object[];
let posts: string[];
beforeEach(() => {
  FuenteFalsa.instalar();
  posts = [];
  vi.stubGlobal("fetch", async (ruta: string, o: RequestInit = {}) => {
    if (o.method === "POST") posts.push(ruta);
    return new Response(JSON.stringify(o.method === "POST" ? {} : mesas));
  });
});
afterEach(cleanup);
const abrir = async () => {
  render(<ProveedorAvisos><Mesero /></ProveedorAvisos>);
  await act(async () => { await new Promise((r) => setTimeout(r, 5)); });
};

it("una mesa pagada se ve sin buscarla y se cierra con un toque", async () => {
  mesas = [mesa()];
  await abrir();
  expect(screen.getByRole("region", { name: "Mesas pagadas" }).textContent).toContain("Mesa 7 pagada");
  expect(screen.getByText("Pagada")).toBeTruthy();
  expect(screen.getByRole("button", { name: /Necesitan atención · 1/ })).toBeTruthy();
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Cerrar mesa 7" })); await new Promise((r) => setTimeout(r, 5)); });
  expect(posts).toEqual(["/api/mesero/sesiones/s7/cerrar"]);
  expect(screen.getByText(/cerrada. ¿Fue un error\?/)).toBeTruthy();
});

it("si sobró dinero, dice de quién y no ofrece cerrar", async () => {
  mesas = [mesa({ saldo_a_favor: { beto: 8500 } })];
  await abrir();
  expect(screen.getByRole("region", { name: "Mesas pagadas" }).textContent).toMatch(/\$85\.00 a favor de Beto/);
  expect(screen.queryByRole("button", { name: "Cerrar mesa 7" })).toBeNull();
});

it("sin mesas pagadas no hay aviso", async () => {
  mesas = [mesa({ saldo_centavos: 100 }, { pagada_en: null })];
  await abrir();
  expect(screen.queryByRole("region", { name: "Mesas pagadas" })).toBeNull();
});
