// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ProveedorAvisos } from "../ui/comun";
import { FormasPago } from "./Pagos";

let puestos: any[];
let respuesta: () => Response;
beforeEach(() => {
  puestos = [];
  respuesta = () => new Response(JSON.stringify(puestos.at(-1)));
  vi.stubGlobal("fetch", async (_: string, o: RequestInit = {}) => {
    if (o.method !== "PUT") return new Response(JSON.stringify({ efectivo: true, tarjeta: true, wallet: true, spei: null }));
    puestos.push(JSON.parse(String(o.body)));
    return respuesta();
  });
});
afterEach(cleanup);
const espera = () => act(async () => { await new Promise((r) => setTimeout(r, 5)); });
const abrir = async () => {
  render(<ProveedorAvisos><FormasPago /></ProveedorAvisos>);
  await espera();
};

it("apagar una forma se guarda al momento", async () => {
  await abrir();
  fireEvent.click(screen.getByRole("switch", { name: /Apple Pay/ }));
  await espera();
  expect(puestos).toEqual([{ efectivo: true, tarjeta: true, wallet: false, spei: null }]);
  expect((screen.getByRole("switch", { name: /Apple Pay/ }) as HTMLInputElement).checked).toBe(false);
});

it("la transferencia no se ofrece hasta tener la cuenta", async () => {
  await abrir();
  fireEvent.click(screen.getByRole("switch", { name: /Transferencia/ }));
  await espera();
  expect(puestos).toEqual([]);
  fireEvent.change(screen.getByLabelText("CLABE (18 números)"), { target: { value: "032180000118359719" } });
  fireEvent.change(screen.getByLabelText("Banco"), { target: { value: "Banco" } });
  fireEvent.change(screen.getByLabelText(/A nombre de/), { target: { value: "Doña Lupe" } });
  fireEvent.click(screen.getByRole("button", { name: "Guardar cuenta" }));
  await espera();
  expect(puestos[0].spei).toEqual({ clabe: "032180000118359719", banco: "Banco", titular: "Doña Lupe" });
});

it("si la CLABE está mal, lo dice y no la da por guardada", async () => {
  respuesta = () => new Response(JSON.stringify({ detail: [{ msg: "Value error, Esa CLABE no existe; revisa los números" }] }), { status: 422 });
  await abrir();
  fireEvent.click(screen.getByRole("switch", { name: /Transferencia/ }));
  fireEvent.change(screen.getByLabelText("CLABE (18 números)"), { target: { value: "032180000118359718" } });
  fireEvent.change(screen.getByLabelText("Banco"), { target: { value: "Banco" } });
  fireEvent.change(screen.getByLabelText(/A nombre de/), { target: { value: "Doña Lupe" } });
  fireEvent.click(screen.getByRole("button", { name: "Guardar cuenta" }));
  await espera();
  expect(screen.getByText("Esa CLABE no existe; revisa los números")).toBeTruthy();
});
