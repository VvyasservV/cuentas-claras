import "@fontsource/instrument-serif/400.css";
import "@fontsource/figtree/400.css";
import "@fontsource/figtree/500.css";
import "@fontsource/figtree/600.css";
import "@fontsource/figtree/700.css";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "@fontsource/ibm-plex-mono/600.css";
import "@fontsource/bricolage-grotesque/600.css";
import "@fontsource/bricolage-grotesque/700.css";
import "@fontsource/fraunces/500.css";
import "@fontsource/fraunces/600.css";
import "@fontsource/work-sans/400.css";
import "@fontsource/work-sans/500.css";
import "@fontsource/work-sans/600.css";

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
  patron: "ninguno" | "puntos" | "lineas" | "cuadricula" | "papel";
};

export type Animaciones = {
  entrada: "ninguna" | "suave" | "deslizar" | "escala" | "rebote" | "cascada";
  velocidad: "lenta" | "normal" | "rapida";
  tarjetas: "ninguna" | "elevar" | "brillo" | "inclinar";
  boton_carrito: "ninguna" | "pulso" | "brillo" | "flotar";
  fondo: "ninguna" | "degradado_vivo" | "burbujas" | "destellos";
  celebrar_pago: "ninguna" | "confeti" | "chispas" | "emoji";
  emoji_celebracion: string;
};

export type Diseno = {
  tarjetas: "lista" | "cuadricula" | "grande" | "compacta";
  foto_forma: "cuadrada" | "redonda" | "ancha";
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
  avisos?: string[];
  textos: { saludo: string; subtitulo: string; palabra_mesa: string; gracias: string };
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

export const FONDO_BASE: FondoMarca = { imagen_url: null, velo: 70, desenfoque: 0, fijo: true, degradado: false, patron: "ninguno" };
export const ANIMACIONES_BASE: Animaciones = {
  entrada: "suave",
  velocidad: "normal",
  tarjetas: "elevar",
  boton_carrito: "ninguna",
  fondo: "ninguna",
  celebrar_pago: "confeti",
  emoji_celebracion: "🎉",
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
    familias: m.familias ?? FAMILIAS[(m.fuentes ?? "clasica") as Fuentes],
  };
}

export const MARCA_BASE: Marca = {
  giro: "restaurante",
  colores: { fondo: "#F4EDE1", superficie: "#FFFBF4", tinta: "#1C1A17", acento: "#D9481C", sobre_acento: "#FFF6EE" },
  fuentes: "clasica",
  familias: FAMILIAS.clasica,
  logo_url: null,
  portada_url: null,
  radio: "redondo",
  fondo: { imagen_url: null, velo: 70, desenfoque: 0, fijo: true, degradado: false, patron: "ninguno" },
  animaciones: {
    entrada: "suave",
    velocidad: "normal",
    tarjetas: "elevar",
    boton_carrito: "ninguna",
    fondo: "ninguna",
    celebrar_pago: "confeti",
    emoji_celebracion: "🎉",
  },
  diseno: {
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
  },
  textos: {
    saludo: "¿Qué se les antoja?",
    subtitulo: "Todo lo que pidan cae en la cuenta de la mesa.",
    palabra_mesa: "Mesa",
    gracias: "¡Gracias por venir!",
  },
  propinas: [0, 10, 15],
  mostrar_fotos: true,
};

/** Temas de ejemplo para que el dueño arranque rápido; luego ajusta lo que quiera. */
export const TEMAS_EJEMPLO: { nombre: string; marca: Partial<Marca> }[] = [
  { nombre: "Cocina de casa", marca: { giro: "restaurante", fuentes: "clasica", colores: MARCA_BASE.colores, radio: "redondo" } },
  {
    nombre: "Taquería de noche",
    marca: {
      giro: "taqueria",
      fuentes: "moderna",
      radio: "suave",
      colores: { fondo: "#141210", superficie: "#1F1C19", tinta: "#F6EFE3", acento: "#F2B705", sobre_acento: "#141210" },
    },
  },
  {
    nombre: "Café de barrio",
    marca: {
      giro: "cafeteria",
      fuentes: "rustica",
      radio: "redondo",
      colores: { fondo: "#EFE7DA", superficie: "#FBF7F0", tinta: "#2B1E16", acento: "#7A4B2A", sobre_acento: "#FBF7F0" },
    },
  },
  {
    nombre: "Barra de sushi",
    marca: {
      giro: "sushi",
      fuentes: "minimal",
      radio: "recto",
      colores: { fondo: "#F3F1EC", superficie: "#FFFFFF", tinta: "#111418", acento: "#C8102E", sobre_acento: "#FFFFFF" },
    },
  },
];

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
    "--tinta-suave": `color-mix(in oklab, ${tinta} 62%, ${fondo})`,
    "--linea": linea,
    "--acento": acento,
    "--acento-suave": `color-mix(in oklab, ${acento} 14%, ${superficie})`,
    "--sobre-acento": sobre_acento,
    "--exito": oscuro ? "#5FBF84" : "#2F7D4F",
    "--aviso": oscuro ? "#E7AE4A" : "#B07514",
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
  for (const [k, v] of Object.entries(variablesDe(marca))) nodo.style.setProperty(k, v);
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", marca.colores.fondo);
}


/** Clases que encienden el diseño y las animaciones elegidas (ver cliente.css). */
export function clasesDe(marca: Marca): string {
  const d = { ...DISENO_BASE, ...marca.diseno };
  const a = { ...ANIMACIONES_BASE, ...marca.animaciones };
  return [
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
  ]
    .filter(Boolean)
    .join(" ");
}
