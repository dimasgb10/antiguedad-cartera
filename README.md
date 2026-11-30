# Antigüedad de cuentas por cobrar

Aplica los abonos a sus facturas hasta una fecha de corte. Muestra por moneda qué saldo está por vencer, cuánto está vencido y cuánto queda a favor.

## CSV de entrada

| Archivo | Columnas obligatorias |
| --- | --- |
| `facturas.csv` | `cliente`, `factura`, `moneda`, `emision`, `vencimiento`, `importe` |
| `abonos.csv` | `cliente`, `factura`, `moneda`, `fecha`, `importe` |

Usa fechas `AAAA-MM-DD` e importes positivos. Si dos abonos de una factura tienen la misma fecha e importe, añade a `abonos.csv` la columna `abono` con un identificador distinto para cada pago.

## Cómo ejecutarlo

Desde la carpeta del programa, usa Python 3 y archivos CSV en UTF-8 separados por comas.

```bash
python3 antiguedad_cartera.py facturas.csv abonos.csv --corte 2030-03-31 > cartera.csv
```

Sustituye la fecha del ejemplo por tu corte. Para agrupar por moneda y tramo de vencimiento, añade `--vista resumen` antes de `>`.
