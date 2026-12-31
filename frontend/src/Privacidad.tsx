// Borrador. Lo tiene que revisar un abogado antes de usarlo con clientes.
// Cada dato de esta página sale de lo que la app guarda hoy: si cambia el código, cambia el aviso.
import { useEffect, useState } from "react";
import { api } from "./api";
import type { Responsable } from "./tipos";
import { Carga } from "./ui/comun";
import "./privacidad.css";

const VERSION = "31 de diciembre de 2026";
type Datos = { restaurante?: string; responsable?: Responsable | null; plataforma: Responsable | null };

export default function Privacidad() {
  const slug = location.pathname.split("/")[2] ?? "";
  const [datos, setDatos] = useState<Datos | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api<Datos>(slug ? `/api/privacidad/${slug}` : "/api/privacidad").then(setDatos, (e) => setError(e instanceof Error ? e.message : "No pudimos cargar el aviso"));
  }, [slug]);
  const titulo = datos?.restaurante ? `Aviso de privacidad de ${datos.restaurante}` : "Aviso de privacidad de Cuentas Claras";
  useEffect(() => {
    if (datos) document.title = titulo;
  }, [datos, titulo]);

  if (error) return <main className="legal"><h1 className="display">Aviso de privacidad</h1><p role="alert">{error}</p></main>;
  if (!datos) return <Carga />;
  return (
    <main className="legal">
      <h1 className="display">{titulo}</h1>
      <p className="suave">Versión del {VERSION}</p>
      {datos.restaurante ? <DelComensal restaurante={datos.restaurante} responsable={datos.responsable ?? null} plataforma={datos.plataforma} /> : <DeLaCuenta plataforma={datos.plataforma} />}
    </main>
  );
}

function Contacto({ de }: { de: Responsable }) {
  return de.contacto.includes("@") ? <a href={`mailto:${de.contacto}`}>{de.contacto}</a> : <a href={`tel:${de.contacto.replace(/[^\d+]/g, "")}`}>{de.contacto}</a>;
}

function DelComensal({ restaurante, responsable, plataforma }: { restaurante: string; responsable: Responsable | null; plataforma: Responsable | null }) {
  return (
    <>
      <h2>Quién responde por tus datos</h2>
      {responsable ? (
        <p>{responsable.nombre}, con domicilio en {responsable.domicilio}. Contacto: <Contacto de={responsable} />.</p>
      ) : (
        <p role="note" className="tarjeta-suave">{restaurante} es responsable de tus datos, pero todavía no publica aquí su domicilio ni un contacto. Pídeselos al personal.</p>
      )}
      <p>
        El restaurante usa Cuentas Claras para llevar los pedidos y los pagos. {plataforma ? `La opera ${plataforma.nombre}, que` : "Quien la opera"} guarda los datos por encargo del restaurante y no los usa para otra cosa.
      </p>

      <h2>Qué datos se usan y para qué</h2>
      <ul>
        <li><b>Tu nombre o apodo.</b> Para saber qué pidió cada quien. Lo ven las personas de tu mesa y el personal.</li>
        <li><b>Lo que pides, tus notas para cocina y cómo se reparte la cuenta.</b> Para prepararlo y cobrarlo.</li>
        <li><b>Tus pagos.</b> Monto, propina, fecha, forma de pago y folio. Para registrar lo que pagaste y aclarar dudas.</li>
        <li><b>Si pagas con CoDi,</b> pey manda la confirmación del pago. Se guardan su folio, estado, monto, fecha y clave de rastreo, para comprobarlo y aclarar dudas. La CLABE y el banco desde los que pagaste no se guardan aquí.</li>
        <li><b>Tu celular,</b> solo si pides que el cobro llegue a tu banco. Se manda a pey para ese cobro y no se guarda. Durante un día queda un código que no muestra el número, para limitar cuántos cobros recibe.</li>
        <li><b>Tu dirección de internet (IP).</b> También se convierte en un código durante un día, para frenar abusos.</li>
      </ul>
      <p>Todo esto es necesario para atenderte y cobrarte. No se usa para publicidad ni para hacer perfiles.</p>
      <p>La app no ve los datos de tu tarjeta: esos pagos se hacen en la terminal del restaurante.</p>
      <p>No te pedimos datos sensibles. Si tienes una alergia u otra condición de salud, díselo al personal en persona y no la escribas en las notas.</p>

      <h2>Con quién se comparten</h2>
      <ul>
        <li>pey, para los cobros con CoDi.</li>
        <li>Render y Neon, que alojan la aplicación y su base de datos. Sus servidores pueden estar fuera de México.</li>
        <li>Las autoridades, si la ley obliga.</li>
      </ul>
      <p>No se venden a nadie.</p>

      <h2>Cuánto tiempo se guardan</h2>
      <p>Los pedidos y los pagos, con tu nombre o apodo, se guardan mientras el restaurante los necesite para aclaraciones y obligaciones fiscales. Hoy no se borran solos. Puedes pedir que se borren.</p>
      <p>Tu navegador guarda una cookie durante 12 horas para reconocerte en la mesa. También recuerda tu nombre y los colores del restaurante hasta que borres los datos del sitio. No hay cookies de publicidad.</p>

      <h2>Cómo limitar el uso de tus datos</h2>
      <p>Usa un apodo, no des tu celular y paga en efectivo o con la terminal. También puedes pedirle todo al mesero, sin usar la app.</p>

      <Derechos responsable={responsable} pideA={restaurante} donde="la fecha y el número de tu mesa" />
    </>
  );
}

function DeLaCuenta({ plataforma }: { plataforma: Responsable | null }) {
  return (
    <>
      <p>Este aviso es para quien entra al panel. Si comiste en un restaurante que usa Cuentas Claras, abre el aviso desde el QR de tu mesa: ahí está quién responde por tus datos.</p>
      <h2>Quién responde por tus datos</h2>
      {plataforma ? (
        <p>{plataforma.nombre}, con domicilio en {plataforma.domicilio}. Contacto: <Contacto de={plataforma} />.</p>
      ) : (
        <p role="note" className="tarjeta-suave">Quien opera este servidor todavía no publica aquí su nombre, domicilio ni contacto.</p>
      )}
      <p>Si trabajas en un restaurante, él dio de alta tu cuenta y también responde por esos datos.</p>

      <h2>Qué datos se usan y para qué</h2>
      <ul>
        <li><b>Tu nombre, correo y puesto.</b> Para dejarte entrar y mostrarte lo que te toca.</li>
        <li><b>Tu contraseña.</b> No se guarda: queda una huella que sirve para comprobarla y no para leerla.</li>
        <li><b>Lo que haces en el sistema,</b> como abrir una mesa, cobrar o cancelar. Para aclarar diferencias de dinero.</li>
        <li><b>Si eres dueño,</b> el nombre, domicilio y contacto de tu aviso de privacidad, que son públicos; tus llaves de pey, que se guardan cifradas y no se vuelven a mostrar; y la CLABE, el banco y el titular que pongas para recibir transferencias, que ven tus clientes.</li>
        <li><b>Tu dirección de internet (IP).</b> Se convierte en un código durante un día, para frenar intentos de entrar a tu cuenta.</li>
      </ul>
      <p>Todo esto es necesario para darte el servicio. No se usa para publicidad.</p>

      <h2>Con quién se comparten</h2>
      <p>Con Render y Neon, que alojan la aplicación y su base de datos y pueden tener servidores fuera de México; con pey, si el restaurante cobra con CoDi; y con las autoridades, si la ley obliga. No se venden a nadie.</p>

      <h2>Cuánto tiempo se guardan</h2>
      <p>Mientras exista tu cuenta. Los movimientos de dinero se conservan después, porque el restaurante los necesita para aclaraciones y obligaciones fiscales. Una cookie mantiene tu sesión abierta durante 12 horas.</p>

      <h2>Cómo limitar el uso de tus datos</h2>
      <p>Pide al dueño del restaurante que quite tu acceso. Desde ese momento tu cuenta ya no puede entrar.</p>

      <Derechos responsable={plataforma} pideA="quien opera este servidor" donde="el correo de tu cuenta" />
    </>
  );
}

function Derechos({ responsable, pideA, donde }: { responsable: Responsable | null; pideA: string; donde: string }) {
  return (
    <>
      <h2>Tus derechos</h2>
      <p>Puedes pedir una copia de tus datos, corregirlos, que se borren u oponerte a que se usen. También puedes retirar tu consentimiento. Es gratis; solo te pueden cobrar copias o envíos.</p>
      <p>
        {responsable ? <>{responsable.contacto.includes("@") ? "Escribe a" : "Llama al"} <Contacto de={responsable} /></> : <>Pídelo a {pideA}</>} con tu nombre, un medio para responderte, algo que acredite tu identidad, qué datos son y qué quieres que se haga. Para encontrarlos ayuda {donde}.
      </p>
      <p>La respuesta llega en un máximo de 20 días hábiles y, si procede, se cumple en los 15 días hábiles siguientes. La ley permite ampliar cada plazo una vez. Algunos datos no se pueden borrar mientras una ley obligue a conservarlos.</p>
      <p>Si no estás de acuerdo con la respuesta, tienes 15 días hábiles para acudir a la Secretaría Anticorrupción y Buen Gobierno. También puedes ir si no te contestan.</p>

      <h2>Si este aviso cambia</h2>
      <p>La versión nueva se publica en esta misma página, con su fecha arriba.</p>
    </>
  );
}
