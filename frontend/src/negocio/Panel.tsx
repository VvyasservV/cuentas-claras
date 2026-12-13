import QRCode from "qrcode";
import { useEffect, useMemo, useState } from "react";
import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { api } from "../api";
import { aCentavos, pesos } from "../dinero";
import * as impresora from "../impresion/impresora";
import { prueba, cuenta, type Impresion } from "../impresion/tickets";
import { contraste, FAMILIAS, TEMAS_EJEMPLO, variablesDe, type Marca } from "../tema";
import { useAviso } from "../ui/comun";
import { useNegocio } from "./contexto";
import Pagos from "./Pagos";

export default function Panel() {
  return (
    <div className="panel">
      <header className="panel-encabezado">
        <h1 className="display">Panel</h1>
        <nav className="pestanas">
          <NavLink to="/negocio/panel/marca">Marca</NavLink>
          <NavLink to="/negocio/panel/impresora">Impresora</NavLink>
          <NavLink to="/negocio/panel/menu">Menú</NavLink>
          <NavLink to="/negocio/panel/mesas">Mesas y QR</NavLink>
          <NavLink to="/negocio/panel/pagos">Pagos</NavLink>
        </nav>
      </header>
      <Routes>
        <Route path="marca" element={<EditorMarca />} />
        <Route path="impresora" element={<EditorImpresora />} />
        <Route path="menu" element={<EditorMenu />} />
        <Route path="mesas" element={<EditorMesas />} />
        <Route path="pagos" element={<Pagos />} />
        <Route path="*" element={<Navigate to="/negocio/panel/marca" replace />} />
      </Routes>
    </div>
  );
}

/* ---------------- Marca ---------------- */

const NOMBRES_COLOR: [keyof Marca["colores"], string][] = [
  ["fondo", "Fondo"],
  ["superficie", "Tarjetas"],
  ["tinta", "Texto"],
  ["acento", "Acento"],
  ["sobre_acento", "Texto en botones"],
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

function EditorMarca() {
  const { config, recargar } = useNegocio();
  const aviso = useAviso();
  const [m, setM] = useState<Marca>(config.marca);
  const [guardando, setGuardando] = useState(false);
  const set = <K extends keyof Marca>(k: K, v: Marca[K]) => setM((x) => ({ ...x, [k]: v }));
  const legible = contraste(m.colores.tinta, m.colores.fondo) >= 4.5 && contraste(m.colores.tinta, m.colores.superficie) >= 4.5;
  const botonLegible = contraste(m.colores.sobre_acento, m.colores.acento) >= 3;
  const cambiado = JSON.stringify(m) !== JSON.stringify(config.marca);

  const guardar = async () => {
    setGuardando(true);
    try {
      const { familias: _f, ...cuerpo } = m;
      await api("/api/panel/marca", { method: "PUT", json: cuerpo });
      await recargar();
      aviso("Listo: las mesas ya ven la marca nueva");
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo guardar", true);
    } finally {
      setGuardando(false);
    }
  };

  return (
    <div className="editor-con-vista">
      <div className="editor pila" style={{ ["--gap" as string]: "26px" }}>
        <section className="pila">
          <h2 className="titulo-bloque">Empieza con un estilo</h2>
          <div className="temas">
            {TEMAS_EJEMPLO.map((t) => {
              const c = t.marca.colores!;
              return (
                <button key={t.nombre} className="tema" onClick={() => setM((x) => ({ ...x, ...t.marca, familias: FAMILIAS[t.marca.fuentes!] }))} style={{ background: c.fondo, color: c.tinta }}>
                  <span style={{ fontFamily: `"${FAMILIAS[t.marca.fuentes!].display}"`, fontSize: 22 }}>Aa</span>
                  <span className="tema-muestras">
                    {[c.superficie, c.acento, c.tinta].map((x) => (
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
          <h2 className="titulo-bloque">Colores</h2>
          <div className="colores">
            {NOMBRES_COLOR.map(([k, nombre]) => (
              <label key={k} className="color">
                <input type="color" value={m.colores[k]} onChange={(e) => set("colores", { ...m.colores, [k]: e.target.value.toUpperCase() })} />
                <span>
                  <b className="pequeno">{nombre}</b>
                  <span className="mono pequeno suave">{m.colores[k]}</span>
                </span>
              </label>
            ))}
          </div>
          {(!legible || !botonLegible) && (
            <div className="alerta">
              {!legible ? "El texto no se lee bien sobre el fondo. Oscurece el texto o aclara el fondo." : "El texto de los botones casi no se ve sobre el acento."}
            </div>
          )}
        </section>

        <section className="pila">
          <h2 className="titulo-bloque">Letra y forma</h2>
          <div className="fuentes">
            {(Object.keys(FAMILIAS) as Marca["fuentes"][]).map((f) => (
              <button key={f} className="fuente" aria-pressed={m.fuentes === f} onClick={() => setM((x) => ({ ...x, fuentes: f, familias: FAMILIAS[f] }))}>
                <span style={{ fontFamily: `"${FAMILIAS[f].display}"`, fontSize: 30, lineHeight: 1 }}>Tacos</span>
                <span className="pequeno suave">{FAMILIAS[f].display}</span>
              </button>
            ))}
          </div>
          <div className="chips">
            {(["redondo", "suave", "recto"] as const).map((r) => (
              <button key={r} className="chip" aria-pressed={m.radio === r} onClick={() => set("radio", r)}>
                {r === "redondo" ? "Redondo" : r === "suave" ? "Suave" : "Recto"}
              </button>
            ))}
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
          <label className="campo">
            <span>Logo (enlace a imagen PNG o SVG, opcional)</span>
            <input className="entrada" value={m.logo_url ?? ""} onChange={(e) => set("logo_url", e.target.value || null)} placeholder="https://…" />
          </label>
        </section>

        <section className="pila">
          <h2 className="titulo-bloque">Propinas sugeridas</h2>
          <div className="chips">
            {[0, 5, 10, 12, 15, 18, 20].map((p) => (
              <button key={p} className="chip" aria-pressed={m.propinas.includes(p)} onClick={() => set("propinas", m.propinas.includes(p) ? m.propinas.filter((x) => x !== p) : [...m.propinas, p].sort((a, b) => a - b))}>
                {p === 0 ? "Sin propina" : `${p}%`}
              </button>
            ))}
          </div>
          <label className="interruptor-fila">
            <span>Mostrar fotos de los platillos</span>
            <input type="checkbox" role="switch" checked={m.mostrar_fotos} onChange={(e) => set("mostrar_fotos", e.target.checked)} />
          </label>
        </section>

        <div className="barra-guardar">
          <button className="btn btn-fantasma" onClick={() => setM(config.marca)} disabled={!cambiado}>Deshacer</button>
          <button className="btn btn-oscuro" onClick={guardar} disabled={!cambiado || guardando || !legible || !botonLegible}>
            Guardar marca
          </button>
        </div>
      </div>
      <VistaCelular marca={m} nombre={config.restaurante.nombre} />
    </div>
  );
}

function VistaCelular({ marca, nombre }: { marca: Marca; nombre: string }) {
  const vars = useMemo(() => variablesDe(marca), [marca]);
  return (
    <div className="vista-previa">
      <span className="mayus suave">Así lo ven tus clientes</span>
      <div className="celular" style={vars as React.CSSProperties}>
        <div className="celular-pantalla">
          <div className="fila pequeno" style={{ color: "var(--tinta-suave)", fontWeight: 600 }}>
            <span>{marca.textos.palabra_mesa} 4 · {nombre}</span>
            <span className="avatares">
              {["#D9481C", "#2F7D4F", "#3B5BA9"].map((c, i) => (
                <span key={c} className="avatar" style={{ background: c, width: 24, height: 24, fontSize: 10 }}>{"ABC"[i]}</span>
              ))}
            </span>
          </div>
          {marca.logo_url && <img src={marca.logo_url} alt="" style={{ maxHeight: 34, width: "auto" }} />}
          <h3 className="display" style={{ fontSize: 34 }}>{marca.textos.saludo}</h3>
          <p className="pequeno" style={{ color: "var(--tinta-suave)", margin: 0 }}>{marca.textos.subtitulo}</p>
          <div className="chips">
            <span className="chip" aria-pressed="true">Entradas</span>
            <span className="chip">Fuertes</span>
            <span className="chip">Bebidas</span>
          </div>
          {[["Guacamole de molcajete", "Con totopos recién hechos.", 9000], ["Tacos de arrachera", "Tres piezas con salsa verde.", 8500]].map(([n, d, p]) => (
            <div key={n as string} className="platillo">
              {marca.mostrar_fotos && <span className="platillo-foto inicial display" style={{ width: 64, height: 64, fontSize: 30 }}>{(n as string)[0]}</span>}
              <span className="platillo-texto">
                <b style={{ fontSize: 14 }}>{n}</b>
                <span className="pequeno" style={{ color: "var(--tinta-suave)", fontSize: 12 }}>{d}</span>
                <span className="fila">
                  <span className="mono negrita" style={{ fontSize: 13 }}>{pesos(p as number)}</span>
                  <span className="mas" style={{ width: 26, height: 26, fontSize: 18 }}>+</span>
                </span>
              </span>
            </div>
          ))}
          <div style={{ flex: 1 }} />
          <div className="btn btn-primario btn-bloque" style={{ minHeight: 46, fontSize: 14, justifyContent: "space-between" }}>
            <span>Ver carrito de la mesa</span>
            <span className="mono">{pesos(17500)}</span>
          </div>
        </div>
      </div>
    </div>
  );
}

/* ---------------- Impresora ---------------- */

function EditorImpresora() {
  const { config, recargar, impresora: estado, setImpresora } = useNegocio();
  const aviso = useAviso();
  const [cfg, setCfg] = useState<Impresion>(config.impresion);
  const [metodo, setMetodo] = useState<impresora.Metodo>(estado.metodo);
  const [baudios, setBaudios] = useState(9600);
  const set = <K extends keyof Impresion>(k: K, v: Impresion[K]) => setCfg((x) => ({ ...x, [k]: v, ...(k === "ancho_mm" ? { columnas: v === 58 ? 32 : 48 } : {}) }));
  const cambiado = JSON.stringify(cfg) !== JSON.stringify(config.impresion);

  const ejemplo = useMemo(
    () =>
      cuenta(
        {
          restaurante: config.restaurante.nombre,
          mesa: "4",
          palabraMesa: config.marca.textos.palabra_mesa,
          items: [
            { nombre: "Guacamole de molcajete", cantidad: 1, importe_centavos: 9000, precio_unitario_centavos: 9000, cancelado: false },
            { nombre: "Tacos de arrachera", cantidad: 2, importe_centavos: 17000, precio_unitario_centavos: 8500, cancelado: false },
            { nombre: "Agua de jamaica", cantidad: 3, importe_centavos: 10500, precio_unitario_centavos: 3500, cancelado: false },
          ],
          consumo_centavos: 36500,
          pagado_centavos: 12000,
          saldo_centavos: 24500,
          propinas: config.marca.propinas,
          urlPago: `${location.origin}/mesa/…`,
        },
        cfg,
      ),
    [cfg, config],
  );

  const conectar = async () => {
    try {
      setImpresora(await impresora.conectar(metodo, baudios));
      aviso("Impresora conectada");
    } catch (e) {
      if ((e as DOMException)?.name !== "NotFoundError") aviso(e instanceof Error ? e.message : "No se pudo conectar", true);
    }
  };

  const guardar = async () => {
    try {
      const { columnas: _c, ...cuerpo } = cfg;
      await api("/api/panel/impresion", { method: "PUT", json: cuerpo });
      await recargar();
      aviso("Ajustes de impresión guardados");
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo guardar", true);
    }
  };

  const metodos: { id: impresora.Metodo; titulo: string; detalle: string; puede: boolean }[] = [
    { id: "usb", titulo: "USB", detalle: "Impresora térmica conectada por cable a esta tableta o compu. Imprime sola, sin ventanas.", puede: impresora.soporta.usb },
    { id: "serial", titulo: "Bluetooth o serie", detalle: "Impresoras Bluetooth emparejadas como puerto COM, o con cable serie.", puede: impresora.soporta.serial },
    { id: "navegador", titulo: "Diálogo de impresión", detalle: "Usa la impresora instalada en el sistema (también de red o Wi-Fi). Funciona en cualquier navegador, pero pide confirmar cada ticket.", puede: true },
  ];

  return (
    <div className="editor-con-vista">
      <div className="editor pila" style={{ ["--gap" as string]: "26px" }}>
        <section className="pila">
          <h2 className="titulo-bloque">Conexión</h2>
          <div className="pila" role="radiogroup" style={{ ["--gap" as string]: "10px" }}>
            {metodos.map((x) => (
              <label key={x.id} className={`opcion-metodo${metodo === x.id ? " elegida" : ""}${x.puede ? "" : " apagada"}`}>
                <input type="radio" name="metodo" checked={metodo === x.id} disabled={!x.puede} onChange={() => setMetodo(x.id)} />
                <span className="pila" style={{ ["--gap" as string]: "2px" }}>
                  <b>{x.titulo}</b>
                  <span className="pequeno suave">{x.puede ? x.detalle : "Este navegador no lo permite. Usa Chrome o Edge."}</span>
                </span>
              </label>
            ))}
          </div>
          {metodo === "serial" && (
            <label className="campo" style={{ maxWidth: 220 }}>
              <span>Velocidad (baudios)</span>
              <select className="entrada" value={baudios} onChange={(e) => setBaudios(Number(e.target.value))}>
                {[9600, 19200, 38400, 115200].map((b) => (
                  <option key={b}>{b}</option>
                ))}
              </select>
            </label>
          )}
          <div className="fila" style={{ justifyContent: "flex-start", gap: 10 }}>
            <button className="btn btn-oscuro" onClick={conectar}>
              {metodo === "navegador" ? "Usar diálogo de impresión" : estado.conectada && estado.metodo === metodo ? "Cambiar impresora" : "Conectar impresora"}
            </button>
            <button className="btn btn-contorno" onClick={() => impresora.imprimirTicket(prueba(cfg, config.restaurante.nombre), cfg.ancho_mm).catch((e) => aviso(e.message, true))}>
              Imprimir prueba
            </button>
          </div>
          <span className={`estado-impresora${estado.conectada ? " ok" : ""}`}>
            <span className="punto" /> {estado.conectada ? `Conectada: ${estado.nombre}` : "Sin conectar en este dispositivo"}
          </span>
        </section>

        <section className="pila">
          <h2 className="titulo-bloque">Papel</h2>
          <div className="chips">
            {([58, 80] as const).map((a) => (
              <button key={a} className="chip" aria-pressed={cfg.ancho_mm === a} onClick={() => set("ancho_mm", a)}>
                {a} mm
              </button>
            ))}
          </div>
          <label className="interruptor-fila">
            <span>Cortar el papel al terminar</span>
            <input type="checkbox" role="switch" checked={cfg.cortar_papel} onChange={(e) => set("cortar_papel", e.target.checked)} />
          </label>
          <label className="interruptor-fila">
            <span>Abrir el cajón de dinero al imprimir la cuenta</span>
            <input type="checkbox" role="switch" checked={cfg.abrir_cajon} onChange={(e) => set("abrir_cajon", e.target.checked)} />
          </label>
        </section>

        <section className="pila">
          <h2 className="titulo-bloque">Comandas de cocina</h2>
          <label className="interruptor-fila">
            <span>Imprimir sola cada ronda nueva (USB o Bluetooth)</span>
            <input type="checkbox" role="switch" checked={cfg.comanda_automatica} onChange={(e) => set("comanda_automatica", e.target.checked)} />
          </label>
          <div className="fila">
            <span>Copias por comanda</span>
            <div className="chips">
              {[1, 2, 3].map((n) => (
                <button key={n} className="chip" aria-pressed={cfg.copias_comanda === n} onClick={() => set("copias_comanda", n)}>
                  {n}
                </button>
              ))}
            </div>
          </div>
        </section>

        <section className="pila">
          <h2 className="titulo-bloque">Ticket de la cuenta</h2>
          <label className="campo">
            <span>Encabezado (dirección, teléfono…)</span>
            <textarea className="entrada" value={cfg.encabezado} maxLength={200} onChange={(e) => set("encabezado", e.target.value)} />
          </label>
          <div className="rejilla-2">
            <label className="campo">
              <span>RFC (opcional)</span>
              <input className="entrada mono" value={cfg.rfc} maxLength={13} onChange={(e) => set("rfc", e.target.value.toUpperCase())} />
            </label>
            <label className="campo">
              <span>Mensaje al final</span>
              <input className="entrada" value={cfg.pie} maxLength={200} onChange={(e) => set("pie", e.target.value)} />
            </label>
          </div>
        </section>

        <div className="barra-guardar">
          <button className="btn btn-fantasma" onClick={() => setCfg(config.impresion)} disabled={!cambiado}>Deshacer</button>
          <button className="btn btn-oscuro" onClick={guardar} disabled={!cambiado}>Guardar ajustes</button>
        </div>
      </div>
      <div className="vista-previa">
        <span className="mayus suave">Vista previa · {cfg.ancho_mm} mm</span>
        <div className={`papel ancho-${cfg.ancho_mm}`} dangerouslySetInnerHTML={{ __html: ejemplo.html() }} />
      </div>
    </div>
  );
}

/* ---------------- Menú ---------------- */

type PlatilloPanel = { id: string; categoria_id: string; nombre: string; descripcion: string; precio_centavos: number; foto_url: string | null; disponible: boolean; archivado: boolean };
type CategoriaPanel = { id: string; nombre: string; orden: number; activa: boolean };

function EditorMenu() {
  const aviso = useAviso();
  const [datos, setDatos] = useState<{ categorias: CategoriaPanel[]; platillos: PlatilloPanel[] }>({ categorias: [], platillos: [] });
  const [nuevaCat, setNuevaCat] = useState("");
  const [nuevo, setNuevo] = useState<{ cat: string; nombre: string; precio: string; descripcion: string } | null>(null);
  const cargar = async () => setDatos(await api("/api/panel/menu"));
  useEffect(() => {
    cargar();
  }, []);

  const intentar = async (f: () => Promise<unknown>, ok?: string) => {
    try {
      await f();
      if (ok) aviso(ok);
      await cargar();
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo", true);
    }
  };

  const editarPrecio = (p: PlatilloPanel) => {
    const v = window.prompt(`Nuevo precio de ${p.nombre}`, (p.precio_centavos / 100).toFixed(2));
    if (v === null) return;
    const c = aCentavos(v);
    if (!c) return aviso("Escribe un precio válido, por ejemplo 85.50", true);
    intentar(() => api(`/api/panel/platillos/${p.id}`, { method: "PATCH", json: { precio_centavos: c } }), "Precio actualizado. Lo ya pedido conserva su precio.");
  };

  return (
    <div className="pila menu-editor" style={{ ["--gap" as string]: "22px" }}>
      <form
        className="fila"
        style={{ justifyContent: "flex-start" }}
        onSubmit={(e) => {
          e.preventDefault();
          if (nuevaCat.trim()) intentar(() => api("/api/panel/categorias", { method: "POST", json: { nombre: nuevaCat.trim(), orden: datos.categorias.length } }), "Categoría creada").then(() => setNuevaCat(""));
        }}
      >
        <input className="entrada" style={{ maxWidth: 320 }} placeholder="Nueva categoría (Entradas, Bebidas…)" value={nuevaCat} onChange={(e) => setNuevaCat(e.target.value)} />
        <button className="btn btn-oscuro btn-chico">Agregar categoría</button>
      </form>
      {datos.categorias.map((c) => (
        <section key={c.id} className="tarjeta pila">
          <div className="fila">
            <h2 className="display" style={{ fontSize: 28 }}>{c.nombre}</h2>
            <div className="fila" style={{ gap: 8 }}>
              <label className="interruptor-fila compacto">
                <span className="pequeno">Visible</span>
                <input type="checkbox" role="switch" checked={c.activa} onChange={(e) => intentar(() => api(`/api/panel/categorias/${c.id}`, { method: "PATCH", json: { activa: e.target.checked } }))} />
              </label>
              <button className="btn btn-contorno btn-chico" onClick={() => setNuevo({ cat: c.id, nombre: "", precio: "", descripcion: "" })}>+ Platillo</button>
            </div>
          </div>
          <table className="tabla">
            <tbody>
              {datos.platillos
                .filter((p) => p.categoria_id === c.id && !p.archivado)
                .map((p) => (
                  <tr key={p.id}>
                    <td>
                      <b>{p.nombre}</b>
                      {p.descripcion && <div className="pequeno suave">{p.descripcion}</div>}
                    </td>
                    <td className="der">
                      <button className="enlace mono" onClick={() => editarPrecio(p)}>{pesos(p.precio_centavos)}</button>
                    </td>
                    <td className="der">
                      <label className="interruptor-fila compacto">
                        <span className="pequeno">{p.disponible ? "Disponible" : "Agotado"}</span>
                        <input type="checkbox" role="switch" checked={p.disponible} onChange={(e) => intentar(() => api(`/api/panel/platillos/${p.id}`, { method: "PATCH", json: { disponible: e.target.checked } }))} />
                      </label>
                    </td>
                    <td className="der">
                      <button className="btn btn-fantasma btn-chico" onClick={() => window.confirm(`¿Quitar ${p.nombre} del menú?`) && intentar(() => api(`/api/panel/platillos/${p.id}`, { method: "PATCH", json: { archivado: true } }), "Quitado del menú")}>
                        Quitar
                      </button>
                    </td>
                  </tr>
                ))}
            </tbody>
          </table>
          {nuevo?.cat === c.id && (
            <form
              className="nuevo-platillo"
              onSubmit={(e) => {
                e.preventDefault();
                const precio = aCentavos(nuevo.precio);
                if (!precio) return aviso("Escribe un precio válido", true);
                intentar(() => api("/api/panel/platillos", { method: "POST", json: { categoria_id: c.id, nombre: nuevo.nombre, descripcion: nuevo.descripcion, precio_centavos: precio } }), "Platillo agregado").then(() => setNuevo(null));
              }}
            >
              <input className="entrada" placeholder="Nombre" value={nuevo.nombre} onChange={(e) => setNuevo({ ...nuevo, nombre: e.target.value })} required autoFocus />
              <input className="entrada mono" placeholder="Precio" inputMode="decimal" value={nuevo.precio} onChange={(e) => setNuevo({ ...nuevo, precio: e.target.value })} required />
              <input className="entrada ancho" placeholder="Descripción corta (opcional)" value={nuevo.descripcion} onChange={(e) => setNuevo({ ...nuevo, descripcion: e.target.value })} />
              <div className="fila" style={{ gap: 8 }}>
                <button type="button" className="btn btn-fantasma btn-chico" onClick={() => setNuevo(null)}>Cancelar</button>
                <button className="btn btn-oscuro btn-chico">Guardar</button>
              </div>
            </form>
          )}
        </section>
      ))}
    </div>
  );
}

/* ---------------- Mesas y QR ---------------- */

type MesaPanel = { id: string; numero: string; qr_token: string; activa: boolean };

function EditorMesas() {
  const { config } = useNegocio();
  const aviso = useAviso();
  const [mesas, setMesas] = useState<MesaPanel[]>([]);
  const [qrs, setQrs] = useState<Record<string, string>>({});
  const [numero, setNumero] = useState("");
  const cargar = async () => setMesas(await api("/api/panel/mesas"));
  useEffect(() => {
    cargar();
  }, []);
  useEffect(() => {
    Promise.all(mesas.map(async (m) => [m.id, await QRCode.toDataURL(`${location.origin}/mesa/${m.qr_token}`, { margin: 1, width: 320, color: { dark: "#1C1A17", light: "#FFFFFF" } })] as const)).then((pares) =>
      setQrs(Object.fromEntries(pares)),
    );
  }, [mesas]);

  const palabra = config.marca.textos.palabra_mesa;
  return (
    <div className="pila" style={{ ["--gap" as string]: "22px" }}>
      <div className="fila no-imprimir">
        <form
          className="fila"
          style={{ justifyContent: "flex-start" }}
          onSubmit={async (e) => {
            e.preventDefault();
            try {
              await api("/api/panel/mesas", { method: "POST", json: { numero } });
              setNumero("");
              cargar();
            } catch (err) {
              aviso(err instanceof Error ? err.message : "No se pudo", true);
            }
          }}
        >
          <input className="entrada" style={{ maxWidth: 220 }} placeholder={`Nueva: ${palabra} 7, Terraza 1…`} value={numero} onChange={(e) => setNumero(e.target.value)} required />
          <button className="btn btn-oscuro btn-chico">Agregar</button>
        </form>
        <button className="btn btn-contorno btn-chico" onClick={() => window.print()}>Imprimir todos los QR</button>
      </div>
      <div className="qr-rejilla">
        {mesas.map((m) => (
          <figure key={m.id} className="qr-tarjeta" style={variablesDe(config.marca) as React.CSSProperties}>
            <span className="mayus" style={{ color: "var(--tinta-suave)" }}>{config.restaurante.nombre}</span>
            <span className="display" style={{ fontSize: 40, color: "var(--tinta)" }}>{palabra} {m.numero}</span>
            {qrs[m.id] && <img src={qrs[m.id]} alt={`QR de ${palabra} ${m.numero}`} />}
            <figcaption className="pequeno" style={{ color: "var(--tinta)" }}>Escanea, pidan juntos y paga tu parte con CoDi</figcaption>
            <button
              className="btn btn-fantasma btn-chico no-imprimir"
              onClick={async () => {
                if (!window.confirm(`El QR actual de ${palabra} ${m.numero} dejará de funcionar. ¿Generar uno nuevo?`)) return;
                await api(`/api/panel/mesas/${m.id}/nuevo-qr`, { method: "POST" });
                cargar();
              }}
            >
              Generar QR nuevo
            </button>
          </figure>
        ))}
      </div>
    </div>
  );
}
