import { api } from "../api";

const LADO_CHICA = 320;

/** WebP, o JPEG si el navegador no sabe WebP. La miniatura debe salir en el formato de la foto. */
async function comprimir(bitmap: ImageBitmap, maxLado: number, calidad: number, tipo?: string): Promise<Blob> {
  const escala = Math.min(1, maxLado / Math.max(bitmap.width, bitmap.height));
  const lienzo = document.createElement("canvas");
  lienzo.width = Math.round(bitmap.width * escala);
  lienzo.height = Math.round(bitmap.height * escala);
  lienzo.getContext("2d")!.drawImage(bitmap, 0, 0, lienzo.width, lienzo.height);
  for (const t of tipo ? [tipo] : ["image/webp", "image/jpeg"]) {
    const blob = await new Promise<Blob | null>((ok) => lienzo.toBlob(ok, t, calidad));
    if (blob?.type === t) return blob;
  }
  throw new Error("No pude comprimir la imagen");
}

const mandar = <T,>(ruta: string, method: string, blob: Blob) => api<T>(ruta, { method, body: blob, headers: { "Content-Type": blob.type }, limite: 60_000 });

/**
 * Reduce y comprime la imagen en el navegador antes de subirla: una foto de 6 MB del celular queda
 * en ~150 KB. Con `miniatura` sube además una de 320 px, que es la que baja la lista del menú.
 */
export async function subirImagen(archivo: File, maxLado = 1600, miniatura = false): Promise<string> {
  if (!archivo.type.startsWith("image/")) throw new Error("Elige una imagen (JPG, PNG o WebP)");
  const bitmap = await createImageBitmap(archivo).catch(() => {
    throw new Error("No pude leer esa imagen");
  });
  try {
    const blob = await comprimir(bitmap, maxLado, 0.82);
    if (blob.size > 1_500_000) throw new Error("La imagen sigue pesando mucho; prueba con una más chica");
    const { url } = await mandar<{ url: string }>("/api/panel/imagenes", "POST", blob);
    // Si la miniatura falla, el menú usa la foto completa.
    if (miniatura) await comprimir(bitmap, LADO_CHICA, 0.78, blob.type).then((c) => mandar(`/api/panel${url.replace("/api", "")}/chica`, "PUT", c)).catch(() => {});
    return url;
  } finally {
    bitmap.close();
  }
}
