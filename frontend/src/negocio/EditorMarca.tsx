import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { pesos } from "../dinero";
import { cargarFuentes, cargarTodas } from "../fuentes";
import { ANIMACIONES_BASE, clasesDe, completar, contraste, DISENO_BASE, FAMILIAS, FONDO_BASE, LETRA_BASE, variablesDe, type Colores, type Fuentes, type Marca } from "../tema";
import "../ui/menu.css";
import "../ui/marca.css";
import "../ui/esencia.css";
import { Carga, useAviso } from "../ui/comun";
import { Celebracion, FondoMarca } from "../ui/marca";
import { useNegocio } from "./contexto";
import { subirImagen } from "./imagenes";
import CATALOGO from "./opciones.json";
import { coloresDeImagen, legible, paletaDe } from "./paleta";
import LISTOS from "./estilos.json";

type Vista = "menu" | "ventana" | "carga" | "bienvenida" | "aviso";
const VISTAS: [Vista, string][] = [["menu", "Menú"], ["ventana", "Ventana"], ["carga", "Carga"], ["bienvenida", "Bienvenida"], ["aviso", "Aviso"]];
const SECCIONES: [string, string][] = [
  ["estilos", "Estilos listos"], ["logo", "Logo y portada"], ["colores", "Colores"], ["letra", "Letra"], ["menu", "Menú"], ["fotos", "Fotos"], ["botones", "Botones"],
  ["ventanas", "Ventanas"], ["fondo", "Fondo"], ["agua", "Marca de agua"], ["animaciones", "Animaciones"], ["carga", "Carga y bienvenida"], ["textos", "Textos y propinas"],
];
const TITULOS = ["Instrument Serif", "Bricolage Grotesque", "Fraunces", "Playfair Display", "Abril Fatface", "Cinzel", "Bebas Neue", "Righteous", "Pacifico", "Caveat", "Permanent Marker", "Figtree", "Work Sans", "Nunito", "Lora", "IBM Plex Mono"];
const TEXTOS = ["Figtree", "Work Sans", "Nunito", "Lora", "IBM Plex Mono"];

type Campo = { titulo: string; seccion: string; vista?: string; opciones: Record<string, string> };
const CAMPOS = Object.entries(CATALOGO as unknown as Record<string, Record<string, Campo>>).flatMap(([grupo, campos]) => Object.entries(campos).map(([clave, campo]) => ({ grupo, clave, ...campo })));
/** El primer valor de cada detalle es el aspecto base. */
const ESTILO_BASE = Object.fromEntries(Object.entries(CATALOGO.estilo).map(([clave, c]) => [clave, Object.keys(c.opciones)[0]]));

/** Un estilo listo cambia el aspecto completo, pero respeta lo que es del negocio: imágenes, textos y propinas. */
export const conEstilo = (m: Marca, listo: Partial<Marca>): Marca => {
  const familias = FAMILIAS[listo.fuentes ?? "clasica"];
  return {
    ...m, ...listo,
    colores: { ...listo.colores! },
    estilo: { ...ESTILO_BASE, ...listo.estilo },
    diseno: { ...DISENO_BASE, mostrar_descripciones: m.diseno.mostrar_descripciones, tamano_texto: m.diseno.tamano_texto, ...listo.diseno },
    animaciones: { ...ANIMACIONES_BASE, ...listo.animaciones },
    letra: { ...LETRA_BASE, ...listo.letra },
    fondo: { ...FONDO_BASE, imagen_url: m.fondo.imagen_url, velo: m.fondo.velo, desenfoque: m.fondo.desenfoque, fijo: m.fondo.fijo, ...listo.fondo },
    familias: { display: listo.letra?.titulos ?? familias.display, texto: familias.texto },
  };
};

const COLORES_BASE: [keyof Colores, string][] = [
  ["fondo", "Fondo"],
  ["superficie", "Tarjetas"],
  ["tinta", "Texto"],
  ["acento", "Acento y botones"],
  ["sobre_acento", "Texto en botones"],
];
const COLORES_EXTRA: [keyof Colores, string][] = [
  ["titulos", "Títulos"],
  ["precio", "Precios"],
  ["secundario", "Detalles"],
  ["borde", "Bordes"],
];

const GIROS: [string, string][] = [
  ["restaurante", "Restaurante"],
  ["taqueria", "Taquería"],
  ["cafeteria", "Cafetería"],
  ["bar", "Bar"],
  ["sushi", "Sushi"],
  ["pizzeria", "Pizzería"],
  ["panaderia", "Panadería"],
  ["food_truck", "Food truck"],
  ["otro", "Otro"],
];

const HEX = /^#[0-9A-Fa-f]{6}$/;

type Opcion<T extends string> = [T, string];

function Opciones<T extends string>({ valor, opciones, cambiar }: { valor: T; opciones: Opcion<T>[]; cambiar: (v: T) => void }) {
  return (
    <div className="chips envolver">
      {opciones.map(([v, n]) => (
        <button key={v} type="button" className="chip" aria-pressed={valor === v} onClick={() => cambiar(v)}>
          {n}
        </button>
      ))}
    </div>
  );
}

function Grupo({ titulo, children }: { titulo: string; children: React.ReactNode }) {
  return (
    <div className="grupo-opcion" role="group" aria-label={titulo}>
      <span className="pequeno negrita">{titulo}</span>
      {children}
    </div>
  );
}

function Interruptor({ texto, valor, cambiar }: { texto: string; valor: boolean; cambiar: (v: boolean) => void }) {
  return (
    <label className="interruptor-fila">
      <span>{texto}</span>
      <input type="checkbox" role="switch" checked={valor} onChange={(e) => cambiar(e.target.checked)} />
    </label>
  );
}

function Deslizador({ texto, valor, min, max, unidad = "", cambiar }: { texto: string; valor: number; min: number; max: number; unidad?: string; cambiar: (v: number) => void }) {
  return (
    <label className="deslizador">
      <span className="fila pequeno">
        <b>{texto}</b>
        <span className="mono suave">{valor}{unidad}</span>
      </span>
      <input type="range" min={min} max={max} value={valor} onChange={(e) => cambiar(Number(e.target.value))} />
    </label>
  );
}

function CampoColor({ nombre, valor, porDefecto, cambiar }: { nombre: string; valor: string | null | undefined; porDefecto?: string; cambiar: (v: string | null) => void }) {
  const [texto, setTexto] = useState(valor ?? "");
  useEffect(() => setTexto(valor ?? ""), [valor]);
  const mostrado = valor ?? porDefecto ?? "#000000";
  return (
    <div className="color">
      <input type="color" value={mostrado} onChange={(e) => cambiar(e.target.value.toUpperCase())} aria-label={nombre} />
      <span className="color-texto">
        <b className="pequeno">{nombre}</b>
        <input
          className="hex mono"
          value={texto}
          placeholder={porDefecto ? "Automático" : "#RRGGBB"}
          maxLength={7}
          onChange={(e) => {
            const v = e.target.value.startsWith("#") ? e.target.value : `#${e.target.value}`;
            setTexto(e.target.value);
            if (HEX.test(v)) cambiar(v.toUpperCase());
          }}
        />
      </span>
      {porDefecto && valor && (
        <button type="button" className="enlace pequeno" onClick={() => cambiar(null)} title="Volver a automático">
          Auto
        </button>
      )}
    </div>
  );
}

function CampoImagen({ titulo, ayuda, url, maxLado, cambiar }: { titulo: string; ayuda: string; url: string | null; maxLado: number; cambiar: (u: string | null) => void }) {
  const aviso = useAviso();
  const entrada = useRef<HTMLInputElement>(null);
  const [subiendo, setSubiendo] = useState(false);
  const elegir = async (f?: File) => {
    if (!f) return;
    setSubiendo(true);
    try {
      cambiar(await subirImagen(f, maxLado));
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo subir", true);
    } finally {
      setSubiendo(false);
      if (entrada.current) entrada.current.value = "";
    }
  };
  return (
    <div className="campo-imagen">
      <div className="miniatura" style={url ? { backgroundImage: `url("${url}")` } : undefined}>{!url && <span className="suave pequeno">Sin imagen</span>}</div>
      <div className="pila" style={{ ["--gap" as string]: "6px", flex: 1, minWidth: 0 }}>
        <b className="pequeno">{titulo}</b>
        <span className="pequeno suave">{ayuda}</span>
        <div className="fila" style={{ justifyContent: "flex-start", gap: 8 }}>
          <button type="button" className="btn btn-contorno btn-chico" disabled={subiendo} onClick={() => entrada.current?.click()}>
            {subiendo ? "Subiendo…" : url ? "Cambiar" : "Subir imagen"}
          </button>
          {url && (
            <button type="button" className="btn btn-fantasma btn-chico" onClick={() => cambiar(null)}>
              Quitar
            </button>
          )}
        </div>
        <input ref={entrada} type="file" accept="image/*" hidden onChange={(e) => elegir(e.target.files?.[0])} />
      </div>
    </div>
  );
}

type Muestra = { nombre: string; descripcion: string; precio_centavos: number; foto_url: string | null };

export default function EditorMarca() {
  const { config, recargar } = useNegocio();
  const aviso = useAviso();
  const original = useMemo(() => {
    const m = completar(config.marca);
    return { ...m, estilo: { ...ESTILO_BASE, ...m.estilo } };
  }, [config.marca]);
  const [m, setM] = useState<Marca>(original);
  const [seccion, setSeccion] = useState("estilos");
  const [vista, setVista] = useState<Vista>("menu");
  const [guardando, setGuardando] = useState(false);
  const [festejo, setFestejo] = useState(0);
  const [toma, setToma] = useState(0);
  const [muestras, setMuestras] = useState<Muestra[]>([]);
  const set = <K extends keyof Marca>(k: K, v: Marca[K]) => setM((x) => ({ ...x, [k]: v }));
  /** Cambia una parte de un grupo: `poner("fondo", { velo: 40 })`. */
  const poner = <K extends "fondo" | "animaciones" | "diseno" | "estilo" | "letra" | "marca_agua" | "textos">(k: K, c: Partial<Marca[K]>) => setM((x) => ({ ...x, [k]: { ...x[k], ...c } }));
  const setColor = (k: keyof Colores, v: string | null) => setM((x) => ({ ...x, colores: { ...x.colores, [k]: v } }));
  const ver = (v: Vista) => {
    setVista(v);
    setToma((n) => n + 1); // vuelve a tocar la animación aunque ya se estuviera viendo
  };
  const setLetra = (c: Partial<Marca["letra"]>, fuentes = m.fuentes) => {
    const letra = { ...m.letra, ...c };
    const familias = { display: letra.titulos ?? FAMILIAS[fuentes].display, texto: letra.texto ?? FAMILIAS[fuentes].texto };
    cargarFuentes(familias.display, familias.texto);
    setM((x) => ({ ...x, letra, fuentes, familias }));
  };

  useEffect(() => void cargarTodas(), []); // aquí se comparan todas las tipografías
  useEffect(() => {
    api<{ platillos: (Muestra & { archivado: boolean })[] }>("/api/panel/menu")
      .then((d) => {
        const vivos = d.platillos.filter((p) => !p.archivado);
        const conFoto = vivos.filter((p) => p.foto_url);
        setMuestras([...conFoto, ...vivos.filter((p) => !p.foto_url)].slice(0, 4));
      })
      .catch(() => undefined);
  }, []);

  const c = m.colores;
  const noSeLee = [
    contraste(c.tinta, c.fondo) < 4.5 || contraste(c.tinta, c.superficie) < 4.5 ? "El texto no se lee bien sobre el fondo o las tarjetas." : "",
    contraste(c.sobre_acento, c.acento) < 4.5 ? "El texto de los botones no se lee bien sobre el acento." : "",
  ].filter(Boolean);
  const cambiado = JSON.stringify(m) !== JSON.stringify(original);

  const colorearConLogo = async (oscura: boolean) => {
    try {
      const [uno, dos] = await coloresDeImagen(m.logo_url!);
      if (!uno) return aviso("Tu logo no tiene colores vivos; elige los colores a mano", true);
      setM((x) => ({ ...x, colores: paletaDe(uno, dos, oscura) }));
    } catch {
      aviso("No pude leer los colores de ese logo. Súbelo desde tu equipo y vuelve a intentar", true);
    }
  };

  const guardar = async () => {
    setGuardando(true);
    try {
      const { familias: _f, avisos: _a, ...cuerpo } = m;
      await api("/api/panel/marca", { method: "PUT", json: cuerpo });
      await recargar();
      aviso("Listo: las mesas ya ven el diseño nuevo");
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo guardar", true);
    } finally {
      setGuardando(false);
    }
  };

  /** Las opciones del catálogo que tocan en esta sección. */
  const recortada = ["hexagono", "boleto"].includes(m.diseno.foto_forma);
  const opciones = CAMPOS.filter((x) => x.seccion === seccion && !(x.clave === "foto_marco" && recortada) && !(x.clave === "degradado_forma" && !m.fondo.degradado) && !(x.clave === "patron_color" && m.fondo.patron === "ninguno") && !(x.clave === "acomodo" && m.marca_agua.tipo === "ninguna")).map((x) => (
    <Grupo key={x.grupo + x.clave} titulo={x.titulo}>
      <Opciones
        valor={(m[x.grupo as "estilo"] as Record<string, string>)[x.clave]}
        opciones={Object.entries(x.opciones)}
        cambiar={(v) => {
          poner(x.grupo as "estilo", { [x.clave]: v });
          if (x.clave === "tipo" && v === "texto" && !m.marca_agua.texto) poner("marca_agua", { texto: config.restaurante.nombre.slice(0, 40) });
          if (x.clave === "celebrar_pago") return setFestejo((n) => n + 1);
          ver((x.vista as Vista) ?? "menu");
        }}
      />
    </Grupo>
  ));

  return (
    <div className="editor-con-vista">
      <div className="editor pila" style={{ ["--gap" as string]: "20px" }}>
        <nav className="chips envolver" aria-label="Qué quieres cambiar">
          {SECCIONES.map(([v, n]) => (
            <button key={v} type="button" className="chip" aria-current={seccion === v ? "true" : undefined} onClick={() => setSeccion(v)}>{n}</button>
          ))}
        </nav>
        <section className="pila" style={{ ["--gap" as string]: "18px" }}>
          <h2 className="titulo-bloque">{SECCIONES.find(([v]) => v === seccion)![1]}</h2>

          {seccion === "estilos" && (
            <>
              <p className="pequeno suave" style={{ margin: 0 }}>Un toque cambia todo el aspecto. Tu logo, tus fotos y tus textos se quedan. Después ajusta lo que quieras.</p>
              <div className="temas">
                {LISTOS.map((t) => {
                  const listo = t.marca as unknown as Partial<Marca>;
                  const tc = listo.colores!;
                  return (
                    <button key={t.nombre} type="button" className="tema" onClick={() => { setM((x) => conEstilo(x, listo)); ver("menu"); }} style={{ background: tc.fondo, color: tc.tinta }}>
                      <span style={{ fontFamily: `"${listo.letra?.titulos ?? FAMILIAS[listo.fuentes!].display}"`, fontSize: 24, lineHeight: 1.2 }}>Aa</span>
                      <span className="tema-muestras">{[tc.superficie, tc.acento, tc.secundario ?? tc.tinta].map((x, i) => <i key={i} style={{ background: x }} />)}</span>
                      <span className="pequeno negrita">{t.nombre}</span>
                    </button>
                  );
                })}
              </div>
            </>
          )}

          {seccion === "logo" && (
            <>
              <CampoImagen titulo="Logo" ayuda="PNG con fondo transparente se ve mejor." url={m.logo_url} maxLado={600} cambiar={(u) => set("logo_url", u)} />
              {m.logo_url && (
                <Grupo titulo="Usar los colores de mi logo">
                  <div className="chips envolver">
                    <button type="button" className="btn btn-contorno btn-chico" onClick={() => colorearConLogo(false)}>Versión clara</button>
                    <button type="button" className="btn btn-contorno btn-chico" onClick={() => colorearConLogo(true)}>Versión oscura</button>
                  </div>
                </Grupo>
              )}
              <CampoImagen titulo="Portada" ayuda="Foto ancha arriba del menú: tu local, tu platillo estrella." url={m.portada_url} maxLado={1600} cambiar={(u) => set("portada_url", u)} />
            </>
          )}

          {seccion === "colores" && (
            <>
              <p className="pequeno suave" style={{ margin: 0 }}>Elige cualquier color. El verde de «pagado» no cambia, para que siempre se reconozca.</p>
              <div className="colores">
                {COLORES_BASE.map(([k, nombre]) => <CampoColor key={k} nombre={nombre} valor={c[k]} cambiar={(v) => v && setColor(k, v)} />)}
              </div>
              <span className="pequeno negrita">Opcionales (en automático salen de los de arriba)</span>
              <div className="colores">
                {COLORES_EXTRA.map(([k, nombre]) => <CampoColor key={k} nombre={nombre} valor={c[k]} porDefecto={k === "secundario" ? c.acento : k === "borde" ? "#CCCCCC" : c.tinta} cambiar={(v) => setColor(k, v)} />)}
              </div>
            </>
          )}

          {seccion === "letra" && (
            <>
              <Grupo titulo="Parejas que combinan">
                <div className="fuentes">
                  {(Object.keys(FAMILIAS) as Fuentes[]).map((f) => (
                    <button key={f} type="button" className="fuente" aria-pressed={m.fuentes === f && !m.letra.titulos && !m.letra.texto} onClick={() => setLetra({ titulos: null, texto: null }, f)}>
                      <span style={{ fontFamily: `"${FAMILIAS[f].display}"`, fontSize: 28, lineHeight: 1 }}>Tacos</span>
                      <span className="pequeno suave" style={{ fontFamily: `"${FAMILIAS[f].texto}"` }}>{FAMILIAS[f].display} + {FAMILIAS[f].texto}</span>
                    </button>
                  ))}
                </div>
              </Grupo>
              <Grupo titulo="Letra de los títulos">
                <div className="chips envolver">
                  {TITULOS.map((f) => <button key={f} type="button" className="chip" style={{ fontFamily: `"${f}"`, fontSize: 17 }} aria-pressed={m.familias.display === f} onClick={() => setLetra({ titulos: f })}>{f}</button>)}
                </div>
              </Grupo>
              <Grupo titulo="Letra del texto">
                <div className="chips envolver">
                  {TEXTOS.map((f) => <button key={f} type="button" className="chip" style={{ fontFamily: `"${f}"` }} aria-pressed={m.familias.texto === f} onClick={() => setLetra({ texto: f })}>{f}</button>)}
                </div>
              </Grupo>
              <div className="rejilla-2">
                <Deslizador texto="Tamaño de los títulos" valor={m.letra.tamano_titulos} min={70} max={150} unidad="%" cambiar={(v) => poner("letra", { tamano_titulos: v })} />
                <Deslizador texto="Espacio entre letras" valor={m.letra.espacio_titulos} min={-5} max={20} cambiar={(v) => poner("letra", { espacio_titulos: v })} />
                <Deslizador texto="Tamaño del texto" valor={m.diseno.tamano_texto} min={85} max={130} unidad="%" cambiar={(v) => poner("diseno", { tamano_texto: v })} />
              </div>
              <Interruptor texto="Títulos en MAYÚSCULAS" valor={m.diseno.mayusculas_titulos} cambiar={(v) => poner("diseno", { mayusculas_titulos: v })} />
            </>
          )}

          {seccion === "fondo" && (
            <>
              <CampoImagen titulo="Foto de fondo" ayuda="Queda detrás de todo, con un velo de tu color de fondo para que se lea." url={m.fondo.imagen_url} maxLado={1600} cambiar={(u) => poner("fondo", { imagen_url: u })} />
              {m.fondo.imagen_url && (
                <>
                  <div className="rejilla-2">
                    <Deslizador texto="Velo sobre la foto" valor={m.fondo.velo} min={0} max={100} unidad="%" cambiar={(v) => poner("fondo", { velo: v })} />
                    <Deslizador texto="Desenfoque" valor={m.fondo.desenfoque} min={0} max={24} unidad=" px" cambiar={(v) => poner("fondo", { desenfoque: v })} />
                  </div>
                  {m.fondo.velo < 40 && <p className="pequeno suave" style={{ margin: 0 }}>Con un velo tan bajo, la foto puede tapar el texto.</p>}
                  <Interruptor texto="La foto se queda quieta al bajar" valor={m.fondo.fijo} cambiar={(v) => poner("fondo", { fijo: v })} />
                </>
              )}
              <Interruptor texto="Degradado con tus colores" valor={m.fondo.degradado} cambiar={(v) => poner("fondo", { degradado: v })} />
            </>
          )}

          {opciones}

          {seccion === "logo" && !m.logo_url && <p className="pequeno suave" style={{ margin: 0 }}>Sube tu logo para ver la forma y el tamaño.</p>}
          {seccion === "colores" && noSeLee.length > 0 && (
            <div className="alerta aviso-suave" role="status">
              {noSeLee.map((a) => <div key={a}>{a}</div>)}
              <button type="button" className="btn btn-contorno btn-chico" style={{ marginTop: 8 }} onClick={() => setM((x) => ({ ...x, colores: legible(x.colores) }))}>Arreglar para que se lea</button>
            </div>
          )}
          {seccion === "menu" && (
            <>
              <Grupo titulo="Esquinas">
                <Opciones valor={m.radio} opciones={[["recto", "Rectas"], ["suave", "Suaves"], ["redondo", "Redondas"], ["pildora", "Muy redondas"]]} cambiar={(v) => set("radio", v)} />
              </Grupo>
              <Interruptor texto="Borde en las tarjetas" valor={m.diseno.borde} cambiar={(v) => poner("diseno", { borde: v })} />
              <Interruptor texto="Mostrar descripciones" valor={m.diseno.mostrar_descripciones} cambiar={(v) => poner("diseno", { mostrar_descripciones: v })} />
            </>
          )}
          {seccion === "fotos" && <Interruptor texto="Mostrar fotos de los platillos" valor={m.mostrar_fotos} cambiar={(v) => set("mostrar_fotos", v)} />}
          {seccion === "fondo" && m.fondo.patron !== "ninguno" && (
            <div className="rejilla-2">
              <Deslizador texto="Qué tanto se nota" valor={m.fondo.patron_fuerza} min={10} max={100} unidad="%" cambiar={(v) => poner("fondo", { patron_fuerza: v })} />
              <Deslizador texto="Tamaño del dibujo" valor={m.fondo.patron_tamano} min={50} max={300} unidad="%" cambiar={(v) => poner("fondo", { patron_tamano: v })} />
            </div>
          )}
          {seccion === "agua" && m.marca_agua.tipo !== "ninguna" && (
            <>
              {m.marca_agua.tipo === "logo" && !m.logo_url && <p className="pequeno suave" style={{ margin: 0 }}>Primero sube tu logo en «Logo y portada».</p>}
              {m.marca_agua.tipo === "imagen" && <CampoImagen titulo="Imagen" ayuda="Un dibujo o sello en PNG con fondo transparente." url={m.marca_agua.imagen_url} maxLado={600} cambiar={(u) => poner("marca_agua", { imagen_url: u })} />}
              {m.marca_agua.tipo === "texto" && (
                <label className="campo">
                  <span>Texto</span>
                  <input className="entrada" value={m.marca_agua.texto} maxLength={40} onChange={(e) => poner("marca_agua", { texto: e.target.value })} />
                </label>
              )}
              <div className="rejilla-2">
                <Deslizador texto="Qué tanto se nota" valor={m.marca_agua.opacidad} min={2} max={25} unidad="%" cambiar={(v) => poner("marca_agua", { opacidad: v })} />
                <Deslizador texto="Tamaño" valor={m.marca_agua.tamano} min={40} max={320} unidad=" px" cambiar={(v) => poner("marca_agua", { tamano: v })} />
                <Deslizador texto="Giro" valor={m.marca_agua.giro} min={-90} max={90} unidad="°" cambiar={(v) => poner("marca_agua", { giro: v })} />
              </div>
            </>
          )}
          {seccion === "animaciones" && (
            <>
              <div className="rejilla-2">
                {m.animaciones.fondo === "emoji" && <CampoEmoji texto="Emoji del fondo" valor={m.animaciones.emoji_fondo} cambiar={(v) => poner("animaciones", { emoji_fondo: v })} />}
                {m.animaciones.celebrar_pago === "emoji" && <CampoEmoji texto="Emoji del festejo" valor={m.animaciones.emoji_celebracion} cambiar={(v) => poner("animaciones", { emoji_celebracion: v })} />}
              </div>
              {m.animaciones.celebrar_pago !== "ninguna" && <button type="button" className="btn btn-contorno btn-chico" style={{ alignSelf: "flex-start" }} onClick={() => setFestejo((n) => n + 1)}>Probar festejo</button>}
              <p className="pequeno suave" style={{ margin: 0 }}>Si tu cliente activó «reducir movimiento» en su celular, las animaciones se apagan.</p>
            </>
          )}
          {seccion === "textos" && (
            <>
              <div className="rejilla-2">
                <label className="campo">
                  <span>Giro</span>
                  <select className="entrada" value={m.giro} onChange={(e) => set("giro", e.target.value)}>
                    {GIROS.map(([v, n]) => <option key={v} value={v}>{n}</option>)}
                  </select>
                </label>
                {TEXTOS_CORTOS.map(([k, titulo, largo]) => <CampoTexto key={k} titulo={titulo} largo={largo} valor={m.textos[k]} cambiar={(v) => poner("textos", { [k]: v })} />)}
              </div>
              {TEXTOS_LARGOS.map(([k, titulo, largo]) => <CampoTexto key={k} titulo={titulo} largo={largo} valor={m.textos[k]} cambiar={(v) => poner("textos", { [k]: v })} />)}
              <Grupo titulo="Propinas sugeridas">
                <div className="chips envolver">
                  {[0, 5, 10, 12, 15, 18, 20, 25].map((p) => (
                    <button key={p} type="button" className="chip" aria-pressed={m.propinas.includes(p)} onClick={() => set("propinas", m.propinas.includes(p) ? m.propinas.filter((x) => x !== p) : [...m.propinas, p].sort((a, b) => a - b))}>
                      {p === 0 ? "Sin propina" : `${p}%`}
                    </button>
                  ))}
                </div>
              </Grupo>
            </>
          )}
        </section>

        <div className="barra-guardar">
          <button type="button" className="btn btn-contorno ver-celular" onClick={() => document.querySelector(".vista-previa")?.scrollIntoView({ behavior: "smooth" })}>Ver cómo queda</button>
          <button className="btn btn-fantasma" onClick={() => setM(original)} disabled={!cambiado}>Deshacer</button>
          <button className="btn btn-oscuro" onClick={guardar} disabled={!cambiado || guardando || !m.textos.carrito.trim() || !m.textos.agregar.trim()}>{guardando ? "Guardando…" : "Guardar diseño"}</button>
        </div>
      </div>
      <VistaCelular marca={m} nombre={config.restaurante.nombre} muestras={muestras} festejo={festejo} vista={vista} toma={toma} ver={ver} />
    </div>
  );
}

const TEXTOS_CORTOS: [keyof Marca["textos"], string, number][] = [["palabra_mesa", "¿Cómo le dicen a la mesa?", 20], ["carrito", "Botón del carrito", 30], ["agregar", "Botón de agregar", 20]];
const TEXTOS_LARGOS: [keyof Marca["textos"], string, number][] = [["saludo", "Saludo grande", 60], ["subtitulo", "Debajo del saludo", 120], ["gracias", "Al cerrar la cuenta", 80], ["pie", "Al final del menú (redes, horario, wifi)", 160]];

function CampoTexto({ titulo, largo, valor, cambiar }: { titulo: string; largo: number; valor: string; cambiar: (v: string) => void }) {
  return (
    <label className="campo">
      <span>{titulo}</span>
      <input className="entrada" value={valor} maxLength={largo} onChange={(e) => cambiar(e.target.value)} />
    </label>
  );
}

function CampoEmoji({ texto, valor, cambiar }: { texto: string; valor: string; cambiar: (v: string) => void }) {
  return (
    <label className="campo">
      <span>{texto}</span>
      <input className="entrada" style={{ width: 90, textAlign: "center", fontSize: 22 }} value={valor} maxLength={8} onChange={(e) => cambiar(e.target.value)} />
    </label>
  );
}

const MUESTRAS_BASE: Muestra[] = [
  { nombre: "Guacamole de molcajete", descripcion: "Con totopos recién hechos.", precio_centavos: 9000, foto_url: null },
  { nombre: "Tacos de arrachera", descripcion: "Tres piezas con salsa verde.", precio_centavos: 8500, foto_url: null },
  { nombre: "Agua de horchata", descripcion: "Vaso de 500 ml.", precio_centavos: 4500, foto_url: null },
];

type PropsVista = { marca: Marca; nombre: string; muestras: Muestra[]; festejo: number; vista: Vista; toma: number; ver: (v: Vista) => void };

function VistaCelular({ marca, nombre, muestras, festejo, vista, toma, ver }: PropsVista) {
  const vars = useMemo(() => variablesDe(marca), [marca]);
  // Cambiar la llave reinicia las animaciones de entrada cuando el dueño cambia algo de ellas.
  const llave = `${marca.animaciones.entrada}-${marca.animaciones.velocidad}-${marca.diseno.tarjetas}`;
  const platillos = muestras.length ? muestras : MUESTRAS_BASE;
  return (
    <div className="vista-previa">
      <span className="mayus suave">Así lo ven tus clientes</span>
      <div className="chips envolver vista-pestanas" role="group" aria-label="Qué ver en el celular">
        {VISTAS.map(([v, n]) => <button key={v} type="button" className="chip" aria-pressed={vista === v} onClick={() => ver(v)}>{n}</button>)}
      </div>
      <div className="celular" style={vars as React.CSSProperties}>
        <div className={`celular-marco marca-raiz ${clasesDe(marca)}`} data-avisos={marca.estilo.avisos}>
          <FondoMarca marca={marca} contenido />
          <div key={llave} className="celular-pantalla" tabIndex={0} role="region" aria-label="Vista previa">
            {vista === "carga" ? (
              <>
                <Carga key={marca.estilo.carga} marca={marca} />
                <div className="hueso qr-vacio" style={{ margin: "0 auto" }} />
                <div className="hueso hueso-linea" style={{ margin: "0 auto 60px" }} />
              </>
            ) : (
              <>
                {marca.portada_url && <div className="portada" style={{ backgroundImage: `url("${marca.portada_url}")`, margin: "-34px -20px 0", height: 150, flex: "none" }} />}
                <div className="fila pequeno" style={{ color: "var(--tinta-suave)", fontWeight: 600 }}>
                  <span>{marca.textos.palabra_mesa} 4 · {nombre}</span>
                </div>
                <div className="pila encabezado-menu" style={{ ["--gap" as string]: "4px" }}>
                  {marca.logo_url && <img src={marca.logo_url} alt="" className="logo-menu" />}
                  <h3 className="display" style={{ fontSize: "calc(34px * var(--escala-titulos))" }}>{marca.textos.saludo}</h3>
                  <p className="pequeno" style={{ color: "var(--tinta-suave)", margin: 0 }}>{marca.textos.subtitulo}</p>
                </div>
                <div className="chips categorias categorias-previa">
                  <span className="chip" role="button" aria-disabled="true" aria-pressed="true">Entradas</span>
                  <span className="chip">Fuertes</span>
                  <span className="chip">Bebidas</span>
                </div>
                <section className="seccion">
                  <h4 className="display titulo-seccion" style={{ margin: "2px 0 10px" }}>Entradas</h4>
                  <div className="pila">
                    {platillos.map((p) => (
                      <div key={p.nombre} className="platillo">
                        {marca.mostrar_fotos && (p.foto_url ? <img src={p.foto_url} alt="" className="platillo-foto" /> : <span className="platillo-foto inicial display">{p.nombre[0]}</span>)}
                        <span className="platillo-texto">
                          <b>{p.nombre}</b>
                          {p.descripcion && <span className="pequeno suave">{p.descripcion}</span>}
                          <span className="fila">
                            <span className="mono negrita">{pesos(p.precio_centavos)}</span>
                            <span className="mas">+</span>
                          </span>
                        </span>
                      </div>
                    ))}
                  </div>
                </section>
                {marca.textos.pie && <p className="pie-menu suave centro">{marca.textos.pie}</p>}
                <div className="carrito-previa">
                  <div className="carrito-flotante">
                    <span>{marca.textos.carrito}</span>
                    <span className="mono">{pesos(17500)}</span>
                  </div>
                </div>
              </>
            )}
          </div>
          {vista === "ventana" && (
            <>
              <div className="velo-previa" />
              <div key={`${toma}-${marca.estilo.ventana_entrada}`} className="hoja hoja-previa">
                <div className="hoja-contenido pila" style={{ ["--gap" as string]: "14px" }}>
                  <h3 className="display" style={{ fontSize: 30 }}>{platillos[0].nombre}</h3>
                  <p className="pequeno suave" style={{ margin: 0 }}>{platillos[0].descripcion}</p>
                  <span className="entrada campo-previa suave">Sin cebolla, término medio…</span>
                  <span className="btn btn-primario btn-bloque">{marca.textos.agregar} · <span className="mono">{pesos(platillos[0].precio_centavos)}</span></span>
                </div>
                <span className="hoja-cerrar" aria-hidden="true">×</span>
              </div>
            </>
          )}
          {vista === "aviso" && <div key={`${toma}-${marca.estilo.avisos}`} className="toast toast-previa">{platillos[0].nombre} va al carrito de la mesa</div>}
          {vista === "bienvenida" &&
            (marca.estilo.bienvenida === "ninguna" ? (
              <div className="toast toast-previa">Sin bienvenida: el menú sale directo</div>
            ) : (
              <div key={`${toma}-${marca.estilo.bienvenida}`} className="bienvenida bienvenida-previa" aria-hidden="true">{marca.logo_url ? <img src={marca.logo_url} alt="" /> : <span className="display">{nombre}</span>}</div>
            ))}
        </div>
      </div>
      {festejo > 0 && <Celebracion key={festejo} marca={marca} />}
    </div>
  );
}
