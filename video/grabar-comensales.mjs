// Graba la parte de los comensales de Cuentas Claras (dos celulares en la misma mesa)
// con un cobro CoDi REAL de $1. Deja en ./toma/: ana.webm, luis.webm y marcas.json.
// Uso: node grabar-comensales.mjs
//   BASE=https://cuentas-claras-8s2h.onrender.com  MESA=myOMY0ymamGR-gyL22VCJw  (por defecto)
//   ESPERA_PAGO_MIN=6  minutos para escanear el QR
import { chromium } from "playwright";
import fs from "node:fs";

const BASE = process.env.BASE || "https://cuentas-claras-8s2h.onrender.com";
const MESA = process.env.MESA || "myOMY0ymamGR-gyL22VCJw";
const ESPERA = Number(process.env.ESPERA_PAGO_MIN || 6) * 60 * 1000;
const HEADLESS = process.env.HEADLESS === "1";
const SALIDA = "toma";
const TEL = { width: 390, height: 844 };
const t0 = Date.now();
const marcas = [];
const marca = (n, nota = "") => { marcas.push({ n, s: +((Date.now() - t0) / 1000).toFixed(2), nota }); console.log(`[${((Date.now() - t0) / 1000).toFixed(1)}s] ${n} ${nota}`); };
const pausa = (ms) => new Promise((r) => setTimeout(r, ms));

fs.rmSync(SALIDA, { recursive: true, force: true });
fs.mkdirSync(SALIDA, { recursive: true });

// Despierta Render (plan gratis) antes de grabar
for (let i = 0; i < 40; i++) {
  try { const r = await fetch(BASE + "/api/salud"); if (r.ok) break; } catch {}
  await pausa(3000);
}
const estado = await (await fetch(`${BASE}/api/mesas/${MESA}`)).json();
if (estado.sesion_activa) { console.error("La mesa ya tiene una sesión abierta. Ciérrala desde el mesero y vuelve a correr."); process.exit(1); }

// Un toque visible para que se entienda dónde se tocó
const toques = () => {
  addEventListener("pointerdown", (e) => {
    const d = document.createElement("div");
    Object.assign(d.style, { position: "fixed", left: e.clientX - 22 + "px", top: e.clientY - 22 + "px", width: "44px", height: "44px",
      borderRadius: "50%", background: "rgba(20,20,20,.28)", border: "2px solid rgba(255,255,255,.8)", zIndex: 999999,
      pointerEvents: "none", transition: "transform .45s ease-out, opacity .45s ease-out" });
    document.documentElement.appendChild(d);
    requestAnimationFrame(() => { d.style.transform = "scale(1.6)"; d.style.opacity = "0"; });
    setTimeout(() => d.remove(), 500);
  }, true);
};

async function celular(nombre, x) {
  // Luis va sin ventana: solo Ana necesita verse para escanear el QR
  const sinVentana = HEADLESS || (nombre === "luis" && process.env.LUIS_CON_VENTANA !== "1");
  const navegador = await chromium.launch({ headless: sinVentana, slowMo: 70, args: [`--window-position=${x},0`, `--window-size=${TEL.width + 20},${TEL.height + 90}`] });
  const ctx = await navegador.newContext({
    viewport: TEL, isMobile: true, hasTouch: true, locale: "es-MX",
    recordVideo: { dir: `${SALIDA}/${nombre}`, size: TEL },
  });
  await ctx.addInitScript(toques);
  const page = await ctx.newPage();
  marca(`inicio_${nombre}`);
  return { navegador, ctx, page };
}

const A = await celular("ana", 0);
const L = await celular("luis", 440);
const ana = A.page, luis = L.page;
const espera = (t) => `<body style="margin:0;height:100vh;display:grid;place-items:center;background:#1C1917;color:#CFC4B6;font:600 20px system-ui,sans-serif">${t}</body>`;
await luis.setContent(espera("Luis llega en un momento…"));

async function bajar(p, px, pasos = 10) { for (let i = 0; i < pasos; i++) { await p.mouse.wheel(0, px / pasos); await pausa(70); } }
async function escribir(p, sel, texto) { await p.locator(sel).click(); await p.locator(sel).pressSequentially(texto, { delay: 70 }); }
async function platillo(p, nombre) {
  const b = p.locator("button.platillo", { hasText: nombre }).first();
  await b.scrollIntoViewIfNeeded(); await pausa(500); await b.click(); await pausa(900);
}
async function agregar(p) { await p.getByRole("button", { name: /^Agregar ·/ }).click(); await pausa(1200); }

// 1. Ana escanea el QR de la mesa
marca("abre_ana", "Ana escanea el QR de su mesa: sin descargar nada");
await ana.goto(`${BASE}/mesa/${MESA}`, { waitUntil: "networkidle" });
await pausa(2500);
await escribir(ana, 'input[placeholder="Tu nombre o apodo"]', "Ana");
await pausa(500);
await ana.getByRole("button", { name: /Abrir la mesa|Unirme a la mesa/ }).click();
await ana.locator("button.platillo").first().waitFor();
await pausa(1500);

// 2. Luis escanea el mismo QR
marca("abre_luis", "Luis escanea el mismo QR y entra a la misma mesa");
await luis.goto(`${BASE}/mesa/${MESA}`, { waitUntil: "networkidle" });
await pausa(1500);
await escribir(luis, 'input[placeholder="Tu nombre o apodo"]', "Luis");
await luis.getByRole("button", { name: /Unirme a la mesa|Abrir la mesa/ }).click();
await luis.locator("button.platillo").first().waitFor();
await pausa(1200);

// 3. Menú con fotos
marca("menu", "El menú es del restaurante: fotos, colores y animaciones los elige el dueño");
await bajar(ana, 900); await pausa(600);
await bajar(luis, 600); await pausa(600);
await bajar(ana, 900); await pausa(800);
await ana.evaluate(() => scrollTo({ top: 0, behavior: "smooth" })); await pausa(900);

// 4. Ana pide un guacamole para compartir y sus tacos
marca("compartido", "Ana pide un guacamole para compartir con Luis");
await platillo(ana, "Guacamole");
await ana.locator("button.chip-persona", { hasText: "Luis" }).click();
await pausa(1500);
await agregar(ana);
await platillo(ana, "pastor");
await agregar(ana);

// 5. Luis ve el carrito en vivo y agrega lo suyo
marca("carrito_vivo", "El carrito es de toda la mesa y se actualiza en vivo en cada celular");
await pausa(1200);
await platillo(luis, "Margarita");
await agregar(luis);
await platillo(luis, "arrachera");
await agregar(luis);
await luis.locator("button.carrito-flotante").click();
await pausa(1800);
await ana.locator("button.carrito-flotante").click();
await pausa(2200);

// 6. Envían la ronda a cocina
marca("enviar", "Cuando están listos, la ronda se manda directo a cocina");
await ana.getByRole("button", { name: "Enviar ronda a cocina" }).click();
await pausa(1200);
if (await ana.getByRole("dialog").count()) { await ana.getByRole("dialog").getByRole("button", { name: /Enviar|Confirmar/ }).last().click(); }
await ana.getByText("Ronda 1").first().waitFor({ timeout: 20000 });
await pausa(2500);
marca("ronda_enviada");
if (process.env.HASTA === "ronda") { for (const x of [A, L]) { await x.ctx.close(); await x.navegador.close(); } console.log("Solo hasta la ronda (ensayo)."); process.exit(0); }

// 7. Pedir la cuenta y pagar
marca("pagar", "Cada quien paga lo suyo: sus platillos, partes iguales o la cantidad que quiera");
await ana.getByRole("button", { name: /Pedir la cuenta y pagar|Pagar mi parte/ }).click();
await pausa(1200);
const otraVez = ana.getByRole("button", { name: /Pagar mi parte/ });
if (await otraVez.count()) { await otraVez.click(); await pausa(1000); }
await ana.getByText("¿Cómo quieres pagar?").waitFor();
await pausa(1500);
for (const t of ["Mis platillos", "Dividir entre todos", "Toda la cuenta"]) {
  await ana.getByRole("radio", { name: new RegExp(t) }).click(); await pausa(1300);
}
marca("un_peso", "Para la demo Ana paga $1 real con \"Otra cantidad\"");
await ana.getByRole("radio", { name: /Otra cantidad/ }).click();
await ana.locator('input[placeholder="$0.00"]').pressSequentially("1", { delay: 120 });
await pausa(600);
await ana.getByRole("button", { name: "Sin propina" }).click();
await pausa(1000);
await ana.getByRole("button", { name: /^Pagar .* con CoDi/ }).click();
await ana.getByText("Escanea con tu banco").waitFor({ timeout: 30000 });
await pausa(1500);
marca("qr", "QR CoDi real generado con la API de pey. Lo escaneamos con la app del banco");
console.log("\n>>> ESCANEA EL QR DE LA VENTANA DE ANA CON TU CELULAR (tienes " + ESPERA / 60000 + " minutos) <<<\n");
marca("esperando_pago");
let pagado = true;
try { await ana.getByText("¡Listo!").waitFor({ timeout: ESPERA }); } catch { pagado = false; }
marca(pagado ? "pago_recibido" : "pago_no_llego", pagado ? "¡Pagado! pey avisa por webhook y la cuenta de la mesa se actualiza sola" : "");
await pausa(5000);

// 8. Luis ve que ya se abonó
marca("luis_ve", "En el celular de Luis ya aparece lo que pagó Ana y lo que falta");
await luis.reload({ waitUntil: "networkidle" }).catch(() => {});
await pausa(1200);
const cuentaL = luis.locator("button.carrito-flotante");
if (await cuentaL.count()) { await cuentaL.click(); await pausa(1000); }
await bajar(luis, 700); await pausa(3500);
marca("fin");

for (const x of [A, L]) { await x.ctx.close(); await x.navegador.close(); }
for (const n of ["ana", "luis"]) {
  const f = fs.readdirSync(`${SALIDA}/${n}`).find((f) => f.endsWith(".webm"));
  fs.renameSync(`${SALIDA}/${n}/${f}`, `${SALIDA}/${n}.webm`); fs.rmSync(`${SALIDA}/${n}`, { recursive: true });
}
fs.writeFileSync(`${SALIDA}/marcas.json`, JSON.stringify({ base: BASE, pagado, marcas }, null, 2));
console.log(pagado ? "Listo, con pago real." : "OJO: el pago no llegó a tiempo.", `Archivos en ./${SALIDA}/`);
