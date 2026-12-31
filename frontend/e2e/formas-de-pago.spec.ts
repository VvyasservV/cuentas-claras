import { expect, test } from "@playwright/test";
import { comoDueno, entrar, mesaAbierta, pedirAlgo, revisar } from "./apoyo";

// CLABE inventada; solo cumple el dígito de control.
const cuenta = { clabe: "032180000118359719", banco: "Banco de prueba", titular: "Fonda de prueba" };

test("avisar no es pagar: cuenta cuando el mesero confirma que recibió el dinero", async ({ browser }) => {
  test.setTimeout(90_000);
  const api = await comoDueno();
  expect((await api.put("/api/panel/formas-pago", { data: { efectivo: true, tarjeta: true, wallet: true, spei: cuenta } })).ok()).toBeTruthy();
  const personal = await (await browser.newContext({ storageState: await api.storageState() })).newPage();
  await personal.goto("/negocio/mesas");

  for (const { forma, titulo, folio } of [
    { forma: "Efectivo", titulo: "Ya le avisamos a tu mesero", folio: "" },
    { forma: "Tarjeta", titulo: "Ya le avisamos a tu mesero", folio: "Folio del voucher" },
    { forma: "Apple Pay o Google Pay", titulo: "Ya le avisamos a tu mesero", folio: "Folio del voucher" },
    { forma: "Transferencia", titulo: "Haz la transferencia", folio: "Clave de rastreo o folio" },
  ]) {
    const mesa = await mesaAbierta(api);
    const page = await (await browser.newContext()).newPage();
    await entrar(page, mesa);
    await pedirAlgo(page);
    await page.getByRole("radio", { name: new RegExp(`^${forma}`) }).check();
    await page.locator(".pie-pago .btn-primario").click();
    await expect(page.getByRole("heading", { name: titulo })).toBeVisible();
    await revisar(page, `espera · ${forma}`);

    const aviso = personal.getByRole("region", { name: "Quieren pagar" }).locator("> div", { hasText: mesa.numero });
    await expect(aviso).toContainText("Ana");
    await expect(page.getByRole("heading", { name: "¡Pagado!" })).toHaveCount(0);
    if (folio) await aviso.getByLabel(folio).fill(`P-${mesa.numero}`);
    await revisar(personal, `aviso al mesero · ${forma}`);
    await aviso.getByRole("button", { name: /^Ya recibí/ }).click();

    await expect(page.getByRole("heading", { name: "¡Pagado!" })).toBeVisible();
    await expect(page.getByText(/El restaurante registró/)).toBeVisible();
    await revisar(page, `pagado · ${forma}`);
    await expect(aviso).toHaveCount(0);
    await page.context().close();
  }
});
