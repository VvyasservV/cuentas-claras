import { useState } from "react";
import { api } from "../api";
import { pesos } from "../dinero";
import type { Sesion } from "../tipos";
import { useAviso } from "../ui/comun";

/** Lo que propuso la mesa, para quien todavía no contesta ni paga. No estorba: se puede pagar sin contestar. */
export function PropuestaDivision({ sesion, alResponder }: { sesion: Sesion; alResponder: (acepta: boolean, s: Sesion) => void }) {
  const aviso = useAviso();
  const [enviando, setEnviando] = useState(false);
  const { division, yo } = sesion;
  const yaPago = sesion.pagos.some((p) => p.pagador_id === yo && p.estado !== "expirado");
  if (!division?.respuestas || !yo || division.respuestas[yo] !== undefined || yaPago) return null;

  const quien = division.acordada_por ? sesion.comensales.find((c) => c.id === division.acordada_por)?.alias ?? "Alguien" : "Tu mesero";
  const responder = async (acepta: boolean) => {
    setEnviando(true);
    try {
      alResponder(acepta, await api<Sesion>(`/api/sesiones/${sesion.id}/division/respuesta`, { method: "POST", json: { personas: division.personas, acepta } }));
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo responder", true);
    } finally {
      setEnviando(false);
    }
  };
  return (
    <section className="tarjeta pila" aria-label="División por aceptar" aria-live="polite" style={{ ["--gap" as string]: "10px" }}>
      <span><b>{quien}</b> propone dividir entre {division.personas}: te tocan <b className="mono">{pesos(division.cuota_centavos)}</b></span>
      <button className="btn btn-oscuro btn-bloque" disabled={enviando} onClick={() => responder(true)}>Aceptar y pagar</button>
      <button className="btn btn-fantasma btn-bloque" disabled={enviando} onClick={() => responder(false)}>Pagar de otra forma</button>
    </section>
  );
}
