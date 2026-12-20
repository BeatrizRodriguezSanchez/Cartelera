#!/usr/bin/env python3
"""Recoge las sesiones de cine de Valencia desde Sensacine y las guarda en data.json.

Uso:  python scraper/scrape.py
Si no consigue ninguna sesión, termina con error y NO sobrescribe data.json.
"""
import datetime as dt
import json
import re
import sys
import time
import unicodedata
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

BASE = "https://www.sensacine.com"
PROVINCIA = BASE + "/cines/provincias-27391/"   # cines de la provincia de Valencia
DAYS = 14          # días que se recogen, empezando por hoy
PAUSE = 1.5        # segundos de espera entre peticiones (sé amable con el servidor)
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data.json"
DEBUG = ROOT / "debug"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; cartelera-personal/1.0)",
           "Accept-Language": "es-ES,es;q=0.9"}

# "match": texto que debe aparecer en el nombre del cine en Sensacine (sin acentos, en minúsculas).
# "sensacine_id": opcional, para fijar el cine si la búsqueda por nombre falla (ej. "E0454").
CINES = [
    {"id": "park",  "match": "abc park", "sensacine_id": "E0040"},
    {"id": "turia", "match": "abc gran turia", "sensacine_id": "E0037"},
    {"id": "yelmo", "match": "yelmo mercado de campanar", "sensacine_id": "E0773"},
    {"id": "lys",   "match": "cines lys", "sensacine_id": "E0187"},
    {"id": "aqua",  "match": "ocine premium aqua", "sensacine_id": "E0474"},
    {"id": "kin",   "match": "kinepolis valencia", "sensacine_id": "E0454"},
    {"id": "mn4",   "match": "mn4", "sensacine_id": "E0287"},
    {"id": "filmo", "fuente": "ivc"},   # La Filmoteca no está en Sensacine: se lee de la web del IVC
    {"id": "star",  "match": "autocine star", "sensacine_id": "E0104"},
]

MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7,
         "agosto": 8, "septiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}
RE_CABECERA = re.compile(r"^(\d{1,2}) de ([a-záéíóú]+) de (\d{4}) - En (.+)$", re.I)
RE_GENERO = re.compile(r"^\d{1,2} de [a-záéíóú]+ de \d{4} \| ([^/]+?)(?: / .*)?$", re.I)
RE_HORA = re.compile(r"^(\d{1,2}):(\d{2})\b")


def log(*a):
    print(*a, flush=True)


def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def get(sess, url):
    time.sleep(PAUSE)
    try:
        return sess.get(url, timeout=30)
    except requests.RequestException as e:
        log("   error de red:", e)
        return None


def descubrir(sess):
    """Busca en las páginas de cines de la provincia el identificador de cada cine."""
    encontrados = {}
    for page in range(1, 6):
        url = PROVINCIA + (f"?page={page}" if page > 1 else "")
        r = get(sess, url)
        if r is None or not r.ok:
            break
        soup = BeautifulSoup(r.text, "html.parser")
        for a in soup.select('a[href*="/cines/cine/E"]'):
            m = re.search(r"/cines/cine/(E\d+)/", a.get("href", ""))
            if not m:
                continue
            bloque = a.find_parent("li") or a
            texto = norm(bloque.get_text(" ", strip=True))
            for c in CINES:
                if c["id"] not in encontrados and norm(c["match"]) in texto:
                    encontrados[c["id"]] = m.group(1)
    return encontrados


def parse_html(html, fecha):
    """Lee una página de cine de Sensacine. Devuelve {titulo: {"g": genero, "s": {(hora, version)}}}."""
    soup = BeautifulSoup(html, "html.parser")
    titulos = {h.get_text(" ", strip=True) for h in soup.select("h2 a[href*='/peliculas/pelicula-']")}
    lineas = [l.strip() for l in soup.get_text("\n").split("\n") if l.strip()]
    res, peli, version = {}, None, None
    for l in lineas:
        if l in titulos:
            peli, version = l, None
            res.setdefault(peli, {"g": None, "s": set()})
            continue
        if not peli:
            continue
        g = RE_GENERO.match(l)
        if g and not res[peli]["g"]:
            res[peli]["g"] = g.group(1).strip()
            continue
        c = RE_CABECERA.match(l)
        if c:
            mes = MESES.get(c.group(2).lower())
            d = f"{c.group(3)}-{mes:02d}-{int(c.group(1)):02d}" if mes else None
            version = ("VOSE" if "original" in c.group(4).lower() else "Doblada") if d == fecha else None
            continue
        h = RE_HORA.match(l)
        if h and version:
            res[peli]["s"].add((f"{int(h.group(1)):02d}:{h.group(2)}", version))
    return {t: v for t, v in res.items() if v["s"]}


def parse_json(data, fecha):
    """Lee la respuesta JSON interna de Sensacine, si existe."""
    res = {}
    for r in data.get("results", []):
        titulo = (r.get("movie") or {}).get("title")
        for clave, lista in (r.get("showtimes") or {}).items():
            version = "VOSE" if clave == "original" else "Doblada"
            for s in lista or []:
                m = re.match(rf"{fecha}T(\d{{2}}:\d{{2}})", s.get("startsAt", ""))
                if titulo and m:
                    res.setdefault(titulo, {"g": None, "s": set()})["s"].add((m.group(1), version))
    return res


def dia_json(sess, sid, fecha):
    acumulado, pagina, ultimo = {}, 1, ""
    while pagina <= 5:
        url = f"{BASE}/_/showtimes/theater-{sid}/d-{fecha}/" + (f"p-{pagina}/" if pagina > 1 else "")
        r = get(sess, url)
        if r is None or not r.ok:
            break
        try:
            data = r.json()
        except ValueError:
            break
        ultimo = r.text
        for t, v in parse_json(data, fecha).items():
            acumulado.setdefault(t, {"g": None, "s": set()})["s"] |= v["s"]
        if pagina >= (data.get("pagination") or {}).get("totalPages", 1):
            break
        pagina += 1
    return acumulado, ultimo


def dia_html(sess, sid, fecha):
    r = get(sess, f"{BASE}/cines/cine/{sid}/?date={fecha}")
    if r is None or not r.ok:
        return {}, ""
    return parse_html(r.text, fecha), r.text


IVC_URL = "https://ivc.gva.es/es/audiovisuales/programacion/programacion-dias?filtro=sede-1"
MESES_CORTOS = {"ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6,
                "jul": 7, "ago": 8, "sep": 9, "oct": 10, "nov": 11, "dic": 12}
RE_SESION = re.compile(r"(\d{1,2})\s*(ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)\s*"
                       r"(?:lun|mar|mié|jue|vie|sáb|dom)\s*(\d{1,2}):(\d{2})\s*h", re.I)


def parse_filmoteca(html, hoy, dias):
    """Lee la programación por días del IVC. Devuelve {fecha: {titulo: {(hora, version)}}} (solo València)."""
    soup = BeautifulSoup(html, "html.parser")
    titulos = []
    for a in soup.select("h2 a[href*='/pelicula-'], h2 a[href*='/programa-']"):
        t = a.get_text(" ", strip=True)
        if t and t not in titulos:
            titulos.append(t)
    texto = re.sub(r"\s+", " ", soup.get_text(" "))
    marcas = list(RE_SESION.finditer(texto))
    res = {}
    for i, m in enumerate(marcas):
        fin = marcas[i + 1].start() if i + 1 < len(marcas) else len(texto)
        bloque = texto[m.end():fin]
        if not re.search(r"Val[eè]ncia\s*-\s*Edificio Rialto", bloque):
            continue
        cand = sorted((bloque.find(t), -len(t), t) for t in titulos if t in bloque)
        if not cand:
            continue
        titulo = cand[0][2]
        try:
            d = dt.date(hoy.year, MESES_CORTOS[m.group(2).lower()], int(m.group(1)))
            if d < hoy.date() - dt.timedelta(days=60):
                d = d.replace(year=hoy.year + 1)
        except ValueError:
            continue
        fecha = d.isoformat()
        if fecha not in dias:
            continue
        version = "VOSE" if re.search(r"\bV\.?O\.?S", bloque.upper()) else "Doblada"
        hora = f"{int(m.group(3)):02d}:{m.group(4)}"
        res.setdefault(fecha, {}).setdefault(titulo.capitalize(), set()).add((hora, version))
    return res


ESTRATEGIAS = {"json": dia_json, "html": dia_html}


def main():
    sess = requests.Session()
    sess.headers.update(HEADERS)
    hoy = dt.datetime.now(ZoneInfo("Europe/Madrid"))
    dias = [(hoy.date() + dt.timedelta(i)).isoformat() for i in range(DAYS)]
    log("Buscando cines en Sensacine...")
    ids = descubrir(sess)
    sesiones = {d: {} for d in dias}
    pelis, informe, total = {}, [], 0
    for c in CINES:
        if c.get("fuente") == "ivc":
            log(f"- {c['id']} (IVC)")
            r = get(sess, IVC_URL)
            por_dia = parse_filmoteca(r.text, hoy, dias) if r is not None and r.ok else {}
            n_cine = 0
            for fecha, pelis_dia in por_dia.items():
                sesiones[fecha][c["id"]] = {t: sorted(v) for t, v in pelis_dia.items()}
                n_cine += sum(len(v) for v in pelis_dia.values())
            log(f"   {n_cine} sesiones")
            if n_cine == 0 and r is not None:
                DEBUG.mkdir(exist_ok=True)
                (DEBUG / f"{c['id']}.txt").write_text(r.text[:200000], encoding="utf-8")
            informe.append({"id": c["id"], "sid": "ivc", "n": n_cine})
            total += n_cine
            continue
        sid = c.get("sensacine_id") or ids.get(c["id"])
        if not sid:
            log(f"- {c['id']}: no encontrado en Sensacine")
            informe.append({"id": c["id"], "sid": None, "n": 0})
            continue
        log(f"- {c['id']} ({sid})")
        orden, n_cine, crudo = list(ESTRATEGIAS), 0, ""
        for fecha in dias:
            res = {}
            for nombre in orden:
                res, raw = ESTRATEGIAS[nombre](sess, sid, fecha)
                crudo = raw or crudo
                if res:
                    orden = [nombre] + [o for o in orden if o != nombre]
                    break
            if not res:
                continue
            sesiones[fecha][c["id"]] = {t: sorted(v["s"]) for t, v in res.items()}
            for t, v in res.items():
                if v["g"]:
                    pelis.setdefault(t, {})["g"] = v["g"]
            n_cine += sum(len(v["s"]) for v in res.values())
        log(f"   {n_cine} sesiones (método preferido: {orden[0]})")
        if n_cine == 0 and crudo:
            DEBUG.mkdir(exist_ok=True)
            (DEBUG / f"{c['id']}.txt").write_text(crudo[:200000], encoding="utf-8")
        informe.append({"id": c["id"], "sid": sid, "n": n_cine})
        total += n_cine
    if total == 0:
        log("ERROR: no se ha conseguido ninguna sesión. data.json no se modifica.")
        sys.exit(1)
    salida = {"generated": hoy.isoformat(timespec="minutes"), "days": dias, "cinemas": informe,
              "films": pelis, "sessions": sesiones}
    OUT.write_text(json.dumps(salida, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    log(f"Listo: {total} sesiones guardadas en {OUT.name}")


if __name__ == "__main__":
    main()



if __name__ == "__main__":
    main()
