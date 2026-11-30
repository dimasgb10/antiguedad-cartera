"""Calcula la antigüedad de las cuentas por cobrar a una fecha de corte.

Facturas: cliente,factura,moneda,emision,vencimiento,importe
Abonos: cliente,factura,moneda,fecha,importe (opcional: abono, un identificador).
Cada factura se identifica por cliente, factura y moneda. Las fechas son ISO
AAAA-MM-DD. Use importes positivos sin separador de miles ni símbolo monetario.
Se admiten hasta 24 dígitos enteros y 12 decimales. Los archivos son CSV UTF-8. Los registros posteriores al corte quedan fuera.

Las facturas repetidas, los abonos sin factura al corte y los pagos anteriores
a la emisión requieren corregir la entrada. Si dos pagos de una misma factura
tienen igual fecha e importe, añada la columna abono para poder distinguirlos.
La salida CSV se imprime en pantalla. Los saldos a favor se muestran separados
de la deuda y las monedas se informan por separado.
"""

import argparse
import csv
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, Inexact, localcontext


CLAVE = ("cliente", "factura", "moneda")
SEPARADORES = {"coma": ",", "punto-y-coma": ";", "tab": "\t"}
IMPORTE = re.compile(r"[0-9]{1,24}(?:[.,][0-9]{1,12})?")


def fecha_iso(texto):
    try:
        dia = date.fromisoformat(texto)
        if dia.isoformat() == texto:
            return dia
    except ValueError:
        pass
    raise ValueError("se espera una fecha válida con formato AAAA-MM-DD")


def leer_tramos(texto):
    try:
        limites = tuple(int(t.strip()) for t in texto.split(","))
    except ValueError:
        limites = ()
    if not limites or limites[0] < 1 or tuple(sorted(set(limites))) != limites:
        raise argparse.ArgumentTypeError("los tramos deben ser enteros positivos en orden creciente")
    return limites


def leer_filas(ruta, separador, obligatorias):
    with open(ruta, encoding="utf-8-sig", newline="") as archivo:
        lector = csv.reader(archivo, delimiter=separador, strict=True)
        columnas = [c.strip().casefold() for c in next(lector, ())]
        if len(set(columnas)) != len(columnas) or not set(obligatorias) <= set(columnas):
            raise ValueError(f"{ruta}: se requieren encabezados únicos y {', '.join(obligatorias)}")
        for fila in lector:
            if not fila:
                continue
            if len(fila) != len(columnas):
                raise ValueError(f"{ruta}, línea {lector.line_num}: cantidad incorrecta de campos")
            yield dict(zip(columnas, (c.strip() for c in fila))), f"{ruta}, línea {lector.line_num}"


def clave(fila):
    cliente, factura, moneda = (fila[c] for c in CLAVE)
    if not cliente or not factura or not moneda:
        raise ValueError("falta cliente, factura o moneda")
    return cliente, factura, moneda.upper()


def importe_positivo(texto):
    if not IMPORTE.fullmatch(texto):
        raise ValueError("importe inválido: use hasta 24 enteros y 12 decimales, sin separador de miles")
    valor = Decimal(texto.replace(",", "."))
    if valor <= 0:
        raise ValueError("el importe debe ser positivo")
    return valor


@dataclass
class Factura:
    emision: date
    vencimiento: date
    importe: Decimal
    abonado: Decimal = Decimal(0)


def armar_cartera(facturas, abonos, separador, corte):
    cartera = {}
    for fila, origen in leer_filas(facturas, separador, (*CLAVE, "emision", "vencimiento", "importe")):
        try:
            emision = fecha_iso(fila["emision"])
            if emision > corte:
                continue
            llave = clave(fila)
            if llave in cartera:
                raise ValueError("factura duplicada")
            vencimiento = fecha_iso(fila["vencimiento"])
            if vencimiento < emision:
                raise ValueError("el vencimiento precede a la emisión")
            cartera[llave] = Factura(emision, vencimiento, importe_positivo(fila["importe"]))
        except ValueError as error:
            raise ValueError(f"{origen}: {error}") from error

    vistos = set()
    for fila, origen in leer_filas(abonos, separador, (*CLAVE, "fecha", "importe")):
        try:
            fecha = fecha_iso(fila["fecha"])
            if fecha > corte:
                continue
            llave = clave(fila)
            if llave not in cartera:
                raise ValueError("el abono no tiene factura emitida al corte")
            documento = cartera[llave]
            if fecha < documento.emision:
                raise ValueError("el abono precede a la emisión de la factura")
            monto = importe_positivo(fila["importe"])
            if "abono" in fila:
                if not fila["abono"]:
                    raise ValueError("la columna abono requiere un identificador en cada pago")
                identidad = (llave, fila["abono"])
            else:
                identidad = (llave, fecha, monto)
            if identidad in vistos:
                raise ValueError("abono duplicado o ambiguo; revise sus identificadores")
            vistos.add(identidad)
            documento.abonado += monto
        except ValueError as error:
            raise ValueError(f"{origen}: {error}") from error
    return cartera


def clasificar(saldo, dias, limites):
    if saldo < 0:
        return "a_favor"
    if saldo == 0:
        return "saldada"
    if dias < 0:
        return "por_vencer"
    if dias == 0:
        return "vence_hoy"
    inicio = 1
    for limite in limites:
        if dias <= limite:
            return f"{inicio}-{limite}"
        inicio = limite + 1
    return f"mas_de_{limites[-1]}"


def texto_csv(valor):
    return "'" + valor if valor.startswith(("=", "+", "-", "@")) else valor


def informar(cartera, corte, limites, vista, separador, salida):
    csv_out = csv.writer(salida, delimiter=separador, lineterminator="\n")
    encabezado_detalle = (*CLAVE, "vencimiento", "dias_vencidos", "tramo", "importe", "abonado", "pendiente", "a_favor")
    encabezado_resumen = ("moneda", "tramo", "facturas", "pendiente", "a_favor")
    csv_out.writerow(encabezado_detalle if vista == "detalle" else encabezado_resumen)
    totales = defaultdict(lambda: [0, Decimal(0), Decimal(0)])
    for llave, doc in sorted(cartera.items()):
        saldo = doc.importe - doc.abonado
        dias = (corte - doc.vencimiento).days
        tramo = clasificar(saldo, dias, limites)
        pendiente = saldo if saldo > 0 else Decimal(0)
        favor = -saldo if saldo < 0 else Decimal(0)
        if vista == "detalle":
            csv_out.writerow((*map(texto_csv, llave), doc.vencimiento, max(dias, 0) if pendiente else 0, tramo,
                              *(format(x, "f") for x in (doc.importe, doc.abonado, pendiente, favor))))
        else:
            total = totales[llave[2], tramo]
            total[0] += 1
            total[1] += pendiente
            total[2] += favor
    rangos = [clasificar(1, limite, limites) for limite in limites]
    orden = ["por_vencer", "vence_hoy", *rangos, f"mas_de_{limites[-1]}", "saldada", "a_favor"]
    for moneda, tramo in sorted(totales, key=lambda k: (k[0], orden.index(k[1]))):
        cantidad, deuda, favor = totales[moneda, tramo]
        csv_out.writerow((texto_csv(moneda), tramo, cantidad, format(deuda, "f"), format(favor, "f")))


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("facturas", help="CSV de facturas")
    cli.add_argument("abonos", help="CSV de pagos aplicados a facturas")
    cli.add_argument("--corte", required=True, metavar="AAAA-MM-DD", help="fecha inclusiva del informe")
    cli.add_argument("--tramos", type=leer_tramos, default="30,60,90", help="límites de días vencidos separados por comas")
    cli.add_argument("--vista", choices=("detalle", "resumen"), default="detalle", help="detalle por factura o totales por moneda y tramo")
    cli.add_argument("--separador", choices=SEPARADORES, default="coma", help="delimitador de los CSV de entrada y de salida")
    args = cli.parse_args()
    try:
        with localcontext() as contexto:
            contexto.prec = 64
            contexto.traps[Inexact] = True
            corte = fecha_iso(args.corte)
            separador = SEPARADORES[args.separador]
            cartera = armar_cartera(args.facturas, args.abonos, separador, corte)
            informar(cartera, corte, args.tramos, args.vista, separador, sys.stdout)
    except Inexact:
        cli.exit(2, "Error: se excedió la precisión decimal admitida en el cálculo.\n")
    except (OSError, UnicodeError, csv.Error, ValueError) as error:
        cli.exit(2, f"Error: {error}\n")


if __name__ == "__main__":
    main()
