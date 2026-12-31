import { pesos } from "../dinero";
import { NOMBRE_METODO, type PagoResumen } from "../tipos";

/** Abre el menú de compartir del celular; si no existe, descarga el archivo. */
export async function guardarImagen(blob: Blob, nombre: string, compartir = false) {
  const archivo = new File([blob], nombre, { type: blob.type });
  if (compartir && navigator.canShare?.({ files: [archivo] })) {
    await navigator.share({ files: [archivo] }).catch((e: Error) => {
      if (e.name !== "AbortError") throw new Error("No se pudo compartir la imagen");
    });
    return;
  }
  const url = URL.createObjectURL(blob);
  const a = Object.assign(document.createElement("a"), { href: url, download: nombre });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

export function blobDeDataUrl(url: string): Blob {
  const [tipo, datos] = url.split(",");
  return new Blob([Uint8Array.from(atob(datos), (c) => c.charCodeAt(0))], { type: tipo.slice(5).split(";")[0] });
}

export const fechaDe = (pago: PagoResumen) =>
  new Date(pago.pagado_en ?? Date.now()).toLocaleString("es-MX", { dateStyle: "medium", timeStyle: "short" });

/** Imagen sencilla para guardar o mandar: no es una factura. */
export async function comprobante(pago: PagoResumen, restaurante: string, mesa: string): Promise<Blob> {
  const lienzo = Object.assign(document.createElement("canvas"), { width: 800, height: 860 });
  const c = lienzo.getContext("2d")!;
  c.fillStyle = "#fff";
  c.fillRect(0, 0, 800, 860);
  c.fillStyle = "#1c1a17";
  c.font = "600 40px system-ui, sans-serif";
  c.fillText(restaurante, 60, 100, 680);
  c.font = "28px system-ui, sans-serif";
  c.fillText("Comprobante de pago", 60, 150);
  const filas = [
    ["Folio", String(pago.folio)], ["Fecha", fechaDe(pago)], ["Lugar", mesa], ["Forma de pago", NOMBRE_METODO[pago.metodo] ?? pago.metodo],
    ["Consumo", pesos(pago.monto_consumo_centavos)], ["Propina", pesos(pago.propina_centavos)], ["Total", pesos(pago.total_centavos)],
  ];
  filas.forEach(([t, v], i) => {
    const y = 250 + i * 72;
    c.font = `${t === "Total" ? "700 36px" : "30px"} system-ui, sans-serif`;
    c.textAlign = "left";
    c.fillText(t, 60, y);
    c.textAlign = "right";
    c.fillText(v, 740, y, 460);
    c.fillStyle = "#ddd";
    c.fillRect(60, y + 24, 680, 2);
    c.fillStyle = "#1c1a17";
  });
  c.textAlign = "left";
  c.font = "24px system-ui, sans-serif";
  c.fillText("No es una factura. Pídela en el restaurante con este folio.", 60, 800);
  return new Promise((ok, no) => lienzo.toBlob((b) => (b ? ok(b) : no(new Error("No se pudo crear el comprobante"))), "image/png"));
}
