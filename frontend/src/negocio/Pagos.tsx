import { useEffect, useState } from "react";
import { api } from "../api";
import { aCentavos, pesos } from "../dinero";
import type { Formas } from "../tipos";
import { useAviso } from "../ui/comun";
import { usePreguntar, type Pregunta } from "../ui/Preguntar";

type EstadoPey = { conectado: boolean; llave_rechazada: boolean; webhook: boolean; webhook_url: string; vigencia_qr_s: number; cobro_a_banco: boolean };

type Bandeja = {
  saldos_a_favor: { sesion_id: string; comensal_id: string; alias: string; mesa: string; sesion_estado: string; monto_centavos: number }[];
  pagos_en_revision: { id: string; folio: number; total_centavos: number; motivo: string | null; sesion_id: string; transaccion_id: string | null }[];
  incidencias: { id: string; transaccion_id: string; monto_centavos: number | null; moneda: string | null; creado_en: string }[];
  sesiones_por_ajustar: { id: string; folio: number; cerrada_en: string | null }[];
};

/** Pestaña del dueño: conexión con pey y todo lo que necesita una decisión suya sobre dinero. */
export default function Pagos() {
  return (
    <div className="pila" style={{ ["--gap" as string]: "28px" }}>
      <FormasPago />
      <ConexionPey />
      <BandejaPagos />
    </div>
  );
}

type Elegidas = Omit<Formas, "codi">;
const SIN_CUENTA = { clabe: "", banco: "", titular: "" };

/** Qué se ofrece en el celular del cliente, además de CoDi. */
export function FormasPago() {
  const aviso = useAviso();
  const [formas, setFormas] = useState<Elegidas | null>(null);
  const [cuenta, setCuenta] = useState(SIN_CUENTA);
  const [abierta, setAbierta] = useState(false);
  const [ocupado, setOcupado] = useState(false);
  const usar = (f: Elegidas) => {
    setFormas(f);
    setCuenta(f.spei ?? SIN_CUENTA);
    setAbierta(!!f.spei);
  };
  useEffect(() => {
    api<Elegidas>("/api/panel/formas-pago").then(usar, (e) => aviso(e instanceof Error ? e.message : "No se pudo cargar", true));
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  if (!formas) return null;

  const guardar = async (cambio: Partial<Elegidas>) => {
    setOcupado(true);
    try {
      usar(await api<Elegidas>("/api/panel/formas-pago", { method: "PUT", json: { ...formas, ...cambio } }));
      aviso("Guardado");
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo guardar", true);
    } finally {
      setOcupado(false);
    }
  };
  const interruptor = (titulo: string, detalle: string, puesta: boolean, cambiar: (si: boolean) => void) => (
    <label className="interruptor-fila">
      <span>{titulo}<span className="pequeno suave bloque">{detalle}</span></span>
      <input type="checkbox" role="switch" checked={puesta} disabled={ocupado} onChange={(e) => cambiar(e.target.checked)} />
    </label>
  );
  const campo = (nombre: keyof typeof SIN_CUENTA, etiqueta: string, extra: object) => (
    <label className="pila pequeno" style={{ ["--gap" as string]: "4px" }}>
      {etiqueta}
      <input className="entrada" required value={cuenta[nombre]} onChange={(e) => setCuenta({ ...cuenta, [nombre]: e.target.value })} {...extra} />
    </label>
  );

  return (
    <section className="tarjeta pila" style={{ ["--gap" as string]: "10px" }}>
      <h2 className="display" style={{ fontSize: 28 }}>Formas de pago</h2>
      <p className="pequeno suave">El cliente elige en su celular y al mesero le llega un aviso. Se cuenta como pagado cuando el mesero confirma que recibió el dinero. CoDi se conecta abajo y se confirma solo.</p>
      {interruptor("Efectivo", "El mesero pasa a cobrar", formas.efectivo, (efectivo) => guardar({ efectivo }))}
      {interruptor("Tarjeta", "Con la terminal del restaurante", formas.tarjeta, (tarjeta) => guardar({ tarjeta }))}
      {interruptor("Apple Pay o Google Pay", "Acercando el celular; tu terminal tiene que aceptar pagos sin contacto", formas.wallet, (wallet) => guardar({ wallet }))}
      {interruptor("Transferencia", "El cliente ve la CLABE del restaurante", abierta, (si) => (!si && formas.spei ? guardar({ spei: null }) : setAbierta(si)))}
      {abierta && (
        <form
          className="pila"
          style={{ ["--gap" as string]: "10px" }}
          onSubmit={(e) => {
            e.preventDefault();
            guardar({ spei: cuenta });
          }}
        >
          {campo("clabe", "CLABE (18 números)", { inputMode: "numeric", autoComplete: "off", maxLength: 24 })}
          {campo("banco", "Banco", { maxLength: 40 })}
          {campo("titular", "A nombre de", { maxLength: 80 })}
          <button className="btn btn-oscuro" style={{ alignSelf: "flex-start" }} disabled={ocupado}>Guardar cuenta</button>
        </form>
      )}
    </section>
  );
}

function ConexionPey() {
  const aviso = useAviso();
  const [estado, setEstado] = useState<EstadoPey | null>(null);
  const [apiKey, setApiKey] = useState("");
  const [secreto, setSecreto] = useState("");
  const [minutos, setMinutos] = useState(10);
  const [aBanco, setABanco] = useState(false);

  useEffect(() => {
    api<EstadoPey>("/api/panel/pey").then((e) => {
      setEstado(e);
      setMinutos(Math.round(e.vigencia_qr_s / 60));
      setABanco(e.cobro_a_banco);
    });
  }, []);

  const guardar = async () => {
    try {
      const e = await api<EstadoPey>("/api/panel/pey", {
        method: "PUT",
        json: { api_key: apiKey.trim() || null, webhook_secret: secreto.trim() || null, vigencia_qr_s: minutos * 60, cobro_a_banco: aBanco },
      });
      setEstado(e);
      setApiKey("");
      setSecreto("");
      aviso("Guardado. Las llaves quedan cifradas y no se vuelven a mostrar.");
    } catch (err) {
      aviso(err instanceof Error ? err.message : "No se pudo guardar", true);
    }
  };

  if (!estado) return null;
  const url = `${location.origin}${estado.webhook_url}`;
  const listo = estado.conectado && estado.webhook && !estado.llave_rechazada;
  const situacion = estado.llave_rechazada ? "Revisa tu API key" : listo ? "Conectado" : estado.conectado ? "Falta el webhook" : "Sin conectar";
  return (
    <section className="tarjeta pila" style={{ ["--gap" as string]: "14px" }}>
      <div className="fila">
        <h2 className="display" style={{ fontSize: 28 }}>Cobros con CoDi (pey)</h2>
        <span className={`etiqueta ${listo ? "exito" : "aviso"}`}>{situacion}</span>
      </div>
      <p className="pequeno suave">Copia tu API key y el secreto del webhook desde portal.pey.mx. Se guardan cifrados; aquí solo ves si ya están.</p>
      {estado.llave_rechazada && (
        <p role="alert">pey no acepta la API key guardada, así que no se pueden generar cobros. Copia una nueva desde portal.pey.mx y guárdala aquí; los cobros pendientes se revisan solos.</p>
      )}
      <label className="pila pequeno" style={{ ["--gap" as string]: "4px" }}>
        <span>API key {estado.conectado && <span className="suave">(ya guardada; escribe otra solo para cambiarla)</span>}</span>
        <input className="entrada mono" type="password" autoComplete="off" value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder="sk_live_…" />
      </label>
      <div className="pila pequeno" style={{ ["--gap" as string]: "4px" }}>
        <span>URL para el webhook en pey</span>
        <span className="fila tarjeta-suave">
          <span className="mono pequeno" style={{ overflowWrap: "anywhere" }}>{url}</span>
          <button className="btn btn-contorno btn-chico" onClick={() => navigator.clipboard.writeText(url).then(() => aviso("URL copiada"))}>Copiar</button>
        </span>
      </div>
      <label className="pila pequeno" style={{ ["--gap" as string]: "4px" }}>
        <span>Secreto del webhook {estado.webhook && <span className="suave">(ya guardado)</span>}</span>
        <input className="entrada mono" type="password" autoComplete="off" value={secreto} onChange={(e) => setSecreto(e.target.value)} placeholder="whsec_…" />
      </label>
      <label className="fila pequeno" style={{ justifyContent: "flex-start", gap: 10 }}>
        El cobro vence en
        <select className="entrada" style={{ maxWidth: 120 }} value={minutos} onChange={(e) => setMinutos(Number(e.target.value))}>
          {[6, 8, 10, 15, 20, 30, 60].map((m) => <option key={m} value={m}>{m} min</option>)}
        </select>
      </label>
      <label className="interruptor-fila">
        <span>
          Mandar el cobro al banco del cliente
          <span className="pequeno suave" style={{ display: "block" }}>Quien paga desde su celular recibe una notificación en vez de escanear. Haz antes una prueba de $1 con tu propio banco. El QR sigue disponible.</span>
        </span>
        <input type="checkbox" role="switch" checked={aBanco} onChange={(e) => setABanco(e.target.checked)} />
      </label>
      <button className="btn btn-oscuro" style={{ alignSelf: "flex-start" }} onClick={guardar}>Guardar</button>
    </section>
  );
}

function BandejaPagos() {
  const aviso = useAviso();
  const [b, setB] = useState<Bandeja | null>(null);
  const cargar = async () => setB(await api<Bandeja>("/api/panel/bandeja"));
  useEffect(() => {
    cargar();
  }, []);

  const abrir = usePreguntar();
  const preguntar = (p: Omit<Pregunta, "hacer">, ruta: string, cuerpo: (v: Record<string, string>) => unknown, ok: string) =>
    abrir({
      ...p,
      hacer: async (v) => {
        await api(ruta, { method: "POST", json: cuerpo(v), limite: 20_000 });
        aviso(ok);
        await cargar();
      },
    });
  const motivo = (...sugerencias: string[]) => ({ nombre: "motivo", etiqueta: "Motivo", sugerencias });

  if (!b) return null;
  const vacia = !b.saldos_a_favor.length && !b.pagos_en_revision.length && !b.incidencias.length && !b.sesiones_por_ajustar.length;
  return (
    <section className="pila" style={{ ["--gap" as string]: "16px" }}>
      <div className="fila">
        <h2 className="display" style={{ fontSize: 28 }}>Por revisar</h2>
        <button className="btn btn-fantasma btn-chico" onClick={cargar}>Actualizar</button>
      </div>
      {vacia && <p className="suave">Todo cuadra. Aquí aparece lo que necesite tu decisión: saldos a favor, pagos que no cuadran y dinero sin cuenta.</p>}

      {b.saldos_a_favor.length > 0 && (
        <div className="tarjeta pila" style={{ ["--gap" as string]: "10px" }}>
          <h3 className="mayus suave">Saldos a favor</h3>
          {b.saldos_a_favor.map((x) => (
            <div key={`${x.sesion_id}-${x.comensal_id}`} className="fila">
              <span>{x.alias} · mesa {x.mesa} · <b className="mono">{pesos(x.monto_centavos)}</b></span>
              <span className="fila" style={{ gap: 8 }}>
                <button
                  className="btn btn-contorno btn-chico"
                  onClick={() =>
                    preguntar(
                      {
                        titulo: `Devolver a ${x.alias}`,
                        texto: `Tiene ${pesos(x.monto_centavos)} a favor. Aquí solo se registra: el dinero lo devuelves tú, por SPEI o en efectivo.`,
                        campos: [
                          { nombre: "monto", etiqueta: "Cuánto le devolviste", tipo: "dinero", inicial: (x.monto_centavos / 100).toFixed(2), maximo: x.monto_centavos },
                          { nombre: "referencia", etiqueta: "Folio del SPEI o del recibo" },
                          motivo("Pagó de más", "Se canceló su platillo"),
                        ],
                        boton: "Registrar devolución",
                      },
                      `/api/panel/sesiones/${x.sesion_id}/devoluciones`,
                      (v) => ({ comensal_id: x.comensal_id, monto_centavos: aCentavos(v.monto), referencia: v.referencia, motivo: v.motivo }),
                      "Devolución registrada",
                    )
                  }
                >
                  Devolver
                </button>
                <button
                  className="btn btn-fantasma btn-chico"
                  onClick={() =>
                    preguntar(
                      { titulo: `Guardar ${pesos(x.monto_centavos)} como crédito`, texto: `Autorizas que el saldo a favor de la mesa ${x.mesa} no se devuelva por ahora. Con esto ya se puede cerrar.`, campos: [motivo("Lo usa en su próxima visita", "Se fue sin recogerlo")], boton: "Guardar como crédito" },
                      `/api/panel/sesiones/${x.sesion_id}/conservar-credito`,
                      (v) => v,
                      "Crédito autorizado; ya se puede cerrar la mesa",
                    )
                  }
                >
                  Conservar crédito
                </button>
              </span>
            </div>
          ))}
        </div>
      )}

      {b.pagos_en_revision.length > 0 && (
        <div className="tarjeta pila" style={{ ["--gap" as string]: "10px" }}>
          <h3 className="mayus suave">Pagos por revisar</h3>
          {b.pagos_en_revision.map((p) => (
            <div key={p.id} className="pila" style={{ ["--gap" as string]: "6px" }}>
              <div className="fila">
                <span>Folio <span className="mono">{p.folio}</span> · se esperaba <b className="mono">{pesos(p.total_centavos)}</b></span>
                <span className="fila" style={{ gap: 8 }}>
                  <button className="btn btn-contorno btn-chico" onClick={() => preguntar({ titulo: `Confirmar el folio ${p.folio}`, texto: "Se vuelve a preguntar a pey. Solo se confirma si el dinero está.", campos: [motivo("Ya lo vi en mi banco")], boton: "Confirmar pago" }, `/api/panel/pagos/${p.id}/resolver`, (v) => ({ accion: "confirmar", ...v }), "Pago confirmado")}>Confirmar</button>
                  <button className="btn btn-fantasma btn-chico" onClick={() => preguntar({ titulo: `Cancelar el folio ${p.folio}`, texto: "Si entró dinero, no se pierde: queda como saldo a favor de quien pagó.", campos: [motivo("No llegó a mi banco", "Pagó otro monto")], boton: "Cancelar pago", peligro: true }, `/api/panel/pagos/${p.id}/resolver`, (v) => ({ accion: "cancelar", ...v }), "Pago cancelado")}>Cancelar</button>
                </span>
              </div>
              {p.motivo && <span className="pequeno suave">{p.motivo}</span>}
            </div>
          ))}
        </div>
      )}

      {b.incidencias.length > 0 && (
        <div className="tarjeta pila" style={{ ["--gap" as string]: "10px" }}>
          <h3 className="mayus suave">Dinero sin cuenta</h3>
          <p className="pequeno suave">pey reportó estos pagos y no corresponden a ningún cobro. Nunca se aplican solos a una mesa.</p>
          {b.incidencias.map((i) => (
            <div key={i.id} className="fila">
              <span className="pequeno"><span className="mono">{i.transaccion_id}</span> · <b className="mono">{i.monto_centavos != null ? pesos(i.monto_centavos) : "—"}</b> {i.moneda}</span>
              <span className="fila" style={{ gap: 8 }}>
                {(["resuelta", "descartada"] as const).map((estado) => (
                  <button
                    key={estado}
                    className="btn btn-contorno btn-chico"
                    onClick={() =>
                      preguntar(
                        {
                          titulo: estado === "resuelta" ? "Marcar como resuelto" : "Descartar este aviso",
                          texto: `${i.monto_centavos != null ? pesos(i.monto_centavos) : "Un monto que pey no aclaró"}. No mueve dinero: solo queda registrado qué hiciste.`,
                          campos: [
                            { nombre: "motivo", etiqueta: estado === "resuelta" ? "Cómo se resolvió" : "Por qué se descarta", sugerencias: estado === "resuelta" ? ["Se devolvió por SPEI", "Se cobró en otra mesa"] : ["Era una prueba", "No es de este restaurante"] },
                            { nombre: "referencia", etiqueta: "Referencia (folio o ticket de soporte)" },
                          ],
                          boton: estado === "resuelta" ? "Marcar resuelto" : "Descartar",
                        },
                        `/api/panel/incidencias/${i.id}/resolver`,
                        (v) => ({ estado, ...v }),
                        "Listo",
                      )
                    }
                  >
                    {estado === "resuelta" ? "Resolver" : "Descartar"}
                  </button>
                ))}
              </span>
            </div>
          ))}
        </div>
      )}

      {b.sesiones_por_ajustar.length > 0 && (
        <div className="tarjeta pila" style={{ ["--gap" as string]: "10px" }}>
          <h3 className="mayus suave">Llegó dinero después de cerrar</h3>
          {b.sesiones_por_ajustar.map((s) => (
            <div key={s.id} className="fila">
              <span>Cuenta <span className="mono">{s.folio}</span>{s.cerrada_en && <> · cerrada {new Date(s.cerrada_en).toLocaleString("es-MX")}</>}</span>
              <button className="btn btn-contorno btn-chico" onClick={() => preguntar({ titulo: `Revisar la cuenta ${s.folio}`, texto: "Entró dinero cuando ya estaba cerrada. Anota qué se hizo con él.", campos: [motivo("Se devolvió al cliente", "Queda como propina", "Queda como crédito")], boton: "Marcar revisado" }, `/api/panel/sesiones/${s.id}/ajuste-revisado`, (v) => v, "Marcado como revisado")}>Marcar revisado</button>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
