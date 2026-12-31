/** Letras que solo se bajan si el restaurante las eligió. */
export const EXTRA: Record<string, () => Promise<unknown>[]> = {
  "Pacifico": () => [import("@fontsource/pacifico/latin-400.css")],
  "Bebas Neue": () => [import("@fontsource/bebas-neue/latin-400.css")],
  "Abril Fatface": () => [import("@fontsource/abril-fatface/latin-400.css")],
  "Righteous": () => [import("@fontsource/righteous/latin-400.css")],
  "Permanent Marker": () => [import("@fontsource/permanent-marker/latin-400.css")],
  "Caveat": () => [import("@fontsource/caveat/latin-600.css")],
  "Playfair Display": () => [import("@fontsource/playfair-display/latin-500.css")],
  "Cinzel": () => [import("@fontsource/cinzel/latin-500.css")],
  "Nunito": () => [import("@fontsource/nunito/latin-400.css"), import("@fontsource/nunito/latin-600.css"), import("@fontsource/nunito/latin-700.css")],
  "Lora": () => [import("@fontsource/lora/latin-400.css"), import("@fontsource/lora/latin-600.css"), import("@fontsource/lora/latin-700.css")],
};
