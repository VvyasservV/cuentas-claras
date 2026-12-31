import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "../api";
import * as impresora from "../impresion/impresora";
import type { Impresion } from "../impresion/tickets";
import { completar, type Marca } from "../tema";

export type Yo = { id: string; nombre: string; rol: "dueno" | "mesero" | "cocina"; restaurante_id: string };
export type Ajustes = {
  apertura_sesion: "mesero" | "cliente" | "cliente_autorizado";
  pide_codigo_sesion: boolean;
  comensal_puede_enviar: boolean;
  dividir_por_acuerdo: boolean;
  mesa_autonoma: boolean;
  max_unidades_ronda: number | null;
};
export type Config = { restaurante: { nombre: string; slug: string }; marca: Marca; impresion: Impresion; ajustes: Ajustes };

type Ctx = {
  yo: Yo;
  config: Config;
  recargar: () => Promise<void>;
  impresora: impresora.Estado;
  setImpresora: (e: impresora.Estado) => void;
};

const Contexto = createContext<Ctx | null>(null);
export const useNegocio = () => useContext(Contexto)!;

export function ProveedorNegocio({ yo, children }: { yo: Yo; children: ReactNode }) {
  const [config, setConfig] = useState<Config | null>(null);
  const [estado, setEstado] = useState<impresora.Estado>({ metodo: impresora.metodoGuardado(), conectada: false, nombre: "Impresora" });
  const recargar = async () => setConfig(await api<Config>("/api/panel/config"));
  useEffect(() => {
    recargar();
    impresora.reconectar().then(setEstado);
  }, []);
  if (!config) return <div className="cargando-negocio" />;
  return (
    <Contexto.Provider value={{ yo, config: { ...config, marca: completar(config.marca ?? {}) }, recargar, impresora: estado, setImpresora: setEstado }}>
      {children}
    </Contexto.Provider>
  );
}
