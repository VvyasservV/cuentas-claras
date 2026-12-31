// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { instalarDialogo } from "../pruebas/dialogo";
import { Hoja, ProveedorAvisos, useAviso } from "./comun";
import { ProveedorPreguntas, usePreguntar } from "./Preguntar";

beforeEach(instalarDialogo);
afterEach(cleanup);
const click = (nombre: string | RegExp) => act(async () => void fireEvent.click(screen.getByRole("button", { name: nombre })));

it("la hoja es un diálogo de verdad y Escape la cierra", () => {
  const cerrar = vi.fn();
  render(<Hoja abierta titulo="Tacos" cerrar={cerrar}>hola</Hoja>);
  const d = screen.getByRole("dialog", { name: "Tacos" });
  expect(d.tagName).toBe("DIALOG");
  fireEvent(d, new Event("cancel", { cancelable: true }));
  expect(cerrar).toHaveBeenCalledTimes(1);
});

function Prueba({ hacer }: { hacer: (v: Record<string, string>) => Promise<unknown> }) {
  const preguntar = usePreguntar();
  return (
    <button onClick={() => preguntar({ titulo: "Devolver $50.00 a Ana", texto: "Queda registrado.", boton: "Registrar devolución", campos: [{ nombre: "monto", etiqueta: "Cuánto", tipo: "dinero", maximo: 5000 }, { nombre: "motivo", etiqueta: "Motivo", sugerencias: ["Pagó de más"] }], hacer })}>
      abrir
    </button>
  );
}

it("pide todo junto, valida el monto y conserva lo escrito si falla", async () => {
  const hacer = vi.fn().mockRejectedValueOnce(new Error("Esa referencia ya se usó")).mockResolvedValueOnce(null);
  render(<ProveedorPreguntas><Prueba hacer={hacer} /></ProveedorPreguntas>);
  await click("abrir");
  const monto = screen.getByLabelText("Cuánto") as HTMLInputElement;
  fireEvent.change(monto, { target: { value: "80" } });
  await click("Pagó de más");
  await click("Registrar devolución");
  expect(hacer).not.toHaveBeenCalled();
  expect(screen.getByRole("alert").textContent).toContain("$50.00");
  fireEvent.change(monto, { target: { value: "50" } });
  await click("Registrar devolución");
  expect(screen.getByRole("alert").textContent).toContain("Esa referencia ya se usó");
  expect(monto.value).toBe("50");
  await click("Registrar devolución");
  expect(hacer).toHaveBeenLastCalledWith({ monto: "50", motivo: "Pagó de más" });
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("un error se ve aunque haya un diálogo abierto", async () => {
  function Con() {
    const aviso = useAviso();
    return <Hoja abierta titulo="X" cerrar={() => {}}><button onClick={() => aviso("No se pudo", true)}>fallar</button></Hoja>;
  }
  render(<ProveedorAvisos><Con /></ProveedorAvisos>);
  await click("fallar");
  expect(screen.getByRole("dialog").textContent).toContain("No se pudo");
});

it("ninguna pantalla usa los cuadros del navegador", () => {
  const fuentes = import.meta.glob("../**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
  const malas = Object.entries(fuentes).filter(([r, t]) => !r.includes(".test.") && /window\.(prompt|confirm|alert)\(/.test(t)).map(([r]) => r);
  expect(malas).toEqual([]);
});
