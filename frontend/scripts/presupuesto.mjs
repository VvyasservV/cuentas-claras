// Falla si lo que baja un comensal para ver el menú pasa del presupuesto (en gzip).
import { readFileSync } from "node:fs";
import { gzipSync } from "node:zlib";

const MAXIMO_KB = 90;
const manifiesto = JSON.parse(readFileSync("dist/.vite/manifest.json", "utf8"));
const archivos = new Set();
const sumar = (clave) => {
  const p = manifiesto[clave];
  if (archivos.has(p.file)) return;
  archivos.add(p.file);
  p.imports?.forEach(sumar);
};
sumar("index.html");
sumar("src/cliente/Mesa.tsx");
let total = 0;
for (const a of archivos) {
  const kb = gzipSync(readFileSync(`dist/${a}`)).length / 1000;
  total += kb;
  console.log(`${kb.toFixed(1).padStart(7)} kB  ${a}`);
}
console.log(`${total.toFixed(1).padStart(7)} kB  JS inicial de la mesa (máximo ${MAXIMO_KB})`);
if (total > MAXIMO_KB) process.exit(1);
