# 9. Cada restaurante elige su aspecto, dentro de una lista

**Contexto.** Un restaurante quiere que su menú se vea suyo: logo, colores, letra, fotos, ventanas, animaciones y hasta la pantalla de carga. La pantalla que se personaliza es la misma donde se paga.

**Decisión.** El aspecto se guarda como opciones con nombre (`ventana: "boleto"`, `carga: "vapor"`), que el servidor valida contra una lista cerrada. Cada opción llega a la pantalla como una clase y su dibujo vive en CSS. El panel arma el editor a partir de `opciones.json`, y una prueba compara ese archivo con lo que acepta el servidor.

Tres cosas no se pueden cambiar: el verde de lo pagado, el QR (siempre negro sobre blanco, sin filtros) y los avisos de error. Si unos colores no se leen, el editor avisa y ofrece arreglarlos.

**Lo que descarté.** Dejar que el dueño escriba CSS da más libertad, pero también permite tapar el total o imitar otra pantalla de pago, y cualquier cambio mío podría romper su diseño.

**Consecuencias.** Agregar una opción pide tres cambios: el modelo, `opciones.json` y su CSS. El menú sigue bajo 90 kB de JavaScript porque las opciones son CSS; el fondo, los festejos y las letras se bajan solo si se usan. Con «reducir movimiento» activado, las animaciones se apagan.

**Código.** `backend/app/servicios/marca.py`, `frontend/src/ui/esencia.css`, `frontend/src/negocio/EditorMarca.tsx`, `frontend/e2e/esencia.spec.ts`.
