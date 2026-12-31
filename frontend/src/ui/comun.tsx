import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { pesos } from "../dinero";

const PALETA = ["#D9481C", "#2F7D4F", "#3B5BA9", "#A23E8C", "#B07514", "#1F7A8C", "#6B4FBB", "#8C5A2B"];
export const colorDe = (id: string, color?: string | null) => color || PALETA[[...id].reduce((a, c) => a + c.charCodeAt(0), 0) % PALETA.length];

export function Avatar({ nombre, id, color, tam = 32 }: { nombre: string; id: string; color?: string | null; tam?: number }) {
  return (
    <span className="avatar" title={nombre} style={{ background: colorDe(id, color), width: tam, height: tam, fontSize: tam * 0.4 }}>
      {nombre.trim().charAt(0).toUpperCase() || "?"}
    </span>
  );
}

export function Progreso({ total, pagado, reservado = 0, texto }: { total: number; pagado: number; reservado?: number; texto?: ReactNode }) {
  const p = total > 0 ? Math.min(100, (pagado / total) * 100) : 0;
  const r = total > 0 ? Math.min(100 - p, (reservado / total) * 100) : 0;
  return (
    <div className="progreso" role="progressbar" aria-valuemin={0} aria-valuemax={total} aria-valuenow={pagado}>
      <div className="fila pequeno">
        <span>{texto ?? <>La mesa lleva <b className="mono">{pesos(pagado)}</b> de <span className="mono">{pesos(total)}</span></>}</span>
        <b className="mono">{Math.round(p)}%</b>
      </div>
      <div className="barra">
        <i style={{ width: `${p}%` }} />
        <i className="reservado" style={{ width: `${r}%` }} />
      </div>
    </div>
  );
}

type Aviso = { texto: string; error?: boolean } | null;
const CtxAviso = createContext<(texto: string, error?: boolean) => void>(() => {});
export const useAviso = () => useContext(CtxAviso);

export function ProveedorAvisos({ children }: { children: ReactNode }) {
  const [aviso, setAviso] = useState<Aviso>(null);
  const mostrar = useCallback((texto: string, error = false) => {
    setAviso({ texto, error });
    window.clearTimeout((mostrar as any).t);
    (mostrar as any).t = window.setTimeout(() => setAviso(null), 3200);
  }, []);
  return (
    <CtxAviso.Provider value={mostrar}>
      {children}
      {aviso && (
        <div className={`toast${aviso.error ? " error" : ""}`} role="status" aria-live="polite">
          {aviso.texto}
        </div>
      )}
    </CtxAviso.Provider>
  );
}

/** Franja que aparece solo mientras la pantalla no recibe cambios. */
export function SinConexion({ conectado }: { conectado: boolean }) {
  if (conectado) return null;
  return (
    <div className="sin-conexion" role="alert">
      Sin conexión. Lo que ves puede estar atrasado; reintentando…
    </div>
  );
}

export function Hoja({ abierta, cerrar, children, titulo }: { abierta: boolean; cerrar: () => void; children: ReactNode; titulo: string }) {
  if (!abierta) return null;
  return (
    <>
      <div className="velo" onClick={cerrar} />
      <div className="hoja" role="dialog" aria-modal="true" aria-label={titulo}>
        {children}
      </div>
    </>
  );
}
