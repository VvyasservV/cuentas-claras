import AxeBuilder from "@axe-core/playwright";
import { expect, request, type Page } from "@playwright/test";

const { baseURL } = { baseURL: process.env.E2E_URL ?? "http://127.0.0.1:8000" };
export const DUENO = { email: "dueno@demo.local", password: process.env.DEMO_CLAVE_DUENO ?? "demo-local" };

/** Sesión del dueño por la API. Se entra una vez por archivo: la entrada tiene límite de intentos. */
export async function comoDueno() {
  const api = await request.newContext({ baseURL });
  const r = await api.post("/api/auth/login", { data: DUENO });
  expect(r.ok(), "¿está DEMO_CLAVE_DUENO?").toBeTruthy();
  return api;
}
type Api = Awaited<ReturnType<typeof comoDueno>>;

/** Un celular inventado por prueba: cada número admite 5 cobros cada 15 minutos. */
export const celular = () => `55${Math.floor(Math.random() * 1e8).toString().padStart(8, "0")}`;

/** Una mesa nueva por prueba, para que ninguna dependa de otra. */
export async function mesaAbierta(api: Api) {
  const numero = `E${Date.now().toString(36)}${Math.floor(Math.random() * 900 + 100)}`.slice(-9);
  expect((await api.post("/api/panel/mesas", { data: { numero } })).ok()).toBeTruthy();
  const mesa = (await (await api.get("/api/panel/mesas")).json()).find((m: { numero: string }) => m.numero === numero);
  const sesion = await (await api.post(`/api/mesero/mesas/${mesa.id}/abrir`)).json();
  return { numero, qr: mesa.qr_token as string, codigo: sesion.codigo_corto as string, sesion: sesion.id as string };
}

export async function entrar(page: Page, mesa: { qr: string; codigo: string }, nombre = "Ana") {
  await page.goto(`/mesa/${mesa.qr}`);
  await page.getByLabel("¿Cómo te llamamos?").fill(nombre);
  const codigo = page.getByLabel(/Código de la mesa/);
  if (await codigo.count()) await codigo.fill(mesa.codigo);
  await page.getByRole("button", { name: "Unirme a la mesa" }).click();
  await expect(page.locator(".platillo").first()).toBeVisible();
}

export async function pedirAlgo(page: Page) {
  await page.locator(".platillo:not(.agotado)").first().click();
  await page.getByRole("button", { name: /^Agregar ·/ }).click();
  await page.getByRole("button", { name: /Ver carrito/ }).click();
  await page.getByRole("button", { name: "Enviar ronda a cocina" }).click();
  await page.getByRole("button", { name: "Pedir la cuenta y pagar" }).click();
  await expect(page.getByRole("heading", { name: "¿Cómo quieres pagar?" })).toBeVisible();
}

/** Hace de banco: confirma el cobro CoDi que está en pantalla. La ruta solo existe con PEY_MODO=simulado. */
export async function pagarEnElBanco(page: Page) {
  const qr = new URL(page.url()).pathname.split("/")[2];
  const { sesion } = await (await page.request.get(`/api/mesas/${qr}`)).json();
  const pago = sesion.pagos.find((p: { pagador_id: string; metodo: string; estado: string }) => p.pagador_id === sesion.yo && p.metodo === "codi" && p.estado === "pendiente");
  expect(pago, "hay un cobro esperando").toBeTruthy();
  expect((await page.request.post(`/api/dev/pagos/${pago.id}/simular`)).ok()).toBeTruthy();
}

/** Nada se sale a los lados y la acción principal queda a la vista. */
export async function cabe(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), page.url()).toBeLessThanOrEqual(0);
}

/** Lo que axe puede comprobar de WCAG 2.2 AA, y que la pantalla quepa. */
export async function revisar(page: Page, pantalla: string) {
  await page.waitForFunction(() => document.getAnimations().every((a) => a.playState !== "running" || a.effect?.getTiming().iterations === Infinity));
  const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  const fallas = violations.flatMap((v) => v.nodes.map((n) => `${v.id}: ${n.target} ${n.any[0]?.message ?? ""}`));
  expect.soft(fallas, pantalla).toEqual([]);
  await cabe(page);
}
