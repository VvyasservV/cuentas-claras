import { useRef, useState } from "react";
import { api } from "../api";
import { pesos } from "../dinero";
import type { PagoResumen, Sesion, Solicitud } from "../tipos";

const COMO: Record<Solicitud["forma"], string> = {
  efectivo: "en efectivo",
  tarjeta: "con tarjeta",
  wallet: "con Apple Pay o Google Pay",
  spei: "por transferencia",
};

type Aviso = (t: string, e?: boolean) => void;
type ConMesa = { numero: string; sesion: Sesion | null };

/** Quienes avisaron desde su celular cómo quieren pagar. Se cobra desde aquí, con el dinero ya recibido. */
export function QuierenPagar({ mesas, palabra, recargar, aviso }: { mesas: ConMesa[]; palabra: string; recargar: () => Promise<void>; aviso: Aviso }) {
  const avisos = mesas.flatMap((m) => (m.sesion?.solicitudes ?? []).map((a) => ({ m, a })));
  if (avisos.length === 0) return null;
  return (
    <section className="mesas-pagadas quieren-pagar" aria-label="Quieren pagar">
      {avisos.map(({ m, a }) => (
        <PorCobrar key={a.id} a={a} mesa={`${palabra} ${m.numero}`} quien={m.sesion!.comensales.find((c) => c.id === a.comensal_id)?.alias ?? "Alguien"} recargar={recargar} aviso={aviso} />
      ))}
    </section>
  );
}

function PorCobrar({ a, mesa, quien, recargar, aviso }: { a: Solicitud; mesa: string; quien: string; recargar: () => Promise<void>; aviso: Aviso }) {
  const [folio, setFolio] = useState("");
  const [falta, setFalta] = useState(false);
  const [ocupado, setOcupado] = useState(false);
  const campo = useRef<HTMLInputElement>(null);
  const pideFolio = a.forma !== "efectivo";
  const total = pesos(a.total_centavos);

  const mandar = async (accion: "cobrar" | "descartar", json: object) => {
    setOcupado(true);
    try {
      const r = await api<{ pago?: PagoResumen }>(`/api/mesero/solicitudes/${a.id}/${accion}`, { method: "POST", json });
      aviso(r.pago ? `Cobrado ${pesos(r.pago.total_centavos)} a ${quien}` : "Aviso quitado");
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo", true);
    }
    await recargar(); // si la cuenta cambió, trae el total nuevo
    setOcupado(false);
  };
  const cobrar = () => {
    const referencia = folio.trim() || null;
    setFalta(pideFolio && !referencia);
    if (pideFolio && !referencia) return campo.current?.focus();
    mandar("cobrar", { total_centavos: a.total_centavos, referencia });
  };

  return (
    <div className="tarjeta-suave pila" style={{ ["--gap" as string]: "10px" }}>
      <div className="fila">
        <span>
          <b>{mesa} · {quien}</b>
          <span className="bloque">Paga <b className="mono">{total}</b> {COMO[a.forma]}</span>
        </span>
        <button className="btn btn-fantasma btn-chico" aria-label={`Quitar el aviso de ${quien}`} disabled={ocupado} onClick={() => mandar("descartar", {})}>Quitar</button>
      </div>
      {a.forma === "spei" && <span className="pequeno">Revísala en la cuenta del restaurante. Una captura de pantalla no comprueba que llegó.</span>}
      {pideFolio && (
        <label className="pila pequeno" style={{ ["--gap" as string]: "4px" }}>
          {a.forma === "spei" ? "Clave de rastreo o folio" : "Folio del voucher"}
          <input ref={campo} className="entrada mono" value={folio} maxLength={80} aria-invalid={falta} onChange={(e) => { setFolio(e.target.value); setFalta(false); }} />
        </label>
      )}
      {falta && <span className="pequeno negrita" role="alert">Escribe el folio para poder buscar este pago después.</span>}
      <button className="btn btn-oscuro" aria-label={`Ya recibí ${total} de ${quien}`} disabled={ocupado} onClick={cobrar}>Ya recibí {total}</button>
    </div>
  );
}
