import "./marca.css";
import { useEffect, useMemo, useState } from "react";
import { ANIMACIONES_BASE, FONDO_BASE, type Marca } from "../tema";

/**
 * Fondo del menú: imagen (con velo del color de fondo y desenfoque), patrón, degradado y
 * una capa animada opcional. `fijo=false` lo encierra en su contenedor (vista previa).
 */
export function FondoMarca({ marca, contenido = false }: { marca: Marca; contenido?: boolean }) {
  const f = { ...FONDO_BASE, ...marca.fondo };
  const a = { ...ANIMACIONES_BASE, ...marca.animaciones };
  const burbujas = useMemo(() => Array.from({ length: 14 }, (_, i) => ({ i, x: (i * 37) % 100, t: 10 + ((i * 7) % 12), s: 18 + ((i * 13) % 50), r: (i * 11) % 9 })), []);
  const nada = !f.imagen_url && f.patron === "ninguno" && !f.degradado && a.fondo === "ninguna";
  if (nada) return null;
  return (
    <div className={`fondo-marca${contenido ? " contenido" : ""}${f.fijo || contenido ? "" : " desplaza"}`} aria-hidden>
      {f.imagen_url && <div className="fondo-imagen" style={{ backgroundImage: `url("${f.imagen_url}")`, filter: f.desenfoque ? `blur(${f.desenfoque}px)` : undefined }} />}
      {f.imagen_url && <div className="fondo-velo" style={{ opacity: f.velo / 100 }} />}
      {f.degradado && <div className="fondo-degradado" />}
      {f.patron !== "ninguno" && <div className={`fondo-patron patron-${f.patron}`} />}
      {a.fondo === "degradado_vivo" && <div className="fondo-vivo" />}
      {(a.fondo === "burbujas" || a.fondo === "destellos") && (
        <div className={`fondo-particulas ${a.fondo}`}>
          {burbujas.map((b) => (
            <i key={b.i} style={{ left: `${b.x}%`, width: a.fondo === "burbujas" ? b.s : 6, height: a.fondo === "burbujas" ? b.s : 6, animationDuration: `calc(${b.t}s * var(--vel, 1))`, animationDelay: `-${b.r}s` }} />
          ))}
        </div>
      )}
    </div>
  );
}

/** Festejo al confirmarse un pago: confeti, chispas o una lluvia del emoji que elija el dueño. */
export function Celebracion({ marca }: { marca: Marca }) {
  const a = { ...ANIMACIONES_BASE, ...marca.animaciones };
  const [visible, setVisible] = useState(true);
  useEffect(() => {
    const t = setTimeout(() => setVisible(false), 4200);
    return () => clearTimeout(t);
  }, []);
  const piezas = useMemo(() => Array.from({ length: a.celebrar_pago === "chispas" ? 26 : 40 }, (_, i) => i), [a.celebrar_pago]);
  if (!visible || a.celebrar_pago === "ninguna") return null;
  if (typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return null;
  const colores = [marca.colores.acento, marca.colores.secundario ?? marca.colores.tinta, marca.colores.precio ?? marca.colores.acento, "#F2B705", "#2F7D4F"];
  return (
    <div className={`celebracion ${a.celebrar_pago}`} aria-hidden>
      {piezas.map((i) => {
        const izq = (i * 53) % 100;
        const retraso = ((i * 37) % 100) / 100;
        const estilo = { left: `${izq}%`, animationDelay: `${retraso}s`, ["--giro" as string]: `${(i * 97) % 720 - 360}deg`, ["--deriva" as string]: `${((i * 29) % 80) - 40}px` };
        if (a.celebrar_pago === "emoji") return <span key={i} style={estilo}>{a.emoji_celebracion || "🎉"}</span>;
        return <i key={i} style={{ ...estilo, background: colores[i % colores.length] }} />;
      })}
    </div>
  );
}
