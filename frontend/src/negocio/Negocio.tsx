import { useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { api, ErrorApi, SIN_SESION } from "../api";
import { useAviso } from "../ui/comun";
import { ProveedorPreguntas } from "../ui/Preguntar";
import Cocina from "./Cocina";
import { ProveedorNegocio, useNegocio, type Yo } from "./contexto";
import Mesero from "./Mesero";
import Panel from "./Panel";
import "./negocio.css";

const INICIO: Record<Yo["rol"], string> = { dueno: "/negocio/mesas", mesero: "/negocio/mesas", cocina: "/negocio/cocina" };

export default function Negocio() {
  const [yo, setYo] = useState<Yo | null | undefined>(undefined);
  useEffect(() => {
    const revisar = () => api<Yo>("/api/auth/yo").then(setYo).catch((e) => (e instanceof ErrorApi && e.estado !== 401 ? undefined : setYo(null)));
    api<Yo>("/api/auth/yo").then(setYo).catch(() => setYo(null));
    // Le quitaron el acceso o venció su sesión: de vuelta a la entrada, no una pantalla que ya no se actualiza.
    window.addEventListener(SIN_SESION, revisar);
    return () => window.removeEventListener(SIN_SESION, revisar);
  }, []);
  if (yo === undefined) return <div className="cargando-negocio" />;
  if (yo === null) return <Login alEntrar={setYo} />;
  return (
    <ProveedorNegocio yo={yo}>
      <Marco salir={() => setYo(null)}>
        <Routes>
          <Route path="cocina" element={<Cocina />} />
          <Route path="mesas" element={yo.rol === "cocina" ? <Navigate to="/negocio/cocina" /> : <Mesero />} />
          <Route path="panel/*" element={yo.rol === "dueno" ? <Panel /> : <Navigate to={INICIO[yo.rol]} />} />
          <Route path="*" element={<Navigate to={INICIO[yo.rol]} replace />} />
        </Routes>
      </Marco>
    </ProveedorNegocio>
  );
}

function Marco({ children, salir }: { children: React.ReactNode; salir: () => void }) {
  const { yo, config, impresora } = useNegocio();
  const navegar = useNavigate();
  const cerrar = async () => {
    await api("/api/auth/logout", { method: "POST" });
    salir();
    navegar("/negocio");
  };
  return (
    <div className="negocio" style={{ ["--acento" as string]: config.marca.colores.acento, ["--sobre-acento" as string]: config.marca.colores.sobre_acento }}>
      <ProveedorPreguntas>
      <aside className="riel">
        <div className="riel-marca">
          <span className="logo-cc">CC</span>
          <span className="riel-nombre">{config.restaurante.nombre}</span>
        </div>
        <nav>
          {yo.rol !== "cocina" && <NavLink to="/negocio/mesas"><Icono d="M4 6h16M4 12h16M4 18h10" />Mesas</NavLink>}
          <NavLink to="/negocio/cocina"><Icono d="M6 3v8a3 3 0 0 0 6 0V3M9 11v10M17 3c-2 2-2 6 0 8v10" />Cocina</NavLink>
          {yo.rol === "dueno" && <NavLink to="/negocio/panel"><Icono d="M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19 12a7 7 0 0 0-.1-1.2l2-1.6-2-3.4-2.4 1a7 7 0 0 0-2-1.2L14 3h-4l-.5 2.6a7 7 0 0 0-2 1.2l-2.4-1-2 3.4 2 1.6a7 7 0 0 0 0 2.4l-2 1.6 2 3.4 2.4-1a7 7 0 0 0 2 1.2L10 21h4l.5-2.6a7 7 0 0 0 2-1.2l2.4 1 2-3.4-2-1.6c.1-.4.1-.8.1-1.2z" />Panel</NavLink>}
        </nav>
        <div className="riel-pie">
          <span className={`estado-impresora${impresora.conectada ? " ok" : ""}`} title={impresora.nombre}>
            <span className="punto" /> {impresora.conectada ? "Impresora lista" : "Sin impresora"}
          </span>
          <span className="pequeno riel-quien">{yo.nombre} · {yo.rol === "dueno" ? "Dueño" : yo.rol === "mesero" ? "Mesero" : "Cocina"}</span>
          <button className="btn btn-fantasma btn-chico" onClick={cerrar}>Salir</button>
        </div>
      </aside>
      <main className="contenido">{children}</main>
      </ProveedorPreguntas>
    </div>
  );
}

export function Icono({ d }: { d: string }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d={d} />
    </svg>
  );
}

function Login({ alEntrar }: { alEntrar: (y: Yo) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [enviando, setEnviando] = useState(false);
  const aviso = useAviso();
  const navegar = useNavigate();
  const entrar = async (e: React.FormEvent) => {
    e.preventDefault();
    setEnviando(true);
    try {
      const yo = await api<Yo>("/api/auth/login", { method: "POST", json: { email, password } });
      alEntrar(yo);
      navegar(INICIO[yo.rol]);
    } catch (err) {
      aviso(err instanceof ErrorApi ? err.message : "No se pudo entrar", true);
    } finally {
      setEnviando(false);
    }
  };
  return (
    <div className="login">
      <form className="login-caja" onSubmit={entrar}>
        <span className="logo-cc grande">CC</span>
        <div className="pila" style={{ ["--gap" as string]: "4px" }}>
          <h1 className="display" style={{ fontSize: 44 }}>Cuentas Claras</h1>
          <p className="suave" style={{ margin: 0 }}>Entra con tu cuenta del restaurante.</p>
        </div>
        <label className="campo">
          <span>Correo</span>
          <input className="entrada" type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" required />
        </label>
        <label className="campo">
          <span>Contraseña</span>
          <input className="entrada" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
        </label>
        <button className="btn btn-oscuro btn-bloque" disabled={enviando}>Entrar</button>
        <a className="pequeno centro" href="/privacidad" target="_blank" rel="noreferrer">Aviso de privacidad</a>
      </form>
    </div>
  );
}
