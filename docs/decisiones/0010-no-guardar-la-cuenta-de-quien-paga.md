# 10. No se guarda la cuenta de quien paga

**Contexto.** La confirmación de pey trae la CLABE y el banco de quien pagó. Para aplicar el pago basta con el folio, el monto, la moneda y el cobro al que corresponde.

**Decisión.** La respuesta completa vive en memoria mientras se aplica el pago. En la base queda el recorte de `servicios/evidencia.py`: folios, tipo, estado, monto, moneda, fechas, clave de rastreo y nuestro `pago_id`. Es una lista de lo permitido, así que un campo nuevo de pey no entra solo.

La migración 0016 recorta lo que ya estaba guardado. Las pruebas buscan la CLABE del simulador en todas las columnas de texto y JSON al terminar cada caso.

**Consecuencias.** Para devolver dinero hay que buscar el pago en pey con su folio. La migración no se puede deshacer, y los respaldos anteriores conservan los datos hasta que se borren.
