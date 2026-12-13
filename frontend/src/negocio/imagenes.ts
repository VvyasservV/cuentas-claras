import { api } from "../api";

/**
 * Reduce y comprime la imagen en el navegador antes de subirla (WebP, o JPEG si el
 * navegador no sabe WebP). Así una foto de 6 MB del celular queda en ~150 KB.
 */
export async function subirImagen(archivo: File, maxLado = 1600, calidad = 0.82): Promise<string> {
  if (!archivo.type.startsWith("image/")) throw new Error("Elige una imagen (JPG, PNG o WebP)");
  const bitmap = await createImageBitmap(archivo).catch(() => {
    throw new Error("No pude leer esa imagen");
  });
  const escala = Math.min(1, maxLado / Math.max(bitmap.width, bitmap.height));
  const lienzo = document.createElement("canvas");
  lienzo.width = Math.round(bitmap.width * escala);
  lienzo.height = Math.round(bitmap.height * escala);
  lienzo.getContext("2d")!.drawImage(bitmap, 0, 0, lienzo.width, lienzo.height);
  bitmap.close();
  const aBlob = (tipo: string) => new Promise<Blob | null>((ok) => lienzo.toBlob(ok, tipo, calidad));
  let blob = await aBlob("image/webp");
  if (!blob || blob.type !== "image/webp") blob = await aBlob("image/jpeg");
  if (!blob) throw new Error("No pude comprimir la imagen");
  if (blob.size > 1_500_000) throw new Error("La imagen sigue pesando mucho; prueba con una más chica");
  const r = await api<{ url: string }>("/api/panel/imagenes", { method: "POST", body: blob, headers: { "Content-Type": blob.type } });
  return r.url;
}
