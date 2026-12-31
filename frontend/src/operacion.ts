/**
 * Id de un envío que no debe duplicarse (un cobro del mesero, un platillo que se agrega). Es el mismo
 * mientras se repita lo mismo (doble toque o reintento sin red) y cambia en cuanto cambia un dato.
 */
export function crearOperacion() {
  let actual: { id: string; datos: string } | null = null;
  return {
    idPara(envio: unknown): string {
      const datos = JSON.stringify(envio);
      if (actual?.datos !== datos) actual = { id: crypto.randomUUID(), datos };
      return actual.id;
    },
    terminar() {
      actual = null;
    },
  };
}
