import { useState, type ReactNode } from "react";
import { api } from "../api";
import { pesos } from "../dinero";
import type { Sesion, Solicitud } from "../tipos";
import { useAviso } from "../ui/comun";
import type { InfoMesa } from "./Mesa";

const COMO: Record<Solicitud["forma"], string> = {
  efectivo: "en efectivo",
  tarjeta: "con tarjeta, en la terminal",
  wallet: "acercando tu celular a la terminal",
  spei: "por transferencia",
};
/** Como viene en los estados de cuenta: banco, plaza, cuenta y dígito de control. */
const separar = (clabe: string) => clabe.replace(/^(\d{3})(\d{3})(\d{11})(\d)$/, "$1 $2 $3 $4");

/** El personal ya sabe cómo quiere pagar. Nada cuenta como pagado hasta que lo confirmen. */
export function CobroEnMesa({ info, sesion, solicitud, alCambiar, progreso }: { info: InfoMesa; sesion: Sesion; solicitud: Solicitud; alCambiar: (s: Sesion) => void; progreso: ReactNode }) {
  const aviso = useAviso();
  const [ocupado, setOcupado] = useState(false);
  const { spei } = info.formas;
  const transferir = solicitud.forma === "spei";
  const alias = sesion.comensales.find((c) => c.id === sesion.yo)?.alias ?? "";

  const cambiar = async () => {
    setOcupado(true);
    try {
      alCambiar(await api<Sesion>(`/api/sesiones/${sesion.id}/cobro-en-mesa`, { method: "DELETE" }));
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo cambiar", true);
      setOcupado(false);
    }
  };
  const copiar = () =>
    navigator.clipboard.writeText(spei!.clabe).then(() => aviso("CLABE copiada"), () => aviso("No se pudo copiar; escríbela en tu banco", true));

  return (
    <>
      <header className="barra-mesa">
        <button className="btn btn-fantasma" onClick={cambiar} disabled={ocupado}>← Cambiar</button>
      </header>
      <h1 className="display titulo-l">{transferir ? "Haz la transferencia" : "Ya le avisamos a tu mesero"}</h1>
      <div className="tarjeta qr-codi">
        <span className="mono monto-grande">{pesos(solicitud.total_centavos)}</span>
        <span className="pequeno suave centro">{transferir ? "Transfiere la cantidad exacta" : COMO[solicitud.forma]}</span>
        {transferir && spei && (
          <>
            <dl className="recibo">
              <div><dt>CLABE</dt><dd className="mono">{separar(spei.clabe)}</dd></div>
              <div><dt>Banco</dt><dd>{spei.banco}</dd></div>
              <div><dt>A nombre de</dt><dd>{spei.titular}</dd></div>
              <div><dt>Concepto</dt><dd>{`${info.marca.textos.palabra_mesa} ${sesion.mesa.numero} ${alias}`}</dd></div>
            </dl>
            <button className="btn btn-oscuro btn-bloque" onClick={copiar}>Copiar CLABE</button>
          </>
        )}
      </div>
      <p className="suave centro" role="status" style={{ margin: 0 }}>
        {transferir ? "El restaurante revisa que haya llegado." : "Va a tu mesa a cobrarte."} Esta pantalla cambia sola cuando registren tu pago.
      </p>
      {progreso}
    </>
  );
}
