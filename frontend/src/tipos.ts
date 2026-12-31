export type Porcion = { id: string; comensal_id: string; partes: number; monto_centavos: number; pagado_centavos: number; reservado_centavos: number };

export type Item = {
  id: string;
  platillo_id: string;
  nombre: string;
  precio_unitario_centavos: number;
  cantidad: number;
  importe_centavos: number;
  notas: string;
  cancelado: boolean;
  agregado_por: string | null;
  porciones: Porcion[];
};

export type Ronda = { id: string; numero: number; estado: "nuevo" | "preparando" | "listo" | "entregado"; enviada_en: string; items: Item[] };

export type Comensal = { id: string; alias: string; color: string | null; sin_telefono: boolean };

/** Acuerdo de la mesa para dividir. `cuota_centavos` es la siguiente parte por pagar. `respuestas` solo viene si el restaurante pide aceptarla. */
export type Division = { personas: number; tomadas: number; restantes: number; cuota_centavos: number; acordada_por: string | null; respuestas?: Record<string, boolean> };

/** Reparto que espera a que lo acepten quienes pagarían más. `montos` va por comensal. */
export type Propuesta = { id: string; item_id: string; propuesta_por: string; por_aceptar: string[]; montos: Record<string, number> };

/** Alguien avisó que quiere pagar en la mesa. No es un pago: falta que el personal lo confirme. */
export type Solicitud = { id: string; comensal_id: string; forma: "efectivo" | "tarjeta" | "wallet" | "spei"; total_centavos: number };

/** Con qué se puede pagar en el restaurante. */
export type Formas = { codi: boolean; efectivo: boolean; tarjeta: boolean; wallet: boolean; spei: { clabe: string; banco: string; titular: string } | null };

/** Cómo se le dice a cada método en pantallas y comprobantes. */
export const NOMBRE_METODO: Record<string, string> = { codi: "CoDi", efectivo: "Efectivo", terminal: "Terminal", spei: "Transferencia", saldo: "Saldo a favor" };

export type Sesion = {
  id: string;
  mesa: { id: string; numero: string };
  estado: "por_autorizar" | "abierta" | "cuenta_pedida" | "cerrada";
  version: number;
  pagada_en: string | null;
  comensales: Comensal[];
  yo: string | null;
  carrito: Item[];
  rondas: Ronda[];
  cuenta: {
    consumo_centavos: number;
    pagado_centavos: number;
    reservado_centavos: number;
    saldo_centavos: number;
    por_comensal: Record<string, { consumo_centavos: number; pagado_centavos: number; pendiente_centavos: number }>;
    saldo_a_favor: Record<string, number>;
  };
  pagos: { id: string; pagador_id: string | null; beneficiario_id: string | null; metodo: string; estado: string; monto_consumo_centavos: number; propina_centavos: number }[];
  solicitudes: Solicitud[];
  division: Division | null;
  propuestas: Propuesta[];
  codigo_corto?: string;
  codigo_bloqueado?: boolean; // solo para el personal
};

export type Platillo = { id: string; nombre: string; descripcion: string; precio_centavos: number; foto_url: string | null; disponible: boolean };
export type Categoria = { id: string; nombre: string; platillos: Platillo[] };

export const ESTADO_RONDA: Record<Ronda["estado"], string> = {
  nuevo: "Recibida en cocina",
  preparando: "Preparando",
  listo: "Lista para servir",
  entregado: "Entregada",
};

/** Un pago como lo regresa el servidor (resumen). El QR solo viene para quien paga. */
export type PagoResumen = {
  id: string;
  folio: number;
  estado: "creando_cobro" | "pendiente" | "pagado" | "expirado" | "cancelado" | "fallido" | "en_revision";
  metodo: string;
  canal: "qr" | "banco";
  pagado_en: string | null;
  monto_consumo_centavos: number;
  propina_centavos: number;
  total_centavos: number;
  sobrante_centavos: number;
  expira_en: string | null;
  motivo: string | null;
  qr_string?: string | null;
  qr_image?: string | null;
};

/** Quién responde por los datos personales: el restaurante, o quien opera la plataforma. */
export type Responsable = { nombre: string; domicilio: string; contacto: string };
