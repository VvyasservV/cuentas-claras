import { useState } from "react";
import { api } from "../api";
import { useAviso } from "../ui/comun";
import { useNegocio, type Ajustes } from "./contexto";
import DatosAviso from "./DatosAviso";

const APERTURAS: { valor: Ajustes["apertura_sesion"]; titulo: string; detalle: string }[] = [
  { valor: "cliente_autorizado", titulo: "El cliente escanea y el mesero autoriza", detalle: "Recomendado. Nada llega a cocina hasta que alguien del equipo confirma que hay gente en la mesa." },
  { valor: "mesero", titulo: "Solo el mesero abre la mesa", detalle: "El QR muestra el menú, pero no se puede pedir hasta que la abran." },
  { valor: "cliente", titulo: "El cliente la abre solo", detalle: "Lo más rápido. Con una foto del QR también se podría pedir desde fuera." },
];

/** Qué puede hacer alguien que tiene el QR. Cada cambio se guarda al momento. */
export default function Acceso() {
  const { config, recargar } = useNegocio();
  const { ajustes } = config;
  const aviso = useAviso();
  const [enviando, setEnviando] = useState(false);
  const [tope, setTope] = useState(String(ajustes.max_unidades_ronda ?? 40));

  const guardar = async (cambio: Partial<Ajustes>) => {
    setEnviando(true);
    try {
      await api("/api/panel/ajustes", { method: "PATCH", json: cambio });
      await recargar();
      aviso("Guardado");
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo guardar", true);
    } finally {
      setEnviando(false);
    }
  };
  const interruptor = (campo: "pide_codigo_sesion" | "comensal_puede_enviar" | "dividir_por_acuerdo" | "mesa_autonoma", titulo: string, detalle: string) => (
    <label className="interruptor-fila">
      <span>{titulo}<span className="pequeno suave bloque">{detalle}</span></span>
      <input type="checkbox" role="switch" checked={ajustes[campo]} disabled={enviando} onChange={(e) => guardar({ [campo]: e.target.checked })} />
    </label>
  );

  return (
    <div className="editor pila" style={{ ["--gap" as string]: "28px" }}>
      <fieldset className="pila grupo" disabled={enviando}>
        <legend className="titulo-bloque">¿Quién abre la mesa?</legend>
        {APERTURAS.map((a) => (
          <label key={a.valor} className="opcion-fila">
            <input type="radio" name="apertura" checked={ajustes.apertura_sesion === a.valor} onChange={() => guardar({ apertura_sesion: a.valor })} />
            <span>{a.titulo}<span className="pequeno suave bloque">{a.detalle}</span></span>
          </label>
        ))}
      </fieldset>

      <section className="pila" style={{ ["--gap" as string]: "4px" }}>
        <h2 className="titulo-bloque">En la mesa</h2>
        {interruptor("pide_codigo_sesion", "Pedir un código para unirse", "Son 4 números. Los ven el mesero y quienes ya están en la mesa.")}
        {interruptor("comensal_puede_enviar", "Los clientes mandan sus pedidos a cocina", "Si lo apagas, arman el carrito y el mesero lo envía.")}
        {interruptor("dividir_por_acuerdo", "Dividir la cuenta con un número por mesa", "Si lo apagas, cada celular elige entre cuántos divide.")}
        {interruptor("mesa_autonoma", "La mesa se cobra sola", "Cada quien acepta su parte en su celular y el mesero recibe un aviso cuando ya no falta nada. Él confirma el cierre.")}
      </section>

      <section className="pila" style={{ ["--gap" as string]: "4px" }}>
        <h2 className="titulo-bloque">Pedidos grandes</h2>
        <label className="interruptor-fila">
          <span>Pasar los pedidos grandes por el mesero<span className="pequeno suave bloque">Cuenta lo que manda una mesa en 15 minutos.</span></span>
          <input type="checkbox" role="switch" checked={ajustes.max_unidades_ronda !== null} disabled={enviando} onChange={(e) => guardar({ max_unidades_ronda: e.target.checked ? Number(tope) || 40 : null })} />
        </label>
        {ajustes.max_unidades_ronda !== null && (
          <form
            className="fila"
            style={{ justifyContent: "flex-start", paddingTop: 10 }}
            onSubmit={(e) => {
              e.preventDefault();
              guardar({ max_unidades_ronda: Number(tope) });
            }}
          >
            <label className="fila" style={{ gap: 10 }}>
              <span>A partir de</span>
              <input className="entrada mono" type="number" min={1} max={1000} required style={{ width: 90 }} value={tope} onChange={(e) => setTope(e.target.value)} />
              <span>platillos</span>
            </label>
            <button className="btn btn-oscuro btn-chico" disabled={enviando || tope === String(ajustes.max_unidades_ronda)}>Guardar</button>
          </form>
        )}
      </section>

      <DatosAviso slug={config.restaurante.slug} />
    </div>
  );
}
