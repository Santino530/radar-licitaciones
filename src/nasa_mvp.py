#!/usr/bin/env python3
"""
Conector Nucleoelectrica Argentina S.A. (NA-SA) — Radar de licitaciones.

De donde saca los datos:
  https://na-sa.com.ar/proveedores/home/licitaciones/vigentes  ->  pagina publica
  (sin usuario) del portal de proveedores. En un solo HTML vienen las tres listas de
  contrataciones vigentes, cada una en su pestaña: Sede Central (id="sede"),
  Atucha (id="cna") y Embalse (id="cne"). El detalle y la oferta si piden usuario.

Por que sirve para el radar:
  NA-SA licita por su cuenta (no entra por COMPR.AR) y San Justo Neumaticos ya se
  registro en el portal (30/12/2026).

Como lo lee:
  Baja el HTML -> saca las filas de las tablas -> filtra por palabras clave. A las del
  radar se suman las de VEHICULOS, porque NA-SA titula muy corto (50 letras) y los
  neumaticos pueden venir adentro de un "INSUMOS PARA VEHICULOS".
  Como es una planta industrial, "neumatico" y "camara" casi siempre son otra cosa
  (valvulas, posicionadores, camaras de muestreo): eso se marca como ruido aca.

Uso:
  python src/nasa_mvp.py                  # muestra lo que matchea
  python src/nasa_mvp.py --todas          # muestra todo lo publicado
"""

import argparse
import html
import re
import ssl
import sys
import time
import urllib.request

import pbac_mvp
from pbac_mvp import KEYWORDS, norm

URL = "https://na-sa.com.ar/proveedores/home/licitaciones/vigentes"
COMPRADOR = "Nucleoeléctrica Argentina (NA-SA)"
SEDES = {"sede": "Sede Central", "cna": "Atucha", "cne": "Embalse"}

KEYWORDS_VEHICULOS = ["vehiculo", "automotor", "rodado", "camioneta"]

RUIDO_NASA = [
    "posicionador", "valv", "actuador", "cilindro neum", "herramienta neum",
    "bomba neum", "camara de muestreo", "plomo-acido",
    "alquiler de vehiculo", "alq. de vehiculo", "alq. vehiculo",
    "adquisicion de vehiculo", "adq. de vehiculo", "adq. vehiculo",
    "seguro", "canto rodado",
]

SSL_CTX = ssl._create_unverified_context()
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) radar-licitaciones"}

_PESTANA = re.compile(r'<div id="(sede|cna|cne)" class="tab-pane')
_FILA = re.compile(r'<tr data-row-id="\d+">(.*?)</tr>', re.S)
_CELDA = re.compile(r"<td[^>]*>(.*?)</td>", re.S)
_FECHA = re.compile(r"(\d{4})-(\d{2})-(\d{2})(?: a las (\d{2}:\d{2}))?")


def es_ruido(texto):
    t = norm(texto)
    return pbac_mvp.es_ruido(texto) or any(p in t for p in RUIDO_NASA)


def descargar(intentos=4):
    ultimo_error = None
    for i in range(1, intentos + 1):
        try:
            req = urllib.request.Request(URL, headers=UA)
            with urllib.request.urlopen(req, timeout=60, context=SSL_CTX) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001  (server lento/inestable)
            ultimo_error = e
            print(f"   intento {i}: {e}, reintento ...", file=sys.stderr)
            time.sleep(3 * i)
    raise RuntimeError(f"NA-SA no devolvio la pagina ({ultimo_error})")


def leer_filas(pagina):
    """Todas las contrataciones publicadas, de las tres pestañas."""
    marcas = list(_PESTANA.finditer(pagina))
    if len(marcas) != len(SEDES):
        raise RuntimeError("NA-SA cambio la pagina: no estan las tres pestañas")
    filas = []
    for i, m in enumerate(marcas):
        fin = marcas[i + 1].start() if i + 1 < len(marcas) else len(pagina)
        for f in _FILA.finditer(pagina, m.end(), fin):
            c = [" ".join(html.unescape(re.sub(r"<[^>]+>", " ", x)).split())
                 for x in _CELDA.findall(f.group(1))]
            if len(c) < 4:
                continue
            fecha = _FECHA.search(c[3])
            apertura = ""
            if fecha:
                a, me, d, hora = fecha.groups()
                apertura = f"{d}/{me}/{a}" + (f" {hora}" if hora else "")
            t = norm(c[1])
            filas.append({
                "nro_proceso": c[0],
                "nombre": c[1],
                "tipo": c[2],
                "fecha_apertura": apertura,
                "estado": "",
                "unidad_ejecutora": f"{COMPRADOR} · {SEDES[m.group(1)]}",
                "keywords_match": ",".join(
                    k for k in KEYWORDS + KEYWORDS_VEHICULOS if k in t),
                "es_ruido": es_ruido(c[1]),
            })
    if not filas:
        raise RuntimeError("NA-SA cambio la pagina: no se leyo ninguna fila")
    return filas


def recolectar(incluir_ruido=True, verbose=False):
    """La usa el orquestador (src/radar.py)."""
    filas = leer_filas(descargar())
    hits = [r for r in filas if r["keywords_match"]
            and (incluir_ruido or not r["es_ruido"])]
    if verbose:
        print(f"   nasa: {len(hits)} filas (de {len(filas)} contrataciones publicadas)")
    return hits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--todas", action="store_true")
    args = ap.parse_args()
    filas = leer_filas(descargar())
    print(f"{len(filas)} contrataciones publicadas")
    for r in filas:
        if args.todas or r["keywords_match"]:
            marca = " [RUIDO]" if r["keywords_match"] and r["es_ruido"] else ""
            print(f"  {r['fecha_apertura']:<17} {r['nro_proceso']} {r['nombre']}{marca}")


if __name__ == "__main__":
    main()
