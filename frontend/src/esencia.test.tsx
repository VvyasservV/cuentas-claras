// @vitest-environment jsdom
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { FuenteFalsa } from "./pruebas/fuente";
import { instalarDialogo } from "./pruebas/dialogo";
import { legible, masUsados, paletaDe } from "./negocio/paleta";
import { clasesDe, completar, contraste, variablesDe } from "./tema";
import { ProveedorAvisos } from "./ui/comun";
import { FondoMarca } from "./ui/marca";
import Mesa from "./cliente/Mesa";

const espera = () => act(async () => { await new Promise((r) => setTimeout(r, 20)); });
const platillo = { id: "x", nombre: "Pizza", descripcion: "", precio_centavos: 24000, foto_url: null, disponible: true };
const info = (marca: object, sesion: object | null = null) => ({
  restaurante: { nombre: "Doña Lupe", pide_codigo: false }, marca, mesa: { numero: "7" }, movida: false, aviso: { slug: "x", responsable: null }, cobro_a_banco: false,
  formas: { codi: true, efectivo: true, tarjeta: true, wallet: true, spei: null }, sesion, sesion_activa: true, puede_abrir: true,
  menu: [{ id: "c", nombre: "Fuertes", platillos: [platillo] }],
});
let respuesta: Promise<Response>;

beforeEach(() => {
  instalarDialogo();
  FuenteFalsa.instalar();
  localStorage.clear();
  sessionStorage.clear();
  history.pushState(null, "", "/mesa/q1");
  vi.stubGlobal("IntersectionObserver", class { observe() {} disconnect() {} });
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal("fetch", () => respuesta);
});
afterEach(cleanup);
const abrir = () => render(<ProveedorAvisos><Mesa /></ProveedorAvisos>);

it("cada detalle elegido enciende su clase y una marca vieja no enciende ninguna", () => {
  expect(clasesDe(completar({ estilo: { ventana: "boleto", carga: "vapor" } }))).toMatch(/e-ventana-boleto.*e-carga-vapor/);
  expect(clasesDe(completar({}))).not.toContain("e-");
});

it("el verde de lo pagado no lo cambia ninguna paleta", () => {
  const verde = variablesDe(completar({}))["--exito"];
  const rosa = completar({ colores: { fondo: "#FFF0F6", superficie: "#FFFFFF", tinta: "#33001A", acento: "#D6006C", sobre_acento: "#FFFFFF" } });
  expect(variablesDe(rosa)["--exito"]).toBe(verde);
});

it("arregla los colores que no se leen y respeta los que sí", () => {
  const mala = { fondo: "#FFFFFF", superficie: "#101010", tinta: "#DDDDDD", acento: "#F2B705", sobre_acento: "#FFFFFF" };
  const c = legible(mala);
  expect(Math.min(contraste(c.tinta, c.fondo), contraste(c.tinta, c.superficie), contraste(c.sobre_acento, c.acento))).toBeGreaterThanOrEqual(4.5);
  expect(c.acento).toBe("#F2B705");
  const buena = completar({}).colores;
  expect(legible(buena)).toEqual(buena);
});

it("saca del logo el color con más presencia e ignora lo transparente, lo blanco y lo gris", () => {
  const px = (n: number, ...c: number[]) => Array.from({ length: n }, () => c).flat();
  const datos = new Uint8ClampedArray([...px(50, 0, 200, 0, 0), ...px(40, 255, 255, 255, 255), ...px(30, 128, 128, 128, 255), ...px(20, 200, 16, 46, 255), ...px(8, 20, 60, 200, 255)]);
  const [uno, dos] = masUsados(datos);
  expect([uno, dos]).toEqual(["#C8102E", "#143CC8"]);
  for (const oscura of [false, true]) {
    const p = paletaDe(uno, dos, oscura);
    expect(p.acento).toBe(uno);
    expect(legible(p)).toEqual(p);
  }
  expect(masUsados(new Uint8ClampedArray(px(9, 255, 255, 255, 255)))).toEqual([]);
});

it("la marca de agua repite el logo, y sin logo no pinta nada", () => {
  const agua = { tipo: "logo", imagen_url: null, texto: "", acomodo: "mosaico", opacidad: 8, tamano: 110, giro: -18 } as const;
  const { rerender } = render(<FondoMarca marca={completar({ logo_url: "/api/imagenes/1", marca_agua: agua })} />);
  expect(document.querySelectorAll(".agua i").length).toBeGreaterThan(20);
  rerender(<FondoMarca marca={completar({ marca_agua: agua })} />);
  expect(document.querySelector(".agua")).toBeNull();
  rerender(<FondoMarca marca={completar({ marca_agua: { ...agua, tipo: "texto", texto: "Doña Lupe", acomodo: "centro" } })} />);
  expect(document.querySelector(".agua")?.textContent).toBe("Doña Lupe");
});

it("la segunda vez carga con la animación del restaurante desde el primer momento", async () => {
  respuesta = Promise.resolve(new Response(JSON.stringify(info({ logo_url: "/api/imagenes/1", estilo: { carga: "logo" } }))));
  abrir();
  await espera();
  cleanup();
  respuesta = new Promise(() => {}); // la red todavía no contesta
  abrir();
  expect(document.querySelector(".e-carga-logo .cargando img")?.getAttribute("src")).toBe("/api/imagenes/1");
  expect(screen.getByRole("status", { name: "Cargando" })).toBeTruthy();
});

it("la bienvenida sale una sola vez por visita y no estorba", async () => {
  respuesta = Promise.resolve(new Response(JSON.stringify(info({ estilo: { bienvenida: "cortina" } }))));
  abrir();
  await espera();
  expect(document.querySelector(".bienvenida")?.textContent).toBe("Doña Lupe");
  expect(document.querySelector(".bienvenida")?.getAttribute("aria-hidden")).toBe("true");
  cleanup();
  respuesta = Promise.resolve(new Response(JSON.stringify(info({ estilo: { bienvenida: "cortina" } }))));
  abrir();
  await espera();
  expect(document.querySelector(".bienvenida")).toBeNull();
});

it("los textos del carrito, del botón y del pie son del restaurante", async () => {
  const item = { id: "i", platillo_id: "x", nombre: "Pizza", precio_unitario_centavos: 24000, cantidad: 1, importe_centavos: 24000, notas: "", cancelado: false, agregado_por: "ana", porciones: [] };
  const sesion = {
    id: "s1", mesa: { id: "m1", numero: "7" }, estado: "abierta", version: 1, yo: "ana", carrito: [item], pagos: [], solicitudes: [], division: null, propuestas: [], rondas: [],
    comensales: [{ id: "ana", alias: "Ana", color: null, sin_telefono: false }],
    cuenta: { consumo_centavos: 0, pagado_centavos: 0, reservado_centavos: 0, saldo_centavos: 0, saldo_a_favor: {}, por_comensal: {} },
  };
  const textos = { carrito: "Mi charola", agregar: "Échale", pie: "Síguenos en @donalupe" };
  respuesta = Promise.resolve(new Response(JSON.stringify(info({ textos }, sesion))));
  abrir();
  await espera();
  expect(screen.getByRole("button", { name: /Mi charola/ })).toBeTruthy();
  expect(screen.getByText("Síguenos en @donalupe")).toBeTruthy();
  await act(async () => screen.getByRole("button", { name: /Pizza/ }).click());
  expect(screen.getByRole("button", { name: /^Échale/ })).toBeTruthy();
});
