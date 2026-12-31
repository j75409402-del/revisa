# revisa

**Revisión de una empresa en 10 segundos**, con datos oficiales de la SEC.

Escribes un ticker de Estados Unidos y la terminal busca el último informe anual (10-K), muestra las cifras clave y revisa la empresa punto por punto, con una explicación sencilla y la regla usada en cada caso.

```bash
revisa NVDA
```

## Qué hace

1. Busca el ticker en la lista oficial de la SEC.
2. Descarga los datos XBRL del informe anual más reciente.
3. Muestra las cifras clave del año fiscal: ventas, ganancia neta, ganancia operativa, activos, pasivos, patrimonio, efectivo, flujo de caja operativo y deuda financiera.
4. Hace 8 revisiones. Cada una termina en verde (✓ cumple), amarillo (~ a revisar) o rojo (✗ no cumple). Si falta un dato, aparece "sin dato".
5. Da un resumen con puntos: verde = 1, amarillo = 0,5, rojo = 0.

### Las 8 revisiones y sus reglas

Las reglas son **reglas prácticas sencillas con fines educativos**, no juicios sobre la empresa. Los umbrales cambian mucho según el sector.

| # | Revisión | Verde | Amarillo | Rojo |
|---|----------|-------|----------|------|
| 1 | Ventas frente al año anterior | suben | bajan menos de 5% | bajan 5% o más |
| 2 | Ganancia neta positiva | mayor que cero | — | cero o negativa |
| 3 | Margen neto (ganancia neta / ventas) | 10% o más | entre 0% y 10% | negativo |
| 4 | Margen operativo (ganancia operativa / ventas) | 15% o más | entre 5% y 15% | menos de 5% |
| 5 | Deuda financiera / patrimonio | hasta 1,0x | hasta 2,0x | más de 2,0x |
| 6 | Caja / deuda de largo plazo | la caja cubre esa deuda | cubre al menos la mitad | cubre menos de la mitad |
| 7 | Flujo de caja libre (operativo − capex) | mayor que cero | — | cero o negativo |
| 8 | Retorno sobre patrimonio, ROE (ganancia neta / patrimonio) | 15% o más | entre 5% y 15% | menos de 5% |

Definiciones usadas:

- **Deuda financiera**: deuda de largo plazo, incluida la parte que vence en menos de un año, más préstamos a corto plazo y papel comercial. No incluye arrendamientos ni otras obligaciones.
- **Deuda de largo plazo**: la parte no corriente de la deuda de largo plazo.
- **Caja**: efectivo y equivalentes. No incluye inversiones a corto plazo.
- **Patrimonio**: el de los accionistas de la empresa (sin participaciones minoritarias, cuando el dato existe).
- **ROE**: usa el patrimonio al cierre del año. La recompra de acciones puede inflarlo; en empresas como Apple el ROE sale muy alto por esa razón.

## Instalación

Necesitas Python 3.9 o superior.

```bash
git clone <url-del-repositorio>
cd revisa
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

También puedes instalar solo las dependencias y usar el lanzador incluido:

```bash
pip install -r requirements.txt
./revisa AAPL
```

## Uso

```bash
revisa AAPL
revisa MSFT
revisa KO
revisa NVDA --sin-animacion     # sin animaciones
revisa NVDA --velocidad 0.6     # animación más rápida
revisa NVDA --ancho 46          # ancho fijo, útil para pantallas estrechas
revisa --help
```

Los datos se guardan en caché durante 12 horas en `~/.cache/revisa`, para no repetir descargas. La SEC pide identificarse con un User-Agent; puedes cambiarlo con la variable `REVISA_USER_AGENT`.

## Fuente de los datos

Solo se usan las API oficiales de SEC EDGAR:

- Lista de tickers: <https://www.sec.gov/files/company_tickers.json>
- Datos XBRL de cada empresa: <https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json>

Se usan los valores anuales (año fiscal completo) del último 10-K. Cuando una empresa usa otra etiqueta XBRL para el mismo concepto, se prueban las alternativas habituales (por ejemplo `Revenues` y `RevenueFromContractWithCustomerExcludingAssessedTax`). En pantalla aparece el número de accession del informe usado.

Comprobación: las ventas y la ganancia neta de Apple (año fiscal 2026: US$478.834 millones y US$132.175 millones) y de NVIDIA (año fiscal 2026: US$215.938 millones y US$120.067 millones) coinciden con sus 10-K publicados en EDGAR.

## Limitaciones

- Solo empresas que presentan 10-K, 20-F o 40-F con datos XBRL en dólares ante la SEC.
- Muchas empresas extranjeras cotizan en Estados Unidos como ADR y no presentan sus estados financieros ante la SEC. Por ejemplo, Schneider Electric (SBGSY): la herramienta lo explica con un mensaje claro en vez de fallar.
- No analiza bancos, aseguradoras ni empresas con estructuras contables especiales de forma distinta; en esos casos algunas revisiones pueden no tener sentido.
- Los datos dependen de cómo cada empresa etiqueta sus cifras en XBRL. Si falta una etiqueta, la revisión aparece como "sin dato".

## Aviso

Herramienta educativa, no es consejo de inversión. El pasado no garantiza resultados futuros. Verifica siempre las cifras en el informe original.

## Licencia

MIT. Ver [LICENSE](LICENSE).

---

Hecho por @MakarovsRD con IA.
