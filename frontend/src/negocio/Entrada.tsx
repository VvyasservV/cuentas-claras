import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import Negocio from "./Negocio";

export default function Entrada() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/negocio/*" element={<Negocio />} />
        <Route path="*" element={<Navigate to="/negocio" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
