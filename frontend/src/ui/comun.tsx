import { createContext, useCallback, useContext, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { pesos } from "../dinero";
import { contraste, type Marca } from "../tema";

const PALETA = ["#C03C14", "#2F7D4F", "#3B5BA9", "#A23E8C", "#8F5D0C", "#1F7A8C", "#6B4FBB", "#8C5A2B"];
export const colorDe = (id: string, color?: string | null) => color || PALETA[[...id].reduce((a, c) => a + c.charCodeAt(0), 0) % PALETA.length];

export function Avatar({ nombre, id, color, tam = 32 }: { nombre: string; id: string; color?: string | null; tam?: number }) {
  const fondo = colorDe(id, color);
  return (
    <span className="avatar" title={nombre} style={{ background: fondo, color: contraste("#FFFFFF", fondo) >= 4.5 ? "#FFFFFF" : "#1C1A17", width: tam, height: tam, fontSize: tam * 0.4 }}>
      {nombre.trim().charAt(0).toUpperCase() || "?"}
    </span>
  );
}

export function Progreso({ total, pagado, reservado = 0, texto }: { total: number; pagado: number; reservado?: number; texto?: ReactNode }) {
  const p = total > 0 ? Math.min(100, (pagado / total) * 100) : 0;
  const r = total > 0 ? Math.min(100 - p, (reservado / total) * 100) : 0;
  return (
    <div className="progreso" role="progressbar" aria-label="Pagado de la cuenta" aria-valuetext={`${pesos(pagado)} de ${pesos(total)}`} aria-valuemin={0} aria-valuemax={total} aria-valuenow={pagado}>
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

type Aviso = { texto: string; error?: boolean; donde: Element } | null;
const CtxAviso = createContext<(texto: string, error?: boolean) => void>(() => {});
export const useAviso = () => useContext(CtxAviso);

export function ProveedorAvisos({ children }: { children: ReactNode }) {
  const [aviso, setAviso] = useState<Aviso>(null);
  const mostrar = useCallback((texto: string, error = false) => {
    // Un diálogo abierto deja lo demás detrás: su error se pinta dentro de él.
    const dialogo = error ? [...document.querySelectorAll("dialog[open]")].at(-1) : undefined;
    setAviso({ texto, error, donde: dialogo ?? document.body });
    window.clearTimeout((mostrar as any).t);
    (mostrar as any).t = window.setTimeout(() => setAviso(null), error ? 6000 : 3200);
  }, []);
  return (
    <CtxAviso.Provider value={mostrar}>
      {children}
      {aviso && createPortal(
        <div className={`toast${aviso.error ? " error" : ""}`} role={aviso.error ? "alert" : "status"}>{aviso.texto}</div>,
        aviso.donde,
      )}
    </CtxAviso.Provider>
  );
}

/** Espera con la animación del restaurante (ver `carga` en ui/esencia.css). */
export function Carga({ marca }: { marca?: Marca }) {
  return (
    <div className="cargando" role="status" aria-label="Cargando">
      <i /><i /><i />
      {marca?.estilo.carga === "logo" && marca.logo_url && <img src={marca.logo_url} alt="" />}
    </div>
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

/** Panel inferior. Es un <dialog>: el navegador encierra el foco y lo regresa al cerrar. */
export function Hoja({ abierta, ...resto }: { abierta: boolean; cerrar: () => void; children: ReactNode; titulo: string }) {
  return abierta ? <Dialogo {...resto} /> : null;
}

function Dialogo({ cerrar, children, titulo }: { cerrar: () => void; children: ReactNode; titulo: string }) {
  const ref = useRef<HTMLDialogElement>(null);
  // Se cierra antes de quitarlo de la página; si no, el foco se pierde en vez de regresar.
  useLayoutEffect(() => {
    const d = ref.current!;
    if (!d.open) d.showModal();
    return () => d.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className="hoja"
      aria-label={titulo}
      onCancel={(e) => {
        if (e.target !== e.currentTarget) return; // cancelar el selector de archivos también avisa aquí
        e.preventDefault();
        cerrar();
      }}
      onClose={() => !ref.current?.open && cerrar()}
      onClick={(e) => e.target === e.currentTarget && cerrar()}
    >
      <div className="hoja-contenido">{children}</div>
      {/* Solo se ve en la ventana de pantalla completa, que no deja un lado libre para tocar. */}
      <button type="button" className="hoja-cerrar" onClick={cerrar} aria-label="Cerrar ventana">×</button>
    </dialog>
  );
}
