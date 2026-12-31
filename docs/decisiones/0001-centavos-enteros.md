# 1. El dinero se guarda en centavos enteros

**Contexto.** Repartir $100 entre tres da 33.333…, y sumar decimales binarios deja diferencias de un centavo que después nadie sabe explicar.

**Decisión.** Todos los montos son enteros en centavos. Al repartir un platillo, cada persona recibe la parte entera y los centavos que sobran se dan uno por uno a quien tiene el residuo más grande. Al dividir la cuenta no guardo cuánto vale cada parte: es lo que falta entre las partes libres, redondeado hacia arriba. Con $100 entre tres salen $33.34, $33.33 y $33.33.

**Consecuencias.** Las partes siempre suman exacto. A cambio, alguien paga un centavo más, y si piden algo después del primer pago, los que faltan pagan más que quien ya pagó.

**Código.** `backend/app/servicios/reparto.py`, `backend/app/servicios/division.py`.
