/**
 * Codificador ESC/POS mínimo para impresoras térmicas de 58 y 80 mm (Epson, Xprinter,
 * 3nStar, Star en modo ESC/POS y casi todas las genéricas).
 *
 * Usa la página de códigos PC850 para que salgan bien los acentos, la ñ, ¿ y ¡.
 */

const ESC = 0x1b;
const GS = 0x1d;
const LF = 0x0a;

// Caracteres fuera de ASCII que usamos en español y su byte en PC850.
const PC850: Record<string, number> = {
  á: 0xa0, é: 0x82, í: 0xa1, ó: 0xa2, ú: 0xa3, ñ: 0xa4, Ñ: 0xa5, ü: 0x81, Ü: 0x9a,
  Á: 0xb5, É: 0x90, Í: 0xd6, Ó: 0xe0, Ú: 0xe9, "¿": 0xa8, "¡": 0xad, "°": 0xf8,
  à: 0x85, è: 0x8a, ç: 0x87, "€": 0xd5, "·": 0xfa, "×": 0x9e,
};

const SUSTITUTOS: Record<string, string> = { "“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-", "…": "...", " ": " " };

export function codificar(texto: string): number[] {
  const bytes: number[] = [];
  for (const ch of texto.normalize("NFC")) {
    const sustituto = SUSTITUTOS[ch];
    if (sustituto !== undefined && sustituto !== ch) {
      bytes.push(...codificar(sustituto));
      continue;
    }
    const c = ch;
    const code = c.charCodeAt(0);
    if (c.length > 1) bytes.push(0x3f);
    else if (code >= 0x20 && code < 0x7f) bytes.push(code);
    else if (c === "\n") bytes.push(LF);
    else if (PC850[c] !== undefined) bytes.push(PC850[c]);
    else bytes.push(0x3f); // "?" para lo que la impresora no sabe dibujar (emojis, etc.)
  }
  return bytes;
}

export type Alineacion = "izq" | "centro" | "der";

/** Parte un texto en renglones que caben en `ancho` columnas sin cortar palabras si se puede. */
export function envolver(texto: string, ancho: number): string[] {
  const renglones: string[] = [];
  for (const parrafo of texto.split("\n")) {
    let actual = "";
    for (const palabra of parrafo.split(/\s+/).filter(Boolean)) {
      let p = palabra;
      while (p.length > ancho) {
        if (actual) {
          renglones.push(actual);
          actual = "";
        }
        renglones.push(p.slice(0, ancho));
        p = p.slice(ancho);
      }
      if (!actual) actual = p;
      else if (actual.length + 1 + p.length <= ancho) actual += " " + p;
      else {
        renglones.push(actual);
        actual = p;
      }
    }
    renglones.push(actual);
  }
  return renglones;
}

/** Texto a la izquierda y a la derecha en el mismo renglón; si no cabe, la izquierda se envuelve. */
export function dosColumnas(izq: string, der: string, ancho: number): string[] {
  const libre = ancho - der.length - 1;
  if (libre < 4) return [...envolver(izq, ancho), der.padStart(ancho)];
  const partes = envolver(izq, libre);
  const ultima = partes.pop() ?? "";
  return [...partes, ultima.padEnd(libre) + " " + der];
}

export type RenglonVista = { texto: string; alineacion: Alineacion; grande: boolean; alto: boolean; negritas: boolean };

const escapar = (t: string) => t.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]!);

export class Ticket {
  private bytes: number[] = [];
  /** Copia en texto de lo impreso, para la vista previa y el diálogo de impresión. */
  vista: RenglonVista[] = [];
  private estado = { alineacion: "izq" as Alineacion, grande: false, alto: false, negritas: false };
  private pendiente = "";

  constructor(public columnas: number) {
    this.bytes.push(ESC, 0x40); // reinicia la impresora
    this.bytes.push(ESC, 0x74, 2); // página de códigos PC850
  }

  alinear(a: Alineacion) {
    this.bytes.push(ESC, 0x61, a === "izq" ? 0 : a === "centro" ? 1 : 2);
    this.estado.alineacion = a;
    return this;
  }

  negritas(si: boolean) {
    this.bytes.push(ESC, 0x45, si ? 1 : 0);
    this.estado.negritas = si;
    return this;
  }

  /** 1 = normal, 2 = doble. Al agrandar el ancho caben la mitad de columnas. */
  tamano(ancho: 1 | 2, alto: 1 | 2 = ancho) {
    this.bytes.push(GS, 0x21, ((ancho - 1) << 4) | (alto - 1));
    this.estado.grande = ancho === 2;
    this.estado.alto = alto === 2;
    return this;
  }

  texto(t: string) {
    this.bytes.push(...codificar(t));
    this.pendiente += t;
    return this;
  }

  renglon(t = "") {
    this.bytes.push(...codificar(t), LF);
    this.vista.push({ texto: this.pendiente + t, ...this.estado });
    this.pendiente = "";
    return this;
  }

  parrafo(t: string, columnas = this.columnas) {
    envolver(t, columnas).forEach((r) => this.renglon(r));
    return this;
  }

  columnas2(izq: string, der: string, columnas = this.columnas) {
    dosColumnas(izq, der, columnas).forEach((r) => this.renglon(r));
    return this;
  }

  separador(ch = "-") {
    return this.renglon(ch.repeat(this.columnas));
  }

  avanzar(n = 1) {
    this.bytes.push(ESC, 0x64, n);
    return this;
  }

  /** QR nativo (modelo 2). Casi todas las térmicas modernas lo soportan. */
  qr(datos: string, modulo = 6) {
    this.vista.push({ texto: "[QR] " + datos, ...this.estado });
    const d = codificar(datos);
    const largo = d.length + 3;
    this.bytes.push(GS, 0x28, 0x6b, 4, 0, 0x31, 0x41, 0x32, 0x00); // modelo 2
    this.bytes.push(GS, 0x28, 0x6b, 3, 0, 0x31, 0x43, Math.min(Math.max(modulo, 1), 16)); // tamaño
    this.bytes.push(GS, 0x28, 0x6b, 3, 0, 0x31, 0x45, 0x31); // corrección M
    this.bytes.push(GS, 0x28, 0x6b, largo & 0xff, largo >> 8, 0x31, 0x50, 0x30, ...d);
    this.bytes.push(GS, 0x28, 0x6b, 3, 0, 0x31, 0x51, 0x30); // imprime
    return this;
  }

  cortar() {
    this.bytes.push(GS, 0x56, 0x42, 0x03); // avanza un poco y corte parcial
    this.vista.push({ texto: "", alineacion: "izq", grande: false, alto: false, negritas: false });
    return this;
  }

  abrirCajon() {
    this.bytes.push(ESC, 0x70, 0x00, 0x19, 0xfa);
    return this;
  }

  bytesFinales(): Uint8Array {
    return Uint8Array.from(this.bytes);
  }

  html(): string {
    return this.vista
      .map((r) => {
        const estilo = [
          r.alineacion !== "izq" ? `text-align:${r.alineacion === "centro" ? "center" : "right"}` : "",
          r.negritas ? "font-weight:700" : "",
          // Doble ancho: caben la mitad de columnas, así que se agranda todo. Solo doble alto: mismo ancho, se estira hacia arriba.
          r.grande ? "font-size:2em" : r.alto ? "transform:scaleY(1.7);transform-origin:center;margin:0.35em 0" : "",
        ]
          .filter(Boolean)
          .join(";");
        return `<pre style="${estilo}">${escapar(r.texto) || "&nbsp;"}</pre>`;
      })
      .join("");
  }
}
