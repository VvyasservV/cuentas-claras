import { contraste, type Colores } from "../tema";

const canales = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
const aHex = (c: number[]) => `#${c.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("")}`.toUpperCase();
/** `parte` de `a` sobre `b`, de 0 a 1. */
const mezclar = (a: string, b: string, parte: number) => aHex(canales(a).map((v, i) => v * parte + canales(b)[i] * (1 - parte)));
/** Blanco o negro, el que mejor se lea sobre todos esos fondos. Sobre un solo fondo siempre alcanza 4.5. */
const legibleSobre = (...fondos: string[]) => {
  const peor = (t: string) => Math.min(...fondos.map((f) => contraste(t, f)));
  return peor("#FFFFFF") >= peor("#000000") ? "#FFFFFF" : "#000000";
};

/** Cambia solo lo que no se lee: el texto y, si fondo y tarjetas piden textos opuestos, las tarjetas. */
export function legible(c: Colores): Colores {
  const r = { ...c };
  const seLee = () => Math.min(contraste(r.tinta, r.fondo), contraste(r.tinta, r.superficie)) >= 4.5;
  if (!seLee()) r.tinta = legibleSobre(r.fondo, r.superficie);
  if (!seLee()) {
    r.tinta = legibleSobre(r.fondo);
    r.superficie = r.fondo;
  }
  if (contraste(r.sobre_acento, r.acento) < 4.5) r.sobre_acento = legibleSobre(r.acento);
  return r;
}

/** Paleta completa a partir del color de la marca, en versión clara u oscura. */
export function paletaDe(acento: string, secundario?: string, oscura = false): Colores {
  const [fondo, superficie, tinta] = oscura
    ? [mezclar(acento, "#0E0E10", 0.06), mezclar(acento, "#1B1B1E", 0.08), "#F7F4EF"]
    : [mezclar(acento, "#FBF8F3", 0.05), "#FFFFFF", mezclar(acento, "#161412", 0.12)];
  return { fondo, superficie, tinta, acento, sobre_acento: legibleSobre(acento), secundario: secundario ?? null, precio: null, titulos: null, borde: null };
}

/** Los dos colores vivos con más presencia en una imagen (píxeles RGBA). Ignora transparente, blanco, negro y grises. */
export function masUsados(datos: Uint8ClampedArray): string[] {
  const cajas = new Map<number, number[]>();
  for (let i = 0; i < datos.length; i += 4) {
    const [r, g, b, a] = datos.subarray(i, i + 4);
    const [alto, bajo] = [Math.max(r, g, b), Math.min(r, g, b)];
    if (a < 128 || alto - bajo < 40) continue;
    const llave = ((r >> 5) << 6) | ((g >> 5) << 3) | (b >> 5);
    const c = cajas.get(llave) ?? [0, 0, 0, 0];
    [r, g, b, 1].forEach((v, k) => (c[k] += v));
    cajas.set(llave, c);
  }
  const orden = [...cajas.values()].sort((x, y) => y[3] - x[3]).map((c) => c.slice(0, 3).map((v) => v / c[3]));
  const lejos = (x: number[], y: number[]) => Math.hypot(...x.map((v, i) => v - y[i])) > 90;
  const otro = orden.find((c) => lejos(c, orden[0]));
  return [orden[0], otro].flatMap((c) => (c ? [aHex(c)] : []));
}

export async function coloresDeImagen(url: string): Promise<string[]> {
  const img = new Image();
  img.src = url;
  await img.decode();
  const lienzo = document.createElement("canvas");
  lienzo.width = lienzo.height = 96;
  const ctx = lienzo.getContext("2d")!;
  ctx.drawImage(img, 0, 0, 96, 96);
  return masUsados(ctx.getImageData(0, 0, 96, 96).data);
}
