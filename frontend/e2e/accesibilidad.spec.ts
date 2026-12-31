import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { cabe, comoDueno, DUENO, entrar, mesaAbierta, pedirAlgo } from "./apoyo";

async function revisar(page: Page, pantalla: string) {
  await page.waitForFunction(() => document.getAnimations().every((a) => a.playState !== "running" || a.effect?.getTiming().iterations === Infinity));
  const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  const fallas = violations.flatMap((v) => v.nodes.map((n) => `${v.id}: ${n.target} ${n.any[0]?.message ?? ""}`));
  expect.soft(fallas, pantalla).toEqual([]);
  await cabe(page);
}

let api: Awaited<ReturnType<typeof comoDueno>>;
test.beforeAll(async () => {
  api = await comoDueno();
  await api.put("/api/panel/pey", { data: { cobro_a_banco: true } });
});

test("el comensal", async ({ page }) => {
  const mesa = await mesaAbierta(api);
  await page.goto(`/mesa/${mesa.qr}`);
  await expect(page.getByLabel("¿Cómo te llamamos?")).toBeVisible();
  await revisar(page, "unirse");
  await entrar(page, mesa);
  await revisar(page, "menú");
  const platillo = page.locator(".platillo:not(.agotado)").first();
  await platillo.click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await revisar(page, "platillo");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(platillo).toBeFocused(); // el foco regresa a donde estaba
  await pedirAlgo(page);
  await revisar(page, "pagar");
  await page.getByRole("radio", { name: /Partes iguales/ }).check();
  await revisar(page, "partes iguales");
  await page.getByRole("radio", { name: /Mostrar un QR/ }).check();
  await page.getByRole("button", { name: /^Pagar/ }).click();
  await expect(page.getByAltText("Código QR de CoDi")).toBeVisible();
  await revisar(page, "QR");
  await page.getByRole("button", { name: /Simular/ }).click();
  await expect(page.getByRole("heading", { name: "¡Pagado!" })).toBeVisible();
  await revisar(page, "pagado");
  await page.getByRole("button", { name: "Ver la cuenta" }).click();
  await revisar(page, "cuenta");
});

test("el personal", async ({ page, browser }) => {
  const mesa = await mesaAbierta(api);
  const cliente = await browser.newPage();
  await entrar(cliente, mesa);
  await pedirAlgo(cliente);
  await page.goto("/negocio");
  await revisar(page, "entrada");
  await page.getByLabel("Correo").fill(DUENO.email);
  await page.getByLabel("Contraseña").fill(DUENO.password);
  await page.getByRole("button", { name: "Entrar" }).click();
  await page.getByRole("button", { name: new RegExp(mesa.numero) }).click();
  await revisar(page, "detalle de la mesa");
  await page.getByRole("button", { name: "Cancelar", exact: true }).click();
  await expect(page.getByRole("dialog", { name: /Cancelar 1×/ })).toBeVisible();
  await revisar(page, "cancelar platillo");
  await page.getByRole("button", { name: "Se agotó" }).click();
  await page.getByRole("button", { name: "Cancelar platillo" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.goto("/negocio/cocina");
  await expect(page.getByRole("button", { name: "Enterado" }).first()).toBeVisible();
  await revisar(page, "cocina");
  for (const pestana of await page.goto("/negocio/panel").then(() => page.locator(".pestanas a").first().waitFor()).then(() => page.locator(".pestanas a").allTextContents())) {
    await page.locator(".pestanas a", { hasText: pestana }).click();
    await page.waitForLoadState("networkidle").catch(() => {});
    await revisar(page, `panel · ${pestana}`);
  }
});
