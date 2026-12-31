import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import { comoDueno, DUENO, entrar, mesaAbierta, pedirAlgo, revisar } from "./apoyo";

const LISTOS: { nombre: string; marca: object }[] = JSON.parse(readFileSync("src/negocio/estilos.json", "utf8"));
let api: Awaited<ReturnType<typeof comoDueno>>;
let antes: object;
// Todas cambian la marca del mismo restaurante: van una tras otra y al final la dejan como estaba.
test.describe.configure({ mode: "serial" });
test.beforeAll(async () => {
  api = await comoDueno();
  const { familias: _f, avisos: _a, ...marca } = (await (await api.get("/api/panel/config")).json()).marca;
  antes = marca;
});
test.afterAll(async () => {
  await api.put("/api/panel/marca", { data: antes });
});
const vestir = async (marca: object) => expect((await api.put("/api/panel/marca", { data: marca })).ok()).toBeTruthy();

test("los estilos listos se leen bien y caben en el celular", async ({ page }) => {
  await vestir({});
  const mesa = await mesaAbierta(api);
  await entrar(page, mesa);
  for (const { nombre, marca } of LISTOS) {
    await vestir(marca);
    await page.reload();
    await page.locator(".platillo:not(.agotado)").first().click();
    await expect(page.getByRole("dialog")).toBeVisible();
    await revisar(page, `${nombre} · ventana`);
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await revisar(page, `${nombre} · menú`);
  }
});

test("un error dentro de la ventana de boleto se alcanza a ver, y la de pantalla completa se puede cerrar", async ({ page }) => {
  await vestir({ estilo: { ventana: "boleto" } });
  const mesa = await mesaAbierta(api);
  await entrar(page, mesa);
  await page.route("**/items", (r) => r.fulfill({ status: 409, json: { detail: "Ese platillo se acaba de agotar" } }));
  await page.locator(".platillo:not(.agotado)").first().click();
  await page.getByRole("button", { name: /^Agregar ·/ }).click();
  const error = page.getByRole("alert");
  await expect(error).toBeVisible();
  await error.evaluate((n) => Promise.all(n.getAnimations().map((a) => a.finished)));
  // Lo que está pintado encima en ese punto es el aviso, no un recorte.
  expect(await error.evaluate((n) => { const r = n.getBoundingClientRect(); (n as HTMLElement).style.pointerEvents = "auto"; return document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2) === n; })).toBe(true);
  await page.keyboard.press("Escape");
  await vestir({ estilo: { ventana: "completa" } });
  await page.reload();
  await page.locator(".platillo:not(.agotado)").first().click();
  await page.getByRole("button", { name: "Cerrar ventana" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("ningún estilo toca el QR: negro sobre blanco, sin filtros ni marca de agua encima", async ({ page }) => {
  const neon = LISTOS.find((e) => e.nombre === "Neón")!.marca;
  await vestir({ ...neon, estilo: { ...(neon as { estilo: object }).estilo, foto_filtro: "sepia" }, marca_agua: { tipo: "texto", texto: "Neón", opacidad: 25 } });
  const mesa = await mesaAbierta(api);
  await entrar(page, mesa);
  await pedirAlgo(page);
  await page.getByRole("radio", { name: /Mostrar un QR/ }).check();
  await page.getByRole("button", { name: /^Pagar/ }).click();
  const qr = page.getByAltText("Código QR de CoDi");
  await expect(qr).toBeVisible();
  const visto = await qr.evaluate((n) => {
    const r = n.getBoundingClientRect(), e = getComputedStyle(n);
    let opacidad = 1;
    for (let p: Element | null = n; p; p = p.parentElement) opacidad *= Number(getComputedStyle(p).opacity);
    return { filtro: e.filter, fondo: e.backgroundColor, opacidad, encima: document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2) === n };
  });
  expect(visto).toEqual({ filtro: "none", fondo: "rgb(255, 255, 255)", opacidad: 1, encima: true });
});

test("con movimiento reducido no hay bienvenida ni fondos animados", async ({ page }) => {
  await vestir({ estilo: { bienvenida: "cortina" }, animaciones: { fondo: "emoji" } });
  const mesa = await mesaAbierta(api);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto(`/mesa/${mesa.qr}`);
  await expect(page.getByLabel("¿Cómo te llamamos?")).toBeVisible();
  await expect(page.locator(".bienvenida")).toBeHidden();
  await expect(page.locator(".fondo-particulas")).toBeHidden();
});

test("el dueño le da su esencia al menú desde el panel", async ({ page }) => {
  await vestir({});
  const mesa = await mesaAbierta(api);
  await page.goto("/negocio");
  await page.getByLabel("Correo").fill(DUENO.email);
  await page.getByLabel("Contraseña").fill(DUENO.password);
  await page.getByRole("button", { name: "Entrar" }).click();
  await page.locator(".cabecera, nav, main").first().waitFor();
  await page.goto("/negocio/panel/marca");
  const seccion = (n: string) => page.getByRole("navigation", { name: "Qué quieres cambiar" }).getByRole("button", { name: n, exact: true }).click();
  const elegir = (grupo: string, opcion: string) => page.getByRole("group", { name: grupo, exact: true }).getByRole("button", { name: opcion, exact: true }).click();
  await page.getByRole("button", { name: /Talavera/ }).click();
  // La vista previa se arma con el mismo CSS que el menú real.
  const caja = (sel: string) => page.locator(`.celular ${sel}`).first().evaluate((n) => { const e = getComputedStyle(n); return [e.display, e.position, e.backgroundColor]; });
  expect((await caja(".platillo"))[0]).toBe("flex");
  expect((await caja(".carrito-flotante"))[2]).toBe("rgb(31, 79, 163)");
  await seccion("Carga y bienvenida");
  await elegir("Mientras carga", "Barra");
  expect((await page.locator(".celular .cargando").boundingBox())!.width).toBeGreaterThan(100);
  await seccion("Ventanas");
  await elegir("Forma de la ventana", "Boleto");
  await seccion("Marca de agua");
  await elegir("Marca de agua", "Un texto");
  await seccion("Colores");
  await page.getByRole("textbox").first().fill("#C9C9C9");
  await page.locator(".hex").nth(2).fill("#DDDDDD");
  await page.getByRole("button", { name: "Arreglar para que se lea" }).click();
  await expect(page.getByRole("button", { name: "Arreglar para que se lea" })).toHaveCount(0);
  for (const nombre of await page.getByRole("navigation", { name: "Qué quieres cambiar" }).getByRole("button").allTextContents()) {
    await seccion(nombre);
    await revisar(page, `editor · ${nombre}`);
  }
  await page.getByRole("button", { name: "Guardar diseño" }).click();
  await expect(page.getByText("Listo: las mesas ya ven el diseño nuevo")).toBeVisible();
  await page.goto(`/mesa/${mesa.qr}`);
  await expect(page.locator("main.e-ventana-boleto")).toBeVisible();
  await expect(page.locator(".agua i").first()).toBeAttached();
});

test("el fondo llena la pantalla, no solo la columna", async ({ page }) => {
  await vestir({ fondo: { patron: "puntos" }, marca_agua: { tipo: "texto", texto: "Doña Lupe", acomodo: "centro", opacidad: 20 }, animaciones: { entrada: "deslizar" } });
  await entrar(page, await mesaAbierta(api));
  const pantalla = await page.evaluate(() => ({ width: document.documentElement.clientWidth, height: innerHeight }));
  await expect.poll(() => page.locator(".fondo-marca").boundingBox()).toMatchObject({ x: 0, y: 0, ...pantalla });
  const agua = (await page.locator(".agua i").boundingBox())!;
  expect(Math.abs(agua.x + agua.width / 2 - pantalla.width / 2)).toBeLessThan(8);
  expect(agua.width).toBeGreaterThan(200);
  if (process.env.CAPTURA) await page.screenshot({ path: process.env.CAPTURA });
});
