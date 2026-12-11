#!/usr/bin/env python3
"""
Conector CEAMSE — Radar de licitaciones.

De donde saca los datos:
  https://www.ceamse.gov.ar/categoria_compra_contratacion/licitaciones-publicas/
  Listado publico (WordPress, sin login) de las licitaciones publicas de CEAMSE
  (Coordinacion Ecologica Area Metropolitana S.E., empresa del Estado que opera los
  rellenos sanitarios del AMBA). Cada item trae fecha de publicacion, titulo con el
  numero ("Licitacion Publica Nacional Nro. 01/26"), una linea de objeto y el link
  a la ficha con los pliegos.

Por que sirve para el radar:
  CEAMSE opera una flota grande de maquinaria y camiones (palas cargadoras, equipos
  de compactacion, transporte): puede licitar neumaticos, cubiertas o rodados. Hoy el
  listado es chico (pocas licitaciones por ano), asi que casi siempre no habra nada:
  sirve de alarma.

Como lo lee:
  GET de las primeras PAGINAS del listado -> separa los <article> -> filtra por
  palabras clave de neumaticos (las del radar + 'rodado') sobre titulo + objeto; para
  las publicadas dentro de la ventana, tambien mira la ficha, porque el objeto del
  listado es una sola linea -> descarta ruido (mismo diccionario que PBAC) -> devuelve
  los dicts con la forma de los otros conectores.

Uso:
  python src/ceamse_mvp.py            # lo que matchea
  python src/ceamse_mvp.py --todo     # todo lo que lee (para ver que la pagina responde)
"""

import argparse
import datetime as dt
import html
import re
import ssl
import sys
import urllib.request

from pbac_mvp import KEYWORDS, es_ruido, norm

URL = "https://www.ceamse.gov.ar/categoria_compra_contratacion/licitaciones-publicas/"
COMPRADOR = "CEAMSE"
PAGINAS = 2            # ~10 items por pagina, de mas nueva a mas vieja
VENTANA_DIAS = 180     # solo lo publicado en los ultimos N dias va al radar
KEYWORDS_CEAMSE = KEYWORDS + ["rodado"]
MESES = {"ENE": 1, "FEB": 2, "MAR": 3, "ABR": 4, "MAY": 5, "JUN": 6, "JUL": 7,
         "AGO": 8, "SEP": 9, "SET": 9, "OCT": 10, "NOV": 11, "DIC": 12}
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) radar-licitaciones"}
SSL_CTX = ssl.create_default_context()


def _get(url, timeout=60):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
        return r.read().decode("utf-8", "replace")


def _texto(frag):
    t = re.sub(r"<(script|style).*?</\1>", " ", frag or "", flags=re.S)
    t = html.unescape(re.sub(r"<[^>]+>", " ", t))
    return re.sub(r"\s+", " ", t).strip()


def _fecha(txt):
    """'04 FEB 2026' -> date (o None)."""
    m = re.match(r"\s*(\d{1,2})\s+([A-Za-z]{3})\w*\s+(\d{4})", txt or "")
    if not m or m.group(2).upper() not in MESES:
        return None
    try:
        return dt.date(int(m.group(3)), MESES[m.group(2).upper()], int(m.group(1)))
    except ValueError:
        return None


def parsear_listado(pagina_html):
    """Devuelve [{fecha, titulo, objeto, url}] de una pagina del listado."""
    out = []
    for art in re.findall(r"<article\b.*?</article>", pagina_html, flags=re.S):
        m_f = re.search(r'class="date"[^>]*>(.*?)</span>', art, flags=re.S)
        m_a = re.search(r'<h2.*?<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', art, flags=re.S)
        m_p = re.search(r"<p>(.*?)</p>", art, flags=re.S)
        if not m_a:
            continue
        out.append({"fecha": _fecha(_texto(m_f.group(1)) if m_f else ""),
                    "titulo": _texto(m_a.group(2)), "url": m_a.group(1),
                    "objeto": _texto(m_p.group(1)) if m_p else ""})
    return out


def leer_listado(paginas=PAGINAS):
    items = []
    for n in range(1, paginas + 1):
        try:
            items += parsear_listado(_get(URL if n == 1 else f"{URL}page/{n}/"))
        except Exception as e:  # noqa: BLE001
            if n == 1:
                raise
            print(f"   ceamse: pagina {n} no disponible ({e})", file=sys.stderr)
            break
    return items


def _kw(texto):
    t = norm(texto)
    return [k for k in KEYWORDS_CEAMSE if k in t]


def _nro(titulo):
    m = re.search(r"(\d+/\d{2,4})", titulo)
    return m.group(1) if m else titulo


def recolectar(incluir_ruido=True, verbose=False, todo=False):
    """Lista de dicts normalizados (mismas claves que corredores/pbac/bac)."""
    items = leer_listado()
    hoy = dt.date.today()
    hits = []
    for it in items:
        reciente = it["fecha"] is None or (hoy - it["fecha"]).days <= VENTANA_DIAS
        if not todo and not reciente:
            continue
        texto = f"{it['titulo']} {it['objeto']}"
        kws = _kw(texto)
        if not kws and reciente:           # el listado trae una sola linea: mirar la ficha
            try:
                ficha = _texto(_get(it["url"]))
                kws = _kw(ficha)
                texto += " " + ficha
            except Exception as e:  # noqa: BLE001
                print(f"   ceamse: ficha {it['url']} no se pudo leer ({e})", file=sys.stderr)
        if not kws and not todo:
            continue
        ruido = es_ruido(texto)
        if ruido and not incluir_ruido and not todo:
            continue
        hits.append({
            "nro_proceso": _nro(it["titulo"]),
            "nombre": it["objeto"] or it["titulo"],
            "tipo": it["titulo"].split(" Nro")[0].strip(),
            "fecha_apertura": "",            # el listado no la trae; se ve en la ficha
            "fecha_publicacion": it["fecha"].strftime("%d/%m/%Y") if it["fecha"] else "",
            "estado": "",
            "unidad_ejecutora": COMPRADOR,
            "keywords_match": ",".join(kws),
            "es_ruido": ruido,
            "url": it["url"],
        })
    if verbose:
        print(f"   ceamse: {len(hits)} filas (de {len(items)} licitaciones leidas)")
    return hits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--todo", action="store_true", help="mostrar todo lo que lee, sin filtrar")
    a = ap.parse_args()
    filas = recolectar(incluir_ruido=True, verbose=True, todo=a.todo)
    for r in filas:
        marca = " [RUIDO]" if r["es_ruido"] else ""
        print(f"  {r['fecha_publicacion']:<11} {r['nro_proceso']:<9} {r['nombre'][:70]}"
              f"  kw={r['keywords_match'] or '-'}{marca}")
    if not filas:
        print("(Hoy no hay licitaciones de neumaticos/cubiertas/rodados recientes en CEAMSE.)")


if __name__ == "__main__":
    main()
