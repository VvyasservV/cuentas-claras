import { expect, test, type Page } from "@playwright/test";
import { comoDueno, entrar, mesaAbierta, revisar } from "./apoyo";

test("cuatro celulares liquidan la mesa y el mesero solo confirma el cierre", async ({ browser }) => {
  test.setTimeout(60_000);
  const api = await comoDueno();
  expect((await api.patch("/api/panel/ajustes", { data: { mesa_autonoma: true } })).ok()).toBeTruthy();
  const mesa = await mesaAbierta(api);

  const personal = await (await browser.newContext({ storageState: await api.storageState() })).newPage();
  await personal.goto("/negocio/mesas");
  const pagadas = personal.getByRole("region", { name: "Mesas pagadas" });

  const celulares: Page[] = [];
  for (const nombre of ["Ana", "Beto", "Caro", "Dani"]) {
    const page = await (await browser.newContext()).newPage();
    await entrar(page, mesa, nombre);
    celulares.push(page);
  }
  const [ana, ...demas] = celulares;
  await ana.locator(".platillo:not(.agotado)").first().click();
  await ana.getByRole("button", { name: /^Agregar ·/ }).click();
  await ana.getByRole("button", { name: /Ver carrito/ }).click();
  await ana.getByRole("button", { name: "Enviar ronda a cocina" }).click();
  await ana.getByRole("button", { name: "Pedir la cuenta y pagar" }).click();
  await ana.getByRole("radio", { name: /Partes iguales/ }).check();
  for (let i = 1; i < 4; i++) await ana.getByRole("button", { name: "Más personas" }).click();
  await ana.getByRole("button", { name: "Proponer a la mesa" }).click();

  for (const page of demas) {
    const propuesta = page.getByRole("region", { name: "División por aceptar" });
    await expect(propuesta).toContainText("Ana propone dividir entre 4");
    if (page === demas[0]) await revisar(page, "división por aceptar");
    await propuesta.getByRole("button", { name: "Aceptar y pagar" }).click();
    await expect(page.getByRole("radio", { name: /Partes iguales/ })).toBeChecked();
  }
  await expect(ana.getByText(/4 de 4 aceptaron/)).toBeVisible();
  await revisar(ana, "quiénes aceptaron");

  // Todos piden su cobro a la vez y lo pagan en otro orden.
  await Promise.all(celulares.map(async (page) => {
    const qr = page.getByRole("radio", { name: /Mostrar un QR/ });
    if (await qr.count()) await qr.check();
    await page.getByRole("button", { name: /^Pagar .* con CoDi/ }).click();
    await expect(page.getByAltText("Código QR de CoDi")).toBeVisible();
  }));
  for (const page of [...demas, ana]) {
    await expect(pagadas.getByText(`${mesa.numero} pagada`)).toHaveCount(0);
    await page.getByRole("button", { name: /Simular pago/ }).click();
    await expect(page.getByRole("heading", { name: "¡Pagado!" })).toBeVisible();
  }
  await expect(ana.getByText("La mesa está pagada y tu mesero ya lo sabe.")).toBeVisible();
  await revisar(ana, "mesa pagada");

  await expect(pagadas.getByText(`${mesa.numero} pagada`)).toBeVisible();
  await revisar(personal, "mesas pagadas");
  const cerrar = pagadas.getByRole("button", { name: new RegExp(`Cerrar .* ${mesa.numero}$`) });
  const [boton, tarjeta] = [await cerrar.boundingBox(), await cerrar.locator("..").boundingBox()];
  expect(boton!.x + boton!.width, "el botón cabe en su tarjeta").toBeLessThanOrEqual(tarjeta!.x + tarjeta!.width);
  await cerrar.click();
  await expect(ana.getByText("La cuenta quedó cerrada.")).toBeVisible();
});
