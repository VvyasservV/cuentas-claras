import { useEffect, useRef, useState } from "react";
import { pesos } from "../dinero";
import type { Division, Item, Sesion } from "../tipos";
import { Avatar, Hoja } from "./comun";

/** Elegir quién paga un platillo que ya se pidió. La usan el comensal y el mesero. */
export function RepartirItem({ item, sesion, nota, guardar, cerrar }: { item: Item; sesion: Sesion; nota: string; guardar: (participantes: { comensal_id: string; partes: number }[]) => Promise<boolean>; cerrar: () => void }) {
  const [con, setCon] = useState(item.porciones.map((p) => p.comensal_id));
  const [enviando, setEnviando] = useState(false);
  const alternar = (id: string) => setCon((c) => (c.includes(id) ? (c.length > 1 ? c.filter((x) => x !== id) : c) : [...c, id]));
  const partes = con.map((id) => ({ comensal_id: id, partes: item.porciones.find((p) => p.comensal_id === id)?.partes ?? 1 }));
  const iguales = partes.every((p) => p.partes === partes[0].partes);
  const sinCambios = con.length === item.porciones.length && item.porciones.every((p) => con.includes(p.comensal_id));

  return (
    <Hoja abierta titulo={`Repartir ${item.nombre}`} cerrar={cerrar}>
      <div className="pila" style={{ ["--gap" as string]: "16px" }}>
        <div className="fila">
          <h2 className="display" style={{ fontSize: 28 }}>{item.nombre}</h2>
          <b className="mono">{pesos(item.importe_centavos)}</b>
        </div>
        <div className="pila" style={{ ["--gap" as string]: "8px" }}>
          <span className="negrita">¿Quién lo paga?</span>
          <div className="chips" style={{ flexWrap: "wrap" }}>
            {sesion.comensales.map((c) => (
              <button key={c.id} className="chip chip-persona" aria-pressed={con.includes(c.id)} onClick={() => alternar(c.id)}>
                <Avatar nombre={c.alias} id={c.id} color={c.color} tam={22} /> {c.id === sesion.yo ? "Yo" : c.alias}
              </button>
            ))}
          </div>
          <span className="pequeno suave">
            {con.length > 1 && iguales ? `${pesos(Math.ceil(item.importe_centavos / con.length))} cada quien, aproximadamente. ` : ""}
            {nota}
          </span>
        </div>
        <button
          className="btn btn-primario btn-bloque"
          disabled={enviando || sinCambios}
          onClick={async () => {
            setEnviando(true);
            if (await guardar(partes)) cerrar();
            else setEnviando(false);
          }}
        >
          Guardar reparto
        </button>
        <button className="btn btn-fantasma btn-bloque" onClick={cerrar}>Dejarlo como está</button>
      </div>
    </Hoja>
  );
}

function Contador({ valor, minimo, cambiar }: { valor: number; minimo: number; cambiar: (n: number) => void }) {
  return (
    <span className="contador chico">
      <button type="button" className="btn btn-contorno btn-redondo" onClick={() => cambiar(Math.max(minimo, valor - 1))} disabled={valor <= minimo} aria-label="Menos personas">−</button>
      <span className="mono" aria-live="polite">{valor}</span>
      <button type="button" className="btn btn-contorno btn-redondo" onClick={() => cambiar(Math.min(50, valor + 1))} disabled={valor >= 50} aria-label="Más personas">+</button>
      <span className="pequeno suave">{valor === 1 ? "persona" : "personas"}</span>
    </span>
  );
}

/**
 * Entre cuántos se divide. Sin acuerdo, el número es de esta pantalla y el primer pago lo fija para
 * todos; con acuerdo, se muestra el de la mesa y cambiarlo lo cambia para todos.
 */
export function EntreCuantos({ division, personas, setPersonas, acordar, proponer }: { division: Division | null; personas: number; setPersonas: (n: number) => void; acordar: (personas: number) => Promise<boolean>; proponer?: boolean }) {
  const [nuevo, setNuevo] = useState<number | null>(null);
  const [enviando, setEnviando] = useState(false);
  const cuota = division?.cuota_centavos;
  const anterior = useRef(cuota);
  const [antes, setAntes] = useState<number | null>(null);
  useEffect(() => {
    // Un centavo de diferencia es el redondeo normal entre partes; más que eso es que la cuenta cambió.
    if (cuota !== undefined && anterior.current !== undefined && Math.abs(cuota - anterior.current) > 1) setAntes(anterior.current);
    anterior.current = cuota;
  }, [cuota]);

  if (!division)
    return (
      <span className="pila" style={{ ["--gap" as string]: "8px" }}>
        <Contador valor={personas} minimo={1} cambiar={setPersonas} />
        {proponer && (
          <button
            type="button"
            className="btn btn-contorno btn-chico"
            style={{ alignSelf: "flex-start" }}
            disabled={enviando}
            onClick={async () => {
              setEnviando(true);
              await acordar(personas);
              setEnviando(false);
            }}
          >
            Proponer a la mesa
          </button>
        )}
      </span>
    );
  if (nuevo === null)
    return (
      <span className="pila" style={{ ["--gap" as string]: "4px" }}>
        <span className="pequeno suave" role="status">{antes !== null && cuota !== undefined && `La parte de cada quien cambió de ${pesos(antes)} a ${pesos(cuota)}.`}</span>
        <button type="button" className="btn btn-contorno btn-chico" style={{ alignSelf: "flex-start" }} onClick={() => setNuevo(division.personas)}>Cambiar entre cuántos</button>
      </span>
    );
  return (
    <span className="pila" style={{ ["--gap" as string]: "8px" }}>
      <Contador valor={nuevo} minimo={division.tomadas + 1} cambiar={setNuevo} />
      <span className="fila" style={{ justifyContent: "flex-start", gap: 8 }}>
        <button
          type="button"
          className="btn btn-oscuro btn-chico"
          disabled={enviando || nuevo === division.personas}
          onClick={async () => {
            setEnviando(true);
            if (await acordar(nuevo)) setNuevo(null);
            setEnviando(false);
          }}
        >
          Guardar
        </button>
        <button type="button" className="btn btn-fantasma btn-chico" onClick={() => setNuevo(null)}>Cancelar</button>
      </span>
    </span>
  );
}

function textoRespuestas(d: Division) {
  if (!d.respuestas) return "";
  const todas = Object.values(d.respuestas);
  const no = todas.filter((r) => !r).length;
  return ` · ${Math.min(todas.length - no, d.personas)} de ${d.personas} aceptaron${no ? ` · ${no} ${no === 1 ? "paga" : "pagan"} de otra forma` : ""}`;
}

export const textoDivision = (d: Division) =>
  (d.tomadas === 0 ? `${d.respuestas ? "Dividir" : "La mesa acordó dividir"} entre ${d.personas}` : `Entre ${d.personas} · ${d.restantes === 1 ? "queda 1 parte" : `quedan ${d.restantes} partes`}`) + textoRespuestas(d);
