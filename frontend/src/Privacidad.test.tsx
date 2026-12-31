// @vitest-environment jsdom
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import Privacidad from "./Privacidad";

const quien = (nombre: string) => ({ nombre, domicilio: `Domicilio de ${nombre}`, contacto: `${nombre.toLowerCase()}@prueba.example` });
let pedidas: string[];
async function abrir(ruta: string, respuesta: () => Response) {
  pedidas = [];
  vi.stubGlobal("fetch", async (r: string) => (pedidas.push(r), respuesta()));
  history.pushState(null, "", ruta);
  render(<Privacidad />);
  await act(async () => { await new Promise((r) => setTimeout(r, 5)); });
}
const json = (d: object) => () => new Response(JSON.stringify(d));
afterEach(cleanup);

it("el de un restaurante lleva su nombre, domicilio y contacto", async () => {
  await abrir("/privacidad/dona-lupe", json({ restaurante: "Doña Lupe", responsable: quien("Lupe"), plataforma: quien("Plataforma") }));
  expect(pedidas).toEqual(["/api/privacidad/dona-lupe"]);
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Aviso de privacidad de Doña Lupe");
  expect(screen.getByText(/Domicilio de Lupe/)).toBeTruthy();
  expect(screen.getAllByRole("link", { name: "lupe@prueba.example" })[0].getAttribute("href")).toBe("mailto:lupe@prueba.example");
});

it("cubre lo que pide la ley: datos, para qué, cómo limitar, derechos y cambios", async () => {
  await abrir("/privacidad/dona-lupe", json({ restaurante: "Doña Lupe", responsable: quien("Lupe"), plataforma: null }));
  for (const t of [/Quién responde/, /Qué datos/, /Con quién/, /Cuánto tiempo/, /limitar/, /Tus derechos/, /Si este aviso cambia/])
    expect(screen.getByRole("heading", { level: 2, name: t }), String(t)).toBeTruthy();
  expect(document.body.textContent).toMatch(/La CLABE y el banco desde los que pagaste no se guardan aquí/);
});

it("si faltan los datos del responsable, lo dice en vez de inventarlos", async () => {
  await abrir("/privacidad/dona-lupe", json({ restaurante: "Doña Lupe", responsable: null, plataforma: null }));
  expect(screen.getByRole("note").textContent).toMatch(/todavía no publica/);
  expect(document.querySelector('a[href^="mailto:"]')).toBeNull();
});

it("sin restaurante es el aviso para quien tiene una cuenta", async () => {
  await abrir("/privacidad", json({ plataforma: quien("Plataforma") }));
  expect(pedidas).toEqual(["/api/privacidad"]);
  expect(screen.getByText(/Domicilio de Plataforma/)).toBeTruthy();
  expect(document.body.textContent).toMatch(/contraseña/);
});

it("una dirección equivocada no muestra un aviso ajeno", async () => {
  await abrir("/privacidad/otro", () => new Response(JSON.stringify({ detail: "No encontramos ese restaurante" }), { status: 404 }));
  expect(screen.getByRole("alert").textContent).toMatch(/No encontramos ese restaurante/);
});
