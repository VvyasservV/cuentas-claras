import { lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";
import "./estilos.css";
import { aplicarMarca, MARCA_BASE } from "./tema";
import { Carga, ProveedorAvisos } from "./ui/comun";

aplicarMarca(MARCA_BASE);

// Quien paga en la mesa no descarga el panel ni su enrutador, y al revés. Nunca se pasa de uno a otro.
const ruta = location.pathname;
const Pagina = lazy(() => (ruta.startsWith("/mesa/") ? import("./cliente/Mesa") : /^\/privacidad(\/|$)/.test(ruta) ? import("./Privacidad") : import("./negocio/Entrada")));

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ProveedorAvisos>
      <Suspense fallback={<Carga />}>
        <Pagina />
      </Suspense>
    </ProveedorAvisos>
  </StrictMode>,
);
