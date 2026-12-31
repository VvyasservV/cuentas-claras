import { expect, test } from "@playwright/test";
import { comoDueno, DUENO, mesaAbierta, revisar } from "./apoyo";

test("el dueño completa su aviso y quien llega a la mesa lo lee antes de dar su nombre", async ({ page, browser }) => {
  const mesa = await mesaAbierta(await comoDueno());
  await page.goto("/negocio");
  await page.getByLabel("Correo").fill(DUENO.email);
  await page.getByLabel("Contraseña").fill(DUENO.password);
  await page.getByRole("button", { name: "Entrar" }).click();
  await expect(page.getByRole("button", { name: new RegExp(mesa.numero) })).toBeVisible();
  await page.goto("/negocio/panel/acceso");
  await page.getByLabel("Nombre de la persona o empresa").fill("Fonda de Prueba, S.A. de C.V.");
  await page.getByLabel("Domicilio").fill(`Calle Inventada ${Date.now() % 1000}, Centro, 00000, Ciudad de Prueba`);
  await page.getByLabel(/Correo o teléfono/).fill("datos@fonda.example");
  await page.locator("form", { hasText: "Aviso de privacidad" }).getByRole("button", { name: "Guardar" }).click();
  await expect(page.getByText("Guardado", { exact: true })).toBeVisible();
  await revisar(page, "acceso con aviso");

  const cliente = await (await browser.newContext({ viewport: { width: 320, height: 640 } })).newPage();
  await cliente.goto(`/mesa/${mesa.qr}`);
  await cliente.getByLabel("¿Cómo te llamamos?").fill("Ana");
  await expect(cliente.getByText(/Fonda de Prueba.*Calle Inventada/)).toBeVisible();
  await revisar(cliente, "unirse con aviso");
  const enlace = cliente.getByRole("link", { name: "Aviso de privacidad" });
  expect(await enlace.evaluate((e) => getComputedStyle(e).color === getComputedStyle(e.parentElement!).color)).toBe(true); // sigue la paleta del restaurante
  const [aviso] = await Promise.all([cliente.waitForEvent("popup"), cliente.getByRole("link", { name: "Aviso de privacidad" }).click()]);
  await expect(aviso.getByRole("heading", { level: 1 })).toContainText("Aviso de privacidad de");
  await revisar(aviso, "aviso del restaurante");
  await expect(cliente.getByLabel("¿Cómo te llamamos?")).toHaveValue("Ana"); // leerlo no borra lo escrito
});

test("el aviso para las cuentas abre sin entrar", async ({ page }) => {
  await page.goto("/negocio");
  const [aviso] = await Promise.all([page.waitForEvent("popup"), page.getByRole("link", { name: "Aviso de privacidad" }).click()]);
  await expect(aviso.getByRole("heading", { level: 1 })).toHaveText("Aviso de privacidad de Cuentas Claras");
  await revisar(aviso, "aviso de la plataforma");
});
