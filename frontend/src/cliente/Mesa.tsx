import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { api, ErrorApi, useEventos } from "../api";
import { pesos } from "../dinero";
import { crearOperacion } from "../operacion";
import { aplicarMarca, clasesDe, completar, type Marca } from "../tema";
import { FondoMarca } from "../ui/marcaTarde";
import { ESTADO_RONDA, type Categoria, type Formas, type Item, type Platillo, type Responsable, type Sesion } from "../tipos";
import { Avatar, Carga, Hoja, Progreso, SinConexion, useAviso } from "../ui/comun";
import { RepartirItem } from "../ui/Reparto";
import { PropuestaDivision } from "./Division";
import Pagar, { guardarComprobante } from "./Pagar";
import { useAlTitulo, useRuta } from "./ruta";
import "../ui/menu.css";
import "./cliente.css";
import "../ui/marca.css";
import "../ui/esencia.css";

export type InfoMesa = {
  restaurante: { nombre: string; pide_codigo: boolean };
  marca: Marca;
  mesa: { numero: string };
  /** El QR era de otra mesa y el personal cambió la cuenta de lugar. */
  movida: boolean;
  cobro_a_banco: boolean;
  mesa_autonoma: boolean;
  formas: Formas;
  aviso: { slug: string; responsable: Responsable | null };
  sesion: Sesion | null;
  sesion_activa: boolean;
  puede_abrir: boolean;
  menu: Categoria[];
};

/** La marca de la visita anterior: así la espera ya se ve como el restaurante y no como cualquier app. */
function marcaGuardada(qr?: string) {
  try {
    return completar(JSON.parse(localStorage.getItem(`cc.marca.${qr}`)!).marca);
  } catch {
    return undefined;
  }
}

export default function Mesa() {
  const { qr, vista, ir } = useRuta();
  const aviso = useAviso();
  const [info, setInfo] = useState<InfoMesa | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sesion, setSesion] = useState<Sesion | null>(null);
  const [acepto, setAcepto] = useState<boolean>();
  const [previa] = useState(() => marcaGuardada(qr));

  const cargar = async () => {
    setError(null);
    try {
      const d = await api<InfoMesa>(`/api/mesas/${qr}`);
      d.marca = completar(d.marca ?? {});
      aplicarMarca(d.marca);
      try {
        localStorage.setItem(`cc.marca.${qr}`, JSON.stringify({ marca: d.marca }));
      } catch { /* sin espacio: la próxima espera se ve sin la marca */ }
      setInfo(d);
      setSesion(d.sesion);
    } catch (e) {
      setError(e instanceof ErrorApi ? e.message : "No pudimos cargar la mesa");
    }
  };
  useEffect(() => {
    cargar();
  }, [qr]);

  useLayoutEffect(() => {
    if (previa) aplicarMarca(previa);
  }, [previa]);
  useAlTitulo(vista);

  const conectado = useEventos(sesion ? `/api/sesiones/${sesion.id}/eventos` : null, (tipo, datos) => {
    if (tipo === "sesion.snapshot") setSesion((s) => (s && datos.version < s.version ? s : { ...datos, yo: s?.yo ?? datos.yo }));
    if (tipo === "menu.disponibilidad")
      setInfo((i) => i && { ...i, menu: i.menu.map((c) => ({ ...c, platillos: c.platillos.map((p) => (p.id === datos.platillo_id ? { ...p, disponible: datos.disponible } : p)) })) });
    if (tipo === "menu.marca") {
      aplicarMarca(datos);
      setInfo((i) => i && { ...i, marca: completar(datos) });
    }
    if (tipo === "menu.actualizado") cargar();
  });

  if (error) return <Pantalla><div className="vacio"><h1 className="display">No pudimos abrir la mesa</h1><p className="suave" role="alert">{error}</p><button className="btn btn-oscuro" onClick={cargar}>Reintentar</button></div></Pantalla>;
  if (!info) return <Pantalla marca={previa}><Carga marca={previa} /></Pantalla>;
  if (!sesion) return <Pantalla marca={info.marca} nombre={info.restaurante.nombre}><Unirse info={info} qr={qr} alUnirse={setSesion} /></Pantalla>;
  if (sesion.estado === "por_autorizar")
    return (
      <Pantalla marca={info.marca}>
        <div className="vacio">
          <div className="espera" aria-hidden><Carga marca={info.marca} /></div>
          <h1 className="display">Un momento…</h1>
          <p className="suave">Tu mesero está por abrir la {info.marca.textos.palabra_mesa.toLowerCase()}. Esta pantalla se actualiza sola.</p>
        </div>
      </Pantalla>
    );
  if (sesion.estado === "cerrada")
    return (
      <Pantalla marca={info.marca}>
        <div className="vacio">
          <h1 className="display">{info.marca.textos.gracias}</h1>
          <p className="suave">La cuenta quedó cerrada.</p>
        </div>
      </Pantalla>
    );

  return (
    <Pantalla marca={info.marca} nombre={info.restaurante.nombre}>
      <SinConexion conectado={conectado} />
      <Propuestas sesion={sesion} />
      <PropuestaDivision
        sesion={sesion}
        alResponder={(acepta, nueva) => {
          setSesion((s) => (s && nueva.version < s.version ? s : nueva));
          setAcepto(acepta);
          ir("pagar");
        }}
      />
      {(info.movida || sesion.mesa.numero !== info.mesa.numero) && (
        <p className="tarjeta-suave" role="status" aria-label="Cambio de mesa" style={{ margin: 0 }}>Tu {info.marca.textos.palabra_mesa.toLowerCase()} ahora es la <b>{sesion.mesa.numero}</b>. Tu cuenta es la misma.</p>
      )}
      {vista === "menu" && <Menu info={info} sesion={sesion} irCarrito={() => ir("carrito")} />}
      {vista === "carrito" && <Carrito info={info} sesion={sesion} volver={() => ir("menu")} irPagar={() => ir("pagar")} aviso={aviso} />}
      {vista === "pagar" && <Pagar info={info} sesion={sesion} acepto={acepto ?? sesion.division?.respuestas?.[sesion.yo ?? ""]} alCambiar={(nueva) => setSesion((s) => (s && nueva.version < s.version ? s : nueva))} irMenu={() => ir("menu")} irCuenta={() => ir("carrito")} />}
    </Pantalla>
  );
}

/** Saludo de un segundo con el logo, una vez por visita. No recibe toques: el menú ya se puede usar debajo. */
function Bienvenida({ marca, nombre }: { marca: Marca; nombre: string }) {
  const [primera] = useState(() => !sessionStorage.getItem("cc.saludo"));
  useEffect(() => sessionStorage.setItem("cc.saludo", "1"), []);
  if (!primera || (marca.estilo.bienvenida ?? "ninguna") === "ninguna") return null;
  return <div className="bienvenida" aria-hidden="true">{marca.logo_url ? <img src={marca.logo_url} alt="" /> : <span className="display">{nombre}</span>}</div>;
}

function Pantalla({ children, marca, nombre }: { children: React.ReactNode; marca?: Marca; nombre?: string }) {
  return (
    <main className={`cliente marca-raiz ${marca ? clasesDe(marca) : ""}`}>
      {marca && <FondoMarca marca={marca} />}
      {marca && nombre && <Bienvenida marca={marca} nombre={nombre} />}
      {children}
    </main>
  );
}

/* ---------------- Propuestas de reparto ---------------- */

function Propuestas({ sesion }: { sesion: Sesion }) {
  const aviso = useAviso();
  const [enviando, setEnviando] = useState(false);
  const yo = sesion.yo ?? "";
  const items = new Map(sesion.rondas.flatMap((r) => r.items).map((i) => [i.id, i]));
  const alias = (id: string) => sesion.comensales.find((c) => c.id === id)?.alias ?? "Alguien";
  const visibles = sesion.propuestas.filter((p) => p.propuesta_por === yo || p.por_aceptar.includes(yo));
  if (visibles.length === 0) return null;

  const responder = async (id: string, accion: "aceptar" | "rechazar", ok: string) => {
    setEnviando(true);
    try {
      await api(`/api/sesiones/${sesion.id}/propuestas/${id}/${accion}`, { method: "POST" });
      aviso(ok);
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo", true);
    } finally {
      setEnviando(false);
    }
  };

  return (
    <section className="pila propuestas" aria-label="Repartos por aceptar" aria-live="polite" style={{ ["--gap" as string]: "10px" }}>
      {visibles.map((p) => {
        const item = items.get(p.item_id);
        const hoy = item?.porciones.find((x) => x.comensal_id === yo)?.monto_centavos ?? 0;
        return p.propuesta_por === yo ? (
          <div key={p.id} className="tarjeta-suave fila">
            <span className="pequeno">Falta que {p.por_aceptar.map(alias).join(" y ")} acepte tu reparto de {item?.nombre}.</span>
            <button className="btn btn-contorno btn-chico" disabled={enviando} onClick={() => responder(p.id, "rechazar", "Retiraste tu propuesta")}>Retirar</button>
          </div>
        ) : (
          <div key={p.id} className="tarjeta pila" style={{ ["--gap" as string]: "10px" }}>
            <span>
              <b>{alias(p.propuesta_por)}</b> propone que pagues <b className="mono">{pesos(p.montos[yo] ?? 0)}</b> de {item?.nombre}
              {hoy > 0 && <span className="suave"> (hoy te tocan {pesos(hoy)})</span>}.
            </span>
            <span className="fila" style={{ justifyContent: "flex-start", gap: 8 }}>
              <button className="btn btn-oscuro btn-chico" disabled={enviando} onClick={() => responder(p.id, "aceptar", "Aceptaste el reparto")}>Aceptar</button>
              <button className="btn btn-contorno btn-chico" disabled={enviando} onClick={() => responder(p.id, "rechazar", "No aceptaste el reparto")}>No aceptar</button>
            </span>
          </div>
        );
      })}
    </section>
  );
}

/* ---------------- Unirse ---------------- */

function Unirse({ info, qr, alUnirse }: { info: InfoMesa; qr: string; alUnirse: (s: Sesion) => void }) {
  const [alias, setAlias] = useState(localStorage.getItem("cc.alias") ?? "");
  const [codigo, setCodigo] = useState("");
  const [enviando, setEnviando] = useState(false);
  const aviso = useAviso();
  const { marca } = info;
  const { responsable } = info.aviso;
  const bloqueada = !info.sesion_activa && !info.puede_abrir;

  const unirse = async (e: React.FormEvent) => {
    e.preventDefault();
    setEnviando(true);
    try {
      localStorage.setItem("cc.alias", alias.trim());
      alUnirse(await api<Sesion>(`/api/mesas/${qr}/unirse`, { method: "POST", json: { alias: alias.trim(), codigo: codigo || null } }));
    } catch (err) {
      aviso(err instanceof Error ? err.message : "No se pudo", true);
    } finally {
      setEnviando(false);
    }
  };

  return (
    <form className="unirse" onSubmit={unirse}>
      <div className="unirse-marca">
        {marca.logo_url ? <img src={marca.logo_url} alt={info.restaurante.nombre} className="logo" /> : <span className="mayus suave">{info.restaurante.nombre}</span>}
      </div>
      <div className="pila" style={{ ["--gap" as string]: "6px" }}>
        <span className="mesa-numero">{marca.textos.palabra_mesa} {info.mesa.numero}</span>
        <h1 className="display titulo-xl">{marca.textos.saludo}</h1>
        <p className="suave">Pidan juntos desde sus celulares y cada quien paga lo suyo.</p>
      </div>
      {bloqueada ? (
        <div className="tarjeta-suave">Pídele a tu mesero que abra la {marca.textos.palabra_mesa.toLowerCase()} para empezar.</div>
      ) : (
        <div className="pila">
          <label className="campo">
            <span>¿Cómo te llamamos?</span>
            <input className="entrada" value={alias} onChange={(e) => setAlias(e.target.value)} maxLength={40} placeholder="Tu nombre o apodo" autoComplete="given-name" required />
          </label>
          {info.restaurante.pide_codigo && info.sesion_activa && (
            <label className="campo">
              <span>Código de la mesa (te lo da tu mesero o alguien de la mesa)</span>
              <input className="entrada mono" value={codigo} onChange={(e) => setCodigo(e.target.value.replace(/\D/g, ""))} maxLength={4} inputMode="numeric" autoComplete="off" required />
            </label>
          )}
          <button className="btn btn-primario btn-bloque" disabled={enviando}>
            {info.sesion_activa ? "Unirme a la mesa" : "Abrir la mesa"}
          </button>
        </div>
      )}
      <p className="pequeno suave centro">
        {responsable
          ? `${responsable.nombre}, con domicilio en ${responsable.domicilio}, guarda tu nombre, lo que pides y tus pagos para llevar tu cuenta. Puedes usar un apodo. `
          : "Tu nombre lo ven tu mesa y el personal. Puedes usar un apodo. "}
        <a href={`/privacidad/${info.aviso.slug}`} target="_blank" rel="noreferrer">Aviso de privacidad</a>
      </p>
    </form>
  );
}

/* ---------------- Menú ---------------- */

function Menu({ info, sesion, irCarrito }: { info: InfoMesa; sesion: Sesion; irCarrito: () => void }) {
  const [activa, setActiva] = useState(info.menu[0]?.id);
  const [elegido, setElegido] = useState<Platillo | null>(null);
  const secciones = useRef<Record<string, HTMLElement | null>>({});
  const totalCarrito = sesion.carrito.reduce((a, i) => a + i.importe_centavos, 0);
  const piezas = sesion.carrito.reduce((a, i) => a + i.cantidad, 0);

  useEffect(() => {
    const obs = new IntersectionObserver(
      (entradas) => entradas.forEach((e) => e.isIntersecting && setActiva(e.target.getAttribute("data-id")!)),
      { rootMargin: "-40% 0px -55% 0px" },
    );
    Object.values(secciones.current).forEach((n) => n && obs.observe(n));
    return () => obs.disconnect();
  }, [info.menu]);

  return (
    <>
      {info.marca.portada_url && <div className="portada arriba" style={{ backgroundImage: `url("${info.marca.portada_url}")` }} role="img" aria-label={info.restaurante.nombre} />}
      <header className="barra-mesa">
        <span className="pequeno suave negrita">
          {info.marca.textos.palabra_mesa} {sesion.mesa.numero} · {info.restaurante.nombre}
          {sesion.codigo_corto && <span className="codigo-invitar">Código para invitar: <b className="mono">{sesion.codigo_corto}</b></span>}
        </span>
        <div className="avatares">
          {sesion.comensales.slice(0, 5).map((c) => (
            <Avatar key={c.id} nombre={c.alias} id={c.id} color={c.color} />
          ))}
        </div>
      </header>
      <section className="pila encabezado-menu" style={{ ["--gap" as string]: "4px" }}>
        {info.marca.logo_url && <img src={info.marca.logo_url} alt={info.restaurante.nombre} className="logo-menu" />}
        <h1 className="display titulo-xl">{info.marca.textos.saludo}</h1>
        <p className="suave">{info.marca.textos.subtitulo}</p>
      </section>
      <nav className="chips categorias" aria-label="Categorías">
        {info.menu.map((c) => (
          <button
            key={c.id}
            className="chip"
            aria-pressed={activa === c.id}
            onClick={() => secciones.current[c.id]?.scrollIntoView({ behavior: "smooth", block: "start" })}
          >
            {c.nombre}
          </button>
        ))}
      </nav>
      {info.menu.map((c) => (
        <section key={c.id} data-id={c.id} ref={(n) => { secciones.current[c.id] = n; }} className="seccion">
          <h2 className="display titulo-seccion">{c.nombre}</h2>
          <div className="pila">
            {c.platillos.map((p) => (
              <TarjetaPlatillo key={p.id} p={p} fotos={info.marca.mostrar_fotos ? info.marca.diseno.tarjetas : null} elegir={() => setElegido(p)} />
            ))}
          </div>
        </section>
      ))}
      {info.marca.textos.pie && <p className="pie-menu suave centro">{info.marca.textos.pie}</p>}
      <div style={{ height: 96 }} />
      {piezas > 0 && (
        <button className="carrito-flotante" onClick={irCarrito}>
          <span>
            {info.marca.textos.carrito} <span className="burbuja">{piezas}</span>
          </span>
          <span className="mono">{pesos(totalCarrito)}</span>
        </button>
      )}
      {piezas === 0 && sesion.rondas.length > 0 && (
        <button className="carrito-flotante oscuro" onClick={irCarrito}>
          <span>Ver la cuenta de la mesa</span>
          <span className="mono">{pesos(sesion.cuenta.saldo_centavos)}</span>
        </button>
      )}
      <AgregarPlatillo boton={info.marca.textos.agregar} platillo={elegido} sesion={sesion} cerrar={() => setElegido(null)} />
    </>
  );
}

const ANCHO_FOTO = { lista: "120px", compacta: "60px", cuadricula: "45vw", grande: "90vw" };

/** Pide la miniatura cuando alcanza. Las fotos de otros sitios se usan tal cual. */
function Foto({ url, tarjetas }: { url: string; tarjetas: keyof typeof ANCHO_FOTO }) {
  const propia = url.startsWith("/api/imagenes/");
  const chica = `${url}?ancho=320`;
  return <img src={propia ? chica : url} srcSet={propia ? `${chica} 320w, ${url} 1000w` : undefined} sizes={propia ? ANCHO_FOTO[tarjetas] : undefined} width={92} height={92} alt="" className="platillo-foto" loading="lazy" decoding="async" />;
}

function TarjetaPlatillo({ p, fotos, elegir }: { p: Platillo; fotos: Marca["diseno"]["tarjetas"] | null; elegir: () => void }) {
  return (
    <button className={`platillo${p.disponible ? "" : " agotado"}`} onClick={elegir} disabled={!p.disponible}>
      {fotos && (p.foto_url ? <Foto url={p.foto_url} tarjetas={fotos} /> : <span className="platillo-foto inicial display">{p.nombre.charAt(0)}</span>)}
      <span className="platillo-texto">
        <b>{p.nombre}</b>
        {p.descripcion && <span className="pequeno suave">{p.descripcion}</span>}
        <span className="fila">
          <span className="mono negrita">{pesos(p.precio_centavos)}</span>
          {p.disponible ? <span className="mas" aria-hidden>+</span> : <span className="etiqueta">Agotado</span>}
        </span>
      </span>
    </button>
  );
}

function AgregarPlatillo({ boton, platillo, sesion, cerrar }: { boton: string; platillo: Platillo | null; sesion: Sesion; cerrar: () => void }) {
  const [cantidad, setCantidad] = useState(1);
  const [notas, setNotas] = useState("");
  const [con, setCon] = useState<string[]>([]);
  const [enviando, setEnviando] = useState(false);
  const operacion = useRef(crearOperacion());
  const aviso = useAviso();
  useEffect(() => {
    operacion.current.terminar();
    setCantidad(1);
    setNotas("");
    setCon(sesion.yo ? [sesion.yo] : []);
  }, [platillo?.id]);
  if (!platillo) return null;
  const compartido = con.length > 1;
  const alternar = (id: string) => setCon((c) => (c.includes(id) ? (c.length > 1 ? c.filter((x) => x !== id) : c) : [...c, id]));

  const agregar = async () => {
    setEnviando(true);
    try {
      const participantes = compartido || con[0] !== sesion.yo ? con.map((id) => ({ comensal_id: id, partes: 1 })) : undefined;
      const alta = { platillo_id: platillo.id, cantidad, notas, participantes };
      await api(`/api/sesiones/${sesion.id}/items`, { method: "POST", json: { ...alta, cliente_item_id: operacion.current.idPara(alta) } });
      operacion.current.terminar();
      aviso(`${platillo.nombre} va al carrito de la mesa`);
      cerrar();
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo agregar", true);
    } finally {
      setEnviando(false);
    }
  };

  return (
    <Hoja abierta titulo={platillo.nombre} cerrar={cerrar}>
      <div className="pila" style={{ ["--gap" as string]: "18px" }}>
        <div className="pila" style={{ ["--gap" as string]: "4px" }}>
          <h2 className="display" style={{ fontSize: 32 }}>{platillo.nombre}</h2>
          {platillo.descripcion && <p className="suave" style={{ margin: 0 }}>{platillo.descripcion}</p>}
        </div>
        <div className="fila">
          <span className="negrita">Cantidad</span>
          <div className="contador">
            <button className="btn btn-contorno btn-redondo" onClick={() => setCantidad((c) => Math.max(1, c - 1))} aria-label="Menos">−</button>
            <span className="mono negrita">{cantidad}</span>
            <button className="btn btn-contorno btn-redondo" onClick={() => setCantidad((c) => Math.min(20, c + 1))} aria-label="Más">+</button>
          </div>
        </div>
        <div className="pila" style={{ ["--gap" as string]: "8px" }}>
          <span className="negrita">¿Para quién es?</span>
          <div className="chips" style={{ flexWrap: "wrap" }}>
            {sesion.comensales.map((c) => (
              <button key={c.id} className="chip chip-persona" aria-pressed={con.includes(c.id)} onClick={() => alternar(c.id)}>
                <Avatar nombre={c.alias} id={c.id} color={c.color} tam={22} /> {c.id === sesion.yo ? "Yo" : c.alias}
              </button>
            ))}
          </div>
          <span className="pequeno suave">
            {compartido ? `Se divide entre ${con.length}: ${pesos(Math.ceil((platillo.precio_centavos * cantidad) / con.length))} c/u aprox.` : "Toca a más personas para compartirlo."}
          </span>
        </div>
        <label className="campo">
          <span>Notas para cocina</span>
          <input className="entrada" value={notas} onChange={(e) => setNotas(e.target.value)} maxLength={200} placeholder="Sin cebolla, término medio…" />
        </label>
        <button className="btn btn-primario btn-bloque" onClick={agregar} disabled={enviando}>
          {boton} · <span className="mono">{pesos(platillo.precio_centavos * cantidad)}</span>
        </button>
      </div>
    </Hoja>
  );
}

/* ---------------- Carrito y cuenta ---------------- */

function quienes(item: Item, sesion: Sesion) {
  const nombres = item.porciones.map((p) => (p.comensal_id === sesion.yo ? "Tú" : sesion.comensales.find((c) => c.id === p.comensal_id)?.alias ?? "Alguien"));
  return item.porciones.length > 1 ? `Compartido · ${nombres.join(", ")}` : nombres[0] ?? "";
}

function Carrito({ info, sesion, volver, irPagar, aviso }: { info: InfoMesa; sesion: Sesion; volver: () => void; irPagar: () => void; aviso: (t: string, e?: boolean) => void }) {
  const [enviando, setEnviando] = useState(false);
  const [repartiendo, setRepartiendo] = useState<Item | null>(null);
  const total = sesion.carrito.reduce((a, i) => a + i.importe_centavos, 0);
  const rondas = [...sesion.rondas].reverse();
  const misPagos = sesion.pagos.filter((p) => p.pagador_id === sesion.yo && p.estado === "pagado");

  const cambiar = async (item: Item, cantidad: number) => {
    try {
      if (cantidad < 1) await api(`/api/sesiones/${sesion.id}/items/${item.id}`, { method: "DELETE" });
      else await api(`/api/sesiones/${sesion.id}/items/${item.id}`, { method: "PATCH", json: { cantidad } });
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo", true);
    }
  };

  const enviar = async () => {
    setEnviando(true);
    try {
      await api(`/api/sesiones/${sesion.id}/rondas`, { method: "POST", headers: { "If-Match": String(sesion.version) } });
      aviso("¡Listo! La ronda ya está en cocina");
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo enviar", true);
    } finally {
      setEnviando(false);
    }
  };

  const pedirCuenta = async () => {
    try {
      await api(`/api/sesiones/${sesion.id}/pedir-cuenta`, { method: "POST" });
      irPagar();
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo", true);
    }
  };

  return (
    <>
      <header className="barra-mesa">
        <button className="btn btn-fantasma" onClick={volver}>← Menú</button>
        <span className="pequeno suave negrita">{info.marca.textos.palabra_mesa} {sesion.mesa.numero}</span>
      </header>
      <h1 className="display titulo-l">{sesion.carrito.length === 0 && rondas.length > 0 ? "Cuenta de la mesa" : "Carrito de la mesa"}</h1>
      {sesion.carrito.length === 0 ? rondas.length === 0 && (
        <div className="tarjeta-suave suave">El carrito está vacío. Lo que agreguen aquí lo ven todos en la mesa.</div>
      ) : (
        <div className="tarjeta pila lista-items">
          {sesion.carrito.map((i) => (
            <div key={i.id} className="item-carrito">
              <div className="fila">
                <b>{i.nombre}</b>
                <span className="mono negrita">{pesos(i.importe_centavos)}</span>
              </div>
              <div className="fila">
                <span className="pequeno suave">
                  {quienes(i, sesion)}
                  {i.notas && ` · “${i.notas}”`}
                </span>
                <span className="contador chico">
                  <button className="btn btn-contorno btn-redondo" onClick={() => cambiar(i, i.cantidad - 1)} aria-label="Quitar uno">−</button>
                  <span className="mono">{i.cantidad}</span>
                  <button className="btn btn-contorno btn-redondo" onClick={() => cambiar(i, i.cantidad + 1)} aria-label="Agregar uno">+</button>
                </span>
              </div>
            </div>
          ))}
          <div className="fila total">
            <span className="negrita">Esta ronda</span>
            <span className="mono negrita">{pesos(total)}</span>
          </div>
        </div>
      )}
      {sesion.carrito.length > 0 && (
        <button className="btn btn-primario btn-bloque btn-fijo" onClick={enviar} disabled={enviando}>
          Enviar ronda a cocina
        </button>
      )}

      {rondas.length > 0 && (
        <section className="pila">
          <h2 className="mayus suave">Ya pedido</h2>
          {rondas.map((r) => (
            <div key={r.id} className="tarjeta-suave pila" style={{ ["--gap" as string]: "6px" }}>
              <div className="fila">
                <b>Ronda {r.numero}</b>
                <span className={`etiqueta ${r.estado === "listo" ? "exito" : r.estado === "entregado" ? "" : "aviso"}`}>
                  <span className="punto" />
                  {ESTADO_RONDA[r.estado]}
                </span>
              </div>
              {r.items.map((i) => (
                <div key={i.id} className={`fila pequeno${i.cancelado ? " tachado" : ""}`}>
                  <span>
                    {i.cantidad}× {i.nombre} <span className="suave">· {quienes(i, sesion)}</span>
                  </span>
                  <span className="fila" style={{ gap: 8 }}>
                    <span className="mono">{pesos(i.importe_centavos)}</span>
                    {!i.cancelado && sesion.comensales.length > 1 && (
                      <button className="btn btn-contorno btn-chico" onClick={() => setRepartiendo(i)} aria-label={`Repartir ${i.nombre}`}>Repartir</button>
                    )}
                  </span>
                </div>
              ))}
            </div>
          ))}
          <div className="tarjeta pila">
            <Progreso total={sesion.cuenta.consumo_centavos} pagado={sesion.cuenta.pagado_centavos} reservado={sesion.cuenta.reservado_centavos} />
            <button className="btn btn-oscuro btn-bloque" onClick={sesion.estado === "cuenta_pedida" ? irPagar : pedirCuenta} disabled={sesion.cuenta.saldo_centavos <= 0}>
              {sesion.cuenta.saldo_centavos <= 0 ? "Todo pagado" : sesion.estado === "cuenta_pedida" ? "Pagar mi parte" : "Pedir la cuenta y pagar"}
            </button>
            {misPagos.map((p) => (
              <div key={p.id} className="fila">
                <span className="pequeno">Tu pago de <b className="mono">{pesos(p.monto_consumo_centavos + p.propina_centavos)}</b></span>
                <button className="btn btn-contorno btn-chico" onClick={() => guardarComprobante(info, sesion, p.id).catch((e) => aviso(e instanceof Error ? e.message : "No se pudo guardar", true))}>Comprobante</button>
              </div>
            ))}
          </div>
        </section>
      )}
      {repartiendo && (
        <RepartirItem
          item={repartiendo}
          sesion={sesion}
          nota="Si a alguien le tocaría pagar más, primero se le pregunta."
          cerrar={() => setRepartiendo(null)}
          guardar={async (participantes) => {
            try {
              const r = await api<Sesion>(`/api/sesiones/${sesion.id}/items/${repartiendo.id}/participantes`, { method: "PUT", json: participantes });
              aviso(r.propuestas.some((p) => p.item_id === repartiendo.id) ? "Propuesta enviada; falta que la acepten" : "Reparto guardado");
              return true;
            } catch (e) {
              aviso(e instanceof Error ? e.message : "No se pudo repartir", true);
              return false;
            }
          }}
        />
      )}
    </>
  );
}
