# 3. Un pago que llega tarde se registra

**Contexto.** Alguien puede pagar un QR cuando ya venció, cuando el mesero lo canceló o cuando otra persona cubrió esa parte. El dinero ya salió de su cuenta.

**Decisión.** Nunca rechazo dinero que pey confirma. Se aplica a lo que falte por pagar, y lo que sobra queda como saldo a favor de quien pagó. Si no se puede ligar a un cobro, aparece en la bandeja del dueño. El aviso de pey solo es una señal: antes de registrar nada consulto la transacción.

**Consecuencias.** La cuenta puede terminar con saldo a favor, y el dueño decide si lo devuelve o lo guarda como crédito. La mesa no se cierra mientras no lo decida.

**Código.** `backend/app/servicios/transacciones.py`, `backend/app/servicios/pagos.py`.
