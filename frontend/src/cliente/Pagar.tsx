import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { api, ErrorApi } from "../api";
import { aCentavos, pesos } from "../dinero";
import { crearOperacion } from "../operacion";
import type { PagoResumen as Pago, Sesion, Solicitud } from "../tipos";
import { Avatar, Progreso, useAviso } from "../ui/comun";
import { Celebracion } from "../ui/marcaTarde";
import { EntreCuantos, textoDivision } from "../ui/Reparto";
import { blobDeDataUrl, comprobante, fechaDe, guardarImagen } from "./guardar";
import { CobroEnMesa } from "./CobroEnMesa";
import type { InfoMesa } from "./Mesa";
import { useAlTitulo } from "./ruta";

type Opcion = "mis_platillos" | "dividir" | "toda_la_cuenta" | "otra_cantidad";
type Canal = Pago["canal"];
/** `banco` y `qr` son CoDi; lo demás lo cobra el personal. */
type Forma = Canal | Solicitud["forma"];

const ACCION: Record<Forma, string> = { banco: "a mi banco", qr: "con CoDi", spei: "", efectivo: "en efectivo", tarjeta: "con tarjeta", wallet: "con mi celular" };
const MESA_PAGADA = "La mesa está pagada y tu mesero ya lo sabe.";
const TERMINADOS = ["cancelado", "expirado", "fallido"];
const mensajeDe = (e: unknown, otro: string) => (e instanceof Error ? e.message : otro);
/** Diez dígitos, con o sin espacios y con o sin +52. */
const celularDe = (texto: string) => texto.replace(/[\s()-]/g, "").replace(/^\+52/, "");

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

export async function guardarComprobante(info: InfoMesa, sesion: Sesion, id: string) {
  const pago = await api<Pago>(`/api/sesiones/${sesion.id}/pagos/${id}`);
  const lugar = `${info.marca.textos.palabra_mesa} ${sesion.mesa.numero}`;
  await guardarImagen(await comprobante(pago, info.restaurante.nombre, lugar), `comprobante-${pago.folio}.png`, true);
}

/** Tarjeta que se elige. `children` va fuera de la etiqueta porque lleva sus propios controles. */
function OpcionRadio({ grupo, elegida, elegir, titulo, detalle, monto, inactiva, children }: { grupo: string; elegida: boolean; elegir: () => void; titulo: string; detalle: string; monto?: string; inactiva?: boolean; children?: ReactNode }) {
  return (
    <div className={`opcion-pago${elegida ? " elegida" : ""}${inactiva ? " inactiva" : ""}`}>
      <label>
        <input type="radio" name={grupo} checked={elegida} onChange={elegir} disabled={inactiva} />
        <span className="opcion-texto">
          <b>{titulo}</b>
          <span className="pequeno suave">{detalle}</span>
        </span>
        {monto && <span className="mono negrita monto">{monto}</span>}
      </label>
      {elegida && children && <div className="opcion-extra">{children}</div>}
    </div>
  );
}

export default function Pagar({ info, sesion, acepto, alCambiar, irMenu, irCuenta }: { info: InfoMesa; sesion: Sesion; acepto?: boolean; alCambiar: (s: Sesion) => void; irMenu: () => void; irCuenta: () => void }) {
  const aviso = useAviso();
  const { mio, total } = disponibles(sesion);
  const deben = Object.values(sesion.cuenta.por_comensal).filter((c) => c.pendiente_centavos > 0).length || 1;
  const { division } = sesion;
  const suya: Opcion = mio > 0 ? "mis_platillos" : acepto === false ? "otra_cantidad" : "dividir";
  const [opcion, setOpcion] = useState<Opcion>(division && acepto !== false ? "dividir" : suya);
  useEffect(() => {
    // Contestó la propuesta con esta pantalla ya abierta.
    if (acepto !== undefined) setOpcion(acepto ? "dividir" : suya);
  }, [acepto]); // eslint-disable-line react-hooks/exhaustive-deps
  const [personas, setPersonas] = useState(deben);
  const [otra, setOtra] = useState("");
  const [propina, setPropina] = useState<number>(info.marca.propinas.includes(10) ? 10 : info.marca.propinas[0] ?? 0);
  // En un celular no se puede escanear la propia pantalla: ahí conviene la notificación.
  const { formas } = info;
  const conBanco = formas.codi && info.cobro_a_banco;
  const [forma, setForma] = useState<Forma | undefined>(() =>
    conBanco && window.matchMedia("(pointer: coarse)").matches ? "banco" : formas.codi ? "qr" : (["efectivo", "tarjeta", "wallet", "spei"] as const).find((f) => formas[f]),
  );
  const [telefono, setTelefono] = useState(""); // vive solo en esta pantalla
  const [pago, setPago] = useState<Pago | null>(null);
  const [enviando, setEnviando] = useState(false);
  const [creando, setCreando] = useState<Canal | null>(null);
  const operacion = useRef(crearOperacion());
  const pedido = useRef<object | null>(null); // lo que se cobró, para repetirlo con QR
  const saldoMio = sesion.yo ? sesion.cuenta.saldo_a_favor?.[sesion.yo] ?? 0 : 0;

  const traer = (id: string) => api<Pago>(`/api/sesiones/${sesion.id}/pagos/${id}`).then(setPago).catch(() => {});

  // Si recargó la página con un cobro vigente, lo recuperamos en vez de pedir otro.
  const pendienteMio = sesion.pagos.find((p) => p.pagador_id === sesion.yo && p.metodo === "codi" && (p.estado === "pendiente" || p.estado === "creando_cobro"));
  useEffect(() => {
    if (!pago && pendienteMio) traer(pendienteMio.id);
  }, [pendienteMio?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // El aviso desaparece cuando el personal registra el pago: ese pago, que antes no estaba, es el comprobante.
  const solicitud = sesion.solicitudes.find((a) => a.comensal_id === sesion.yo);
  const habia = useRef<Set<string> | null>(null);
  useEffect(() => {
    const mios = sesion.pagos.filter((p) => p.pagador_id === sesion.yo && p.estado === "pagado").map((p) => p.id);
    if (solicitud) habia.current = new Set(mios);
    else if (habia.current) {
      const nuevo = mios.find((id) => !habia.current!.has(id));
      habia.current = null;
      if (nuevo) traer(nuevo);
    }
  }, [sesion.version, solicitud?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // El estado real llega por el snapshot de la mesa (webhook de pey o barrido).
  // Un pago en revisión ya no viene en el snapshot: ese estado solo lo trae la respuesta al cancelar.
  const estadoReal = pago ? sesion.pagos.find((p) => p.id === pago.id)?.estado ?? pago.estado : null;
  const confirmado = estadoReal === "pagado";
  useEffect(() => {
    // Al pasar de «creando» a listo falta el QR; al pagarse, la hora para el comprobante.
    if (pago && estadoReal !== pago.estado && (estadoReal === "pendiente" || confirmado)) traer(pago.id);
  }, [estadoReal]); // eslint-disable-line react-hooks/exhaustive-deps

  const montos: Record<Opcion, number> = {
    mis_platillos: mio,
    dividir: division ? division.cuota_centavos : Math.ceil(total / Math.max(1, personas)),
    toda_la_cuenta: total,
    otra_cantidad: Math.min(aCentavos(otra) ?? 0, total),
  };
  const consumo = montos[opcion];
  const montoPropina = Math.round((consumo * propina) / 100);
  const celular = celularDe(telefono);
  const [falta, setFalta] = useState<"celular" | "monto" | null>(null);
  const campo = useRef<HTMLInputElement>(null);
  const campoMonto = useRef<HTMLInputElement>(null);
  useAlTitulo(creando ? "creando" : !pago ? (solicitud ? "en-mesa" : "elegir") : confirmado ? "pagado" : estadoReal === "en_revision" ? "revision" : `cobro-${pago.canal}`);

  const cobrar = async (eleccion: object, a?: string) => {
    const cuerpo = { ...eleccion, telefono: a };
    setEnviando(true);
    setCreando(a ? "banco" : "qr");
    try {
      const r = await api<Pago>(`/api/sesiones/${sesion.id}/pagos`, { method: "POST", json: cuerpo, headers: { "Idempotency-Key": operacion.current.idPara(cuerpo) }, limite: 20_000 });
      if (TERMINADOS.includes(r.estado)) {
        operacion.current.terminar();
        aviso("Ese cobro no se completó. Intenta otra vez.", true);
        return;
      }
      pedido.current = eleccion;
      setPago(r);
    } catch (e) {
      // Sin respuesta, el cobro pudo haberse creado: repetirlo con la misma llave no lo duplica.
      if (!(e instanceof ErrorApi && e.incierto)) operacion.current.terminar();
      aviso(mensajeDe(e, "No se pudo generar el cobro"), true);
    } finally {
      setEnviando(false);
      setCreando(null);
    }
  };
  const avisar = async (f: Solicitud["forma"], eleccion: object) => {
    setEnviando(true);
    try {
      alCambiar(await api<Sesion>(`/api/sesiones/${sesion.id}/cobro-en-mesa`, { method: "POST", json: { forma: f, ...eleccion } }));
    } catch (e) {
      aviso(mensajeDe(e, "No se pudo avisar"), true);
    } finally {
      setEnviando(false);
    }
  };
  const pagar = () => {
    // El botón siempre responde: si falta un dato, lleva a él en vez de quedarse apagado.
    const f = consumo <= 0 ? "monto" : forma === "banco" && !/^\d{10}$/.test(celular) ? "celular" : null;
    setFalta(f);
    if (f) return (f === "monto" ? campoMonto : campo).current?.focus();
    const eleccion = { opcion, personas: opcion === "dividir" ? personas : undefined, monto: opcion === "otra_cantidad" ? consumo : undefined, propina_porcentaje: propina };
    if (forma === "banco" || forma === "qr") cobrar(eleccion, forma === "banco" ? celular : undefined);
    else if (forma) avisar(forma, eleccion);
  };

  /** Devuelve si quedó cancelado. El servidor le pregunta antes a pey: si ya se pagó, lo confirma. */
  const cancelar = async () => {
    if (!pago) return false;
    setEnviando(true);
    try {
      const r = await api<Pago>(`/api/sesiones/${sesion.id}/pagos/${pago.id}/cancelar`, { method: "POST", limite: 20_000 });
      operacion.current.terminar();
      const libre = r.estado !== "pagado" && r.estado !== "en_revision";
      setPago(libre ? null : r);
      return libre;
    } catch (e) {
      aviso(mensajeDe(e, "No se pudo cancelar"), true);
      return false;
    } finally {
      setEnviando(false);
    }
  };
  const cambiarAQr = async () => {
    const mismo = pedido.current;
    if (!(await cancelar())) return;
    setForma("qr");
    if (mismo) await cobrar(mismo); // si se recargó la página no sabemos qué eligió: vuelve a elegir
  };

  const acordar = async (n: number) => {
    try {
      await api(`/api/sesiones/${sesion.id}/division`, { method: "POST", json: { personas: n } });
      return true;
    } catch (e) {
      aviso(mensajeDe(e, "No se pudo cambiar"), true);
      return false;
    }
  };

  const progreso = <Progreso total={sesion.cuenta.consumo_centavos} pagado={sesion.cuenta.pagado_centavos} reservado={sesion.cuenta.reservado_centavos} />;

  if (pago && confirmado)
    return (
      <div className="exito-pago">
        <Celebracion marca={info.marca} />
        <div className="palomita" aria-hidden>✓</div>
        <h1 className="display titulo-xl">¡Pagado!</h1>
        <p className="suave centro" role="status">{pago.metodo === "codi" ? "Tu banco confirmó" : "El restaurante registró"} <b className="mono">{pesos(pago.total_centavos)}</b>.</p>
        <dl className="tarjeta recibo">
          <div><dt>Folio</dt><dd className="mono">{pago.folio}</dd></div>
          <div><dt>Hora</dt><dd>{fechaDe(pago)}</dd></div>
          <div><dt>Consumo</dt><dd className="mono">{pesos(pago.monto_consumo_centavos)}</dd></div>
          <div><dt>Propina</dt><dd className="mono">{pesos(pago.propina_centavos)}</dd></div>
        </dl>
        <div className="tarjeta" style={{ width: "100%" }}>{progreso}</div>
        {sesion.pagada_en && <p className="negrita centro" role="status">{MESA_PAGADA}</p>}
        {saldoMio > 0 && <p className="pequeno suave centro">Te quedaron <b className="mono">{pesos(saldoMio)}</b> a favor; el restaurante te los devuelve o los guarda como crédito.</p>}
        <div className="pila" style={{ width: "100%", ["--gap" as string]: "8px" }}>
          <button className="btn btn-oscuro btn-bloque" onClick={() => guardarComprobante(info, sesion, pago.id).catch((e) => aviso(mensajeDe(e, "No se pudo guardar"), true))}>Guardar comprobante</button>
          <div className="dos-botones">
            <button className="btn btn-contorno" onClick={irMenu}>Pedir algo más</button>
            <button className="btn btn-contorno" onClick={irCuenta}>Ver la cuenta</button>
          </div>
        </div>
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

  if (creando) return <Preparando canal={creando} />;

  if (pago) return <CobroCodi pago={pago} estado={estadoReal ?? pago.estado} sesion={sesion} ocupado={enviando} cancelar={cancelar} cambiarAQr={cambiarAQr} progreso={progreso} />;

  if (solicitud) return <CobroEnMesa info={info} sesion={sesion} solicitud={solicitud} alCambiar={alCambiar} progreso={progreso} />;

  if (pendienteMio && total <= 0)
    return (
      <div className="vacio">
        <h1 className="display">Ya tienes un cobro en curso</h1>
        <p className="suave">Lo estamos abriendo. Si tarda, revisa tu internet y toca el botón.</p>
        <button className="btn btn-oscuro" onClick={() => traer(pendienteMio.id)}>Abrir mi cobro</button>
      </div>
    );

  if (total <= 0)
    return (
      <div className="vacio">
        <h1 className="display">{sesion.cuenta.saldo_centavos > 0 ? "Alguien ya lo está pagando" : "No falta nada por pagar"}</h1>
        <p className="suave">{sesion.cuenta.saldo_centavos > 0 ? "Lo que falta de la cuenta está en otro cobro. Si no se completa, aquí vuelve a aparecer." : sesion.pagada_en ? MESA_PAGADA : "La cuenta de la mesa está al corriente."}</p>
        <button className="btn btn-oscuro" onClick={irCuenta}>Ver la cuenta</button>
      </div>
    );

  return (
    <>
      <header className="barra-mesa">
        <button className="btn btn-fantasma" onClick={irCuenta}>← Cuenta</button>
        <span className="pequeno suave negrita">Total <span className="mono">{pesos(sesion.cuenta.consumo_centavos)}</span></span>
      </header>
      <h1 className="display titulo-l">¿Cómo quieres pagar?</h1>
      {saldoMio > 0 && <p className="etiqueta exito">Tienes {pesos(saldoMio)} a favor: pídele al mesero que lo aplique.</p>}
      {progreso}
      <fieldset className="grupo">
        <legend>Qué pagas</legend>
        <OpcionRadio grupo="que" elegida={opcion === "mis_platillos"} elegir={() => setOpcion("mis_platillos")} titulo="Lo mío" detalle={mio > 0 ? "Lo que pediste y tu parte de lo compartido" : "Ya no debes nada de lo tuyo"} monto={pesos(mio)} inactiva={mio <= 0} />
        <OpcionRadio grupo="que" elegida={opcion === "dividir"} elegir={() => setOpcion("dividir")} titulo="Partes iguales" detalle={division ? textoDivision(division) : `Lo que falta, entre ${personas} ${personas === 1 ? "persona" : "personas"}`} monto={pesos(montos.dividir)}>
          <EntreCuantos division={division} personas={personas} setPersonas={setPersonas} acordar={acordar} proponer={info.mesa_autonoma && sesion.comensales.length > 1} />
        </OpcionRadio>
        <OpcionRadio grupo="que" elegida={opcion === "toda_la_cuenta"} elegir={() => setOpcion("toda_la_cuenta")} titulo="Toda la mesa" detalle="Todo lo que falta de la cuenta" monto={pesos(total)} />
        <OpcionRadio grupo="que" elegida={opcion === "otra_cantidad"} elegir={() => setOpcion("otra_cantidad")} titulo="Otra cantidad" detalle="Tú eliges cuánto" monto={otra ? pesos(montos.otra_cantidad) : undefined}>
          <input ref={campoMonto} className="entrada mono" aria-label="Cuánto quieres pagar" inputMode="decimal" placeholder="$0.00" value={otra} onChange={(e) => setOtra(e.target.value)} />
          {falta === "monto" && consumo <= 0 && <span className="error-campo pequeno" role="alert">Escribe cuánto quieres pagar.</span>}
          {(aCentavos(otra) ?? 0) > total && <span className="pequeno suave">Solo faltan {pesos(total)}.</span>}
        </OpcionRadio>
      </fieldset>
      {info.marca.propinas.length > 0 && (
        <div className="grupo" role="group" aria-labelledby="propina">
          <span className="leyenda" id="propina">Propina para el equipo</span>
          <div className="chips envuelve">
            {info.marca.propinas.map((p) => (
              <button key={p} className="chip" aria-pressed={propina === p} onClick={() => setPropina(p)}>
                {p === 0 ? "Sin propina" : <>{p}% <span className="mono">{pesos(Math.round((consumo * p) / 100))}</span></>}
              </button>
            ))}
          </div>
        </div>
      )}
      {forma ? (
        <fieldset className="grupo">
          <legend>Con qué pagas</legend>
          {conBanco && (
            <OpcionRadio grupo="como" elegida={forma === "banco"} elegir={() => setForma("banco")} titulo="Mandarlo a mi banco con CoDi" detalle="Te llega una notificación y ahí lo aceptas">
              <label className="campo">
                <span>Tu celular registrado en CoDi (10 dígitos)</span>
                <input ref={campo} className="entrada mono" type="tel" aria-describedby="nota-celular" inputMode="tel" autoComplete="tel-national" maxLength={18} value={telefono} onChange={(e) => setTelefono(e.target.value)} />
              </label>
              {falta === "celular" && !/^\d{10}$/.test(celular) && <span className="error-campo pequeno" role="alert">Escribe los 10 dígitos de tu celular.</span>}
              <span className="pequeno suave" id="nota-celular">Solo lo usamos para mandar este cobro. No lo guardamos.</span>
            </OpcionRadio>
          )}
          {formas.codi && <OpcionRadio grupo="como" elegida={forma === "qr"} elegir={() => setForma("qr")} titulo="Mostrar un QR de CoDi" detalle="Escanéalo desde otro teléfono o guárdalo" />}
          {formas.spei && <OpcionRadio grupo="como" elegida={forma === "spei"} elegir={() => setForma("spei")} titulo="Transferencia" detalle="Te damos la CLABE del restaurante" />}
          {formas.efectivo && <OpcionRadio grupo="como" elegida={forma === "efectivo"} elegir={() => setForma("efectivo")} titulo="Efectivo" detalle="Tu mesero pasa a cobrarte" />}
          {formas.tarjeta && <OpcionRadio grupo="como" elegida={forma === "tarjeta"} elegir={() => setForma("tarjeta")} titulo="Tarjeta" detalle="Tu mesero te lleva la terminal" />}
          {formas.wallet && <OpcionRadio grupo="como" elegida={forma === "wallet"} elegir={() => setForma("wallet")} titulo="Apple Pay o Google Pay" detalle="Acercas tu celular a la terminal" />}
        </fieldset>
      ) : (
        <p className="tarjeta-suave" style={{ margin: 0 }}>Para pagar, pídele la cuenta a tu mesero.</p>
      )}
      <div style={{ flex: 1 }} />
      <div className="pie-pago">
        {montoPropina > 0 && <span className="pequeno centro">{pesos(consumo)} de consumo + {pesos(montoPropina)} de propina</span>}
        <button className="btn btn-primario btn-bloque" onClick={pagar} disabled={!forma || enviando || (consumo <= 0 && opcion !== "otra_cantidad")}>
          {enviando ? "Un momento…" : <>{forma === "banco" ? "Mandar" : forma === "spei" ? "Transferir" : "Pagar"} <span className="mono">{pesos(consumo + montoPropina)}</span> {forma && ACCION[forma]}</>}
        </button>
      </div>
    </>
  );
}

/** Silueta del cobro mientras pey lo crea: mide lo mismo que el QR para que nada brinque cuando llega. */
function Preparando({ canal }: { canal: Canal }) {
  return (
    <>
      <header className="barra-mesa" aria-hidden="true"><span className="hueso hueso-linea" /></header>
      <h1 className="display titulo-l">{canal === "banco" ? "Mandando el cobro a tu banco" : "Preparando tu QR"}</h1>
      <div className="tarjeta qr-codi" aria-hidden="true">
        {canal === "qr" && <div className="hueso qr-vacio" />}
        <div className="hueso hueso-monto" />
        <div className="hueso hueso-linea" />
      </div>
      <p className="suave centro" style={{ margin: 0 }}>Suele tardar unos segundos.</p>
    </>
  );
}

function useQr(pago: Pago) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    let vigente = true;
    const poner = (s: string | null) => vigente && setSrc(s);
    if (pago.qr_image) poner(pago.qr_image.startsWith("data:") ? pago.qr_image : `data:image/png;base64,${pago.qr_image}`);
    else if (pago.qr_string) {
      const texto = pago.qr_string;
      import("qrcode").then(({ default: q }) => q.toDataURL(texto, { margin: 2, width: 640, errorCorrectionLevel: "M" })).then(poner).catch(() => poner(null));
    } else poner(null);
    return () => {
      vigente = false;
    };
  }, [pago.qr_image, pago.qr_string]);
  return src;
}

type PropsCobro = { pago: Pago; estado: string; sesion: Sesion; ocupado: boolean; cancelar: () => Promise<boolean>; cambiarAQr: () => void; progreso: ReactNode };

function CobroCodi({ pago, estado, sesion, ocupado, cancelar, cambiarAQr, progreso }: PropsCobro) {
  const aviso = useAviso();
  const [ahora, setAhora] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setAhora(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const qr = useQr(pago);
  const alBanco = pago.canal === "banco";
  const restante = pago.expira_en ? Math.max(0, new Date(pago.expira_en).getTime() - ahora) : null;
  const vencido = TERMINADOS.includes(estado) || restante === 0;
  const mm = restante !== null ? `${Math.floor(restante / 60000)}:${String(Math.floor((restante % 60000) / 1000)).padStart(2, "0")}` : "";
  const quien = useMemo(
    () =>
      sesion.comensales.map((c) => {
        const pagos = sesion.pagos.filter((p) => p.pagador_id === c.id);
        const pagado = pagos.filter((p) => p.estado === "pagado").reduce((a, p) => a + p.monto_consumo_centavos, 0);
        return { c, pagado, pendiente: pagos.some((p) => p.estado === "pendiente") };
      }),
    [sesion],
  );
  const guardarQr = (compartir: boolean) => guardarImagen(blobDeDataUrl(qr!), `qr-codi-${pago.folio}.png`, compartir).catch((e) => aviso(mensajeDe(e, "No se pudo guardar"), true));

  return (
    <>
      <header className="barra-mesa">
        <button className="btn btn-fantasma" onClick={cancelar} disabled={ocupado}>← Cambiar</button>
        <span className="pequeno suave mono">Folio {pago.folio}</span>
      </header>
      <h1 className="display titulo-l">{vencido ? "Este cobro ya venció" : alBanco ? "Abre la app de tu banco" : "Escanea tu QR"}</h1>
      <div className={`tarjeta qr-codi${vencido ? " vencido" : ""}`}>
        {!alBanco && (qr ? <img src={qr} alt="Código QR de CoDi" /> : !vencido && <div className="hueso qr-vacio" role="status" aria-label="Generando tu QR" />)}
        <span className="mono monto-grande">{pesos(pago.total_centavos)}</span>
        <span className="pequeno suave centro">
          {pago.propina_centavos > 0 && <>Incluye {pesos(pago.propina_centavos)} de propina · </>}
          {vencido ? "ya no se puede pagar" : restante !== null && `vence en ${mm}`}
        </span>
        {vencido && <button className="btn btn-primario" onClick={cancelar} disabled={ocupado}>Intentar otra vez</button>}
      </div>
      {!vencido && (
        <>
          <p className="suave centro" style={{ margin: 0 }}>
            {alBanco ? "Te mandamos el cobro como notificación. Ábrela y acéptalo." : "En la app de tu banco entra a CoDi y escanea."} Esta pantalla cambia sola cuando tu banco confirme.
          </p>
          {alBanco ? (
            <button className="btn btn-contorno btn-bloque" onClick={cambiarAQr} disabled={ocupado}>No me llegó: pagar con QR</button>
          ) : (
            qr && (
              <div className="pila" style={{ ["--gap" as string]: "8px" }}>
                <span className="pequeno suave centro">¿Tu banco está en este mismo celular? Guarda el QR y, si tu app lo permite, ábrelo desde tus fotos.</span>
                <div className="dos-botones">
                  <button className="btn btn-contorno" onClick={() => guardarQr(false)}>Guardar QR</button>
                  <button className="btn btn-contorno" onClick={() => guardarQr(true)}>Compartir</button>
                </div>
              </div>
            )
          )}
        </>
      )}
      {progreso}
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
