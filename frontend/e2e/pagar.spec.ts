import { expect, test } from "@playwright/test";
import { cabe, celular, comoDueno, entrar, mesaAbierta, pedirAlgo } from "./apoyo";

let api: Awaited<ReturnType<typeof comoDueno>>;
test.beforeAll(async () => {
  api = await comoDueno();
  await api.put("/api/panel/pey", { data: { cobro_a_banco: true } });
});

test("una persona pide y paga con un solo celular, sin escanear nada", async ({ page }) => {
  await entrar(page, await mesaAbierta(api));
  await cabe(page);
  await pedirAlgo(page);
  await cabe(page);
  await expect(page.getByRole("radio", { name: /Mandarlo a mi banco/ })).toBeChecked();
  const boton = page.getByRole("button", { name: /Mandar .* a mi banco/ });
  await expect(boton).toBeInViewport(); // el total y la acción se ven sin bajar
  await boton.click(); // sin el dato no se queda mudo: lleva a él
  await expect(page.getByLabel(/celular registrado/)).toBeFocused();
  await expect(page.getByRole("alert")).toHaveText("Escribe los 10 dígitos de tu celular.");
  await page.getByLabel(/celular registrado/).fill(celular().replace(/^(..)(....)/, "$1 $2 "));
  await boton.click();
  await expect(page.getByRole("heading", { name: "Abre la app de tu banco" })).toBeVisible();
  await cabe(page);
  await page.getByRole("button", { name: /Simular pago/ }).click();
  await expect(page.getByRole("heading", { name: "¡Pagado!" })).toBeVisible();
  await cabe(page);
  const [archivo] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Guardar comprobante" }).click()]);
  expect(archivo.suggestedFilename()).toMatch(/^comprobante-\d+\.png$/);
  await page.getByRole("button", { name: "Pedir algo más" }).click();
  await expect(page.locator(".platillo").first()).toBeVisible();
});

test("si la notificación no llega, el QR está a un toque", async ({ page }) => {
  await entrar(page, await mesaAbierta(api));
  await pedirAlgo(page);
  await page.getByLabel(/celular registrado/).fill(celular());
  await page.getByRole("button", { name: /a mi banco/ }).click();
  await page.getByRole("button", { name: /pagar con QR/ }).click();
  await expect(page.getByAltText("Código QR de CoDi")).toBeVisible();
  const [archivo] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Guardar QR" }).click()]);
  expect(archivo.suggestedFilename()).toMatch(/^qr-codi-/);
});

test("el botón de atrás regresa a la pantalla anterior", async ({ page }) => {
  await entrar(page, await mesaAbierta(api));
  await pedirAlgo(page);
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Cuenta de la mesa" })).toBeVisible();
  await page.goBack();
  await expect(page.locator(".platillo").first()).toBeVisible();
});
