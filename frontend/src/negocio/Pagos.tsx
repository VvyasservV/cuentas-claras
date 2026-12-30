import { useEffect, useState } from "react";
import { api } from "../api";
import { aCentavos, pesos } from "../dinero";
import { useAviso } from "../ui/comun";

type EstadoPey = { conectado: boolean; llave_rechazada: boolean; webhook: boolean; webhook_url: string; vigencia_qr_s: number };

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
      <ConexionPey />
      <BandejaPagos />
    </div>
  );
}

function ConexionPey() {
  const aviso = useAviso();
  const [estado, setEstado] = useState<EstadoPey | null>(null);
  const [apiKey, setApiKey] = useState("");
  const [secreto, setSecreto] = useState("");
  const [minutos, setMinutos] = useState(10);

  useEffect(() => {
    api<EstadoPey>("/api/panel/pey").then((e) => {
      setEstado(e);
      setMinutos(Math.round(e.vigencia_qr_s / 60));
    });
  }, []);

  const guardar = async () => {
    try {
      const e = await api<EstadoPey>("/api/panel/pey", {
        method: "PUT",
        json: { api_key: apiKey.trim() || null, webhook_secret: secreto.trim() || null, vigencia_qr_s: minutos * 60 },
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
        El QR vence en
        <select className="entrada" style={{ maxWidth: 120 }} value={minutos} onChange={(e) => setMinutos(Number(e.target.value))}>
          {[6, 8, 10, 15, 20, 30, 60].map((m) => <option key={m} value={m}>{m} min</option>)}
        </select>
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

  const hacer = async (ruta: string, cuerpo: unknown, ok: string) => {
    try {
      await api(ruta, { method: "POST", json: cuerpo });
      aviso(ok);
      await cargar();
    } catch (e) {
      aviso(e instanceof Error ? e.message : "No se pudo", true);
    }
  };
  const pedir = (pregunta: string) => window.prompt(pregunta)?.trim() || null;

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
                  onClick={() => {
                    const monto = aCentavos(pedir(`¿Cuánto le devuelves a ${x.alias}? (máximo ${pesos(x.monto_centavos)})`) ?? "");
                    if (!monto) return;
                    const referencia = pedir("Folio del SPEI o recibo de efectivo");
                    const motivo = referencia && pedir("Motivo");
                    if (motivo) hacer(`/api/panel/sesiones/${x.sesion_id}/devoluciones`, { comensal_id: x.comensal_id, monto_centavos: monto, referencia, motivo }, "Devolución registrada");
                  }}
                >
                  Devolver
                </button>
                <button
                  className="btn btn-fantasma btn-chico"
                  onClick={() => {
                    const motivo = pedir("¿Por qué se conserva como crédito?");
                    if (motivo) hacer(`/api/panel/sesiones/${x.sesion_id}/conservar-credito`, { motivo }, "Crédito autorizado; ya se puede cerrar la mesa");
                  }}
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
                  <button className="btn btn-contorno btn-chico" onClick={() => { const m = pedir("Motivo (se vuelve a consultar a pey)"); if (m) hacer(`/api/panel/pagos/${p.id}/resolver`, { accion: "confirmar", motivo: m }, "Pago confirmado"); }}>Confirmar</button>
                  <button className="btn btn-fantasma btn-chico" onClick={() => { const m = pedir("Motivo. Si entró dinero, queda como saldo a favor."); if (m) hacer(`/api/panel/pagos/${p.id}/resolver`, { accion: "cancelar", motivo: m }, "Pago cancelado"); }}>Cancelar</button>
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
                    onClick={() => {
                      const motivo = pedir(estado === "resuelta" ? "¿Cómo se resolvió? (p. ej., se devolvió por SPEI)" : "¿Por qué se descarta?");
                      const referencia = motivo && pedir("Referencia (folio de devolución, ticket de soporte…)");
                      if (referencia) hacer(`/api/panel/incidencias/${i.id}/resolver`, { estado, motivo, referencia }, "Listo");
                    }}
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
              <button className="btn btn-contorno btn-chico" onClick={() => { const m = pedir("¿Qué se hizo con ese dinero?"); if (m) hacer(`/api/panel/sesiones/${s.id}/ajuste-revisado`, { motivo: m }, "Marcado como revisado"); }}>Marcar revisado</button>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
