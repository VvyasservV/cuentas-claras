import { useEffect, useRef, useState } from "react";
import { api, useEventos } from "../api";
import { cadaTanto } from "../eventos";
import type { Ticket } from "../impresion/escpos";
import { imprimirTicket } from "../impresion/impresora";
import { cancelacion, comanda, type TarjetaCocina } from "../impresion/tickets";
import { Hoja, SinConexion, useAviso } from "../ui/comun";
import { useNegocio } from "./contexto";

type Tarjeta = TarjetaCocina & { estado: "nuevo" | "preparando" | "listo"; sesion_id: string };

const COLUMNAS: { estado: Tarjeta["estado"]; titulo: string; accion?: string; siguiente?: string }[] = [
  { estado: "nuevo", titulo: "Nuevas", accion: "Empezar", siguiente: "preparando" },
  { estado: "preparando", titulo: "Preparando", accion: "Listo", siguiente: "listo" },
  { estado: "listo", titulo: "Para servir" },
];

const minutos = (desde: string, ahora: number) => Math.max(0, Math.floor((ahora - new Date(desde).getTime()) / 60000));

export default function Cocina() {
  const { config, impresora } = useNegocio();
  const aviso = useAviso();
  const [tarjetas, setTarjetas] = useState<Tarjeta[]>([]);
  const [ahora, setAhora] = useState(Date.now());
  const [agotados, setAgotados] = useState(false);
  const vistas = useRef<Set<string> | null>(null); // null hasta la primera carga
  const cambios = useRef(0);
  const cola = useRef<Promise<void>>(Promise.resolve());

  const enPapel = async (ticket: Ticket) => {
    try {
      await imprimirTicket(ticket, config.impresion.ancho_mm);
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo imprimir", true);
    }
  };
  const imprimir = (t: TarjetaCocina) => enPapel(comanda(t, config.impresion, config.marca.textos.palabra_mesa));
  // Solo si hay impresora directa: con el diálogo del navegador sería una ventana por pedido.
  const imprimeSola = config.impresion.comanda_automatica && impresora.conectada && impresora.metodo !== "navegador";

  /** Suena e imprime una vez por ronda, llegue por aviso o al recargar después de un corte. */
  const llego = (t: Tarjeta) => {
    if (vistas.current?.has(t.id)) return;
    vistas.current?.add(t.id);
    sonar();
    if (imprimeSola) imprimir(t);
  };
  const cargar = () =>
    (cola.current = cola.current.then(async () => {
      try {
        // Si algo cambió mientras se leía, la respuesta puede venir atrasada: se lee otra vez.
        for (let intento = 0; intento < 3; intento++) {
          const antes = cambios.current;
          const todas = await api<Tarjeta[]>("/api/cocina/rondas");
          if (antes !== cambios.current && intento < 2) continue;
          setTarjetas(todas);
          if (vistas.current) todas.filter((t) => t.estado === "nuevo").forEach(llego);
          vistas.current = new Set([...(vistas.current ?? []), ...todas.map((t) => t.id)]);
          return;
        }
      } catch {
        /* la franja de conexión ya lo dice; se vuelve a intentar solo */
      }
    }));
  useEffect(() => {
    cargar();
    const t = setInterval(() => setAhora(Date.now()), 15000);
    const dejar = cadaTanto(60000, cargar);
    return () => {
      clearInterval(t);
      dejar();
    };
  }, []);

  const conectado = useEventos("/api/cocina/eventos", (tipo, datos) => {
    cambios.current++;
    if (tipo === "ronda.nueva") {
      setTarjetas((ts) => [...ts.filter((t) => t.id !== datos.id), datos]);
      llego(datos);
    }
    if (tipo === "ronda.actualizada") {
      setTarjetas((ts) => ts.map((t) => (t.id === datos.id ? { ...t, estado: datos.estado } : t)).filter((t) => t.estado !== ("entregado" as string)));
    }
    if (tipo === "item.cancelado") {
      const t = tarjetas.find((x) => x.id === datos.ronda_id);
      const i = t?.items.find((x) => x.id === datos.item_id);
      if (!t || !i || i.cancelado) return;
      setTarjetas((ts) => ts.map((x) => (x.id === t.id ? { ...x, items: x.items.map((y) => (y.id === i.id ? { ...y, cancelado: true } : y)) } : x)));
      sonar(440);
      aviso(`Cancelado: ${i.cantidad}× ${i.nombre}, ${config.marca.textos.palabra_mesa.toLowerCase()} ${t.mesa}`, true);
      if (imprimeSola) enPapel(cancelacion(t, i, config.impresion, config.marca.textos.palabra_mesa));
    }
  }, cargar);

  const mover = async (t: Tarjeta, estado: string) => {
    try {
      const nueva = await api<Tarjeta>(`/api/cocina/rondas/${t.id}`, { method: "PATCH", json: { estado } });
      setTarjetas((ts) => ts.map((x) => (x.id === t.id ? { ...x, ...nueva } : x)));
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo", true);
    }
  };

  return (
    <div className="kds">
      <SinConexion conectado={conectado} />
      <header className="kds-encabezado">
        <div>
          <h1 className="display">Cocina</h1>
          <span className="suave pequeno">{tarjetas.length} {tarjetas.length === 1 ? "ronda activa" : "rondas activas"}</span>
        </div>
        <div className="fila" style={{ gap: 8 }}>
          <button className="btn btn-contorno btn-chico" onClick={() => setAgotados(true)}>Agotados</button>
        </div>
      </header>
      <div className="kds-columnas">
        {COLUMNAS.map((col) => {
          const lista = tarjetas.filter((t) => t.estado === col.estado);
          return (
            <section key={col.estado} className={`kds-columna ${col.estado}`}>
              <h2 className="fila">
                <span>{col.titulo}</span>
                <span className="kds-cuenta">{lista.length}</span>
              </h2>
              <div className="pila">
                {lista.map((t) => {
                  const m = minutos(t.enviada_en, ahora);
                  const todoCancelado = t.items.length > 0 && t.items.every((i) => i.cancelado);
                  return (
                    <article key={t.id} className={`comanda${m >= 20 ? " tarde" : m >= 10 ? " atento" : ""}`}>
                      <header className="fila">
                        <span className="comanda-mesa">{config.marca.textos.palabra_mesa} {t.mesa}</span>
                        <span className="comanda-tiempo mono">{m} min</span>
                      </header>
                      <span className="pequeno suave">Ronda {t.numero}{todoCancelado && " · cancelada, no la prepares"}</span>
                      <ul>
                        {t.items.map((i) => (
                          <li key={i.id} className={i.cancelado ? "cancelado" : ""}>
                            <span className="cant mono">{i.cantidad}</span>
                            <span>
                              {i.nombre}
                              {i.notas && <em>{i.notas}</em>}
                            </span>
                          </li>
                        ))}
                      </ul>
                      <footer className="fila">
                        <button className="btn btn-fantasma btn-chico" onClick={() => imprimir(t)} aria-label="Imprimir comanda">Imprimir</button>
                        {!todoCancelado && col.estado !== "nuevo" && (
                          <button className="btn btn-fantasma btn-chico" onClick={() => mover(t, col.estado === "listo" ? "preparando" : "nuevo")}>Regresar</button>
                        )}
                        {todoCancelado && <button className="btn btn-contorno btn-chico" onClick={() => mover(t, "entregado")}>Enterado</button>}
                        {!todoCancelado && col.accion && (
                          <button className="btn btn-primario btn-chico" onClick={() => mover(t, col.siguiente!)}>
                            {col.accion}
                          </button>
                        )}
                      </footer>
                    </article>
                  );
                })}
                {lista.length === 0 && <div className="kds-vacio">Nada por aquí</div>}
              </div>
            </section>
          );
        })}
      </div>
      <Agotados abierta={agotados} cerrar={() => setAgotados(false)} />
    </div>
  );
}

function Agotados({ abierta, cerrar }: { abierta: boolean; cerrar: () => void }) {
  const [platillos, setPlatillos] = useState<{ id: string; nombre: string; disponible: boolean }[]>([]);
  const aviso = useAviso();
  useEffect(() => {
    if (abierta) api<typeof platillos>("/api/cocina/platillos").then(setPlatillos);
  }, [abierta]);
  const alternar = async (id: string, disponible: boolean) => {
    try {
      await api(`/api/cocina/platillos/${id}/disponible`, { method: "PATCH", json: { disponible } });
      setPlatillos((ps) => ps.map((p) => (p.id === id ? { ...p, disponible } : p)));
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo", true);
    }
  };
  return (
    <Hoja abierta={abierta} cerrar={cerrar} titulo="Agotados">
      <h2 className="display" style={{ fontSize: 30 }}>¿Qué se acabó?</h2>
      <p className="suave pequeno">Lo que apagues deja de aparecer para pedir en todas las mesas al instante.</p>
      <div className="pila" style={{ ["--gap" as string]: "6px" }}>
        {platillos.map((p) => (
          <label key={p.id} className="interruptor-fila">
            <span>{p.nombre}</span>
            <input type="checkbox" role="switch" checked={p.disponible} onChange={(e) => alternar(p.id, e.target.checked)} />
          </label>
        ))}
      </div>
    </Hoja>
  );
}

function sonar(tono = 880) {
  try {
    const ctx = new AudioContext();
    const o = ctx.createOscillator();
    const g = ctx.createGain();
    o.frequency.value = tono;
    g.gain.setValueAtTime(0.0001, ctx.currentTime);
    g.gain.exponentialRampToValueAtTime(0.25, ctx.currentTime + 0.02);
    g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + 0.5);
    o.connect(g).connect(ctx.destination);
    o.start();
    o.stop(ctx.currentTime + 0.5);
  } catch {
    /* sin audio no pasa nada */
  }
}
