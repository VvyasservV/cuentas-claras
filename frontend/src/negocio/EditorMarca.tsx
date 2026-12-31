import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { pesos } from "../dinero";
import { cargarTodas } from "../fuentes";
import { clasesDe, completar, contraste, FAMILIAS, TEMAS_EJEMPLO, variablesDe, type Colores, type Fuentes, type Marca } from "../tema";
import { useAviso } from "../ui/comun";
import { Celebracion, FondoMarca } from "../ui/marca";
import { useNegocio } from "./contexto";
import { subirImagen } from "./imagenes";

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
    <div className="grupo-opcion">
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
  const original = useMemo(() => completar(config.marca), [config.marca]);
  const [m, setM] = useState<Marca>(original);
  const [guardando, setGuardando] = useState(false);
  const [festejo, setFestejo] = useState(0);
  const [muestras, setMuestras] = useState<Muestra[]>([]);
  const set = <K extends keyof Marca>(k: K, v: Marca[K]) => setM((x) => ({ ...x, [k]: v }));
  const setFondo = (c: Partial<Marca["fondo"]>) => setM((x) => ({ ...x, fondo: { ...x.fondo, ...c } }));
  const setAnim = (c: Partial<Marca["animaciones"]>) => setM((x) => ({ ...x, animaciones: { ...x.animaciones, ...c } }));
  const setDis = (c: Partial<Marca["diseno"]>) => setM((x) => ({ ...x, diseno: { ...x.diseno, ...c } }));
  const setColor = (k: keyof Colores, v: string | null) => setM((x) => ({ ...x, colores: { ...x.colores, [k]: v } }));

  useEffect(cargarTodas, []); // aquí se comparan todas las tipografías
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
  const avisos = [
    contraste(c.tinta, c.fondo) < 4.5 || contraste(c.tinta, c.superficie) < 4.5 ? "El texto no se lee bien sobre el fondo o las tarjetas." : "",
    contraste(c.sobre_acento, c.acento) < 4.5 ? "El texto de los botones no se lee bien sobre el acento. Prueba un acento más oscuro." : "",
    m.fondo.imagen_url && m.fondo.velo < 40 ? "Con un velo tan bajo, la foto de fondo puede tapar el texto." : "",
  ].filter(Boolean);
  const cambiado = JSON.stringify(m) !== JSON.stringify(original);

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

  return (
    <div className="editor-con-vista">
      <div className="editor pila" style={{ ["--gap" as string]: "28px" }}>
        <section className="pila">
          <h2 className="titulo-bloque">Empieza con un estilo</h2>
          <div className="temas">
            {TEMAS_EJEMPLO.map((t) => {
              const tc = t.marca.colores!;
              return (
                <button key={t.nombre} className="tema" onClick={() => setM((x) => completar({ ...x, ...t.marca, colores: { ...tc }, familias: FAMILIAS[t.marca.fuentes!] }))} style={{ background: tc.fondo, color: tc.tinta }}>
                  <span style={{ fontFamily: `"${FAMILIAS[t.marca.fuentes!].display}"`, fontSize: 22 }}>Aa</span>
                  <span className="tema-muestras">
                    {[tc.superficie, tc.acento, tc.tinta].map((x) => (
                      <i key={x} style={{ background: x }} />
                    ))}
                  </span>
                  <span className="pequeno negrita">{t.nombre}</span>
                </button>
              );
            })}
          </div>
        </section>

        <section className="pila">
          <h2 className="titulo-bloque">Imágenes</h2>
          <CampoImagen titulo="Logo" ayuda="PNG con fondo transparente se ve mejor." url={m.logo_url} maxLado={600} cambiar={(u) => set("logo_url", u)} />
          <CampoImagen titulo="Portada" ayuda="Foto ancha arriba del menú: tu local, tu platillo estrella." url={m.portada_url} maxLado={1600} cambiar={(u) => set("portada_url", u)} />
          <CampoImagen titulo="Fondo del menú" ayuda="Queda detrás de todo, con un velo de tu color de fondo para que se lea." url={m.fondo.imagen_url} maxLado={1600} cambiar={(u) => setFondo({ imagen_url: u })} />
          {m.fondo.imagen_url && (
            <div className="rejilla-2">
              <Deslizador texto="Velo sobre la foto" valor={m.fondo.velo} min={0} max={100} unidad="%" cambiar={(v) => setFondo({ velo: v })} />
              <Deslizador texto="Desenfoque" valor={m.fondo.desenfoque} min={0} max={24} unidad=" px" cambiar={(v) => setFondo({ desenfoque: v })} />
            </div>
          )}
          {m.fondo.imagen_url && <Interruptor texto="La foto de fondo se queda quieta al bajar" valor={m.fondo.fijo} cambiar={(v) => setFondo({ fijo: v })} />}
          <Grupo titulo="Textura del fondo">
            <Opciones valor={m.fondo.patron} opciones={[["ninguno", "Lisa"], ["puntos", "Puntos"], ["lineas", "Líneas"], ["cuadricula", "Cuadrícula"], ["papel", "Papel"]]} cambiar={(v) => setFondo({ patron: v })} />
          </Grupo>
          <Interruptor texto="Degradado suave con tus colores" valor={m.fondo.degradado} cambiar={(v) => setFondo({ degradado: v })} />
        </section>

        <section className="pila">
          <h2 className="titulo-bloque">Colores</h2>
          <p className="pequeno suave">Cualquier color que quieras. Escríbelo en #RRGGBB o elígelo en la paleta.</p>
          <div className="colores">
            {COLORES_BASE.map(([k, nombre]) => (
              <CampoColor key={k} nombre={nombre} valor={c[k]} cambiar={(v) => v && setColor(k, v)} />
            ))}
          </div>
          <span className="pequeno negrita">Opcionales (si los dejas en automático salen de los de arriba)</span>
          <div className="colores">
            {COLORES_EXTRA.map(([k, nombre]) => (
              <CampoColor key={k} nombre={nombre} valor={c[k]} porDefecto={k === "secundario" ? c.acento : k === "borde" ? "#CCCCCC" : c.tinta} cambiar={(v) => setColor(k, v)} />
            ))}
          </div>
          {avisos.length > 0 && (
            <div className="alerta aviso-suave">
              {avisos.map((a) => (
                <div key={a}>{a}</div>
              ))}
              <div className="pequeno" style={{ fontWeight: 400 }}>Es solo un aviso: puedes guardar igual.</div>
            </div>
          )}
        </section>

        <section className="pila">
          <h2 className="titulo-bloque">Letra</h2>
          <div className="fuentes">
            {(Object.keys(FAMILIAS) as Fuentes[]).map((f) => (
              <button key={f} className="fuente" aria-pressed={m.fuentes === f} onClick={() => setM((x) => ({ ...x, fuentes: f, familias: FAMILIAS[f] }))}>
                <span style={{ fontFamily: `"${FAMILIAS[f].display}"`, fontSize: 28, lineHeight: 1 }}>Tacos</span>
                <span className="pequeno suave" style={{ fontFamily: `"${FAMILIAS[f].texto}"` }}>
                  {FAMILIAS[f].display} + {FAMILIAS[f].texto}
                </span>
              </button>
            ))}
          </div>
          <Deslizador texto="Tamaño del texto" valor={m.diseno.tamano_texto} min={85} max={130} unidad="%" cambiar={(v) => setDis({ tamano_texto: v })} />
          <div className="rejilla-2">
            <Grupo titulo="Títulos">
              <Opciones valor={m.diseno.alinear_titulos} opciones={[["izquierda", "A la izquierda"], ["centro", "Centrados"]]} cambiar={(v) => setDis({ alinear_titulos: v })} />
            </Grupo>
            <Interruptor texto="Títulos en MAYÚSCULAS" valor={m.diseno.mayusculas_titulos} cambiar={(v) => setDis({ mayusculas_titulos: v })} />
          </div>
        </section>

        <section className="pila">
          <h2 className="titulo-bloque">Diseño del menú</h2>
          <Grupo titulo="Cómo se ven los platillos">
            <Opciones valor={m.diseno.tarjetas} opciones={[["lista", "Lista"], ["cuadricula", "Cuadrícula de 2"], ["grande", "Foto grande"], ["compacta", "Compacta"]]} cambiar={(v) => setDis({ tarjetas: v })} />
          </Grupo>
          <div className="rejilla-2">
            <Grupo titulo="Forma de la foto">
              <Opciones valor={m.diseno.foto_forma} opciones={[["cuadrada", "Cuadrada"], ["redonda", "Redonda"], ["ancha", "Ancha"]]} cambiar={(v) => setDis({ foto_forma: v })} />
            </Grupo>
            <Grupo titulo="Lado de la foto">
              <Opciones valor={m.diseno.foto_lado} opciones={[["izquierda", "Izquierda"], ["derecha", "Derecha"]]} cambiar={(v) => setDis({ foto_lado: v })} />
            </Grupo>
            <Grupo titulo="Esquinas">
              <Opciones valor={m.radio} opciones={[["recto", "Rectas"], ["suave", "Suaves"], ["redondo", "Redondas"], ["pildora", "Muy redondas"]]} cambiar={(v) => set("radio", v)} />
            </Grupo>
            <Grupo titulo="Espacio">
              <Opciones valor={m.diseno.densidad} opciones={[["compacta", "Apretado"], ["normal", "Normal"], ["amplia", "Amplio"]]} cambiar={(v) => setDis({ densidad: v })} />
            </Grupo>
            <Grupo titulo="Sombra de las tarjetas">
              <Opciones valor={m.diseno.sombra} opciones={[["ninguna", "Sin sombra"], ["suave", "Suave"], ["marcada", "Marcada"]]} cambiar={(v) => setDis({ sombra: v })} />
            </Grupo>
            <Grupo titulo="Categorías">
              <Opciones valor={m.diseno.categorias} opciones={[["chips", "Botones"], ["pastillas", "Pastillas de color"], ["subrayado", "Subrayado"]]} cambiar={(v) => setDis({ categorias: v })} />
            </Grupo>
          </div>
          <Interruptor texto="Borde en las tarjetas" valor={m.diseno.borde} cambiar={(v) => setDis({ borde: v })} />
          <Interruptor texto="Mostrar fotos de los platillos" valor={m.mostrar_fotos} cambiar={(v) => set("mostrar_fotos", v)} />
          <Interruptor texto="Mostrar descripciones" valor={m.diseno.mostrar_descripciones} cambiar={(v) => setDis({ mostrar_descripciones: v })} />
        </section>

        <section className="pila">
          <h2 className="titulo-bloque">Animaciones</h2>
          <p className="pequeno suave">Si el cliente tiene activado "reducir movimiento" en su celular, se respetan y no se animan.</p>
          <Grupo titulo="Al abrir el menú">
            <Opciones valor={m.animaciones.entrada} opciones={[["ninguna", "Sin animación"], ["suave", "Aparecer"], ["deslizar", "Deslizar"], ["escala", "Crecer"], ["rebote", "Rebote"], ["cascada", "Cascada"]]} cambiar={(v) => setAnim({ entrada: v })} />
          </Grupo>
          <Grupo titulo="Al pasar o tocar un platillo">
            <Opciones valor={m.animaciones.tarjetas} opciones={[["ninguna", "Nada"], ["elevar", "Se eleva"], ["brillo", "Destello"], ["inclinar", "Se inclina"]]} cambiar={(v) => setAnim({ tarjetas: v })} />
          </Grupo>
          <Grupo titulo="Botón del carrito">
            <Opciones valor={m.animaciones.boton_carrito} opciones={[["ninguna", "Quieto"], ["pulso", "Late"], ["flotar", "Flota"], ["brillo", "Brilla"]]} cambiar={(v) => setAnim({ boton_carrito: v })} />
          </Grupo>
          <Grupo titulo="Fondo animado">
            <Opciones valor={m.animaciones.fondo} opciones={[["ninguna", "Quieto"], ["degradado_vivo", "Colores en movimiento"], ["burbujas", "Burbujas"], ["destellos", "Destellos"]]} cambiar={(v) => setAnim({ fondo: v })} />
          </Grupo>
          <Grupo titulo="Velocidad">
            <Opciones valor={m.animaciones.velocidad} opciones={[["lenta", "Lenta"], ["normal", "Normal"], ["rapida", "Rápida"]]} cambiar={(v) => setAnim({ velocidad: v })} />
          </Grupo>
          <Grupo titulo="Cuando alguien termina de pagar">
            <Opciones valor={m.animaciones.celebrar_pago} opciones={[["ninguna", "Nada"], ["confeti", "Confeti"], ["chispas", "Chispas"], ["emoji", "Lluvia de emoji"]]} cambiar={(v) => setAnim({ celebrar_pago: v })} />
          </Grupo>
          <div className="fila" style={{ justifyContent: "flex-start", gap: 10 }}>
            {m.animaciones.celebrar_pago === "emoji" && (
              <input className="entrada" style={{ width: 90, textAlign: "center", fontSize: 22 }} value={m.animaciones.emoji_celebracion} maxLength={8} onChange={(e) => setAnim({ emoji_celebracion: e.target.value })} aria-label="Emoji" />
            )}
            {m.animaciones.celebrar_pago !== "ninguna" && (
              <button type="button" className="btn btn-contorno btn-chico" onClick={() => setFestejo((n) => n + 1)}>
                Probar festejo
              </button>
            )}
          </div>
        </section>

        <section className="pila">
          <h2 className="titulo-bloque">Textos</h2>
          <div className="rejilla-2">
            <label className="campo">
              <span>Giro</span>
              <select className="entrada" value={m.giro} onChange={(e) => set("giro", e.target.value)}>
                {GIROS.map(([v, n]) => (
                  <option key={v} value={v}>{n}</option>
                ))}
              </select>
            </label>
            <label className="campo">
              <span>¿Cómo le dicen a la mesa?</span>
              <input className="entrada" value={m.textos.palabra_mesa} maxLength={20} onChange={(e) => set("textos", { ...m.textos, palabra_mesa: e.target.value })} placeholder="Mesa, Barra, Lugar…" />
            </label>
          </div>
          <label className="campo">
            <span>Saludo grande</span>
            <input className="entrada" value={m.textos.saludo} maxLength={60} onChange={(e) => set("textos", { ...m.textos, saludo: e.target.value })} />
          </label>
          <label className="campo">
            <span>Debajo del saludo</span>
            <input className="entrada" value={m.textos.subtitulo} maxLength={120} onChange={(e) => set("textos", { ...m.textos, subtitulo: e.target.value })} />
          </label>
          <label className="campo">
            <span>Al terminar de pagar</span>
            <input className="entrada" value={m.textos.gracias} maxLength={80} onChange={(e) => set("textos", { ...m.textos, gracias: e.target.value })} />
          </label>
        </section>

        <section className="pila">
          <h2 className="titulo-bloque">Propinas sugeridas</h2>
          <div className="chips envolver">
            {[0, 5, 10, 12, 15, 18, 20, 25].map((p) => (
              <button key={p} className="chip" aria-pressed={m.propinas.includes(p)} onClick={() => set("propinas", m.propinas.includes(p) ? m.propinas.filter((x) => x !== p) : [...m.propinas, p].sort((a, b) => a - b))}>
                {p === 0 ? "Sin propina" : `${p}%`}
              </button>
            ))}
          </div>
        </section>

        <div className="barra-guardar">
          <button className="btn btn-fantasma" onClick={() => setM(original)} disabled={!cambiado}>
            Deshacer
          </button>
          <button className="btn btn-oscuro" onClick={guardar} disabled={!cambiado || guardando}>
            {guardando ? "Guardando…" : "Guardar diseño"}
          </button>
        </div>
      </div>
      <VistaCelular marca={m} nombre={config.restaurante.nombre} muestras={muestras} festejo={festejo} />
    </div>
  );
}

const MUESTRAS_BASE: Muestra[] = [
  { nombre: "Guacamole de molcajete", descripcion: "Con totopos recién hechos.", precio_centavos: 9000, foto_url: null },
  { nombre: "Tacos de arrachera", descripcion: "Tres piezas con salsa verde.", precio_centavos: 8500, foto_url: null },
  { nombre: "Agua de horchata", descripcion: "Vaso de 500 ml.", precio_centavos: 4500, foto_url: null },
];

function VistaCelular({ marca, nombre, muestras, festejo }: { marca: Marca; nombre: string; muestras: Muestra[]; festejo: number }) {
  const vars = useMemo(() => variablesDe(marca), [marca]);
  // Cambiar la llave reinicia las animaciones de entrada cuando el dueño cambia algo de ellas.
  const llave = `${marca.animaciones.entrada}-${marca.animaciones.velocidad}-${marca.diseno.tarjetas}`;
  const platillos = muestras.length ? muestras : MUESTRAS_BASE;
  return (
    <div className="vista-previa">
      <span className="mayus suave">Así lo ven tus clientes</span>
      <div className="celular" style={vars as React.CSSProperties}>
        <div key={llave} tabIndex={0} role="region" aria-label="Vista previa del menú" className={`celular-pantalla marca-raiz ${clasesDe(marca)}`}>
          <FondoMarca marca={marca} contenido />
          {marca.portada_url && <div className="portada" style={{ backgroundImage: `url("${marca.portada_url}")`, margin: "-34px -18px 0", height: 150, flex: "none" }} />}
          <div className="fila pequeno" style={{ color: "var(--tinta-suave)", fontWeight: 600 }}>
            <span>{marca.textos.palabra_mesa} 4 · {nombre}</span>
          </div>
          <div className="pila encabezado-menu" style={{ ["--gap" as string]: "4px" }}>
            {marca.logo_url && <img src={marca.logo_url} alt="" className="logo-menu" style={{ maxHeight: 34 }} />}
            <h3 className="display" style={{ fontSize: "calc(32px * var(--escala-texto))" }}>{marca.textos.saludo}</h3>
            <p className="pequeno" style={{ color: "var(--tinta-suave)", margin: 0 }}>{marca.textos.subtitulo}</p>
          </div>
          <div className="chips categorias" style={{ position: "static", margin: 0, padding: "4px 0", background: "transparent", backdropFilter: "none", flex: "none" }}>
            <span className="chip" role="button" aria-disabled="true" aria-pressed="true">Entradas</span>
            <span className="chip">Fuertes</span>
            <span className="chip">Bebidas</span>
          </div>
          <section className="seccion">
            <h4 className="display titulo-seccion" style={{ fontSize: 22, margin: "2px 0 8px" }}>Entradas</h4>
            <div className="pila">
              {platillos.map((p) => (
                <div key={p.nombre} className="platillo">
                  {marca.mostrar_fotos && (p.foto_url ? <img src={p.foto_url} alt="" className="platillo-foto" /> : <span className="platillo-foto inicial display">{p.nombre[0]}</span>)}
                  <span className="platillo-texto">
                    <b style={{ fontSize: 14 }}>{p.nombre}</b>
                    {p.descripcion && <span className="pequeno" style={{ color: "var(--tinta-suave)", fontSize: 12 }}>{p.descripcion}</span>}
                    <span className="fila">
                      <span className="mono negrita" style={{ fontSize: 13 }}>{pesos(p.precio_centavos)}</span>
                      <span className="mas" style={{ width: 26, height: 26, fontSize: 18 }}>+</span>
                    </span>
                  </span>
                </div>
              ))}
            </div>
          </section>
          <div className="carrito-previa">
            <div className="carrito-flotante">
              <span>Ver carrito de la mesa</span>
              <span className="mono">{pesos(17500)}</span>
            </div>
          </div>
        </div>
      </div>
      {festejo > 0 && <Celebracion key={festejo} marca={marca} />}
    </div>
  );
}
