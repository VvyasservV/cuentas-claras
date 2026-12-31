import { lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";
import "./estilos.css";
import { aplicarMarca, MARCA_BASE } from "./tema";
import { ProveedorAvisos } from "./ui/comun";

aplicarMarca(MARCA_BASE);

// Quien paga en la mesa no descarga el panel ni su enrutador, y al revés. Nunca se pasa de uno a otro.
const Pagina = lazy(() => (location.pathname.startsWith("/mesa/") ? import("./cliente/Mesa") : import("./negocio/Entrada")));

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ProveedorAvisos>
      <Suspense fallback={<div className="cargando" role="status" aria-label="Cargando" />}>
        <Pagina />
      </Suspense>
    </ProveedorAvisos>
  </StrictMode>,
);
