import { useEffect, useState } from "react";
import { api } from "../api";
import { useAviso } from "../ui/comun";
import { usePreguntar } from "../ui/Preguntar";
import { useNegocio, type Yo } from "./contexto";

type Persona = { id: string; nombre: string; email: string; rol: Yo["rol"]; activo: boolean };
const PUESTOS: Record<Yo["rol"], string> = { mesero: "Mesero", cocina: "Cocina", dueno: "Dueño" };
const CLAVE = { type: "password", minLength: 10, maxLength: 200, autoComplete: "new-password", required: true } as const;

export default function Personal() {
  const { yo } = useNegocio();
  const aviso = useAviso();
  const preguntar = usePreguntar();
  const [gente, setGente] = useState<Persona[] | null>(null);
  const [abierta, setAbierta] = useState<string | null>(null); // id de la persona, o "alta"
  const [enviando, setEnviando] = useState(false);
  const cargar = () => api<Persona[]>("/api/panel/personal").then(setGente).catch((e) => aviso(e.message, true));
  useEffect(() => {
    cargar();
  }, []);

  const hacer = async (ruta: string, method: string, json: unknown, ok: string) => {
    setEnviando(true);
    try {
      await api(ruta, { method, json });
      aviso(ok);
      setAbierta(null);
      await cargar();
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo", true);
    } finally {
      setEnviando(false);
    }
  };
  const campos = (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    return Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
  };

  if (!gente) return <div className="cargando-negocio" />;
  return (
    <div className="editor pila" style={{ ["--gap" as string]: "18px" }}>
      <div className="fila">
        <p className="suave pequeno" style={{ margin: 0 }}>Dale su propia cuenta a cada quien: así sabes quién cobró y puedes quitarle el acceso cuando se vaya.</p>
        <button className="btn btn-oscuro btn-chico" onClick={() => setAbierta(abierta === "alta" ? null : "alta")} aria-expanded={abierta === "alta"}>Agregar</button>
      </div>
      {abierta === "alta" && (
        <form className="tarjeta pila" onSubmit={(e) => { const d = campos(e); hacer("/api/panel/personal", "POST", d, `${d.nombre} ya puede entrar`); }}>
          <label className="campo"><span>Nombre</span><input className="entrada" name="nombre" maxLength={120} required /></label>
          <label className="campo"><span>Correo</span><input className="entrada" name="email" type="email" maxLength={200} autoComplete="off" required /></label>
          <label className="campo"><span>Puesto</span><Puesto inicial="mesero" /></label>
          <label className="campo"><span>Contraseña (al menos 10 caracteres)</span><input className="entrada" name="password" {...CLAVE} /></label>
          <button className="btn btn-primario" disabled={enviando}>Crear cuenta</button>
        </form>
      )}
      <ul className="lista-personal">
        {gente.map((p) => {
          const soyYo = p.id === yo.id;
          return (
            <li key={p.id} className="tarjeta pila">
              <div className="fila">
                <span className="persona">
                  <b>{p.nombre}{soyYo && " (tú)"}</b>
                  <span className="pequeno suave">{PUESTOS[p.rol]} · {p.email}</span>
                </span>
                {!p.activo && <span className="etiqueta">Sin acceso</span>}
                <button className="btn btn-contorno btn-chico" onClick={() => setAbierta(abierta === p.id ? null : p.id)} aria-expanded={abierta === p.id} aria-label={`Editar a ${p.nombre}`}>Editar</button>
              </div>
              {abierta === p.id && (soyYo ? (
                <form className="pila" onSubmit={(e) => hacer("/api/auth/clave", "POST", campos(e), "Contraseña cambiada. Se cerraron tus otras sesiones.")}>
                  <label className="campo"><span>Contraseña actual</span><input className="entrada" name="actual" type="password" autoComplete="current-password" required /></label>
                  <label className="campo"><span>Contraseña nueva (al menos 10 caracteres)</span><input className="entrada" name="nueva" {...CLAVE} /></label>
                  <button className="btn btn-oscuro" disabled={enviando}>Cambiar mi contraseña</button>
                </form>
              ) : (
                <div className="pila">
                  <form className="fila fila-form" onSubmit={(e) => hacer(`/api/panel/personal/${p.id}`, "PATCH", campos(e), "Guardado")}>
                    <label className="campo"><span>Puesto</span><Puesto inicial={p.rol} /></label>
                    <button className="btn btn-contorno" disabled={enviando}>Cambiar puesto</button>
                  </form>
                  <form className="fila fila-form" onSubmit={(e) => hacer(`/api/panel/personal/${p.id}/clave`, "POST", campos(e), "Contraseña cambiada. Tiene que volver a entrar.")}>
                    <label className="campo"><span>Contraseña nueva (al menos 10 caracteres)</span><input className="entrada" name="password" {...CLAVE} /></label>
                    <button className="btn btn-contorno" disabled={enviando}>Cambiar</button>
                  </form>
                  <button
                    className={`btn btn-contorno${p.activo ? " enlace-peligro" : ""}`}
                    disabled={enviando}
                    onClick={() => {
                      if (p.activo)
                        return preguntar({
                          titulo: `Quitar el acceso a ${p.nombre}`,
                          texto: "Sale de todos sus dispositivos y no puede volver a entrar. Se lo puedes devolver después.",
                          boton: "Quitar acceso",
                          peligro: true,
                          hacer: async () => {
                            await api(`/api/panel/personal/${p.id}`, { method: "PATCH", json: { activo: false } });
                            aviso("Ya no tiene acceso");
                            setAbierta(null);
                            await cargar();
                          },
                        });
                      hacer(`/api/panel/personal/${p.id}`, "PATCH", { activo: true }, "Ya puede entrar de nuevo");
                    }}
                  >
                    {p.activo ? "Quitar acceso" : "Devolver acceso"}
                  </button>
                </div>
              ))}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function Puesto({ inicial }: { inicial: Yo["rol"] }) {
  return (
    <select className="entrada" name="rol" defaultValue={inicial}>
      {(Object.keys(PUESTOS) as Yo["rol"][]).map((r) => <option key={r} value={r}>{PUESTOS[r]}</option>)}
    </select>
  );
}
