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

export type Marca = {
  giro: string;
  colores: { fondo: string; superficie: string; tinta: string; acento: string; sobre_acento: string };
  fuentes: "clasica" | "moderna" | "rustica" | "minimal";
  familias: { display: string; texto: string };
  logo_url: string | null;
  radio: "suave" | "redondo" | "recto";
  textos: { saludo: string; subtitulo: string; palabra_mesa: string; gracias: string };
  propinas: number[];
  mostrar_fotos: boolean;
};

export const FAMILIAS: Record<Marca["fuentes"], Marca["familias"]> = {
  clasica: { display: "Instrument Serif", texto: "Figtree" },
  moderna: { display: "Bricolage Grotesque", texto: "Figtree" },
  rustica: { display: "Fraunces", texto: "Work Sans" },
  minimal: { display: "Figtree", texto: "Figtree" },
};

export const MARCA_BASE: Marca = {
  giro: "restaurante",
  colores: { fondo: "#F4EDE1", superficie: "#FFFBF4", tinta: "#1C1A17", acento: "#D9481C", sobre_acento: "#FFF6EE" },
  fuentes: "clasica",
  familias: FAMILIAS.clasica,
  logo_url: null,
  radio: "redondo",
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

const RADIOS = { suave: ["10px", "12px"], redondo: ["18px", "999px"], recto: ["2px", "2px"] } as const;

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
  const { fondo, superficie, tinta, acento, sobre_acento } = marca.colores;
  const oscuro = luminancia(fondo) < 0.2;
  const fam = marca.familias ?? FAMILIAS[marca.fuentes];
  const [rt, rb] = RADIOS[marca.radio] ?? RADIOS.redondo;
  return {
    "--fondo": fondo,
    "--superficie": superficie,
    "--superficie-2": `color-mix(in oklab, ${tinta} ${oscuro ? 10 : 7}%, ${fondo})`,
    "--tinta": tinta,
    "--tinta-suave": `color-mix(in oklab, ${tinta} 62%, ${fondo})`,
    "--linea": `color-mix(in oklab, ${tinta} ${oscuro ? 18 : 13}%, ${fondo})`,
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

export function aplicarMarca(marca: Marca, nodo: HTMLElement = document.documentElement) {
  for (const [k, v] of Object.entries(variablesDe(marca))) nodo.style.setProperty(k, v);
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", marca.colores.fondo);
}
