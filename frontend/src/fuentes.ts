/** Cada familia se descarga solo si la marca la usa. Los pesos son los que pide el diseño. */
const FAMILIAS: Record<string, () => Promise<unknown>[]> = {
  "Instrument Serif": () => [import("@fontsource/instrument-serif/latin-400.css")],
  Figtree: () => [import("@fontsource/figtree/latin-400.css"), import("@fontsource/figtree/latin-500.css"), import("@fontsource/figtree/latin-600.css"), import("@fontsource/figtree/latin-700.css")],
  "IBM Plex Mono": () => [import("@fontsource/ibm-plex-mono/latin-400.css"), import("@fontsource/ibm-plex-mono/latin-500.css"), import("@fontsource/ibm-plex-mono/latin-600.css")],
  "Bricolage Grotesque": () => [import("@fontsource/bricolage-grotesque/latin-600.css"), import("@fontsource/bricolage-grotesque/latin-700.css")],
  Fraunces: () => [import("@fontsource/fraunces/latin-500.css"), import("@fontsource/fraunces/latin-600.css")],
  "Work Sans": () => [import("@fontsource/work-sans/latin-400.css"), import("@fontsource/work-sans/latin-500.css"), import("@fontsource/work-sans/latin-600.css")],
};
/** Las demás letras viajan aparte: casi ningún comensal las necesita. */
const otras = () => import("./fuentesExtra").then((m) => m.EXTRA);
const pedidas = new Set<string>();

export function cargarFuentes(...familias: string[]) {
  for (const f of familias)
    if (!pedidas.has(f)) {
      pedidas.add(f);
      const bajar = async () => Promise.all((FAMILIAS[f] ?? (await otras())[f])?.() ?? []);
      bajar().catch(() => pedidas.delete(f)); // sin red se ve con la letra del sistema
    }
}
export const cargarTodas = () => otras().then((x) => cargarFuentes(...Object.keys(FAMILIAS), ...Object.keys(x)), () => undefined);
