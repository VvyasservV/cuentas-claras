import { describe, expect, it } from "vitest";
import { crearOperacion } from "./operacion";

describe("id de cada cobro del mesero", () => {
  it("se conserva si se repite el mismo cobro", () => {
    const op = crearOperacion();
    expect(op.idPara({ metodo: "efectivo", monto: 100 })).toBe(op.idPara({ metodo: "efectivo", monto: 100 }));
  });
  it("cambia si cambia cualquier dato", () => {
    const op = crearOperacion();
    const a = op.idPara({ metodo: "efectivo", pagador: "ana" });
    expect(op.idPara({ metodo: "efectivo", pagador: "beto" })).not.toBe(a);
  });
  it("cambia después de un cobro terminado, aunque el siguiente sea igual", () => {
    const op = crearOperacion();
    const a = op.idPara({ metodo: "efectivo" });
    op.terminar();
    expect(op.idPara({ metodo: "efectivo" })).not.toBe(a);
  });
});
