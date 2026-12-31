# Prompt para crear tu propia versión de revisa

Copia el siguiente texto y pégalo en Grok, ChatGPT o Claude.

```text
Crea una herramienta de terminal en español llamada revisa. Se ejecuta así: python revisa.py NVDA. Debe ser un único archivo de Python 3.9 o superior (usa from __future__ import annotations) que solo dependa de requests y rich. El archivo debe llamarse revisa.py. Entrégame el código completo y ejecutable, sin omitir partes ni dejar marcadores.

OBJETIVO
Buscar la empresa por su ticker de Estados Unidos, descargar los datos XBRL de su informe anual más reciente desde SEC EDGAR, mostrar sus cifras y hacer 8 comprobaciones educativas. Usa solo datos descargados, nunca cifras inventadas.

1. DESCARGA E IDENTIFICACIÓN
- La SEC exige un encabezado User-Agent que identifique a quien hace las peticiones, con un nombre y un correo de contacto (ejemplo: "MiProyecto nombre@example.com"). Léelo de la variable de entorno REVISA_USER_AGENT. Si no está definida, muestra cómo definirla y termina sin hacer peticiones. Incluye estos comandos, cambiando el ejemplo por un nombre y un correo reales: en Windows PowerShell, $env:REVISA_USER_AGENT="MiProyecto nombre@example.com"; en Windows CMD, set REVISA_USER_AGENT=MiProyecto nombre@example.com; en macOS y Linux, export REVISA_USER_AGENT="MiProyecto nombre@example.com".
- Envía también Accept-Encoding: gzip, deflate y usa un timeout de 30 segundos.
- La SEC permite como máximo 10 peticiones por segundo. Deja al menos 0,15 segundos entre peticiones.
- Guarda las respuestas en caché durante 12 horas en ~/.cache/revisa. Si un archivo de caché está dañado, vuelve a descargarlo. Si no se puede escribir la caché, continúa.
- Muestra mensajes claros, sin trazas, ante errores de conexión, errores HTTP 403, 429 y otros. Si recibes 429, indica que hay que esperar antes de reintentar.

2. TICKER Y DATOS
- Normaliza el ticker: quita espacios, convierte a mayúsculas y elimina un $ inicial.
- Descarga https://www.sec.gov/files/company_tickers.json. Es un objeto cuyas filas contienen cik_str, ticker y title. Busca el ticker y acepta la variante que intercambia punto y guion (BRK.B y BRK-B).
- Con ese CIK descarga https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json, completando el CIK a 10 dígitos con ceros a la izquierda (AAPL: CIK0000320193.json). Los conceptos están en doc["facts"][taxonomía][etiqueta]["units"][unidad].

3. SELECCIÓN DEL PERÍODO ANUAL
- Acepta solo registros con form igual a 10-K, 10-K/A, 20-F, 20-F/A, 40-F o 40-F/A y con fp igual a FY. Usa únicamente la unidad USD.
- Para cada etiqueta busca primero en us-gaap y después en ifrs-full; usa la primera taxonomía que devuelva registros válidos.
- Flujos (ventas, ganancias, flujo de caja): exige start y end separados entre 330 y 400 días, para excluir trimestres.
- Saldos del balance: exige registros sin start.
- El último cierre es la fecha end más reciente entre: NetIncomeLoss, ProfitLoss, Revenues, RevenueFromContractWithCustomerExcludingAssessedTax y Revenue (como flujos), y Assets (como saldo). En caso de empate, elige el registro con filed más reciente. Usa el fy y el form de ese registro; si falta fy, usa el año de end.
- Extrae todas las cifras con esa misma fecha de cierre. El cierre del año anterior es la fecha end más reciente, entre 330 y 400 días antes, encontrada en los flujos de NetIncomeLoss, ProfitLoss, Revenues, RevenueFromContractWithCustomerExcludingAssessedTax o Revenue, y se usa para las ventas anteriores.
- Para cada concepto prueba las etiquetas en el orden indicado y toma la primera que tenga datos para esa fecha y ese tipo de registro. Si hay varias versiones, usa la de filed más reciente. Conserva el valor 0 cuando exista: 0 no es un dato faltante.

ETIQUETAS, EN ORDEN DE PRIORIDAD
Ventas: Revenues, RevenueFromContractWithCustomerExcludingAssessedTax, RevenueFromContractWithCustomerIncludingAssessedTax, SalesRevenueNet, SalesRevenueGoodsNet, RevenuesNetOfInterestExpense, Revenue, RevenueFromContractsWithCustomers
Ganancia neta: NetIncomeLoss, ProfitLoss, NetIncomeLossAvailableToCommonStockholdersBasic, ProfitLossAttributableToOwnersOfParent
Ganancia operativa: OperatingIncomeLoss, ProfitLossFromOperatingActivities
Activos: Assets
Pasivos: Liabilities
Patrimonio: StockholdersEquity, StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest, EquityAttributableToOwnersOfParent, Equity
Caja: CashAndCashEquivalentsAtCarryingValue, CashAndCashEquivalents, CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents, Cash
Flujo de caja operativo: NetCashProvidedByUsedInOperatingActivities, NetCashProvidedByUsedInOperatingActivitiesContinuingOperations, CashFlowsFromUsedInOperatingActivities
Capex: PaymentsToAcquirePropertyPlantAndEquipment, PaymentsToAcquireProductiveAssets, PaymentsForPropertyPlantAndEquipment, PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities

Para las ventas del año anterior, intenta primero la misma etiqueta usada para las ventas actuales y luego las alternativas. Si faltan los pasivos y existen los activos, calcúlalos como activos menos patrimonio total: usa StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest, luego Equity, y si no hay ninguno, el patrimonio normal.

4. DEUDA
La deuda financiera comprende la deuda de largo plazo, incluida su parte corriente, más préstamos a corto plazo y papel comercial. La "deuda de largo plazo" de la comprobación 6 es solo la parte no corriente. Todos estos son saldos del balance.
- T, deuda de largo plazo total: LongTermDebt, LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities, DebtAndCapitalLeaseObligations, Borrowings
- N, parte no corriente: LongTermDebtNoncurrent, LongTermDebtAndCapitalLeaseObligations, NoncurrentPortionOfNoncurrentBorrowings, LongtermBorrowings
- C, parte corriente: LongTermDebtCurrent, LongTermDebtAndCapitalLeaseObligationsCurrent, CurrentPortionOfLongtermBorrowings
- D: DebtCurrent

Calcula la base sin duplicar conceptos:
- Si existe T: deuda total = T. Deuda de largo plazo = N si existe; si no existe N y existe C, T menos C; si no existe ninguno de los dos, T.
- Si no existe T pero existe N o C: deuda de largo plazo = N o 0 si falta; deuda total = deuda de largo plazo + C (o 0 si falta C).
- Si no existe T, N ni C: ambas quedan como sin dato.
- Si la deuda total existe, súmale ShortTermBorrowings; si no existe, súmale CommercialPaper. Suma después OtherShortTermBorrowings si existe.
- Suma D solo si la deuda total existe, no se usó T, y no existen C, ShortTermBorrowings ni CommercialPaper.
- Muestra una nota de que el cálculo de deuda depende de las etiquetas disponibles y puede ser incompleto.

5. LAS 8 COMPROBACIONES
Si falta un dato necesario, marca "sin dato". Evalúa las condiciones en el orden verde, amarillo, rojo.
1. Ventas frente al año anterior: crecimiento = ventas / ventas anteriores - 1. Verde si crece (mayor que 0); amarillo si está entre -5% y 0%, sin incluir -5% (incluye ventas sin cambios); rojo si baja 5% o más. Sin dato si las ventas anteriores son 0.
2. Ganancia neta: verde si es mayor que 0; rojo si es 0 o negativa.
3. Margen neto: ganancia neta / ventas. Verde desde 10%; amarillo desde 0% hasta menos de 10%; rojo si es negativo. Sin dato si las ventas son 0.
4. Margen operativo: ganancia operativa / ventas. Verde desde 15%; amarillo desde 5% hasta menos de 15%; rojo por debajo de 5%. Sin dato si las ventas son 0.
5. Deuda / patrimonio: verde hasta 1,0x inclusive; amarillo hasta 2,0x inclusive; rojo por encima de 2,0x. Si el patrimonio es 0 o negativo, rojo.
6. Caja / deuda de largo plazo: verde desde 1,0x; amarillo desde 0,5x hasta menos de 1,0x; rojo por debajo de 0,5x. Si la deuda de largo plazo es 0 y existe el dato de caja, verde con el texto "sin deuda de largo plazo".
7. Flujo de caja libre: flujo de caja operativo menos el valor absoluto del capex. Verde si es mayor que 0; rojo si es 0 o negativo.
8. ROE: ganancia neta / patrimonio al cierre. Verde desde 15%; amarillo desde 5% hasta menos de 15%; rojo por debajo de 5%. Si el patrimonio es 0 o negativo, sin dato. Añade una nota de que las recompras de acciones pueden inflar el ROE.

6. SALIDA CON RICH
- Encabezado en un Panel y una Table con las cifras del año fiscal, en millones de dólares: ventas, ganancia neta, ganancia operativa, activos, pasivos, patrimonio, efectivo, flujo de caja operativo y deuda financiera.
- Muestra el nombre de la empresa, el formulario, el año fiscal, la fecha de cierre y el número de accession (accn) de la fuente.
- Muestra las 8 comprobaciones, cada una con símbolo y color: verde ✓ cumple, amarillo ~ a revisar, rojo ✗ no cumple, gris · sin dato. Incluye el valor y la regla aplicada.
- Añade una animación breve con Live o Spinner solo si la salida es una terminal. Acepta --sin-animacion y --ancho para fijar el ancho, y adapta el texto a pantallas estrechas.
- Puntuación: verde = 1, amarillo = 0,5, rojo = 0. El máximo es el número de comprobaciones con datos; excluye las que están sin dato e indica cuántas faltan. Evita dividir entre cero si no hay ninguna.
- Formato de números español: punto para miles y coma para decimales.

7. EMPRESAS EXTRANJERAS, ADR Y ERRORES
- Algunas empresas extranjeras presentan 20-F o 40-F ante la SEC: procésalas con las reglas anteriores si reportan en USD.
- Si el ticker no está en la lista, o companyfacts devuelve 404, no contiene facts o no tiene datos anuales en USD, termina con código 2 y un mensaje claro. Explica que el ticker puede estar mal escrito o que la empresa puede ser extranjera o un ADR que no publica datos XBRL anuales en dólares ante la SEC, y sugiere consultar el informe anual en la web de relaciones con inversores o en su regulador local. Indica la moneda disponible si encuentras otras monedas. Trata SBGSY (Schneider Electric) como ejemplo conocido de ADR sin esos datos.
- Si no se pasa un ticker, muestra la ayuda.

8. AVISO Y PRUEBAS
- Al final, siempre, muestra: "Herramienta educativa, no es consejo de inversión. Los datos pasados no garantizan resultados futuros. Los umbrales cambian según el sector y algunas comprobaciones no son adecuadas para bancos o aseguradoras. Verifica las cifras en el informe original." Muestra el aviso también cuando ocurra un error controlado.
- Añade pruebas automáticas sin conexión con datos ficticios para: alternativa de etiquetas, exclusión de trimestres, elección del dato más reciente, deuda sin duplicar, límites de cada umbral, patrimonio negativo, datos faltantes y ADR sin datos.
- Explica paso a paso cómo crear un entorno virtual, instalar requests y rich y ejecutar el programa en Windows, macOS y Linux.
- Si puedes ejecutar código, pruébalo con NVDA, KO y SBGSY. Si no puedes, dime cómo comprobar manualmente las ventas y la ganancia neta contra el informe original en EDGAR. No afirmes que ejecutaste pruebas que no ejecutaste.
```
