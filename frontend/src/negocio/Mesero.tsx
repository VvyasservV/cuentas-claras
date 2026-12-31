import { useEffect, useRef, useState } from "react";
import { api, useEventos } from "../api";
import { aCentavos, pesos } from "../dinero";
import { agrupar, cadaTanto } from "../eventos";
import { imprimirTicket } from "../impresion/impresora";
import { cuenta } from "../impresion/tickets";
import { crearOperacion } from "../operacion";
import { ESTADO_RONDA, NOMBRE_METODO, type Item, type PagoResumen, type Sesion } from "../tipos";
import { Avatar, Progreso, SinConexion, useAviso } from "../ui/comun";
import { usePreguntar } from "../ui/Preguntar";
import { EntreCuantos, RepartirItem, textoDivision } from "../ui/Reparto";
import { useNegocio } from "./contexto";
import { QuierenPagar } from "./QuierenPagar";

type MesaPiso = { id: string; numero: string; estado: "libre" | "por_autorizar" | "abierta" | "cuenta_pedida"; sesion: Sesion | null; minutos_sin_movimiento: number | null };

const SIN_MOVIMIENTO_MIN = 120;
const ETIQUETA: Record<MesaPiso["estado"], string> = { libre: "Libre", por_autorizar: "Por abrir", abierta: "Ocupada", cuenta_pedida: "Pidió la cuenta" };

export default function Mesero() {
  const { config } = useNegocio();
  const aviso = useAviso();
  const preguntar = usePreguntar();
  const [mesas, setMesas] = useState<MesaPiso[]>([]);
  const [elegida, setElegida] = useState<string | null>(null);
  const [filtro, setFiltro] = useState<"todas" | "atencion">("todas");
  const [cerrada, setCerrada] = useState<{ id: string; numero: string } | null>(null);

  // Una lectura a la vez y en orden: una respuesta lenta no puede tapar a otra más nueva.
  const cola = useRef<Promise<void>>(Promise.resolve());
  const traer = (ids?: string[]) =>
    (cola.current = cola.current.then(async () => {
      try {
        const nuevas = await api<MesaPiso[]>(`/api/mesero/mesas${ids ? `?${ids.map((i) => `mesa=${i}`).join("&")}` : ""}`);
        // Una mesa creada con la pantalla abierta todavía no está en la lista: se agrega al final.
        setMesas((ms) => (ids ? [...ms.map((m) => nuevas.find((n) => n.id === m.id) ?? m), ...nuevas.filter((n) => !ms.some((m) => m.id === n.id))] : nuevas));
      } catch {
        /* la franja de conexión ya lo dice; se vuelve a intentar solo */
      }
    }));
  const cargar = () => traer();
  const cambios = useRef(agrupar<string>(300, traer));
  useEffect(() => {
    cargar();
    const dejar = cadaTanto(60000, cargar);
    return () => {
      dejar();
      cambios.current.cancelar();
    };
  }, []);
  const palabra = config.marca.textos.palabra_mesa;
  const conectado = useEventos("/api/mesero/eventos", (tipo, datos) => {
    cambios.current.agregar(...datos.mesas);
    const m = mesas.find((x) => x.id === datos.mesas[0]);
    if (m && tipo === "sesion.pagada") aviso(`${palabra} ${m.numero} pagada`);
    if (m && tipo === "sesion.cobro_pedido") aviso(`${palabra} ${m.numero} quiere pagar`);
  }, cargar);

  const mesa = mesas.find((m) => m.id === elegida) ?? null;
  const quieta = (m: MesaPiso) => (m.minutos_sin_movimiento ?? 0) >= SIN_MOVIMIENTO_MIN;
  const atencion = (m: MesaPiso) => m.estado === "cuenta_pedida" || m.estado === "por_autorizar" || !!m.sesion?.pagada_en || !!m.sesion?.solicitudes.length || quieta(m) || !!m.sesion?.codigo_bloqueado || !!m.sesion?.rondas.some((r) => r.estado === "listo");
  const visibles = filtro === "atencion" ? mesas.filter(atencion) : mesas;
  const ocupadas = mesas.filter((m) => m.estado !== "libre").length;
  const porCobrar = mesas.reduce((a, m) => a + (m.sesion?.cuenta.saldo_centavos ?? 0), 0);

  return (
    <div className={`piso${mesa ? " con-detalle" : ""}`}>
      <div className="piso-principal">
        <SinConexion conectado={conectado} />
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
        <QuierenPagar mesas={mesas} palabra={palabra} recargar={cargar} aviso={aviso} />
        <MesasPagadas
          mesas={mesas}
          palabra={palabra}
          cerrar={async (m, id) => {
            try {
              await api(`/api/mesero/sesiones/${id}/cerrar`, { method: "POST", json: {} });
              setCerrada({ id, numero: m.numero });
            } catch (e) {
              aviso(e instanceof Error ? e.message : "No se pudo cerrar", true);
            }
            await cargar();
          }}
        />
        {cerrada && (
          <div className="tarjeta-suave fila aviso-reabrir">
            <span className="pequeno">{config.marca.textos.palabra_mesa} {cerrada.numero} cerrada. ¿Fue un error?</span>
            <span className="fila" style={{ gap: 8 }}>
              <button
                className="btn btn-contorno btn-chico"
                onClick={() =>
                  preguntar({
                    titulo: `Reabrir ${config.marca.textos.palabra_mesa.toLowerCase()} ${cerrada.numero}`,
                    texto: "La cuenta vuelve como estaba. Se puede hasta 30 minutos después de cerrarla.",
                    campos: [{ nombre: "motivo", etiqueta: "Motivo", sugerencias: ["Se cerró por error", "Van a pedir algo más"] }],
                    boton: "Reabrir",
                    hacer: async (v) => {
                      await api(`/api/mesero/sesiones/${cerrada.id}/reabrir`, { method: "POST", json: v });
                      aviso("Mesa reabierta");
                      setCerrada(null);
                      await cargar();
                    },
                  })
                }
              >
                Reabrir
              </button>
              <button className="btn btn-fantasma btn-chico" onClick={() => setCerrada(null)} aria-label="Ocultar">×</button>
            </span>
          </div>
        )}
        <div className="mesas-rejilla">
          {visibles.map((m) => {
            const s = m.sesion;
            const listas = s?.rondas.filter((r) => r.estado === "listo").length ?? 0;
            return (
              <button key={m.id} className={`mesa-tarjeta ${m.estado}${elegida === m.id ? " elegida" : ""}`} onClick={() => setElegida(m.id)}>
                <div className="fila">
                  <span className="mesa-num display">{m.numero}</span>
                  <span className={`etiqueta ${s?.pagada_en ? "exito" : m.estado === "cuenta_pedida" ? "acento" : m.estado === "abierta" ? "exito" : m.estado === "por_autorizar" ? "aviso" : ""}`}>
                    {s?.pagada_en ? "Pagada" : ETIQUETA[m.estado]}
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
                    {quieta(m) && <span className="pequeno negrita">Sin movimiento hace {Math.floor(m.minutos_sin_movimiento! / 60)} h</span>}
                    {s.codigo_bloqueado && <span className="pequeno negrita">Intentaron adivinar el código</span>}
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
      {mesa && (
        <Detalle
          key={mesa.id}
          mesa={mesa}
          cerrar={() => setElegida(null)}
          alCerrarMesa={(id) => setCerrada({ id, numero: mesa.numero })}
          recargar={cargar}
          palabraMesa={config.marca.textos.palabra_mesa}
          aviso={aviso}
        />
      )}
    </div>
  );
}

/** Las mesas que ya no deben nada. El mesero confirma el cierre; si sobró dinero, primero lo resuelve el dueño. */
function MesasPagadas({ mesas, palabra, cerrar }: { mesas: MesaPiso[]; palabra: string; cerrar: (m: MesaPiso, sesion: string) => Promise<void> }) {
  const [cerrando, setCerrando] = useState<string | null>(null);
  const pagadas = mesas.filter((m) => m.sesion?.pagada_en);
  if (pagadas.length === 0) return null;
  return (
    <section className="pila mesas-pagadas" aria-label="Mesas pagadas" style={{ ["--gap" as string]: "8px" }}>
      {pagadas.map((m) => {
        const s = m.sesion!;
        const sobra = Object.entries(s.cuenta.saldo_a_favor ?? {}).filter(([, v]) => v > 0);
        return (
          <div key={m.id} className="tarjeta-suave fila">
            <span>
              <b>{palabra} {m.numero} pagada</b>
              <span className="pequeno suave bloque">
                {sobra.length
                  ? `Quedan ${sobra.map(([id, v]) => `${pesos(v)} a favor de ${s.comensales.find((c) => c.id === id)?.alias ?? "alguien"}`).join(" y ")}. El dueño lo resuelve en Pagos antes de cerrar.`
                  : `${pesos(s.cuenta.pagado_centavos)} de consumo, sin contar la propina`}
              </span>
            </span>
            {sobra.length === 0 && (
              <button
                className="btn btn-oscuro"
                aria-label={`Cerrar ${palabra.toLowerCase()} ${m.numero}`}
                disabled={cerrando === s.id}
                onClick={async () => {
                  setCerrando(s.id);
                  await cerrar(m, s.id);
                  setCerrando(null);
                }}
              >
                Cerrar
              </button>
            )}
          </div>
        );
      })}
    </section>
  );
}

type Aviso = (t: string, e?: boolean) => void;

function Detalle({ mesa, cerrar, alCerrarMesa, recargar, palabraMesa, aviso }: { mesa: MesaPiso; cerrar: () => void; alCerrarMesa: (id: string) => void; recargar: () => Promise<void>; palabraMesa: string; aviso: Aviso }) {
  const { config } = useNegocio();
  const preguntar = usePreguntar();
  const s = mesa.sesion;
  const [sinTel, setSinTel] = useState("");
  const [repartiendo, setRepartiendo] = useState<Item | null>(null);

  const accion = async (ruta: string, cuerpo?: unknown, ok?: string) => {
    try {
      await api(ruta, { method: "POST", json: cuerpo ?? {} });
      if (ok) aviso(ok);
      await recargar();
      return true;
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo", true);
      return false;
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
    const listo = () => {
      alCerrarMesa(s.id);
      cerrar();
    };
    const ruta = `/api/mesero/sesiones/${s.id}/cerrar`;
    if (s.cuenta.saldo_centavos <= 0) {
      if (await accion(ruta, {}, `${palabraMesa} ${mesa.numero} cerrada`)) listo();
      return;
    }
    preguntar({
      titulo: `Cerrar con ${pesos(s.cuenta.saldo_centavos)} sin pagar`,
      texto: `${palabraMesa} ${mesa.numero} queda cerrada y ese dinero ya no se cobra. El motivo queda registrado a tu nombre.`,
      campos: [{ nombre: "motivo", etiqueta: "Motivo", sugerencias: ["Se fueron sin pagar", "Cortesía de la casa", "Se cobró por fuera"] }],
      boton: "Cerrar sin cobrar",
      peligro: true,
      hacer: async (v) => {
        await api(ruta, { method: "POST", json: v });
        aviso(`${palabraMesa} ${mesa.numero} cerrada`);
        await recargar();
        listo();
      },
    });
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
          {config.ajustes.pide_codigo_sesion && s.codigo_corto && (
            <div className="tarjeta-suave pila" style={{ ["--gap" as string]: "6px" }}>
              <div className="fila">
                <span className="pequeno suave">Código para unirse</span>
                <b className="mono" style={{ fontSize: 22, letterSpacing: "0.2em" }}>{s.codigo_corto}</b>
              </div>
              {s.codigo_bloqueado && <span className="pequeno">Alguien falló 5 veces, así que nadie más puede unirse durante 10 minutos. Genera otro código para quitar el bloqueo.</span>}
              <button className={`btn btn-chico ${s.codigo_bloqueado ? "btn-oscuro" : "btn-contorno"}`} style={{ alignSelf: "flex-start" }} onClick={() => accion(`/api/mesero/sesiones/${s.id}/codigo`, undefined, "Código nuevo listo")}>Generar otro código</button>
            </div>
          )}
          {s.carrito.length > 0 && (
            <section className="tarjeta pila" style={{ ["--gap" as string]: "8px", padding: 14 }}>
              <div className="fila">
                <b>En el carrito, sin enviar</b>
                <span className="mono pequeno">{pesos(s.carrito.reduce((a, i) => a + i.importe_centavos, 0))}</span>
              </div>
              {s.carrito.map((i) => <span key={i.id} className="pequeno">{i.cantidad}× {i.nombre}{i.notas && ` (${i.notas})`}</span>)}
              <button className="btn btn-oscuro btn-chico" onClick={() => accion(`/api/mesero/sesiones/${s.id}/rondas`, undefined, "Ronda enviada a cocina")}>Enviar a cocina</button>
            </section>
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
                    {(s.cuenta.saldo_a_favor?.[c.id] ?? 0) > 0 && <span className="etiqueta acento">{pesos(s.cuenta.saldo_a_favor[c.id])} a favor</span>}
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
          <QrPendientes sesion={s} recargar={recargar} aviso={aviso} />
          {s.cuenta.saldo_centavos > 0 && <Cobrar key={s.id} sesion={s} recargar={recargar} aviso={aviso} />}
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
                    <span className="fila" style={{ gap: 8 }}>
                      <span className="mono">{pesos(i.importe_centavos)}</span>
                      {!i.cancelado && s.comensales.length > 1 && (
                        <button className="btn btn-fantasma btn-chico" onClick={() => setRepartiendo(i)}>Repartir</button>
                      )}
                      {!i.cancelado && (
                        <button
                          className="btn btn-fantasma btn-chico enlace-peligro"
                          onClick={() => {
                            const pagado = i.porciones.reduce((a, p) => a + p.pagado_centavos, 0);
                            preguntar({
                              titulo: `Cancelar ${i.cantidad}× ${i.nombre}`,
                              texto: `${pesos(i.importe_centavos)} salen de la cuenta y se avisa a cocina.${pagado > 0 ? ` Ya se pagaron ${pesos(pagado)}: quedan como saldo a favor de quien los pagó.` : ""}`,
                              campos: [{ nombre: "motivo", etiqueta: "Motivo", sugerencias: ["Se agotó", "Se pidió por error", "Cambió de opinión", "Tardó mucho"] }],
                              boton: "Cancelar platillo",
                              peligro: true,
                              hacer: async (v) => {
                                await api(`/api/mesero/items/${i.id}/cancelar`, { method: "POST", json: v });
                                aviso("Platillo cancelado");
                                await recargar();
                              },
                            });
                          }}
                        >
                          Cancelar
                        </button>
                      )}
                    </span>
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
          {repartiendo && (
            <RepartirItem
              item={repartiendo}
              sesion={s}
              nota="Se aplica de inmediato."
              cerrar={() => setRepartiendo(null)}
              guardar={async (participantes) => {
                try {
                  await api(`/api/mesero/sesiones/${s.id}/items/${repartiendo.id}/participantes`, { method: "PUT", json: participantes });
                  aviso("Reparto guardado");
                  await recargar();
                  return true;
                } catch (e) {
                  aviso(e instanceof Error ? e.message : "No se pudo repartir", true);
                  return false;
                }
              }}
            />
          )}
        </div>
      )}
    </aside>
  );
}


const RESULTADO_CANCELAR: Partial<Record<PagoResumen["estado"], string>> = {
  cancelado: "Cobro cancelado",
  pagado: "No se canceló: el banco ya confirmó ese pago",
  en_revision: "No se canceló: entró un pago por otro monto y lo revisa el dueño",
};

function QrPendientes({ sesion, recargar, aviso }: { sesion: Sesion; recargar: () => Promise<void>; aviso: Aviso }) {
  const alias = (id: string | null) => sesion.comensales.find((c) => c.id === id)?.alias ?? "Alguien";
  const preguntar = usePreguntar();
  const cancelar = (p: Sesion["pagos"][number]) =>
    preguntar({
      titulo: `Cancelar el cobro de ${alias(p.pagador_id)}`,
      texto: `Son ${pesos(p.monto_consumo_centavos + p.propina_centavos)}. Antes se revisa con el banco: si ya se pagó, no se cancela.`,
      campos: [{ nombre: "motivo", etiqueta: "Motivo", sugerencias: ["Va a pagar en efectivo", "Va a pagar con tarjeta", "Su banco no lo leyó"] }],
      boton: "Cancelar cobro",
      peligro: true,
      hacer: async (v) => {
        const r = await api<PagoResumen>(`/api/mesero/pagos/${p.id}/cancelar`, { method: "POST", json: v, limite: 20_000 });
        aviso(RESULTADO_CANCELAR[r.estado] ?? "Ese cobro ya no estaba activo", r.estado === "en_revision");
        await recargar();
      },
    });
  const pendientes = sesion.pagos.filter((p) => p.metodo === "codi" && (p.estado === "pendiente" || p.estado === "creando_cobro"));
  if (pendientes.length === 0) return null;
  return (
    <section className="pila" style={{ ["--gap" as string]: "8px" }}>
      <h3 className="mayus suave">Pagando con CoDi</h3>
      {pendientes.map((p) => (
        <div key={p.id} className="fila tarjeta-suave">
          <span className="pequeno">
            {alias(p.pagador_id)} · <span className="mono">{pesos(p.monto_consumo_centavos + p.propina_centavos)}</span>
          </span>
          <button
            className="btn btn-contorno btn-chico"
            disabled={p.estado !== "pendiente"}
            onClick={() => cancelar(p)}
          >
            Cancelar cobro
          </button>
        </div>
      ))}
    </section>
  );
}

type Metodo = "efectivo" | "terminal" | "spei" | "saldo";
type OpcionCobro = "mis_platillos" | "dividir" | "toda_la_cuenta" | "otra_cantidad";

/** Cobro en efectivo, terminal, transferencia o saldo a favor. El monto final lo calcula el servidor. */
function Cobrar({ sesion, recargar, aviso }: { sesion: Sesion; recargar: () => Promise<void>; aviso: Aviso }) {
  const { config } = useNegocio();
  const conDeuda = sesion.comensales.filter((c) => (sesion.cuenta.por_comensal[c.id]?.pendiente_centavos ?? 0) > 0);
  const [pagador, setPagador] = useState(conDeuda[0]?.id ?? sesion.comensales[0]?.id ?? "");
  const [beneficiario, setBeneficiario] = useState("");
  const [opcion, setOpcion] = useState<OpcionCobro>("mis_platillos");
  const [metodo, setMetodo] = useState<Metodo>("efectivo");
  const [personas, setPersonas] = useState(Math.max(1, conDeuda.length));
  const [otra, setOtra] = useState("");
  const [propina, setPropina] = useState<number>(config.marca.propinas.includes(10) ? 10 : config.marca.propinas[0] ?? 0);
  const [referencia, setReferencia] = useState("");
  const [enviando, setEnviando] = useState(false);
  const operacion = useRef(crearOperacion());
  const pideFolio = metodo === "terminal" || metodo === "spei";
  const saldo = sesion.cuenta.saldo_a_favor?.[pagador] ?? 0;
  // Quien ya no debe deja de estar elegido, para que el siguiente cobro no salga a su nombre.
  const debe = conDeuda.some((c) => c.id === pagador);
  useEffect(() => {
    if (!debe && conDeuda[0]) {
      setPagador(conDeuda[0].id);
      setBeneficiario("");
    }
  }, [debe]); // eslint-disable-line react-hooks/exhaustive-deps

  const acordar = async (n: number) => {
    try {
      await api(`/api/mesero/sesiones/${sesion.id}/division`, { method: "POST", json: { personas: n } });
      await recargar();
      return true;
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo cambiar", true);
      return false;
    }
  };

  const cobrar = async () => {
    setEnviando(true);
    try {
      const cobro = {
        metodo,
        opcion,
        pagador_id: pagador,
        beneficiario_id: opcion === "mis_platillos" ? beneficiario || null : null,
        personas: opcion === "dividir" ? personas : null,
        monto: opcion === "otra_cantidad" ? aCentavos(otra) : null,
        propina_porcentaje: metodo === "saldo" ? null : propina,
        referencia: pideFolio ? referencia.trim() : null,
      };
      const r = await api<{ pago: PagoResumen; nuevo: boolean }>(`/api/mesero/sesiones/${sesion.id}/pagos`, {
        method: "POST",
        json: { ...cobro, operacion_id: operacion.current.idPara(cobro) },
      });
      aviso(r.nuevo ? `Cobrado ${pesos(r.pago.total_centavos)} (${NOMBRE_METODO[metodo].toLowerCase()})` : `Ese cobro de ${pesos(r.pago.total_centavos)} ya estaba registrado`);
      operacion.current.terminar();
      setReferencia("");
      setOtra("");
      await recargar();
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo cobrar", true);
      recargar().catch(() => {}); // si el cobro sí entró y solo se perdió la respuesta, que se vea en la cuenta
    } finally {
      setEnviando(false);
    }
  };

  const opciones: [OpcionCobro, string][] = [["mis_platillos", "Lo suyo"], ["dividir", "Dividir"], ["toda_la_cuenta", "Todo"], ["otra_cantidad", "Otra cantidad"]];
  const metodos: [Metodo, string][] = [["efectivo", "Efectivo"], ["terminal", "Terminal"], ["spei", "Transferencia"], ...(saldo > 0 ? ([["saldo", `Saldo ${pesos(saldo)}`]] as [Metodo, string][]) : [])];
  return (
    <section className="pila cobro-mesero" style={{ ["--gap" as string]: "10px" }}>
      <h3 className="mayus suave">Cobrar</h3>
      <label className="pila pequeno" style={{ ["--gap" as string]: "4px" }}>
        Quién paga
        <select className="entrada" value={pagador} onChange={(e) => setPagador(e.target.value)}>
          {sesion.comensales.map((c) => <option key={c.id} value={c.id}>{c.alias}</option>)}
        </select>
      </label>
      {opcion === "mis_platillos" && (
        <label className="pila pequeno" style={{ ["--gap" as string]: "4px" }}>
          Lo de quién
          <select className="entrada" value={beneficiario} onChange={(e) => setBeneficiario(e.target.value)}>
            <option value="">Lo suyo</option>
            {sesion.comensales.filter((c) => c.id !== pagador).map((c) => <option key={c.id} value={c.id}>Lo de {c.alias}</option>)}
          </select>
        </label>
      )}
      <div className="chips">
        {opciones.map(([id, t]) => <button key={id} className="chip" aria-pressed={opcion === id} onClick={() => setOpcion(id)}>{t}</button>)}
      </div>
      {opcion === "dividir" && (
        <div className="tarjeta-suave pila" style={{ ["--gap" as string]: "6px" }}>
          {sesion.division && (
            <span className="fila">
              <span className="pequeno">{textoDivision(sesion.division)}</span>
              <b className="mono">{pesos(sesion.division.cuota_centavos)}</b>
            </span>
          )}
          <EntreCuantos division={sesion.division} personas={personas} setPersonas={setPersonas} acordar={acordar} proponer={config.ajustes.mesa_autonoma} />
        </div>
      )}
      {opcion === "otra_cantidad" && <input className="entrada mono" inputMode="decimal" placeholder="$0.00" value={otra} onChange={(e) => setOtra(e.target.value)} />}
      <div className="chips">
        {metodos.map(([id, t]) => <button key={id} className="chip" aria-pressed={metodo === id} onClick={() => setMetodo(id)}>{t}</button>)}
      </div>
      {pideFolio && <input className="entrada mono" placeholder={metodo === "spei" ? "Clave de rastreo o folio" : "Folio del voucher"} value={referencia} onChange={(e) => setReferencia(e.target.value)} maxLength={80} />}
      {metodo !== "saldo" && config.marca.propinas.length > 0 && (
        <div className="chips">
          {config.marca.propinas.map((p) => <button key={p} className="chip" aria-pressed={propina === p} onClick={() => setPropina(p)}>{p === 0 ? "Sin propina" : `${p}%`}</button>)}
        </div>
      )}
      <button className="btn btn-primario btn-bloque" onClick={cobrar} disabled={enviando || !pagador || (pideFolio && !referencia.trim()) || (opcion === "otra_cantidad" && !aCentavos(otra))}>
        Registrar cobro
      </button>
    </section>
  );
}
