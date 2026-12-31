import { useEffect, useMemo, useRef, useState } from "react";
import QRCode from "qrcode";
import { useParams } from "react-router-dom";
import { api, ErrorApi, useEventos } from "../api";
import { aCentavos, pesos } from "../dinero";
import { crearOperacion } from "../operacion";
import { aplicarMarca, clasesDe, completar, type Marca } from "../tema";
import { Celebracion, FondoMarca } from "../ui/marca";
import { ESTADO_RONDA, type Categoria, type Item, type PagoResumen, type Platillo, type Sesion } from "../tipos";
import { Avatar, Hoja, Progreso, SinConexion, useAviso } from "../ui/comun";
import { EntreCuantos, RepartirItem, textoDivision } from "../ui/Reparto";
import "./cliente.css";

type InfoMesa = {
  restaurante: { nombre: string; pide_codigo: boolean };
  marca: Marca;
  mesa: { numero: string };
  sesion: Sesion | null;
  sesion_activa: boolean;
  puede_abrir: boolean;
  menu: Categoria[];
};

type Vista = "menu" | "carrito" | "pagar";

export default function Mesa() {
  const { qr = "" } = useParams();
  const aviso = useAviso();
  const [info, setInfo] = useState<InfoMesa | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sesion, setSesion] = useState<Sesion | null>(null);
  const [vista, setVista] = useState<Vista>("menu");

  const cargar = async () => {
    try {
      const d = await api<InfoMesa>(`/api/mesas/${qr}`);
      d.marca = completar(d.marca ?? {});
      aplicarMarca(d.marca);
      setInfo(d);
      setSesion(d.sesion);
    } catch (e) {
      setError(e instanceof ErrorApi ? e.message : "No pudimos cargar la mesa");
    }
  };
  useEffect(() => {
    cargar();
  }, [qr]);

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

  if (error) return <Pantalla><div className="vacio"><h1 className="display">Uy.</h1><p className="suave">{error}</p></div></Pantalla>;
  if (!info) return <Pantalla><div className="cargando" aria-label="Cargando" /></Pantalla>;
  if (!sesion) return <Pantalla marca={info.marca}><Unirse info={info} qr={qr} alUnirse={setSesion} /></Pantalla>;
  if (sesion.estado === "por_autorizar")
    return (
      <Pantalla marca={info.marca}>
        <div className="vacio">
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
    <Pantalla marca={info.marca}>
      <SinConexion conectado={conectado} />
      <Propuestas sesion={sesion} />
      {vista === "menu" && <Menu info={info} sesion={sesion} irCarrito={() => setVista("carrito")} />}
      {vista === "carrito" && <Carrito info={info} sesion={sesion} volver={() => setVista("menu")} irPagar={() => setVista("pagar")} aviso={aviso} />}
      {vista === "pagar" && <Pagar info={info} sesion={sesion} volver={() => setVista("carrito")} />}
    </Pantalla>
  );
}

function Pantalla({ children, marca }: { children: React.ReactNode; marca?: Marca }) {
  return (
    <main className={`cliente marca-raiz ${marca ? clasesDe(marca) : ""}`}>
      {marca && <FondoMarca marca={marca} />}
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
        <p className="suave">Pidan juntos desde sus celulares y cada quien paga lo suyo con CoDi.</p>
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
          <button className="btn btn-primario btn-bloque" disabled={enviando || !alias.trim()}>
            {info.sesion_activa ? "Unirme a la mesa" : "Abrir la mesa"}
          </button>
        </div>
      )}
      <p className="pequeno suave centro">Sin descargar nada. Tu nombre solo lo ve tu mesa.</p>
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
              <TarjetaPlatillo key={p.id} p={p} fotos={info.marca.mostrar_fotos} elegir={() => setElegido(p)} />
            ))}
          </div>
        </section>
      ))}
      <div style={{ height: 96 }} />
      {piezas > 0 && (
        <button className="carrito-flotante" onClick={irCarrito}>
          <span>
            Ver carrito de la mesa <span className="burbuja">{piezas}</span>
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
      <AgregarPlatillo platillo={elegido} sesion={sesion} cerrar={() => setElegido(null)} />
    </>
  );
}

function TarjetaPlatillo({ p, fotos, elegir }: { p: Platillo; fotos: boolean; elegir: () => void }) {
  return (
    <button className={`platillo${p.disponible ? "" : " agotado"}`} onClick={elegir} disabled={!p.disponible}>
      {fotos && (p.foto_url ? <img src={p.foto_url} alt="" className="platillo-foto" loading="lazy" /> : <span className="platillo-foto inicial display">{p.nombre.charAt(0)}</span>)}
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

function AgregarPlatillo({ platillo, sesion, cerrar }: { platillo: Platillo | null; sesion: Sesion; cerrar: () => void }) {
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
          Agregar · <span className="mono">{pesos(platillo.precio_centavos * cantidad)}</span>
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
      <h1 className="display titulo-l">Carrito de la mesa</h1>
      {sesion.carrito.length === 0 ? (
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

/* ---------------- Pagar ---------------- */

type Opcion = "mis_platillos" | "dividir" | "toda_la_cuenta" | "otra_cantidad";
type Pago = PagoResumen;

function disponibles(sesion: Sesion) {
  let mio = 0;
  let total = 0;
  for (const r of sesion.rondas)
    for (const i of r.items)
      if (!i.cancelado)
        for (const p of i.porciones) {
          const d = p.monto_centavos - p.pagado_centavos - p.reservado_centavos;
          if (d <= 0) continue;
          total += d;
          if (p.comensal_id === sesion.yo) mio += d;
        }
  return { mio, total };
}

function Pagar({ info, sesion, volver }: { info: InfoMesa; sesion: Sesion; volver: () => void }) {
  const aviso = useAviso();
  const { mio, total } = disponibles(sesion);
  const deben = Object.values(sesion.cuenta.por_comensal).filter((c) => c.pendiente_centavos > 0).length || 1;
  const { division } = sesion;
  const [opcion, setOpcion] = useState<Opcion>(division ? "dividir" : mio > 0 ? "mis_platillos" : "dividir");
  const [personas, setPersonas] = useState(deben);
  const [otra, setOtra] = useState("");
  const [propina, setPropina] = useState<number>(info.marca.propinas.includes(10) ? 10 : info.marca.propinas[0] ?? 0);
  const [pago, setPago] = useState<Pago | null>(null);
  const [enviando, setEnviando] = useState(false);
  const llave = useRef(crypto.randomUUID());
  const saldoMio = sesion.yo ? sesion.cuenta.saldo_a_favor?.[sesion.yo] ?? 0 : 0;

  // Si recargó la página con un QR vigente, lo recuperamos en vez de pedir otro.
  const pendienteMio = sesion.pagos.find((p) => p.pagador_id === sesion.yo && p.metodo === "codi" && (p.estado === "pendiente" || p.estado === "creando_cobro"));
  useEffect(() => {
    if (!pago && pendienteMio) api<Pago>(`/api/sesiones/${sesion.id}/pagos/${pendienteMio.id}`).then(setPago).catch(() => {});
  }, [pendienteMio?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const montos: Record<Opcion, number> = {
    mis_platillos: mio,
    dividir: division ? division.cuota_centavos : Math.ceil(total / Math.max(1, personas)),
    toda_la_cuenta: total,
    otra_cantidad: Math.min(aCentavos(otra) ?? 0, total),
  };
  const consumo = montos[opcion];
  const montoPropina = Math.round((consumo * propina) / 100);

  // El estado real llega por el snapshot de la mesa (webhook de pey o barrido).
  // Un pago en revisión ya no viene en el snapshot: ese estado solo lo trae la respuesta al cancelar.
  const estadoReal = pago ? sesion.pagos.find((p) => p.id === pago.id)?.estado ?? pago.estado : null;
  const confirmado = estadoReal === "pagado";

  const pagar = async () => {
    setEnviando(true);
    try {
      const cuerpo = {
        opcion,
        personas: opcion === "dividir" ? personas : undefined,
        monto: opcion === "otra_cantidad" ? consumo : undefined,
        propina_porcentaje: propina,
      };
      setPago(await api<Pago>(`/api/sesiones/${sesion.id}/pagos`, { method: "POST", json: cuerpo, headers: { "Idempotency-Key": llave.current } }));
    } catch (e) {
      llave.current = crypto.randomUUID(); // el intento falló: el siguiente es otro intento
      aviso(e instanceof Error ? e.message : "No se pudo generar el cobro", true);
    } finally {
      setEnviando(false);
    }
  };

  const acordar = async (n: number) => {
    try {
      await api(`/api/sesiones/${sesion.id}/division`, { method: "POST", json: { personas: n } });
      return true;
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo cambiar", true);
      return false;
    }
  };

  const cancelar = async () => {
    if (!pago) return;
    try {
      // El servidor le pregunta a pey antes de cancelar: si ya se pagó, lo confirma.
      const r = await api<Pago>(`/api/sesiones/${sesion.id}/pagos/${pago.id}/cancelar`, { method: "POST" });
      if (r.estado === "pagado" || r.estado === "en_revision") {
        setPago(r);
        return;
      }
      setPago(null);
      llave.current = crypto.randomUUID();
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo cancelar", true);
    }
  };

  if (confirmado)
    return (
      <div className="exito-pago">
        <Celebracion marca={info.marca} />
        <div className="palomita" aria-hidden>✓</div>
        <h1 className="display titulo-xl">¡Listo!</h1>
        <p className="suave centro">Tu banco confirmó <b className="mono">{pesos(pago!.total_centavos)}</b>.</p>
        <div className="tarjeta" style={{ width: "100%" }}>
          <Progreso total={sesion.cuenta.consumo_centavos} pagado={sesion.cuenta.pagado_centavos} reservado={sesion.cuenta.reservado_centavos} />
        </div>
        {saldoMio > 0 && <p className="pequeno suave centro">Te quedaron <b className="mono">{pesos(saldoMio)}</b> a favor; el restaurante te los devuelve o los guarda como crédito.</p>}
        <p className="display" style={{ fontSize: 26 }}>{info.marca.textos.gracias}</p>
      </div>
    );

  if (pago && estadoReal === "en_revision")
    return (
      <div className="exito-pago">
        <h1 className="display titulo-l">Estamos revisando tu pago</h1>
        <p className="suave centro">No pudimos confirmarlo en automático y el restaurante ya lo ve. Si tu banco hizo el cargo, no vuelvas a pagar: avísale al mesero.</p>
        <button className="btn btn-contorno" onClick={() => setPago(null)}>Volver a la cuenta</button>
      </div>
    );

  if (pago) return <CobroCodi pago={pago} estado={estadoReal ?? pago.estado} sesion={sesion} cancelar={cancelar} />;

  const opciones: { id: Opcion; titulo: string; detalle: string }[] = [
    { id: "mis_platillos", titulo: "Mis platillos", detalle: "Lo que pediste más tu parte de lo compartido" },
    { id: "dividir", titulo: "Dividir entre todos", detalle: division ? textoDivision(division) : `Lo que falta entre ${personas} ${personas === 1 ? "persona" : "personas"}` },
    { id: "toda_la_cuenta", titulo: "Toda la cuenta", detalle: "Pagas lo que falta de la mesa" },
    { id: "otra_cantidad", titulo: "Otra cantidad", detalle: "Tú eliges cuánto" },
  ];

  return (
    <>
      <header className="barra-mesa">
        <button className="btn btn-fantasma" onClick={volver}>← Carrito</button>
        <span className="pequeno suave negrita">Cuenta · <span className="mono">{pesos(sesion.cuenta.consumo_centavos)}</span></span>
      </header>
      <h1 className="display titulo-l">¿Cómo quieres pagar?</h1>
      {saldoMio > 0 && <p className="etiqueta exito">Tienes {pesos(saldoMio)} a favor: pídele al mesero que lo aplique.</p>}
      <Progreso total={sesion.cuenta.consumo_centavos} pagado={sesion.cuenta.pagado_centavos} reservado={sesion.cuenta.reservado_centavos} />
      <div className="pila" role="radiogroup" aria-label="Forma de pagar" style={{ ["--gap" as string]: "10px" }}>
        {opciones.map((o) => (
          <div key={o.id} className={`opcion-pago${opcion === o.id ? " elegida" : ""}`} role="radio" aria-checked={opcion === o.id} tabIndex={0} onClick={() => setOpcion(o.id)} onKeyDown={(e) => e.key === " " && setOpcion(o.id)}>
            <span className="pila" style={{ ["--gap" as string]: "2px" }}>
              <b>{o.titulo}</b>
              <span className="pequeno suave">{o.detalle}</span>
              {o.id === "dividir" && opcion === "dividir" && (
                <span onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
                  <EntreCuantos division={division} personas={personas} setPersonas={setPersonas} acordar={acordar} />
                </span>
              )}
              {o.id === "otra_cantidad" && opcion === "otra_cantidad" && (
                <input className="entrada mono" inputMode="decimal" placeholder="$0.00" value={otra} onChange={(e) => setOtra(e.target.value)} onClick={(e) => e.stopPropagation()} autoFocus />
              )}
            </span>
            <span className="mono negrita monto">{o.id === "otra_cantidad" && !otra ? "—" : pesos(montos[o.id])}</span>
          </div>
        ))}
      </div>
      {info.marca.propinas.length > 0 && (
        <div className="pila" style={{ ["--gap" as string]: "8px" }}>
          <span className="pequeno suave negrita">Propina para el equipo</span>
          <div className="chips">
            {info.marca.propinas.map((p) => (
              <button key={p} className="chip" aria-pressed={propina === p} onClick={() => setPropina(p)}>
                {p === 0 ? "Sin propina" : `${p}%`}
              </button>
            ))}
          </div>
        </div>
      )}
      <div style={{ flex: 1 }} />
      <button className="btn btn-primario btn-bloque btn-fijo" onClick={pagar} disabled={enviando || consumo <= 0}>
        Pagar <span className="mono">{pesos(consumo + montoPropina)}</span> con CoDi
      </button>
    </>
  );
}

function useQr(pago: Pago) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    if (pago.qr_image) setSrc(pago.qr_image.startsWith("data:") ? pago.qr_image : `data:image/png;base64,${pago.qr_image}`);
    else if (pago.qr_string) QRCode.toDataURL(pago.qr_string, { margin: 1, width: 480, errorCorrectionLevel: "M" }).then(setSrc).catch(() => setSrc(null));
    else setSrc(null);
  }, [pago.qr_image, pago.qr_string]);
  return src;
}

function CobroCodi({ pago, estado, sesion, cancelar }: { pago: Pago; estado: string; sesion: Sesion; cancelar: () => void }) {
  const [ahora, setAhora] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setAhora(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const qr = useQr(pago);
  const restante = pago.expira_en ? Math.max(0, new Date(pago.expira_en).getTime() - ahora) : null;
  const vencido = estado === "expirado" || estado === "cancelado" || estado === "fallido" || restante === 0;
  const mm = restante !== null ? `${Math.floor(restante / 60000)}:${String(Math.floor((restante % 60000) / 1000)).padStart(2, "0")}` : "";
  const quien = useMemo(
    () =>
      sesion.comensales.map((c) => {
        const pagos = sesion.pagos.filter((p) => p.pagador_id === c.id);
        const pagado = pagos.filter((p) => p.estado === "pagado").reduce((a, p) => a + p.monto_consumo_centavos, 0);
        const pendiente = pagos.some((p) => p.estado === "pendiente");
        return { c, pagado, pendiente };
      }),
    [sesion],
  );
  return (
    <>
      <header className="barra-mesa">
        <button className="btn btn-fantasma" onClick={cancelar}>← Cambiar forma de pago</button>
        <span className="pequeno suave mono">Folio {pago.folio}</span>
      </header>
      <h1 className="display titulo-l">{vencido ? "Este QR ya venció" : "Escanea con tu banco"}</h1>
      <div className={`tarjeta qr-codi${vencido ? " vencido" : ""}`}>
        {qr ? <img src={qr} alt="Código QR de CoDi" /> : <div className="qr-vacio">Generando QR…</div>}
        <span className="mono monto-grande">{pesos(pago.total_centavos)}</span>
        <span className="pequeno suave">
          {pago.propina_centavos > 0 && <>Incluye {pesos(pago.propina_centavos)} de propina · </>}
          {vencido ? "ya no se puede pagar" : restante !== null && `vence en ${mm}`}
        </span>
        {vencido && <button className="btn btn-primario" onClick={cancelar}>Generar otro QR</button>}
      </div>
      <p className="pequeno suave centro">Abre la app de tu banco, entra a CoDi y escanea. Esta pantalla cambia sola cuando tu banco confirme.</p>
      <Progreso total={sesion.cuenta.consumo_centavos} pagado={sesion.cuenta.pagado_centavos} reservado={sesion.cuenta.reservado_centavos} />
      <div className="tarjeta pila" style={{ ["--gap" as string]: "10px" }}>
        {quien.map(({ c, pagado, pendiente }) => (
          <div key={c.id} className="fila">
            <span className="fila" style={{ gap: 10 }}>
              <Avatar nombre={c.alias} id={c.id} color={c.color} tam={26} />
              {c.id === sesion.yo ? `${c.alias} (tú)` : c.alias}
            </span>
            {pagado > 0 ? <span className="etiqueta exito">Pagó {pesos(pagado)}</span> : pendiente ? <span className="etiqueta aviso">Pagando…</span> : <span className="pequeno suave">Aún no</span>}
          </div>
        ))}
      </div>
    </>
  );
}
