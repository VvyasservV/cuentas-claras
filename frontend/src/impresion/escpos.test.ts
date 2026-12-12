import { describe, expect, it } from "vitest";
import { codificar, dosColumnas, envolver, Ticket } from "./escpos";
import { agrupar, comanda, cuenta, type Impresion } from "./tickets";

const cfg: Impresion = {
  ancho_mm: 58,
  columnas: 32,
  comanda_automatica: true,
  copias_comanda: 1,
  imprimir_cuenta_al_pedirla: false,
  encabezado: "",
  pie: "Gracias",
  rfc: "",
  cortar_papel: true,
  abrir_cajon: true,
};

const contiene = (todo: Uint8Array, parte: number[]) => {
  outer: for (let i = 0; i <= todo.length - parte.length; i++) {
    for (let j = 0; j < parte.length; j++) if (todo[i + j] !== parte[j]) continue outer;
    return true;
  }
  return false;
};

describe("codificar", () => {
  it("usa PC850 para el español", () => {
    expect(codificar("¿Piña?")).toEqual([0xa8, 0x50, 0x69, 0xa4, 0x61, 0x3f]);
    expect(codificar("Ñandú")).toEqual([0xa5, 0x61, 0x6e, 0x64, 0xa3]);
  });
  it("cambia lo que no sabe dibujar por ?", () => {
    expect(codificar("🌮")).toEqual([0x3f]);
    expect(codificar("“hola”")).toEqual(codificar('"hola"'));
  });
});

describe("renglones", () => {
  it("envuelve sin pasarse del ancho", () => {
    const r = envolver("Guacamole de molcajete con chapulines", 12);
    expect(r.every((x) => x.length <= 12)).toBe(true);
    expect(r.join(" ")).toBe("Guacamole de molcajete con chapulines");
  });
  it("alinea precio a la derecha", () => {
    const [r] = dosColumnas("2 Tacos", "$170.00", 32);
    expect(r).toHaveLength(32);
    expect(r.endsWith("$170.00")).toBe(true);
  });
  it("envuelve el nombre largo y deja el precio en el último renglón", () => {
    const r = dosColumnas("1 Pizza al pastor con piña asada y cilantro", "$240.00", 32);
    expect(r.length).toBeGreaterThan(1);
    expect(r.at(-1)!.endsWith("$240.00")).toBe(true);
    expect(r.every((x) => x.length <= 32)).toBe(true);
  });
});

describe("tickets", () => {
  it("arranca con reinicio y PC850, y termina con corte", () => {
    const b = new Ticket(32).renglon("x").cortar().bytesFinales();
    expect([...b.slice(0, 5)]).toEqual([0x1b, 0x40, 0x1b, 0x74, 2]);
    expect([...b.slice(-4)]).toEqual([0x1d, 0x56, 0x42, 0x03]);
  });

  it("la comanda no lleva precios y repite por copia", () => {
    const t = { id: "abcdef123456", mesa: "4", numero: 2, enviada_en: new Date().toISOString(), items: [{ id: "1", nombre: "Tacos", cantidad: 3, notas: "sin cebolla", cancelado: false }] };
    const una = comanda(t, cfg).bytesFinales();
    const dos = comanda(t, { ...cfg, copias_comanda: 2 }).bytesFinales();
    expect(contiene(una, codificar("MESA 4"))).toBe(true);
    expect(contiene(una, codificar("> sin cebolla"))).toBe(true);
    expect(contiene(una, codificar("$"))).toBe(false);
    expect(dos.length).toBeGreaterThan(una.length * 1.8);
  });

  it("la cuenta agrupa, suma y abre el cajón si se pide", () => {
    const items = [
      { nombre: "Tacos", cantidad: 1, importe_centavos: 8500, precio_unitario_centavos: 8500, cancelado: false },
      { nombre: "Tacos", cantidad: 2, importe_centavos: 17000, precio_unitario_centavos: 8500, cancelado: false },
      { nombre: "Refresco", cantidad: 1, importe_centavos: 3000, precio_unitario_centavos: 3000, cancelado: true },
    ];
    expect(agrupar(items)).toEqual([{ nombre: "Tacos", cantidad: 3, importe: 25500 }]);
    const b = cuenta({ restaurante: "La Mesa", mesa: "4", items, consumo_centavos: 25500, pagado_centavos: 0, saldo_centavos: 25500, propinas: [0, 10] }, cfg, true).bytesFinales();
    expect(contiene(b, codificar("Refresco"))).toBe(false);
    expect(contiene(b, codificar("$255.00"))).toBe(true);
    expect(contiene(b, codificar("$25.50"))).toBe(true);
    expect(contiene(b, [0x1b, 0x70, 0x00])).toBe(true);
  });

  it("la vista previa refleja lo impreso", () => {
    const tk = new Ticket(32).alinear("centro").negritas(true).renglon("Hola <mesa>").negritas(false).alinear("izq").columnas2("A", "$1.00");
    expect(tk.vista[0]).toMatchObject({ texto: "Hola <mesa>", alineacion: "centro", negritas: true });
    expect(tk.vista[1].texto).toHaveLength(32);
    expect(tk.html()).toContain("Hola &lt;mesa&gt;");
  });
});
