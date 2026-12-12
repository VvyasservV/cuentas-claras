/**
 * Conexión con la impresora térmica desde el navegador de la tableta o compu del negocio.
 *
 * - USB (WebUSB): Chrome/Edge en Android, Windows, Mac y Linux. Impresoras ESC/POS USB.
 * - Serial (Web Serial): impresoras con puerto serie, adaptadores USB-serie y Bluetooth
 *   emparejado como puerto COM (Windows) o rfcomm (Linux).
 * - Navegador: diálogo de impresión normal con el driver instalado. Sirve para impresoras
 *   de red (puerto 9100) o cualquier cosa que el sistema ya sepa usar, y para Safari/iPad.
 *
 * Las impresoras de red no se pueden alcanzar directo desde una página web; para esas se
 * usa la opción "Navegador" con la impresora agregada en el sistema.
 */

export type Metodo = "usb" | "serial" | "navegador";

const CLAVE = "cc.impresora";

// Fabricantes comunes de térmicas ESC/POS; el navegador solo muestra dispositivos de esta lista.
const FILTROS_USB: USBDeviceFilter[] = [
  { vendorId: 0x04b8 }, // Epson
  { vendorId: 0x0519 }, // Star Micronics
  { vendorId: 0x0416 }, // Winbond (muchas genéricas / Xprinter)
  { vendorId: 0x0483 }, // STMicro (genéricas)
  { vendorId: 0x0fe6 }, // ICS (genéricas 58 mm)
  { vendorId: 0x28e9 }, // GD32 (genéricas)
  { vendorId: 0x1fc9 }, // NXP (genéricas)
  { vendorId: 0x1504 }, // Bixolon
  { vendorId: 0x154f }, // SNBC
  { vendorId: 0x20d1 }, // Rongta
  { vendorId: 0x6868 }, // Hprt / genéricas
  { classCode: 0x07 }, // cualquier impresora USB
];

export const soporta = {
  usb: typeof navigator !== "undefined" && "usb" in navigator,
  serial: typeof navigator !== "undefined" && "serial" in navigator,
};

export type Estado = { metodo: Metodo; conectada: boolean; nombre: string };

type Guardado = { metodo: Metodo; vendorId?: number; productId?: number; baudios?: number };

function leer(): Guardado {
  try {
    return JSON.parse(localStorage.getItem(CLAVE) ?? "") as Guardado;
  } catch {
    return { metodo: "navegador" };
  }
}

function guardar(g: Guardado) {
  localStorage.setItem(CLAVE, JSON.stringify(g));
}

let usb: { dispositivo: USBDevice; interfaz: number; endpoint: number } | null = null;
let serial: SerialPort | null = null;

async function abrirUsb(d: USBDevice) {
  if (!d.opened) await d.open();
  if (d.configuration === null) await d.selectConfiguration(1);
  for (const intf of d.configuration!.interfaces) {
    for (const alt of intf.alternates) {
      const salida = alt.endpoints.find((e) => e.direction === "out" && e.type === "bulk");
      if (salida) {
        await d.claimInterface(intf.interfaceNumber);
        usb = { dispositivo: d, interfaz: intf.interfaceNumber, endpoint: salida.endpointNumber };
        return;
      }
    }
  }
  throw new Error("Esa impresora USB no tiene salida de datos compatible");
}

async function abrirSerial(p: SerialPort, baudios: number) {
  if (!p.writable) await p.open({ baudRate: baudios });
  serial = p;
}

/** Pide permiso al navegador (necesita un clic del usuario). */
export async function conectar(metodo: Metodo, baudios = 9600): Promise<Estado> {
  if (metodo === "usb") {
    const d = await navigator.usb.requestDevice({ filters: FILTROS_USB });
    await abrirUsb(d);
    guardar({ metodo, vendorId: d.vendorId, productId: d.productId });
    return { metodo, conectada: true, nombre: d.productName || "Impresora USB" };
  }
  if (metodo === "serial") {
    const p = await navigator.serial.requestPort();
    await abrirSerial(p, baudios);
    guardar({ metodo, baudios });
    return { metodo, conectada: true, nombre: "Impresora serie / Bluetooth" };
  }
  guardar({ metodo });
  return { metodo, conectada: true, nombre: "Diálogo de impresión" };
}

/** Al recargar la página, recupera la impresora ya autorizada sin volver a preguntar. */
export async function reconectar(): Promise<Estado> {
  const g = leer();
  try {
    if (g.metodo === "usb" && soporta.usb) {
      const d = (await navigator.usb.getDevices()).find((x) => x.vendorId === g.vendorId && x.productId === g.productId);
      if (d) {
        await abrirUsb(d);
        return { metodo: "usb", conectada: true, nombre: d.productName || "Impresora USB" };
      }
      return { metodo: "usb", conectada: false, nombre: "Impresora USB" };
    }
    if (g.metodo === "serial" && soporta.serial) {
      const [p] = await navigator.serial.getPorts();
      if (p) {
        await abrirSerial(p, g.baudios ?? 9600);
        return { metodo: "serial", conectada: true, nombre: "Impresora serie / Bluetooth" };
      }
      return { metodo: "serial", conectada: false, nombre: "Impresora serie / Bluetooth" };
    }
  } catch {
    return { metodo: g.metodo, conectada: false, nombre: "Impresora" };
  }
  return { metodo: "navegador", conectada: true, nombre: "Diálogo de impresión" };
}

export function metodoGuardado(): Metodo {
  return leer().metodo ?? "navegador";
}

async function enviarBytes(bytes: Uint8Array) {
  if (usb) {
    // Algunas impresoras se atragantan con bloques grandes; mandamos de 4 KB en 4 KB.
    for (let i = 0; i < bytes.length; i += 4096) {
      await usb.dispositivo.transferOut(usb.endpoint, bytes.slice(i, i + 4096));
    }
    return;
  }
  if (serial?.writable) {
    const w = serial.writable.getWriter();
    try {
      await w.write(bytes);
    } finally {
      w.releaseLock();
    }
    return;
  }
  throw new Error("La impresora no está conectada");
}

/**
 * Imprime un ticket. `bytes` es ESC/POS para USB/serie; `html` es la versión para el
 * diálogo de impresión. Se manda a una cola para que dos comandas seguidas no se mezclen.
 */
let cola: Promise<void> = Promise.resolve();
export function imprimir(bytes: Uint8Array, html: string, anchoMm: number): Promise<void> {
  const metodo = metodoGuardado();
  const trabajo = cola.then(() => (metodo === "navegador" ? imprimirHtml(html, anchoMm) : enviarBytes(bytes)));
  cola = trabajo.catch(() => undefined);
  return trabajo;
}

function imprimirHtml(html: string, anchoMm: number): Promise<void> {
  return new Promise((resolve) => {
    const marco = document.createElement("iframe");
    marco.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0";
    document.body.appendChild(marco);
    const doc = marco.contentDocument!;
    doc.open();
    doc.write(`<!doctype html><html><head><meta charset="utf-8"><style>
      @page { size: ${anchoMm}mm auto; margin: 0 }
      body { margin: 0; padding: 3mm; width: ${anchoMm - 6}mm; font: 12px/1.35 "IBM Plex Mono", ui-monospace, monospace; color: #000 }
      pre { margin: 0; white-space: pre-wrap; font: inherit }
      .g { font-size: 22px; font-weight: 700; text-align: center }
      .c { text-align: center }
    </style></head><body>${html}</body></html>`);
    doc.close();
    setTimeout(() => {
      marco.contentWindow!.focus();
      marco.contentWindow!.print();
      setTimeout(() => {
        marco.remove();
        resolve();
      }, 500);
    }, 150);
  });
}

/** Atajo: imprime un Ticket con el método elegido. */
export function imprimirTicket(tk: { bytesFinales(): Uint8Array; html(): string }, anchoMm: number) {
  return imprimir(tk.bytesFinales(), tk.html(), anchoMm);
}
