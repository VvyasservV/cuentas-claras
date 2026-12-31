# 7. La mesa se cobra sola, pero la cierra el mesero

**Contexto.** Al dividir, alguien tenía que preguntar quién ya pagó y avisarle al mesero. Los celulares ya saben las dos cosas.

**Decisión.** Una persona propone entre cuántos dividir y las demás aceptan en su pantalla. Aceptar informa a la mesa, pero no es requisito: quien no contesta o prefiere pagar lo suyo no detiene a nadie. Cada respuesta guarda el número de personas que veía, así que si la división cambia hay que volver a aceptar.

La mesa queda pagada cuando hubo consumo, no se debe nada, el carrito está vacío y ningún cobro puede moverse todavía. En ese momento el mesero recibe un aviso y confirma el cierre con un toque. Si piden algo más, deja de estar pagada.

**Por qué no se cierra sola.** Una mesa cerrada expulsa a quienes siguen ahí, y un pago tardío tendría que revisarlo el dueño. Lo cambiaría después de un piloto que mida cuántas mesas piden algo más tras pagar.

**Consecuencias.** Viene apagado y se enciende en Panel → Acceso. Con la opción encendida, cada cambio de la mesa vuelve a calcular la cuenta. Quien no tiene celular no puede aceptar; su parte la cobra el mesero.

**Código.** `backend/app/servicios/division.py`, `backend/app/servicios/sesiones.py`, `frontend/src/cliente/Division.tsx`.
