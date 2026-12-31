import { lazy, Suspense } from "react";
import type { Marca } from "../tema";

/** Adornos que llegan aparte del menú. Si no se pueden bajar, la pantalla sigue sin ellos. */
const adorno = <P extends { marca: Marca }>(cual: (m: typeof import("./marca")) => React.ComponentType<P>) => {
  const Pieza = lazy(() => import("./marca").then((m) => ({ default: cual(m) }), () => ({ default: (() => null) as React.ComponentType<P> })));
  return (p: P) => <Suspense fallback={null}><Pieza {...(p as any)} /></Suspense>;
};
export const FondoMarca = adorno((m) => m.FondoMarca);
export const Celebracion = adorno((m) => m.Celebracion);
