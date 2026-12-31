import { cargarFuentes } from "./fuentes";

export type Colores = {
  fondo: string;
  superficie: string;
  tinta: string;
  acento: string;
  sobre_acento: string;
  precio?: string | null;
  titulos?: string | null;
  secundario?: string | null;
  borde?: string | null;
};

export type FondoMarca = {
  imagen_url: string | null;
  velo: number;
  desenfoque: number;
  fijo: boolean;
  degradado: boolean;
  degradado_forma: string;
  patron: string;
  patron_color: "tinta" | "acento" | "secundario";
  patron_fuerza: number;
  patron_tamano: number;
};

/** Detalles que solo cambian cómo se ve. Las opciones están en negocio/opciones.json y su CSS en ui/esencia.css. */
export type Estilo = Record<string, string>;

export type Letra = { titulos: string | null; texto: string | null; tamano_titulos: number; espacio_titulos: number };

export type MarcaAgua = {
  tipo: "ninguna" | "logo" | "texto" | "imagen";
  imagen_url: string | null;
  texto: string;
  acomodo: "mosaico" | "centro" | "esquina";
  opacidad: number;
  tamano: number;
  giro: number;
};

export type Animaciones = {
  entrada: string;
  velocidad: "lenta" | "normal" | "rapida";
  tarjetas: string;
  boton_carrito: "ninguna" | "pulso" | "brillo" | "flotar";
  fondo: string;
  celebrar_pago: string;
  emoji_fondo: string;
  emoji_celebracion: string;
};

export type Diseno = {
  tarjetas: "lista" | "cuadricula" | "grande" | "compacta";
  foto_forma: string;
  foto_lado: "izquierda" | "derecha";
  densidad: "compacta" | "normal" | "amplia";
  sombra: "ninguna" | "suave" | "marcada";
  borde: boolean;
  tamano_texto: number;
  alinear_titulos: "izquierda" | "centro";
  mayusculas_titulos: boolean;
  categorias: "chips" | "subrayado" | "pastillas";
  mostrar_descripciones: boolean;
};

export type Fuentes = "clasica" | "moderna" | "rustica" | "minimal" | "elegante" | "urbana" | "editorial" | "tecnica";

export type Marca = {
  giro: string;
  colores: Colores;
  fuentes: Fuentes;
  familias: { display: string; texto: string };
  logo_url: string | null;
  portada_url: string | null;
  radio: "suave" | "redondo" | "recto" | "pildora";
  fondo: FondoMarca;
  animaciones: Animaciones;
  diseno: Diseno;
  estilo: Estilo;
  letra: Letra;
  marca_agua: MarcaAgua;
  avisos?: string[];
  textos: { saludo: string; subtitulo: string; palabra_mesa: string; gracias: string; carrito: string; agregar: string; pie: string };
  propinas: number[];
  mostrar_fotos: boolean;
};

export const FAMILIAS: Record<Fuentes, Marca["familias"]> = {
  clasica: { display: "Instrument Serif", texto: "Figtree" },
  moderna: { display: "Bricolage Grotesque", texto: "Figtree" },
  rustica: { display: "Fraunces", texto: "Work Sans" },
  minimal: { display: "Figtree", texto: "Figtree" },
  elegante: { display: "Fraunces", texto: "Figtree" },
  urbana: { display: "Bricolage Grotesque", texto: "Work Sans" },
  editorial: { display: "Instrument Serif", texto: "Work Sans" },
  tecnica: { display: "IBM Plex Mono", texto: "Figtree" },
};

export const FONDO_BASE: FondoMarca = { imagen_url: null, velo: 70, desenfoque: 0, fijo: true, degradado: false, degradado_forma: "diagonal", patron: "ninguno", patron_color: "tinta", patron_fuerza: 50, patron_tamano: 100 };
export const LETRA_BASE: Letra = { titulos: null, texto: null, tamano_titulos: 100, espacio_titulos: -1 };
export const AGUA_BASE: MarcaAgua = { tipo: "ninguna", imagen_url: null, texto: "", acomodo: "mosaico", opacidad: 8, tamano: 110, giro: -18 };
export const ANIMACIONES_BASE: Animaciones = {
  entrada: "suave",
  velocidad: "normal",
  tarjetas: "elevar",
  boton_carrito: "ninguna",
  fondo: "ninguna",
  celebrar_pago: "confeti",
  emoji_celebracion: "🎉",
  emoji_fondo: "🌶️",
};
export const DISENO_BASE: Diseno = {
  tarjetas: "lista",
  foto_forma: "cuadrada",
  foto_lado: "izquierda",
  densidad: "normal",
  sombra: "suave",
  borde: true,
  tamano_texto: 100,
  alinear_titulos: "izquierda",
  mayusculas_titulos: false,
  categorias: "chips",
  mostrar_descripciones: true,
};

/** Completa una marca vieja (de antes de estas opciones) con los valores por defecto. */
export function completar(m: Partial<Marca>): Marca {
  return {
    ...MARCA_BASE,
    ...m,
    colores: { ...MARCA_BASE.colores, ...m.colores },
    textos: { ...MARCA_BASE.textos, ...m.textos },
    fondo: { ...FONDO_BASE, ...m.fondo },
    animaciones: { ...ANIMACIONES_BASE, ...m.animaciones },
    diseno: { ...DISENO_BASE, ...m.diseno },
    estilo: { ...m.estilo },
    letra: { ...LETRA_BASE, ...m.letra },
    marca_agua: { ...AGUA_BASE, ...m.marca_agua },
    familias: m.familias ?? FAMILIAS[(m.fuentes ?? "clasica") as Fuentes],
  };
}

export const MARCA_BASE: Marca = {
  giro: "restaurante",
  colores: { fondo: "#F4EDE1", superficie: "#FFFBF4", tinta: "#1C1A17", acento: "#C03C14", sobre_acento: "#FFF6EE" },
  fuentes: "clasica",
  familias: FAMILIAS.clasica,
  logo_url: null,
  portada_url: null,
  radio: "redondo",
  fondo: FONDO_BASE,
  animaciones: ANIMACIONES_BASE,
  diseno: DISENO_BASE,
  estilo: {},
  letra: LETRA_BASE,
  marca_agua: AGUA_BASE,
  textos: {
    saludo: "¿Qué se les antoja?",
    subtitulo: "Todo lo que pidan cae en la cuenta de la mesa.",
    palabra_mesa: "Mesa",
    gracias: "¡Gracias por venir!",
    carrito: "Ver carrito de la mesa",
    agregar: "Agregar",
    pie: "",
  },
  propinas: [0, 10, 15],
  mostrar_fotos: true,
};

const RADIOS = { suave: ["10px", "12px"], redondo: ["18px", "999px"], recto: ["2px", "2px"], pildora: ["28px", "999px"] } as const;
const DENSIDAD = { compacta: ["8px", "10px"], normal: ["12px", "14px"], amplia: ["18px", "20px"] } as const;
const VELOCIDAD = { lenta: 1.6, normal: 1, rapida: 0.6 } as const;

function luminancia(hex: string) {
  const c = [1, 3, 5].map((i) => {
    const v = parseInt(hex.slice(i, i + 2), 16) / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
}

export function contraste(a: string, b: string) {
  const [x, y] = [luminancia(a), luminancia(b)].sort((m, n) => n - m);
  return (x + 0.05) / (y + 0.05);
}

/** Convierte la marca en variables CSS. Los tonos intermedios salen de mezclar tinta y fondo. */
export function variablesDe(marca: Marca): Record<string, string> {
  const f = { ...FONDO_BASE, ...marca.fondo };
  const letra = { ...LETRA_BASE, ...marca.letra };
  const { fondo, superficie, tinta, acento, sobre_acento, precio, titulos, secundario, borde } = marca.colores;
  const oscuro = luminancia(fondo) < 0.2;
  const fam = marca.familias ?? FAMILIAS[marca.fuentes];
  const [rt, rb] = RADIOS[marca.radio] ?? RADIOS.redondo;
  const d = { ...DISENO_BASE, ...marca.diseno };
  const a = { ...ANIMACIONES_BASE, ...marca.animaciones };
  const [pad, gap] = DENSIDAD[d.densidad] ?? DENSIDAD.normal;
  const sombra =
    d.sombra === "ninguna"
      ? "none"
      : d.sombra === "marcada"
        ? `0 2px 0 color-mix(in oklab, ${tinta} 8%, transparent), 0 18px 38px -14px color-mix(in oklab, ${tinta} 45%, transparent)`
        : `0 1px 0 color-mix(in oklab, ${tinta} 6%, transparent), 0 8px 24px -12px color-mix(in oklab, ${tinta} 30%, transparent)`;
  const linea = borde ?? `color-mix(in oklab, ${tinta} ${oscuro ? 18 : 13}%, ${fondo})`;
  return {
    // Hacia dónde se mueve el acento en un degradado para que el texto del botón se lea mejor, no peor.
    "--contra": luminancia(sobre_acento) > luminancia(acento) ? "#000" : "#FFF",
    "--patron": `var(--${f.patron_color})`,
    "--patron-fuerza": String(f.patron_fuerza / 100),
    "--patron-tamano": String(f.patron_tamano / 100),
    "--escala-titulos": String(letra.tamano_titulos / 100),
    "--espacio-titulos": `${letra.espacio_titulos / 100}em`,
    "--precio": precio ?? tinta,
    "--titulos": titulos ?? tinta,
    "--secundario": secundario ?? acento,
    "--sombra": sombra,
    "--sombra-tarjeta": d.sombra === "ninguna" ? "none" : sombra,
    "--borde-tarjeta": d.borde ? `1px solid ${linea}` : "1px solid transparent",
    "--pad-tarjeta": pad,
    "--gap-tarjetas": gap,
    "--escala-texto": String(d.tamano_texto / 100),
    "--vel": String(VELOCIDAD[a.velocidad] ?? 1),
    "--fondo": fondo,
    "--superficie": superficie,
    "--superficie-2": `color-mix(in oklab, ${tinta} ${oscuro ? 10 : 7}%, ${fondo})`,
    "--tinta": tinta,
    "--tinta-suave": `color-mix(in oklab, ${tinta} 68%, ${fondo})`,
    "--linea": linea,
    "--acento": acento,
    "--acento-suave": `color-mix(in oklab, ${acento} 14%, ${superficie})`,
    "--sobre-acento": sobre_acento,
    "--exito": oscuro ? "#5FBF84" : "#276B43",
    "--aviso": oscuro ? "#E7AE4A" : "#85560B",
    "--peligro": oscuro ? "#FF7B6B" : "#B3261E",
    "--radio-tarjeta": rt,
    "--radio-boton": rb,
    "--f-display": `"${fam.display}", Georgia, serif`,
    "--f-texto": `"${fam.texto}", system-ui, sans-serif`,
    "--f-mono": `"IBM Plex Mono", ui-monospace, monospace`,
    "color-scheme": oscuro ? "dark" : "light",
  };
}

export function aplicarMarca(parcial: Partial<Marca>, nodo: HTMLElement = document.documentElement) {
  const marca = completar(parcial);
  cargarFuentes(marca.familias.display, marca.familias.texto, "IBM Plex Mono");
  for (const [k, v] of Object.entries(variablesDe(marca))) nodo.style.setProperty(k, v);
  nodo.dataset.avisos = marca.estilo.avisos ?? ""; // los avisos se pintan fuera del menú
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", marca.colores.fondo);
}

/** Clases que encienden el diseño y las animaciones elegidas (ver ui/marca.css y ui/esencia.css). */
export function clasesDe(marca: Marca): string {
  const d = { ...DISENO_BASE, ...marca.diseno };
  const a = { ...ANIMACIONES_BASE, ...marca.animaciones };
  return [
    marca.fondo?.imagen_url ? "con-foto" : "",
    `dis-${d.tarjetas}`,
    `foto-${d.foto_forma}`,
    `foto-lado-${d.foto_lado}`,
    `titulos-${d.alinear_titulos}`,
    d.mayusculas_titulos ? "titulos-mayus" : "",
    `cats-${d.categorias}`,
    d.mostrar_descripciones ? "" : "sin-descripciones",
    `entrada-${a.entrada}`,
    `hover-${a.tarjetas}`,
    `carrito-${a.boton_carrito}`,
    ...Object.entries(marca.estilo ?? {}).map(([clave, valor]) => `e-${clave}-${valor}`),
  ]
    .filter(Boolean)
    .join(" ");
}
