// @vitest-environment jsdom
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FuenteFalsa } from "../pruebas/fuente";

const imprimir = vi.hoisted(() => vi.fn(async (_ticket: unknown, _ancho: number) => {}));
vi.mock("../impresion/impresora", () => ({ imprimirTicket: imprimir }));
const negocio = vi.hoisted(() => ({
  config: { impresion: { comanda_automatica: true, columnas: 32, copias_comanda: 1, ancho_mm: 58 }, marca: { textos: { palabra_mesa: "Mesa" } } },
  impresora: { conectada: true, metodo: "usb" },
}));
vi.mock("./contexto", () => ({ useNegocio: () => negocio }));

import Cocina from "./Cocina";

const ronda = (id: string, mesa: string) => ({
  id, mesa, numero: 1, estado: "nuevo", sesion_id: "s", enviada_en: new Date().toISOString(),
  items: [{ id: `${id}-1`, nombre: "Pozole", cantidad: 1, notas: "", cancelado: false }, { id: `${id}-2`, nombre: "Agua", cantidad: 2, notas: "", cancelado: false }],
});
let enServidor: ReturnType<typeof ronda>[];
const esperar = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });

beforeEach(async () => {
  FuenteFalsa.instalar();
  imprimir.mockClear();
  enServidor = [ronda("a", "1")];
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(enServidor))));
  render(<Cocina />);
  await esperar();
  await act(async () => FuenteFalsa.ultima().abrir());
});
afterEach(cleanup);

it("tacha el platillo cancelado e imprime el aviso", async () => {
  await act(async () => FuenteFalsa.ultima().mandar("item.cancelado", { ronda_id: "a", item_id: "a-1" }));
  expect(screen.getByText("Pozole").closest("li")!.className).toContain("cancelado");
  expect(screen.getByText("Agua").closest("li")!.className).not.toContain("cancelado");
  expect(imprimir).toHaveBeenCalledTimes(1);
});

it("no imprime lo que ya estaba al abrir la pantalla", () => {
  expect(imprimir).not.toHaveBeenCalled();
});

it("al volver la conexión trae e imprime una sola vez lo que llegó mientras tanto", async () => {
  enServidor = [ronda("a", "1"), ronda("b", "7")];
  await act(async () => {
    FuenteFalsa.ultima().abrir();
    FuenteFalsa.ultima().mandar("ronda.nueva", ronda("b", "7"), "9");
  });
  await esperar();
  expect(screen.getAllByText("Mesa 7")).toHaveLength(1);
  expect(imprimir).toHaveBeenCalledTimes(1);
});

it("avisa si se queda sin conexión", async () => {
  vi.useFakeTimers();
  act(() => FuenteFalsa.ultima().fallar());
  expect(screen.queryByRole("alert")).toBeNull();
  act(() => vi.advanceTimersByTime(5000));
  expect(screen.getByRole("alert").textContent).toContain("Sin conexión");
  vi.useRealTimers();
});

it("una ronda cancelada completa se quita con «Enterado»", async () => {
  await act(async () => {
    FuenteFalsa.ultima().mandar("item.cancelado", { ronda_id: "a", item_id: "a-1" });
    FuenteFalsa.ultima().mandar("item.cancelado", { ronda_id: "a", item_id: "a-2" });
  });
  expect(screen.queryByRole("button", { name: "Empezar" })).toBeNull();
  expect(screen.getByRole("button", { name: "Enterado" })).toBeTruthy();
});
