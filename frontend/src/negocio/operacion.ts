/**
 * Id de un cobro del mesero. Es el mismo mientras se repita el mismo cobro (doble toque o reintento
 * sin red) y cambia en cuanto cambia un dato, para que el servidor no confunda dos cobros distintos.
 */
export function crearOperacion() {
  let actual: { id: string; datos: string } | null = null;
  return {
    idPara(cobro: unknown): string {
      const datos = JSON.stringify(cobro);
      if (actual?.datos !== datos) actual = { id: crypto.randomUUID(), datos };
      return actual.id;
    },
    terminar() {
      actual = null;
    },
  };
}
