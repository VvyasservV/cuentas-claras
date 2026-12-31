import { expect, test } from "@playwright/test";
import { comoDueno, entrar, mesaAbierta, pedirAlgo } from "./apoyo";

test("si se pierde la respuesta del cobro, aparece solo y no se duplica", async ({ page }) => {
  const api = await comoDueno();
  await api.put("/api/panel/pey", { data: { cobro_a_banco: true } });
  const mesa = await mesaAbierta(api);
  await entrar(page, mesa);
  await pedirAlgo(page);
  let intentos = 0;
  await page.route("**/pagos", async (ruta) => {
    intentos++;
    await ruta.fetch(); // el servidor sí lo recibe, pero la respuesta se pierde
    await ruta.abort("connectionreset");
  });
  await page.getByRole("radio", { name: /Mostrar un QR/ }).check();
  await page.getByRole("button", { name: /^Pagar/ }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Se perdió la conexión" })).toBeVisible();
  await expect(page.getByAltText("Código QR de CoDi")).toBeVisible();
  expect(intentos).toBe(1);
  const { pagos } = await (await page.request.get(`/api/sesiones/${mesa.sesion}`)).json();
  expect(pagos).toHaveLength(1);
});
