import { useEffect, useState } from "react";
import { api, useEventos } from "../api";
import { pesos } from "../dinero";
import { imprimirTicket } from "../impresion/impresora";
import { cuenta } from "../impresion/tickets";
import { ESTADO_RONDA, type Sesion } from "../tipos";
import { Avatar, Progreso, useAviso } from "../ui/comun";
import { useNegocio } from "./contexto";

type MesaPiso = { id: string; numero: string; estado: "libre" | "por_autorizar" | "abierta" | "cuenta_pedida"; sesion: Sesion | null };

const ETIQUETA: Record<MesaPiso["estado"], string> = { libre: "Libre", por_autorizar: "Por abrir", abierta: "Ocupada", cuenta_pedida: "Pidió la cuenta" };

export default function Mesero() {
  const { config } = useNegocio();
  const aviso = useAviso();
  const [mesas, setMesas] = useState<MesaPiso[]>([]);
  const [elegida, setElegida] = useState<string | null>(null);
  const [filtro, setFiltro] = useState<"todas" | "atencion">("todas");

  const cargar = async () => setMesas(await api<MesaPiso[]>("/api/mesero/mesas"));
  useEffect(() => {
    cargar();
  }, []);
  useEventos("/api/mesero/eventos", (tipo) => {
    if (tipo.startsWith("sesion.") || tipo.startsWith("ronda.")) cargar();
  });

  const mesa = mesas.find((m) => m.id === elegida) ?? null;
  const atencion = (m: MesaPiso) => m.estado === "cuenta_pedida" || m.estado === "por_autorizar" || !!m.sesion?.rondas.some((r) => r.estado === "listo");
  const visibles = filtro === "atencion" ? mesas.filter(atencion) : mesas;
  const ocupadas = mesas.filter((m) => m.estado !== "libre").length;
  const porCobrar = mesas.reduce((a, m) => a + (m.sesion?.cuenta.saldo_centavos ?? 0), 0);

  return (
    <div className={`piso${mesa ? " con-detalle" : ""}`}>
      <div className="piso-principal">
        <header className="piso-encabezado">
          <div>
            <h1 className="display">Mesas</h1>
            <span className="suave pequeno">
              {ocupadas} de {mesas.length} ocupadas · <span className="mono">{pesos(porCobrar)}</span> por cobrar
            </span>
          </div>
          <div className="chips">
            <button className="chip" aria-pressed={filtro === "todas"} onClick={() => setFiltro("todas")}>Todas</button>
            <button className="chip" aria-pressed={filtro === "atencion"} onClick={() => setFiltro("atencion")}>
              Necesitan atención · {mesas.filter(atencion).length}
            </button>
          </div>
        </header>
        <div className="mesas-rejilla">
          {visibles.map((m) => {
            const s = m.sesion;
            const listas = s?.rondas.filter((r) => r.estado === "listo").length ?? 0;
            return (
              <button key={m.id} className={`mesa-tarjeta ${m.estado}${elegida === m.id ? " elegida" : ""}`} onClick={() => setElegida(m.id)}>
                <div className="fila">
                  <span className="mesa-num display">{m.numero}</span>
                  <span className={`etiqueta ${m.estado === "cuenta_pedida" ? "acento" : m.estado === "abierta" ? "exito" : m.estado === "por_autorizar" ? "aviso" : ""}`}>
                    {ETIQUETA[m.estado]}
                  </span>
                </div>
                {s ? (
                  <>
                    <div className="avatares">
                      {s.comensales.slice(0, 6).map((c) => (
                        <Avatar key={c.id} nombre={c.alias} id={c.id} color={c.color} tam={26} />
                      ))}
                    </div>
                    <div className="fila pequeno">
                      <span className="suave">Por cobrar</span>
                      <b className="mono">{pesos(s.cuenta.saldo_centavos)}</b>
                    </div>
                    <div className="barra fina">
                      <i style={{ width: `${s.cuenta.consumo_centavos ? (s.cuenta.pagado_centavos / s.cuenta.consumo_centavos) * 100 : 0}%` }} />
                    </div>
                    {listas > 0 && <span className="aviso-listo">{listas === 1 ? "1 ronda lista para servir" : `${listas} rondas listas`}</span>}
                  </>
                ) : (
                  <span className="suave pequeno">Toca para abrirla</span>
                )}
              </button>
            );
          })}
        </div>
      </div>
      {mesa && <Detalle mesa={mesa} cerrar={() => setElegida(null)} recargar={cargar} palabraMesa={config.marca.textos.palabra_mesa} aviso={aviso} />}
    </div>
  );
}

function Detalle({ mesa, cerrar, recargar, palabraMesa, aviso }: { mesa: MesaPiso; cerrar: () => void; recargar: () => Promise<void>; palabraMesa: string; aviso: (t: string, e?: boolean) => void }) {
  const { config } = useNegocio();
  const s = mesa.sesion;
  const [sinTel, setSinTel] = useState("");

  const accion = async (ruta: string, cuerpo?: unknown, ok?: string) => {
    try {
      await api(ruta, { method: "POST", json: cuerpo ?? {} });
      if (ok) aviso(ok);
      await recargar();
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo", true);
    }
  };

  const imprimirCuenta = async () => {
    if (!s) return;
    try {
      const tk = cuenta(
        {
          restaurante: config.restaurante.nombre,
          mesa: mesa.numero,
          palabraMesa,
          items: s.rondas.flatMap((r) => r.items),
          consumo_centavos: s.cuenta.consumo_centavos,
          pagado_centavos: s.cuenta.pagado_centavos,
          saldo_centavos: s.cuenta.saldo_centavos,
          propinas: config.marca.propinas,
        },
        config.impresion,
        true,
      );
      await imprimirTicket(tk, config.impresion.ancho_mm);
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo imprimir", true);
    }
  };

  const cerrarMesa = async () => {
    if (!s) return;
    let motivo: string | undefined;
    if (s.cuenta.saldo_centavos > 0) {
      const r = window.prompt(`Quedan ${pesos(s.cuenta.saldo_centavos)} sin pagar. ¿Por qué se cierra así?`);
      if (!r) return;
      motivo = r;
    }
    await accion(`/api/mesero/sesiones/${s.id}/cerrar`, { motivo }, `${palabraMesa} ${mesa.numero} cerrada`);
    cerrar();
  };

  return (
    <aside className="detalle-mesa" aria-label={`Detalle de ${palabraMesa} ${mesa.numero}`}>
      <header className="fila">
        <div>
          <span className="mayus suave">{palabraMesa}</span>
          <h2 className="display" style={{ fontSize: 48 }}>{mesa.numero}</h2>
        </div>
        <button className="btn btn-fantasma btn-redondo" onClick={cerrar} aria-label="Cerrar detalle">×</button>
      </header>
      {!s ? (
        <div className="pila">
          <p className="suave">Mesa libre. Ábrela si los clientes no van a usar su celular, o deja que ellos la abran al escanear el QR.</p>
          <button className="btn btn-oscuro btn-bloque" onClick={() => accion(`/api/mesero/mesas/${mesa.id}/abrir`, undefined, "Mesa abierta")}>Abrir mesa</button>
        </div>
      ) : (
        <div className="pila" style={{ ["--gap" as string]: "18px" }}>
          {s.estado === "por_autorizar" && (
            <button className="btn btn-primario btn-bloque" onClick={() => accion(`/api/mesero/mesas/${mesa.id}/abrir`, undefined, "Mesa autorizada")}>
              Autorizar mesa
            </button>
          )}
          {s.codigo_corto && (
            <div className="tarjeta-suave fila">
              <span className="pequeno suave">Código para unirse</span>
              <b className="mono" style={{ fontSize: 22, letterSpacing: "0.2em" }}>{s.codigo_corto}</b>
            </div>
          )}
          <Progreso total={s.cuenta.consumo_centavos} pagado={s.cuenta.pagado_centavos} reservado={s.cuenta.reservado_centavos} />
          <section className="pila" style={{ ["--gap" as string]: "8px" }}>
            <h3 className="mayus suave">Comensales</h3>
            {s.comensales.map((c) => {
              const f = s.cuenta.por_comensal[c.id];
              return (
                <div key={c.id} className="fila">
                  <span className="fila" style={{ gap: 10 }}>
                    <Avatar nombre={c.alias} id={c.id} color={c.color} tam={28} />
                    {c.alias}
                    {c.sin_telefono && <span className="etiqueta">sin celular</span>}
                  </span>
                  <span className="pequeno mono">
                    {f ? (f.pendiente_centavos <= 0 && f.consumo_centavos > 0 ? <span className="etiqueta exito">Pagó</span> : pesos(f.pendiente_centavos)) : "—"}
                  </span>
                </div>
              );
            })}
            <form
              className="fila"
              onSubmit={(e) => {
                e.preventDefault();
                if (sinTel.trim()) accion(`/api/mesero/sesiones/${s.id}/comensales`, { alias: sinTel.trim() }, "Agregado").then(() => setSinTel(""));
              }}
            >
              <input className="entrada" placeholder="Agregar persona sin celular" value={sinTel} onChange={(e) => setSinTel(e.target.value)} maxLength={40} />
              <button className="btn btn-contorno btn-chico">Agregar</button>
            </form>
          </section>
          <section className="pila" style={{ ["--gap" as string]: "8px" }}>
            <h3 className="mayus suave">Rondas</h3>
            {s.rondas.length === 0 && <p className="suave pequeno">Aún no piden nada.</p>}
            {[...s.rondas].reverse().map((r) => (
              <div key={r.id} className="tarjeta pila" style={{ ["--gap" as string]: "6px", padding: 14 }}>
                <div className="fila">
                  <b>Ronda {r.numero}</b>
                  <span className={`etiqueta ${r.estado === "listo" ? "exito" : r.estado === "entregado" ? "" : "aviso"}`}>{ESTADO_RONDA[r.estado]}</span>
                </div>
                {r.items.map((i) => (
                  <div key={i.id} className={`fila pequeno${i.cancelado ? " tachado" : ""}`}>
                    <span>{i.cantidad}× {i.nombre}</span>
                    <span className="mono">{pesos(i.importe_centavos)}</span>
                  </div>
                ))}
                {r.estado === "listo" && (
                  <button className="btn btn-primario btn-chico" onClick={() => accion(`/api/mesero/rondas/${r.id}/entregar`, undefined, "Ronda entregada")}>
                    Marcar como entregada
                  </button>
                )}
              </div>
            ))}
          </section>
          <div className="detalle-acciones">
            <button className="btn btn-contorno" onClick={imprimirCuenta} disabled={s.rondas.length === 0}>Imprimir cuenta</button>
            <button className="btn btn-oscuro" onClick={cerrarMesa}>Cerrar mesa</button>
          </div>
        </div>
      )}
    </aside>
  );
}
