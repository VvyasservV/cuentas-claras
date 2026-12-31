import { useEffect, useRef, useState } from "react";

const leer = () => {
  const [, , qr = "", vista = ""] = location.pathname.split("/");
  return { qr: decodeURIComponent(qr), vista: vista === "carrito" || vista === "pagar" ? vista : ("menu" as const) };
};

/** /mesa/:qr, /mesa/:qr/carrito y /mesa/:qr/pagar. Son tres: un enrutador completo pesaría más que el menú. */
export function useRuta() {
  const [ruta, setRuta] = useState(leer);
  useEffect(() => {
    const cambio = () => setRuta(leer());
    window.addEventListener("popstate", cambio);
    return () => window.removeEventListener("popstate", cambio);
  }, []);
  const ir = (vista: "menu" | "carrito" | "pagar") => {
    history.pushState(null, "", `/mesa/${encodeURIComponent(ruta.qr)}${vista === "menu" ? "" : `/${vista}`}`);
    setRuta(leer());
  };
  return { ...ruta, ir };
}

/** Al cambiar de pantalla, la lectura empieza en su título y no donde quedó la anterior. */
export function useAlTitulo(pantalla: string) {
  const anterior = useRef(pantalla);
  useEffect(() => {
    if (anterior.current === pantalla) return;
    anterior.current = pantalla;
    window.scrollTo(0, 0);
    const titulo = document.querySelector<HTMLElement>("main h1");
    titulo?.setAttribute("tabindex", "-1");
    titulo?.focus({ preventScroll: true });
  }, [pantalla]);
}
