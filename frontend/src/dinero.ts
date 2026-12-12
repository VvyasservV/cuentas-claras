const formato = new Intl.NumberFormat("es-MX", { style: "currency", currency: "MXN" });

/** Todo el dinero viaja en centavos enteros; solo se convierte a pesos para mostrarlo. */
export const pesos = (centavos: number) => formato.format(centavos / 100);

export const aCentavos = (texto: string): number | null => {
  const limpio = texto.replace(/[$,\s]/g, "");
  if (!/^\d+(\.\d{1,2})?$/.test(limpio)) return null;
  const [ent, dec = ""] = limpio.split(".");
  return Number(ent) * 100 + Number(dec.padEnd(2, "0"));
};
