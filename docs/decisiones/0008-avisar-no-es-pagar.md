# 8. Avisar cómo se va a pagar no es pagar

**Contexto.** CoDi se confirma solo porque pey avisa. El efectivo, la terminal y una transferencia no le avisan a la app, y muchos clientes quieren pagar así.

**Decisión.** El comensal elige la forma en su celular y eso crea un aviso (`solicitud_cobro`), que no es dinero ni aparta nada de la cuenta. El pago se crea cuando el mesero confirma que lo recibió, con el total que tiene a la vista. Si la cuenta cambió mientras tanto, no se cobra: el mesero ve el total nuevo y vuelve a confirmar. Confirmar dos veces el mismo aviso registra un solo pago.

Tarjeta, Apple Pay y Google Pay se cobran en la terminal del restaurante y piden el folio del voucher. La transferencia pide la clave de rastreo, y la pantalla le recuerda al mesero revisarla en el banco, porque una captura se puede falsificar.

**Lo que descarté.** Cobrar tarjetas en línea necesita un procesador, una cuenta por restaurante y una comisión por pago. Lo agregaría si un restaurante lo pide.

**Consecuencias.** La app confía en lo que confirma el personal; por eso cada pago guarda quién lo registró y su folio. La CLABE la ve cualquiera que abra el QR de la mesa, así que en la auditoría solo guardo sus últimos cuatro dígitos.

**Código.** `backend/app/servicios/solicitudes.py`, `backend/app/servicios/formas_pago.py`, `frontend/src/cliente/CobroEnMesa.tsx`, `frontend/src/negocio/QuierenPagar.tsx`.
