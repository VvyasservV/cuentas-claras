import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import Mesa from "./cliente/Mesa";
import Negocio from "./negocio/Negocio";
import "./estilos.css";
import { aplicarMarca, MARCA_BASE } from "./tema";
import { ProveedorAvisos } from "./ui/comun";

aplicarMarca(MARCA_BASE);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <ProveedorAvisos>
      <BrowserRouter>
        <Routes>
          <Route path="/mesa/:qr" element={<Mesa />} />
          <Route path="/negocio/*" element={<Negocio />} />
          <Route path="*" element={<Navigate to="/negocio" replace />} />
        </Routes>
      </BrowserRouter>
    </ProveedorAvisos>
  </StrictMode>,
);
