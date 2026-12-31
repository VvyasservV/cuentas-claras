import { createContext, useCallback, useContext, useState, type FormEvent, type ReactNode } from "react";
import { aCentavos, pesos } from "../dinero";
import { Hoja } from "./comun";

type Campo = { nombre: string; etiqueta: string; tipo?: "texto" | "dinero"; inicial?: string; sugerencias?: string[]; maximo?: number };
export type Pregunta = {
  titulo: string;
  /** Qué va a pasar, con la persona y el monto. */
  texto?: ReactNode;
  campos?: Campo[];
  /** El verbo exacto: «Cancelar platillo», no «Aceptar». */
  boton: string;
  peligro?: boolean;
  /** Si falla, el error se ve aquí mismo y no se pierde lo escrito. */
  hacer: (valores: Record<string, string>) => Promise<unknown>;
};

const Ctx = createContext<(p: Pregunta) => void>(() => {});
export const usePreguntar = () => useContext(Ctx);

export function ProveedorPreguntas({ children }: { children: ReactNode }) {
  const [pregunta, setPregunta] = useState<Pregunta | null>(null);
  const cerrar = useCallback(() => setPregunta(null), []);
  return (
    <Ctx.Provider value={setPregunta}>
      {children}
      {pregunta && <Formulario p={pregunta} cerrar={cerrar} />}
    </Ctx.Provider>
  );
}

function Formulario({ p, cerrar }: { p: Pregunta; cerrar: () => void }) {
  const campos = p.campos ?? [];
  const [valores, setValores] = useState<Record<string, string>>(() => Object.fromEntries(campos.map((c) => [c.nombre, c.inicial ?? ""])));
  const [error, setError] = useState("");
  const [enviando, setEnviando] = useState(false);
  const poner = (nombre: string, valor: string) => setValores((v) => ({ ...v, [nombre]: valor }));

  const enviar = async (e: FormEvent) => {
    e.preventDefault();
    const limpios = Object.fromEntries(Object.entries(valores).map(([k, v]) => [k, v.trim()]));
    for (const c of campos) {
      if (!limpios[c.nombre]) return setError(`Falta: ${c.etiqueta.toLowerCase()}`);
      if (c.tipo !== "dinero") continue;
      const monto = aCentavos(limpios[c.nombre]);
      if (!monto) return setError("Escribe un monto válido, por ejemplo 85.50");
      if (c.maximo && monto > c.maximo) return setError(`Lo más que se puede es ${pesos(c.maximo)}`);
    }
    setEnviando(true);
    setError("");
    try {
      await p.hacer(limpios);
      cerrar();
    } catch (err) {
      setError(err instanceof Error ? err.message : "No se pudo");
      setEnviando(false);
    }
  };

  return (
    <Hoja abierta titulo={p.titulo} cerrar={cerrar}>
      <form className="pila" style={{ ["--gap" as string]: "16px" }} onSubmit={enviar} noValidate>
        <h2 className="display" style={{ fontSize: 28 }}>{p.titulo}</h2>
        {p.texto && <p className="suave" style={{ margin: 0 }}>{p.texto}</p>}
        {campos.map((c, i) => (
          <div key={c.nombre} className="pila" style={{ ["--gap" as string]: "8px" }}>
            {c.sugerencias && (
              <div className="chips envuelve" role="group" aria-label={`Sugerencias: ${c.etiqueta}`}>
                {c.sugerencias.map((s) => (
                  <button key={s} type="button" className="chip" aria-pressed={valores[c.nombre] === s} onClick={() => poner(c.nombre, s)}>{s}</button>
                ))}
              </div>
            )}
            <label className="campo">
              <span>{c.sugerencias ? `${c.etiqueta} (elige uno o escríbelo)` : c.etiqueta}</span>
              <input
                className={`entrada${c.tipo === "dinero" ? " mono" : ""}`}
                inputMode={c.tipo === "dinero" ? "decimal" : undefined}
                value={valores[c.nombre]}
                onChange={(e) => poner(c.nombre, e.target.value)}
                maxLength={c.tipo === "dinero" ? 12 : 300}
                autoComplete="off"
                aria-label={c.etiqueta}
                autoFocus={i === 0 && !c.sugerencias}
              />
            </label>
          </div>
        ))}
        {error && <p className="error-campo" role="alert">{error}</p>}
        <button className={`btn btn-bloque ${p.peligro ? "btn-peligro" : "btn-oscuro"}`} disabled={enviando}>{p.boton}</button>
        <button type="button" className="btn btn-fantasma btn-bloque" onClick={cerrar}>No, regresar</button>
      </form>
    </Hoja>
  );
}
