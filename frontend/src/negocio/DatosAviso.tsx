import { useEffect, useState } from "react";
import { api } from "../api";
import type { Responsable } from "../tipos";
import { useAviso } from "../ui/comun";

const VACIO: Responsable = { nombre: "", domicilio: "", contacto: "" };
const CAMPOS: { campo: keyof Responsable; titulo: string; ejemplo: string; largo: [number, number] }[] = [
  { campo: "nombre", titulo: "Nombre de la persona o empresa", ejemplo: "Como aparece en tus facturas", largo: [3, 160] },
  { campo: "domicilio", titulo: "Domicilio", ejemplo: "Calle, número, colonia, código postal y ciudad", largo: [10, 300] },
  { campo: "contacto", titulo: "Correo o teléfono para dudas sobre datos", ejemplo: "datos@turestaurante.mx", largo: [5, 120] },
];

/** Quién responde por los datos de los clientes. Sin esto, el aviso de privacidad queda incompleto. */
export default function DatosAviso({ slug }: { slug: string }) {
  const aviso = useAviso();
  const [datos, setDatos] = useState<Responsable>(VACIO);
  const [guardado, setGuardado] = useState<Responsable | null>();
  const [enviando, setEnviando] = useState(false);

  useEffect(() => {
    api<Responsable | null>("/api/panel/privacidad").then(
      (r) => {
        setGuardado(r);
        if (r) setDatos(r);
      },
      (e) => aviso(e instanceof Error ? e.message : "No pudimos cargar tu aviso de privacidad", true),
    );
  }, []);

  const guardar = async (e: React.FormEvent) => {
    e.preventDefault();
    setEnviando(true);
    try {
      const r = await api<Responsable>("/api/panel/privacidad", { method: "PUT", json: datos });
      setGuardado(r);
      setDatos(r);
      aviso("Guardado");
    } catch (err) {
      aviso(err instanceof Error ? err.message : "No se pudo guardar", true);
    } finally {
      setEnviando(false);
    }
  };

  if (guardado === undefined) return null;
  return (
    <form className="pila" onSubmit={guardar}>
      <h2 className="titulo-bloque">Aviso de privacidad</h2>
      <p className="pequeno suave" style={{ margin: 0 }}>
        Tus clientes ven estos datos antes de escribir su nombre. {!guardado && <b>Faltan para que tu aviso esté completo.</b>}
      </p>
      {CAMPOS.map(({ campo, titulo, ejemplo, largo }) => (
        <label key={campo} className="campo">
          <span>{titulo}</span>
          <input className="entrada" required minLength={largo[0]} maxLength={largo[1]} placeholder={ejemplo} value={datos[campo]} onChange={(e) => setDatos({ ...datos, [campo]: e.target.value })} />
        </label>
      ))}
      <div className="fila" style={{ justifyContent: "flex-start" }}>
        <button className="btn btn-oscuro btn-chico" disabled={enviando || JSON.stringify(datos) === JSON.stringify(guardado)}>Guardar</button>
        <a href={`/privacidad/${slug}`} target="_blank" rel="noreferrer">Ver mi aviso</a>
      </div>
    </form>
  );
}
