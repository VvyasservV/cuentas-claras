import { pesos } from "../dinero";
import { Ticket } from "./escpos";

export type Impresion = {
  ancho_mm: 58 | 80;
  columnas: number;
  comanda_automatica: boolean;
  copias_comanda: number;
  imprimir_cuenta_al_pedirla: boolean;
  encabezado: string;
  pie: string;
  rfc: string;
  cortar_papel: boolean;
  abrir_cajon: boolean;
};

export type TarjetaCocina = {
  id: string;
  mesa: string;
  numero: number;
  enviada_en: string;
  items: { id: string; nombre: string; cantidad: number; notas: string; cancelado: boolean }[];
};

export type ItemCuenta = { nombre: string; cantidad: number; importe_centavos: number; precio_unitario_centavos: number; cancelado: boolean };

export type DatosCuenta = {
  restaurante: string;
  mesa: string;
  palabraMesa?: string;
  items: ItemCuenta[];
  consumo_centavos: number;
  pagado_centavos: number;
  saldo_centavos: number;
  propinas: number[];
  urlPago?: string;
  fecha?: Date;
};

const hora = (d: Date) => d.toLocaleTimeString("es-MX", { hour: "2-digit", minute: "2-digit" });
const fechaHora = (d: Date) => d.toLocaleString("es-MX", { dateStyle: "short", timeStyle: "short" });

/** Comanda para cocina: grande, sin precios y con las notas bien visibles. */
export function comanda(t: TarjetaCocina, cfg: Impresion, palabraMesa = "Mesa"): Ticket {
  const tk = new Ticket(cfg.columnas);
  const mitad = Math.floor(cfg.columnas / 2);
  for (let copia = 0; copia < cfg.copias_comanda; copia++) {
    tk.alinear("centro").tamano(2).negritas(true).renglon(`${palabraMesa} ${t.mesa}`.toUpperCase()).tamano(1).negritas(false);
    tk.renglon(`Ronda ${t.numero} · ${hora(new Date(t.enviada_en))}`);
    tk.alinear("izq").separador("=");
    for (const i of t.items.filter((x) => !x.cancelado)) {
      tk.tamano(1, 2).negritas(true).columnas2(`${i.cantidad}x ${i.nombre}`, "", cfg.columnas).negritas(false).tamano(1);
      if (i.notas) tk.parrafo(`  > ${i.notas}`);
    }
    const cancelados = t.items.filter((x) => x.cancelado);
    if (cancelados.length) {
      tk.separador();
      cancelados.forEach((i) => tk.renglon(`CANCELADO ${i.cantidad}x ${i.nombre}`.slice(0, cfg.columnas)));
    }
    tk.separador("=").alinear("centro").renglon(`#${t.id.slice(0, 8)}`.padStart(mitad)).avanzar(2);
    if (cfg.cortar_papel) tk.cortar();
  }
  return tk;
}

/** Aviso para cocina de algo que ya no se prepara. */
export function cancelacion(t: TarjetaCocina, i: TarjetaCocina["items"][number], cfg: Impresion, palabraMesa = "Mesa"): Ticket {
  const tk = new Ticket(cfg.columnas);
  tk.alinear("centro").tamano(2).negritas(true).renglon("CANCELADO").renglon(`${palabraMesa} ${t.mesa}`.toUpperCase()).tamano(1).negritas(false);
  tk.renglon(`Ronda ${t.numero} · ${hora(new Date())}`).alinear("izq").separador("=");
  tk.tamano(1, 2).negritas(true).columnas2(`${i.cantidad}x ${i.nombre}`, "", cfg.columnas).negritas(false).tamano(1);
  if (i.notas) tk.parrafo(`  > ${i.notas}`);
  tk.separador("=").avanzar(2);
  if (cfg.cortar_papel) tk.cortar();
  return tk;
}

/** Agrupa platillos iguales para que la cuenta sea corta. */
export function agrupar(items: ItemCuenta[]) {
  const mapa = new Map<string, { nombre: string; cantidad: number; importe: number }>();
  for (const i of items.filter((x) => !x.cancelado)) {
    const k = `${i.nombre}|${i.precio_unitario_centavos}`;
    const fila = mapa.get(k) ?? { nombre: i.nombre, cantidad: 0, importe: 0 };
    fila.cantidad += i.cantidad;
    fila.importe += i.importe_centavos;
    mapa.set(k, fila);
  }
  return [...mapa.values()];
}

/** Cuenta (pre-ticket) para la mesa. No es comprobante fiscal. */
export function cuenta(d: DatosCuenta, cfg: Impresion, conCajon = false): Ticket {
  const tk = new Ticket(cfg.columnas);
  tk.alinear("centro").tamano(2).negritas(true).parrafo(d.restaurante, Math.floor(cfg.columnas / 2)).tamano(1).negritas(false);
  if (cfg.encabezado) tk.parrafo(cfg.encabezado);
  if (cfg.rfc) tk.renglon(`RFC ${cfg.rfc}`);
  tk.renglon(fechaHora(d.fecha ?? new Date()));
  tk.alinear("izq").separador();
  tk.negritas(true).renglon(`${d.palabraMesa ?? "Mesa"} ${d.mesa}`).negritas(false);
  tk.separador();
  for (const f of agrupar(d.items)) tk.columnas2(`${f.cantidad} ${f.nombre}`, pesos(f.importe));
  tk.separador();
  tk.negritas(true).tamano(1, 2).columnas2("TOTAL", pesos(d.consumo_centavos)).tamano(1).negritas(false);
  if (d.pagado_centavos > 0) {
    tk.columnas2("Ya pagado", pesos(d.pagado_centavos));
    tk.negritas(true).columnas2("Por pagar", pesos(d.saldo_centavos)).negritas(false);
  }
  const sugeridas = d.propinas.filter((p) => p > 0);
  if (sugeridas.length) {
    tk.renglon().renglon("Propina sugerida:");
    sugeridas.forEach((p) => tk.columnas2(`  ${p}%`, pesos(Math.round((d.consumo_centavos * p) / 100))));
  }
  if (d.urlPago) {
    tk.renglon().alinear("centro").renglon("Paga tu parte con CoDi:").qr(d.urlPago, cfg.ancho_mm === 58 ? 4 : 6).renglon();
  }
  tk.alinear("centro");
  if (cfg.pie) tk.renglon().parrafo(cfg.pie);
  tk.parrafo("Este ticket no es comprobante fiscal").avanzar(3);
  if (cfg.cortar_papel) tk.cortar();
  if (conCajon && cfg.abrir_cajon) tk.abrirCajon();
  return tk;
}

export function prueba(cfg: Impresion, restaurante: string): Ticket {
  const tk = new Ticket(cfg.columnas);
  tk.alinear("centro").tamano(2).negritas(true).renglon("Prueba").tamano(1).negritas(false);
  tk.renglon(restaurante).renglon(`${cfg.ancho_mm} mm · ${cfg.columnas} columnas`).separador();
  tk.alinear("izq").renglon("Acentos: á é í ó ú ñ Ñ ¿ ¡ ü");
  tk.columnas2("Izquierda", "Derecha").renglon("1234567890".repeat(Math.ceil(cfg.columnas / 10)).slice(0, cfg.columnas));
  tk.avanzar(3);
  if (cfg.cortar_papel) tk.cortar();
  return tk;
}
