#!/usr/bin/env python3
"""Reeldibs · generador de quizzes: datos de Wikidata (CC0) contrastados con Wikipedia.

Genera www/data/quiz_auto.json con:
  peliculas: {clave: [[nivel, pregunta, opciones|{n,u}, curiosidad], ...]}  (clave = título en minúsculas del catálogo)
  cinefilo:  [[nivel, pregunta, opciones|{n,u}, curiosidad, [etiquetas]], ...]
Las opciones tipo test llevan la correcta en primer lugar; la app las baraja.
Un dato solo entra si está en Wikidata Y en la ficha de Wikipedia, en su campo (director, música, fotografía…).
Si las dos fuentes no coinciden, no hay pregunta.
"""
import json, os, pickle, re, sys, concurrent.futures as cf, time, random, hashlib, datetime, unicodedata, urllib.request, urllib.parse
from html import unescape
from expertas import fichas, limpio

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Solo se leen títulos y años para buscarlos en Wikidata: los datos de plataformas no se guardan en este repositorio
CAT = "https://txsbufjfubrijhisrxvp.supabase.co/functions/v1/catalogo"
CINES = "https://txsbufjfubrijhisrxvp.supabase.co/functions/v1/cartelera?pelis=quiz"
OUT = os.path.join(ROOT, "www/data/quiz_auto.json")
CACHE = os.path.join(ROOT, "scripts/cache/wikidata_ids.json")
UA = "ReeldibsQuiz/1.0 (https://github.com/Varelitaaaaa/Reeldibs-app; generador de quizzes)"
API = "https://www.wikidata.org/w/api.php"
SPARQL = "https://query.wikidata.org/sparql"
LIGHT = "--light" in sys.argv  # pruebas rápidas


def http(url, params=None, post=None, tries=6):
    for i in range(tries):
        try:
            if post is not None:
                req = urllib.request.Request(url, data=urllib.parse.urlencode(post).encode(),
                    headers={"User-Agent": UA, "Accept": "application/sparql-results+json",
                             "Content-Type": "application/x-www-form-urlencoded"})
            else:
                req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params),
                    headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.load(r)
        except Exception as e:
            print("  reintento", i + 1, url[:40], type(e).__name__, str(e)[:160], flush=True)
            ra = getattr(e, "headers", None) and e.headers.get("Retry-After")
            time.sleep(int(ra) + 2 if ra and ra.isdigit() else (30 if "429" in str(e) else 5) * (i + 1))
    raise RuntimeError("Sin respuesta de " + url)


API_ERR = [0]
def api(**p):
    p.update(format="json")
    time.sleep(0.1)
    r = http(API, p)
    for k in range(4):  # buscador saturado: esperar y repetir
        if "too-busy" not in json.dumps(r.get("error", "")): break
        time.sleep(4 * (k + 1)); r = http(API, p)
    if "error" in r:
        API_ERR[0] += 1
        if API_ERR[0] <= 5: print("  error API:", json.dumps(r["error"])[:300], flush=True)
    return r


def sparql(q):
    time.sleep(0.6)
    return http(SPARQL, post={"query": q, "format": "json"})["results"]["bindings"]


QID = re.compile(r"^Q\d+$")
def qid(uri): return uri.rsplit("/", 1)[-1]
def ok_label(s): return bool(s) and not QID.match(s) and len(s) < 90
def year_of(s):
    m = re.match(r"^-?(\d{4})-", s or "")
    return int(m.group(1)) if m else None


def values(ids):
    return " ".join("wd:" + i for i in ids)


def batched(ids, n=120):
    ids = list(ids)
    for b in range(0, len(ids), n):
        yield ids[b:b + n]


# ---------- 1. Emparejar el catálogo con Wikidata ----------
FILMISH = {"Q11424", "Q202866", "Q24869", "Q506240", "Q5398426", "Q1259759", "Q526877", "Q581714",
           "Q117467246", "Q63952888", "Q20650540", "Q93204", "Q229390", "Q24862", "Q17517379",
           "Q3464665", "Q2431196", "Q431289", "Q13593818", "Q1261214", "Q15416", "Q336144"}


def match_catalog(items):
    cache = json.load(open(CACHE, encoding="utf8")) if os.path.exists(CACHE) else {}
    semana = datetime.date.today().day % 7 == 0  # los no encontrados se reintentan una vez por semana
    todo = [x for x in items if x["t"].lower() not in cache or semana and not cache[x["t"].lower()]]
    if LIGHT: todo = todo[:40]
    imdb = {x["i"]: x["t"].lower() for x in items if x.get("i")}  # con el identificador de IMDb no hay que adivinar
    for b in batched(imdb, 300):
        for r in sparql("SELECT ?f ?i WHERE { VALUES ?i { " + " ".join(f'"{i}"' for i in b) + " } ?f wdt:P345 ?i }"): cache[imdb[r["i"]["value"]]] = qid(r["f"]["value"])
    todo = [x for x in todo if not cache.get(x["t"].lower())]
    print("Catálogo:", len(items), "títulos ·", len(todo), "por emparejar")
    # Primero, por título exacto (rápido y sin buscador); lo que quede, con el buscador
    cand = {}; formas = {}
    for x in todo:
        for v, lang in ((x["t"], "es"), (x["t"], "en"), (x.get("o"), "en"), (x.get("o"), "es"), (x.get("o"), "mul"), (x["t"], "mul")):
            if v: formas.setdefault((v.replace("\\", "").replace('"', '\\"'), lang), set()).add(x["t"].lower())
    for b in batched(formas, 150):
        for r in sparql("SELECT DISTINCT ?f ?l WHERE { VALUES ?l { " + " ".join(f'"{v}"@{g}' for v, g in b) + " } ?f rdfs:label ?l ; wdt:P577|wdt:P580 ?d }"):
            l = r["l"]
            for k in formas.get((l["value"].replace('"', '\\"'), l["xml:lang"]), ()): cand.setdefault(k, []).append(qid(r["f"]["value"]))
    print("  por título exacto:", len(cand), flush=True)
    exactos = dict(cand)
    for x in todo:
        if x["t"].lower() in exactos: continue
        found = []
        variants = list(dict.fromkeys(v for v in (x["t"], x.get("o")) if v))
        if ":" in x["t"]: variants.append(x["t"].split(":")[0].strip())
        for v in variants:
            for lang in ("es", "en"):
                r = api(action="wbsearchentities", search=v, language=lang, uselang="es", type="item", limit=8)
                found += [s["id"] for s in r.get("search", [])]
        cand[x["t"].lower()] = list(dict.fromkeys(found))
        if len(cand) % 50 == 0: print("  buscados", len(cand), flush=True)
    allc = sorted({c for l in cand.values() for c in l})
    info = {}
    for b in batched(allc, 150):
        q = f"""SELECT ?c ?t ?d ?s ?dir WHERE {{ VALUES ?c {{ {values(b)} }}
          OPTIONAL {{ ?c wdt:P31 ?t }} OPTIONAL {{ ?c wdt:P577 ?d }} OPTIONAL {{ ?c wdt:P580 ?s }} OPTIONAL {{ ?c wdt:P57 ?dir }} }}"""
        for r in sparql(q):
            c = qid(r["c"]["value"]); e = info.setdefault(c, {"t": set(), "y": set(), "dir": False})
            if "t" in r: e["t"].add(qid(r["t"]["value"]))
            for k in ("d", "s"):
                if k in r:
                    y = year_of(r[k]["value"])
                    if y: e["y"].add(y)
            if "dir" in r: e["dir"] = True
    if todo:
        x0 = todo[0]; print("  ejemplo:", x0["t"], x0["y"], cand.get(x0["t"].lower()), [(c, info.get(c)) for c in cand.get(x0["t"].lower(), [])[:3]])
    # Mismo título y mismo año no basta (hay dos «Titanic»): tiene que coincidir alguien del equipo o del reparto
    vale = {x["t"].lower(): [c for c in dict.fromkeys(cand[x["t"].lower()]) if c in info and (info[c]["t"] & FILMISH or info[c]["dir"])
                             and any(abs(y - x["y"]) <= 1 for y in info[c]["y"])] for x in todo}
    GENTE = ("P57", "P170", "P161")
    E = {c: [vid(v) for P in GENTE for v in vals(e, P)] for c, e in entidades({c for l in vale.values() for c in l}, "claims")}
    N = {v: [l["value"] for l in e.get("labels", {}).values()] for v, e in entidades({v for l in E.values() for v in l}, "labels")}
    for x in todo:
        k = x["t"].lower(); txt = norm(" ".join(v for v in (x.get("c"), x.get("s")) if v))
        cache[k] = next((c for c in vale[k] if any(dice(txt, N.get(v, [])) for v in E.get(c, []))), None)
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    json.dump(cache, open(CACHE, "w", encoding="utf8"), ensure_ascii=False, indent=0, sort_keys=True)
    hit = sum(1 for x in items if cache.get(x["t"].lower()))
    print("Emparejados:", hit, "de", len(items))
    return cache


# ---------- 2. Hechos de cada obra, contrastados ----------
LAB = 'SERVICE wikibase:label { bd:serviceParam wikibase:language "es,mul,en". }'
ROLES = {"P57": "dir", "P170": "creador", "P86": "musica", "P58": "guion", "P344": "foto", "P1040": "montaje"}
# Campo de la ficha de Wikipedia donde tiene que aparecer cada oficio
CAMPO = {"dir": "directors?|directed_by|dirección|dirigida_por", "creador": "creators?|created_by|developers?|creador(?:es)?", "musica": "music|composers?|theme_music_composer|música",
         "guion": "writers?|screenplay|story|written_by|gui[oó]n", "foto": "cinematography|cinematographer|fotografía", "montaje": "editing|editors?|montaje"}
CAT_OSCAR = {"Best Director": "a la mejor dirección", "Best Cinematography": "a la mejor fotografía", "Best Film Editing": "al mejor montaje",
             "Best Original Score": "a la mejor banda sonora", "Best Costume Design": "al mejor vestuario", "Best Actor": "al mejor actor",
             "Best Actress": "a la mejor actriz", "Best Supporting Actor": "al mejor actor de reparto", "Best Supporting Actress": "a la mejor actriz de reparto",
             "Best Production Design": "al mejor diseño de producción", "Best Writing, Original Screenplay": "al mejor guion original",
             "Best Writing, Adapted Screenplay": "al mejor guion adaptado"}


def norm(t):
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()
    return " " + re.sub(r"[^a-z0-9]+", " ", t) + " "


def limpia(l):
    l = re.sub(r"(?: (?:o|y|e|u|en|y en))+$", "", (l or "").strip(" ‹›,;:")); return limpia_(l.rstrip(")") if l.count(")") > l.count("(") else l)
def limpia_(l):  # «Gianfranco Rosi (director)», «Anexo:Óscar…»
    return re.sub(r"^Anexo:", "", re.sub(r"\s*\([^)]*\)$", "", l or "")).strip()


def junto(t): return norm(t).replace(" ", "")


def dice(texto, nombres):
    """¿Aparece alguna forma del nombre? Nombre completo, o nombre de pila y último apellido."""
    for n in nombres:
        n = norm(n).split()
        if n and (" " + " ".join(n) + " " in texto or (len(n) > 2 and f" {n[0]} {n[-1]} " in texto)): return True
    return False


def campo(wt, nombres):
    m = re.search(rf"\n\s*\|\s*(?:{nombres})\s*=(.*?)(?=\n\s*\|\s*\w+\s*=|\n\}}\}})", wt, re.S)
    return norm(m.group(1)) if m and len(norm(m.group(1)).strip()) > 3 else None


TITULOS = dict(l.strip().split("|") for l in open(os.path.join(ROOT, "scripts/titulos_es.txt"), encoding="utf8") if "|" in l and l[0] != "#")


def titulo_espana(html, pagina):
    """El título con el que se estrenó en España, según la entradilla de la Wikipedia en español. Vacío si no queda claro."""
    t = unescape(re.sub(r"<(?!/?[ib]>)[^>]*>|[\u200b\u200e]", "", html[:3000]))
    t = re.sub(r"(?:<[ib]>)+", "‹", re.sub(r"(?:</[ib]>)+", "›", t)); t = re.sub(r"\s+", " ", t)[:1100]
    ini = t.find("›")
    if limpia(pagina) in TITULOS: return TITULOS[limpia(pagina)]
    if junto(t[:ini]) == junto(limpia(pagina)) and re.search(r"\ben (?:español|castellano)\b[^.‹]{0,45}‹", t[ini:ini + 90]): return ""  # no dice de qué país es cada título
    for m in re.finditer(r"\b(?:en|para|y|e) España\b", t):
        a = re.search(r"‹([^›]{1,80})› $", t[:m.start()])
        if a and a.end(1) > ini: return limpia(a.group(1).strip(" ,.:"))  # «Perseguido en España, El sobreviviente en…»
        d = re.match(r"(?: (?:e|y)(?: en)? (?:Hispanoam[ée]rica|Latinoam[ée]rica))?(?:[:,]| como| se| fue| es| conocida| titulada| tituló| estrenada| estrenó| con| por| el| título| de| bajo)* ?‹([^›]{1,80})›(?! ?\(?(?:en|para) (?!España))", t[m.end():])
        if d: return limpia(d.group(1).strip(" ,.:‹"))
        a = re.search(r"‹([^›]{1,80})›([^‹›.;]{0,60})$", t[:m.start()])
        if not a: continue
        g = a.group(2)
        if re.search(r"mism[ao]|igual", g): return limpia(pagina)
        if a.end(1) > ini and (not re.search(r"Am[ée]rica|am[ée]rica|M[ée]xico|Argentina", g) or m.group(0)[0] in "ye"): return limpia(a.group(1).strip(" ,.:"))
        if "(" in g and ")" not in g: return ""  # lo cuenta de otra manera: mejor no arriesgar
    return limpia(pagina)


def entidades(ids, props="labels|claims|sitelinks"):
    """Fichas enteras de Wikidata, de 50 en 50"""
    ids = list(ids)
    def pide(b): return http(API, dict(action="wbgetentities", ids="|".join(b), props=props, languages="es|mul|en", format="json"))
    with cf.ThreadPoolExecutor(3) as ex:
        for n, r in enumerate(ex.map(pide, batched(ids, 50))):
            if n % 40 == 39: print("   fichas", (n + 1) * 50, "de", len(ids), flush=True)
            yield from r.get("entities", {}).items()


def nombre(e):
    l = e.get("labels", {}); return limpia(next((l[k]["value"] for k in ("es", "mul", "en") if k in l), ""))


def vals(e, P):
    """Valores de una propiedad: los preferidos si los hay; nunca los descartados"""
    c = [x for x in e.get("claims", {}).get(P, []) if x["rank"] != "deprecated" and x["mainsnak"].get("snaktype") == "value"]
    return [x for x in c if x["rank"] == "preferred"] or c
def vid(x): return x["mainsnak"]["datavalue"]["value"].get("id")


def hechos(ids, de_catalogo):
    """{id: ficha}. Personas como (id, nombre). Solo quedan los datos en los que coinciden Wikidata y Wikipedia."""
    F = {}; gente = set(); obras = set(); pers = set()
    for f, x in entidades(ids):
        sl = x.get("sitelinks", {})
        if "enwiki" not in sl and "eswiki" not in sl: continue
        e = F[f] = {"sl": sum(k.endswith("wiki") for k in sl), "crudo": {k: [vid(c) for c in vals(x, P)] for P, k in ROLES.items()}, "rep": [], "per": {},
                    "pais": {vid(c) for c in vals(x, "P495")}, "gen": {vid(c) for P in ("P136", "P31") for c in vals(x, P)},
                    "tor": {c["mainsnak"]["datavalue"]["value"]["text"] for c in vals(x, "P1476")}, "obra": [vid(c) for c in vals(x, "P144")]}
        for k in ("en", "es"):
            if k + "wiki" in sl: e["w" + k] = sl[k + "wiki"]["title"]
        for c in vals(x, "P161"):
            q = [y["datavalue"]["value"]["id"] for y in c.get("qualifiers", {}).get("P453", []) if y.get("snaktype") == "value"]
            e["rep"].append(vid(c)); pers |= set(q)
            if len(q) == 1: e["per"][vid(c)] = q[0]
        gente |= {v for l in e["crudo"].values() for v in l} | set(e["rep"]); obras |= set(e["obra"])
    print("Con ficha en Wikipedia:", len(F), "· personas:", len(gente), flush=True)
    autores = {}
    for w, x in entidades(obras, "claims"): autores[w] = [vid(c) for c in vals(x, "P50")]
    gente |= {a for l in autores.values() for a in l}
    N, ALIAS = {}, {}
    for v, x in entidades(gente | pers, "labels"):
        n = nombre(x)
        if ok_label(n): N[v] = n; ALIAS[v] = {n} | {y["value"] for y in x.get("labels", {}).values()}
    for e in F.values():
        for k, l in e.pop("crudo").items(): e[k] = [(v, N[v]) for v in dict.fromkeys(l) if v in N]
        e["rep"] = [(v, N[v]) for v in dict.fromkeys(e["rep"]) if v in N]
        e["per"] = {v: N[c] for v, c in e["per"].items() if c in N and N[c][0].isupper()}
        e["autor"] = [(a, N[a]) for w in e.pop("obra") for a in autores.get(w, []) if a in N]
    ids = list(F)
    # --- segunda fuente: la ficha en inglés y, si no hay, la española ---
    wt = {g: fichas(g, sorted({e["w" + g] for e in F.values() if "w" + g in e and (g == "en" or "wen" not in e)}), 50) for g in ("en", "es")}
    ANO = re.compile(r"\[\[(?:Category:(\d{4}) (?:[\w-]+ )*?(?:films|debuts)\b|Categoría:(?:Películas|Series)[^\]|]*? (\d{4})\])")
    for f in ids:
        e = F[f]; g = "en" if "wen" in e else "es"; w = wt[g].get(e["w" + g]); e["ok"] = bool(w)
        if not w: continue
        an = {int(a or b) for a, b in ANO.findall(w)}
        e["y"] = an.pop() if len(an) == 1 else None
        for k in ROLES.values():
            c = campo(w, CAMPO[k])
            e[k] = [p for p in e[k] if c and dice(c, ALIAS[p[0]])]
        cartel = campo(w, "starring|reparto") or ""; w = e["txt"] = norm(limpio(w))
        def lugar(p):  # el orden del cartel; después, por orden de aparición en la ficha
            i = [x for x in (cartel.find(norm(n)) for n in ALIAS[p[0]]) if x >= 0]
            return (0, min(i)) if i else (1, min([x for x in (w.find(norm(n)) for n in ALIAS[p[0]]) if x >= 0] or [9 ** 9]))
        e["rep"] = sorted((p for p in e["rep"] if dice(w, ALIAS[p[0]])), key=lugar)
        e["per"] = {v: c for v, c in e["per"].items() if norm(c).split() and norm(c).split()[0] in w.split()}
        e["autor"] = [p for p in e["autor"] if dice(w, ALIAS[p[0]])]
    del wt
    html = extractos([e["wes"] for e in F.values() if "wes" in e])
    for f, e in F.items():
        e["t"] = de_catalogo.get(f) or titulo_espana(html.get(e.get("wes"), ""), e.get("wes", ""))
    F = {f: e for f, e in F.items() if e["ok"] and e["y"] and ok_label(e["t"]) and re.fullmatch(r"[\x20-\u024f\u2010-\u205f]+", e["t"]) and not e["t"][0].islower()}
    print("Contrastadas:", len(F), flush=True)
    return F, ALIAS


def extractos(titulos):
    out = {}
    for b in batched(titulos, 20):
        r = http("https://es.wikipedia.org/w/api.php", dict(action="query", prop="extracts", exintro=1, exlimit=20, redirects=1, titles="|".join(b), format="json", formatversion=2))
        red = {x["to"]: x["from"] for x in r["query"].get("redirects", [])}
        for p in r["query"].get("pages", []): out[red.get(p["title"], p["title"])] = p.get("extract", "")
        time.sleep(0.2)
    return out


# ---------- 3. Preguntas ----------
GEN = {"Q200092": "terror", "Q471839": "cifi", "Q157443": "comedia", "Q202866": "animacion", "Q581714": "animacion"}
OFICIO = {"dir": "directores", "musica": "musica"}
ESPANA = "Q29"


def mujeres(ids):
    """Para que en «¿quién interpreta a…?» las opciones falsas no se descarten solas"""
    return {qid(r["p"]["value"]) for b in batched(sorted(ids), 800) for r in sparql(f"SELECT ?p WHERE {{ VALUES ?p {{ {values(b)} }} ?p wdt:P21 wd:Q6581072 }}")}


class Banco:
    """Índices para que las opciones falsas sean creíbles: gente del mismo oficio, época y fama."""
    def __init__(s, F, ALIAS, mujeres=()):
        s.F, s.A, s.idx, s.M = F, ALIAS, {}, set(mujeres)
        for f, e in F.items():
            for k in (*ROLES.values(), "rep", "autor"):
                for p in (e[k][:12] if k == "rep" else e.get(k, [])):
                    q = s.idx.setdefault(k, {}).setdefault(p[0], {"n": p[1], "f": []}); q["f"].append(f)
        for d in s.idx.values():
            for q in d.values():
                q["f"].sort(key=lambda f: -F[f]["sl"]); q["y"] = sorted(F[f]["y"] for f in q["f"])[len(q["f"]) // 2]
                q["w"] = F[q["f"][0]]["sl"]; q["es"] = sum(ESPANA in F[f].get("pais", ()) for f in q["f"]) * 2 > len(q["f"])
                q["pais"] = set().union(*(F[f].get("pais", ()) for f in q["f"][:4]))

    def pares(s, k, p, rnd, fuera=(), texto=""):
        yo = s.idx[k][p]; fuera = set(fuera) | {p}; dichos = {yo["n"]}
        c = sorted((abs(q["y"] - yo["y"]) / 12 + abs(q["w"] - yo["w"]) / 25 + abs(min(len(q["f"]), 8) - min(len(yo["f"]), 8)) / 3 + 3 * (q["es"] != yo["es"]) + 2 * (not q["pais"] & yo["pais"]) + 2 * (k == "rep" and (v in s.M) != (p in s.M)) + rnd.random(), v)
                   for v, q in s.idx[k].items() if v not in fuera)
        out = []
        for _, v in c:
            n = s.idx[k][v]["n"]
            if n in dichos or (texto and dice(texto, s.A.get(v, [n]))): continue
            dichos.add(n); out.append(n)
            if len(out) == 8: break
        rnd.shuffle(out)
        return out[:3]

    def pelis(s, f, rnd, vale, n=3, dy=9):
        """Películas parecidas a f (época y fama) que cumplen la condición"""
        e = s.F[f]; T = {e["t"]}
        c = sorted((abs(g["y"] - e["y"]) / 5 + abs(g["sl"] - e["sl"]) / 20 + 3 * ((ESPANA in g.get("pais", ())) != (ESPANA in e.get("pais", ()))) + rnd.random(), i)
                   for i, g in s.F.items() if i != f and abs(g["y"] - e["y"]) <= dy and bool(g.get("serie")) == bool(e.get("serie")))
        out = []
        for _, i in c:
            g = s.F[i]
            if g["t"] not in T and vale(i): out.append(i); T.add(g["t"])
            if len(out) >= n + 3: break
        rnd.shuffle(out); return out[:n]

    def otras(s, k, p, f, n=2):
        """Curiosidad: por qué más se le conoce. No destripa ninguna otra pregunta de la misma película."""
        t = [f"«{s.F[g]['t']}»" for g in s.idx[k][p]["f"] if g != f and s.F[g]["t"] != s.F[f]["t"]][:n] if p in s.idx.get(k, {}) else []
        return (t[0] + (" y " + t[1] if len(t) > 1 else "")) if t else ""


def preguntas(B, f, rnd, con_ano):
    """Todas las preguntas sobre una obra: (dificultad 0-10, texto, opciones, curiosidad, temas)"""
    e = B.F[f]; T = f"«{e['t']}»" + (f" ({e['y']})" if con_ano else ""); serie = e.get("serie"); C = []
    base = next((i for i, t in enumerate((130, 100, 80, 62, 48, 36, 25)) if e["sl"] >= t), 7)

    def add(d, q, o, dato, *tags):
        if len(o) == 4 and len({junto(x) or x for x in o}) == 4 and all(o) and not (len(o[0]) > 4 and junto(o[0]) in junto(q)): C.append((base + d, q, o, dato, tags))
    PREG = {"dir": (0, ["¿Quién dirigió {}?", "¿Quién está detrás de la cámara en {}?"], "También dirigió {}."),
            "creador": (0, ["¿Quién creó {}?"], "También creó {}."),
            "musica": (3, ["¿Quién compuso la música de {}?", "¿De quién es la banda sonora de {}?"], "También puso música a {}."),
            "guion": (3, ["¿Quién firma el guion de {}?"], "También escribió {}."),
            "foto": (4, ["¿Quién fue el director o directora de fotografía de {}?", "¿Quién firma la fotografía de {}?"], "También fotografió {}."),
            "montaje": (5, ["¿Quién montó {}?", "¿En la sala de montaje de quién se terminó {}?"], "También montó {}.")}
    for k, (d, qs, cur) in PREG.items():
        L = e.get(k, [])
        if not L or (serie and k == "dir") or (k == "guion" and {p[0] for p in L} & {p[0] for p in e["dir"] + e["creador"]}): continue
        p = L[0]; o = B.otras(k, p[0], f)
        if k != "dir" and not o: continue  # sin más obra conocida, la pregunta no le dice nada a nadie
        add(d, rnd.choice(qs).format(T), [p[1]] + B.pares(k, p[0], rnd, [x[0] for x in L], e["txt"]), cur.format(o) if o else f"Se estrenó en {e['y']}.", OFICIO.get(k, ""))
    au = e["autor"]
    if au and not {v for v, _ in au} & {p[0] for p in e["dir"]}:
        o = B.otras("autor", au[0][0], f)
        add(2, f"¿Quién escribió la obra en la que se basa {T}?", [au[0][1]] + B.pares("autor", au[0][0], rnd, [v for v, _ in au], e["txt"]),
            f"De sus libros salen también {o}." if " y " in o else f"De otro libro suyo sale {o}." if o else f"Se estrenó en {e['y']}.", "libros")
    rep = e["rep"][:6]; per = [(v, n, e["per"][v]) for v, n in e["rep"] if v in e["per"]]
    if len(per) >= 4:
        for i, (v, n, c) in enumerate(per[:4]):
            r = [x for x in per if x[0] != v][:8]; rnd.shuffle(r); r.sort(key=lambda x: (x[0] in B.M) != (v in B.M))
            if i % 2 == 0: add(1 + i, f"¿Qué personaje interpreta {n} en {T}?", [c] + [x[2] for x in r[:3]], "Los cuatro personajes salen de verdad en la historia.", "actores")
            else: add(1 + i, f"¿Quién interpreta a {c} en {T}?", [n] + [x[1] for x in r[:3]], f"{n} sale también en {B.otras('rep', v, f)}." if B.otras("rep", v, f) else "Los cuatro están en el reparto.", "actores")
    if rep:
        v, n = rep[0]
        add(0, f"¿Quién sale en {T}?", [n] + B.pares("rep", v, rnd, [p[0] for p in e["rep"]], e["txt"]), f"Sale también en {B.otras('rep', v, f)}." if B.otras("rep", v, f) else f"Se estrenó en {e['y']}.", "actores")
    if len(rep) >= 4:
        x = B.pares("rep", rep[0][0], rnd, [p[0] for p in e["rep"]], e["txt"])
        if x: add(2, f"Tres de estos salen en {T}. ¿Quién no?", [x[0]] + [p[1] for p in rnd.sample(rep[:5], 3)], "Los otros tres están en el reparto.", "actores")
    tor = next(iter(e["tor"])) if len(e.get("tor", ())) == 1 else ""
    if tor and norm(tor) != norm(e["t"]) and re.fullmatch(r"[\x20-\u024f’–…]+", tor) and junto(e["t"]) not in junto(tor) and junto(tor) not in junto(e["t"]):
        if rnd.random() < .5: g = B.pelis(f, rnd, lambda i: B.F[i]["t"] != e["t"]); add(2, f"¿Con qué título se estrenó en España «{tor}», de {e['y']}?", [f"«{e['t']}»"] + [f"«{B.F[i]['t']}»" for i in g], f"La dirigió {e['dir'][0][1]}." if e["dir"] else "", "titulos")
        else: g = [next(iter(B.F[i]["tor"])) for i in B.pelis(f, rnd, lambda i: len(B.F[i].get("tor", ())) == 1 and re.fullmatch(r"[\x20-\u024f’–…]+", next(iter(B.F[i]["tor"]))) and norm(next(iter(B.F[i]["tor"]))) != norm(B.F[i]["t"]) and len(next(iter(B.F[i]["tor"]))) < 60)]; add(2, f"¿Cuál es el título original de {T}?", [tor] + g, f"Se estrenó en {e['y']}.", "titulos")
    if e["sl"] >= 45 and e["dir"]:
        ys = [y for y in range(e["y"] - 7, e["y"] + 8) if abs(y - e["y"]) >= 2 and y <= datetime.date.today().year]; rnd.shuffle(ys); o = []
        for y in ys:
            if all(abs(y - z) >= 2 for z in o): o.append(y)
        add(1, f"¿En qué año se estrenó «{e['t']}», de {e['dir'][0][1]}?" if con_ano else f"¿En qué año se estrenó {T}?", [str(e["y"])] + [str(y) for y in o[:3]], f"De su director es también {B.otras('dir', e['dir'][0][0], f, 1)}." if B.otras("dir", e["dir"][0][0], f, 1) else "")
    return C


def temas(e):
    t = {f"d{e['y'] // 10 * 10}"} | {GEN[g] for g in e.get("gen", ()) if g in GEN}
    if e["y"] < 1970: t.add("clasicos")
    if e.get("pais") == {ESPANA}: t.add("espana")
    if e["y"] >= datetime.date.today().year - 1: t.add("actual")
    if e.get("serie"): t.add("tele")
    return t


def cruzadas(B, rnd):
    """Preguntas que cruzan varias películas: son las que de verdad separan a los cinéfilos"""
    Q = []; F = B.F
    def add(d, q, o, dato, *t):
        if len(o) == 4 and len(set(o)) == 4: Q.append((d, q, o, dato, t))
    t = lambda f: f"«{F[f]['t']}»"
    for v, q in B.idx["dir"].items():
        fs = [f for f in q["f"] if not F[f].get("serie") and len(F[f]["dir"]) == 1]; n = q["n"]
        if len(fs) < 3: continue
        dif = max(0, min(8, 7 - q["w"] // 18)); es = ["espana"] if q["es"] else []
        ajena = lambda i: v not in [p[0] for p in F[i]["dir"]] and not dice(F[i]["txt"], B.A[v])
        for _ in range(min(3, len(fs) // 3)):
            tres = rnd.sample(fs[:9], 3); otra = B.pelis(tres[0], rnd, ajena, 1)
            if otra: add(dif + 2, f"¿Cuál de estas películas NO dirigió {n}?", [t(otra[0])] + [t(f) for f in tres], f"La dirigió {F[otra[0]]['dir'][0][1]}." if F[otra[0]]["dir"] else "Las otras tres son suyas.", "directores", *es)
            add(dif + 1, f"¿Quién dirigió {t(tres[0])}, {t(tres[1])} y {t(tres[2])}?", [n] + B.pares("dir", v, rnd), f"También dirigió {t(next((f for f in fs if f not in tres), tres[0]))}." if len(fs) > 3 else "Las tres son suyas.", "directores", *es)
        o = sorted(rnd.sample(fs[:10], min(4, len(fs))), key=lambda f: F[f]["y"])
        if len(o) == 4 and F[o[1]]["y"] - F[o[0]]["y"] >= 2: add(dif + 3, f"¿Cuál de estas películas de {n} es la más antigua?", [t(f) for f in o], f"Es de {F[o[0]]['y']}.", "directores", *es)
        if len(o) == 4 and F[o[3]]["y"] - F[o[2]]["y"] >= 2: add(dif + 3, f"¿Cuál de estas películas de {n} es la más reciente?", [t(f) for f in o[::-1]], f"Es de {F[o[3]]['y']}.", "directores", *es)
        # colaboradores de siempre
        for k, como, tag in (("foto", "su director o directora de fotografía", ""), ("musica", "su compositor o compositora", "musica"), ("montaje", "la persona que le hizo el montaje", ""), ("rep", "el actor o la actriz que comparten", "actores")):
            cnt = {}
            for f in fs:
                for p in F[f].get(k, []): cnt.setdefault(p[0], (p[1], []))[1].append(f)
            for p, (m, g) in sorted(cnt.items(), key=lambda x: -len(x[1][1]))[:2]:
                if len(g) < 3 or p == v or p not in B.idx[k]: continue
                g3 = rnd.sample(g, 3); txt = " ".join(F[f]["txt"] for f in g3)
                add(dif + 4, f"{t(g3[0])}, {t(g3[1])} y {t(g3[2])}, de {n}: ¿quién es {como}?", [m] + B.pares(k, p, rnd, [v], txt), f"Coinciden en {len(g)} películas, contando solo las más conocidas.", tag or "directores", *es)
            for p, (m, g) in list(cnt.items())[:12]:
                if k == "rep" and 1 <= len(g) <= 2 and p in B.idx["rep"] and len(B.idx["rep"][p]["f"]) >= 4 and p != v:
                    no = [f for f in fs if f not in g and not dice(F[f]["txt"], B.A[p])]
                    if len(no) >= 3: add(dif + 3, f"¿En qué película de {n} trabaja {m}?", [t(g[0])] + [t(f) for f in rnd.sample(no[:8], 3)], f"Es de {F[g[0]]['y']}.", "actores", "directores", *es); break
    for v, q in B.idx["rep"].items():
        if len(q["f"]) < 4: continue
        f = rnd.choice(q["f"][:5]); d = max(0, min(8, 6 - q["w"] // 20)); es = ["espana"] if q["es"] else []
        no = B.pelis(f, rnd, lambda i: not dice(F[i]["txt"], B.A[v]))
        add(d, f"¿En cuál de estas películas actúa {q['n']}?", [t(f)] + [t(i) for i in no], f"Es de {F[f]['y']}" + (f" y la dirigió {F[f]['dir'][0][1]}." if F[f]["dir"] else "."), "actores", *es)
        tres = rnd.sample(q["f"][:8], 3); no = B.pelis(tres[0], rnd, lambda i: not dice(F[i]["txt"], B.A[v]), 1)
        if no: add(d + 1, f"¿En cuál de estas películas NO sale {q['n']}?", [t(no[0])] + [t(i) for i in tres], f"Es de {F[no[0]]['y']}" + (f" y la dirigió {F[no[0]]['dir'][0][1]}." if F[no[0]]["dir"] else "."), "actores", *es)
    return Q


def premios(B, rnd):
    F = B.F; Q = []; t = lambda f: f"«{F[f]['t']}»"
    def add(d, q, o, dato, *tg):
        if len(o) == 4 and len(set(o)) == 4: Q.append((d, q, o, dato, tg))
    G = {}
    for en, es, tg, voz in (("Academy Award for Best Picture", "El Óscar a la mejor película", "oscar", "Academy Award"), ("Palme d'Or", "La Palma de Oro de Cannes", "festivales", "Palme d'Or"),
                       ("Golden Lion", "El León de Oro de Venecia", "festivales", "Golden Lion"), ("Golden Bear", "El Oso de Oro de Berlín", "festivales", "Golden Bear"), ("Goya Award for Best Film", "El Goya a la mejor película", "espana", "Goya")):
        a = find_award(en)
        if a: G[es] = ({qid(r["f"]["value"]) for r in sparql(f"SELECT ?f WHERE {{ ?f wdt:P166 wd:{a} }}")} & set(F), tg, norm(voz).strip())
    for es, (win, tg, voz) in G.items():
        for f in sorted(win):
            # las otras tres opciones: premios que no ganó, ni la ficha los nombra (salvo el Óscar, que sale en casi todas)
            no = [o for o, (w, _, v) in G.items() if o != es and f not in w and (v == "academy award" or v not in F[f]["txt"])]
            if voz not in F[f]["txt"] or len(no) < 3: continue
            add(max(1, 8 - F[f]["sl"] // 16), f"¿Qué gran premio ganó {t(f)} ({F[f]['y']})?", [es] + rnd.sample(no, 3), f"La dirigió {F[f]['dir'][0][1]}." if F[f]["dir"] else "", tg, *(["espana"] if F[f].get("pais") == {ESPANA} else []))
        print("  premio", es, len(win), flush=True)
    for en, es in CAT_OSCAR.items():
        a = find_award("Academy Award for " + en)
        if not a: continue
        W = []
        for r in sparql(f"""SELECT DISTINCT ?p ?pLabel ?pen ?f WHERE {{ ?p p:P166 ?s . ?s ps:P166 wd:{a} ; pq:P1686 ?f . OPTIONAL {{ ?p rdfs:label ?pen FILTER(lang(?pen)="en") }} {LAB} }}"""):
            f, n = qid(r["f"]["value"]), limpia(r["pLabel"]["value"])
            if f in F and ok_label(n) and dice(F[f]["txt"], [n, r.get("pen", {}).get("value", n)]): W.append((F[f]["y"], qid(r["p"]["value"]), n, f))
        W.sort()
        for y, p, n, f in W:
            c = [x for x in W if x[3] != f and x[1] not in [z[1] for z in W if z[3] == f]]
            cer = sorted({x[1]: (abs(x[0] - y) + rnd.random() * 4, x[2]) for x in c if not dice(F[f]["txt"], [x[2]])}.values())[:6]; rnd.shuffle(cer)
            d = max(1, 9 - F[f]["sl"] // 16)
            add(d, f"¿Quién ganó el Óscar {es} por {t(f)}?", [n] + [x[1] for x in cer[:3]], f"La película es de {y}. Las otras tres personas también lo ganaron, por otras.", "oscar", *(["musica"] if "Score" in en else []))
            suyas = {x[3] for x in W if x[1] == p}
            for k in ("dir", "foto", "musica", "montaje", "rep"):
                no = [g for g in B.idx[k].get(p, {}).get("f", []) if g not in suyas]
                if len(no) >= 3: add(d, f"¿Por cuál de estas películas ganó {n} el Óscar {es}?", [t(f)] + [t(g) for g in rnd.sample(no[:6], 3)], f"Es de {y}.", "oscar", *(["musica"] if k == "musica" else [])); break
        print("  Óscar", es, len(W), flush=True)
    return Q


AWARD_IDS = {"Academy Award for Best Picture": "Q102427", "Palme d'Or": "Q179808", "Golden Lion": "Q209459", "Golden Bear": "Q154590"}
def find_award(en):
    q = AWARD_IDS.get(en)
    if q:
        rows = sparql(f"""SELECT ?l WHERE {{ wd:{q} rdfs:label ?l FILTER(lang(?l)="en") }}""")
        if rows and rows[0]["l"]["value"].lower() == en.lower(): return q
    r = api(action="wbsearchentities", search=en, language="en", type="item", limit=5)
    for s in r.get("search", []):
        l = s.get("label") or s.get("display", {}).get("label", {}).get("value", "")
        if l.lower() == en.lower(): return s["id"]
    print("  premio no encontrado:", en, flush=True)


def niveles(Q):
    """Reparte del 1 al 10 por dificultad, para que haya de todo"""
    o = sorted(range(len(Q)), key=lambda i: (Q[i][0], i))
    for r, i in enumerate(o): Q[i][0] = 1 + min(9, r * 10 // max(1, len(Q)))
    return Q


def escala(C): return [[1 + round(i * 9 / (len(C) - 1)), q, o, d] for i, (_, q, o, d, _) in enumerate(C)]


def main():
    with urllib.request.urlopen(urllib.request.Request(CAT, headers={"apikey": "quizzes"}), timeout=60) as r: items = json.load(r)["items"]
    if LIGHT: items = items[:60]
    veces = {}
    for x in items: veces[x["t"].lower()] = veces.get(x["t"].lower(), 0) + 1
    ids = match_catalog(items); cat = {}
    ids = {t: q for t, q in ids.items() if veces.get(t) == 1}  # dos obras con el mismo título: la app no sabría cuál es
    for x in items:
        if ids.get(x["t"].lower()): cat.setdefault(ids[x["t"].lower()], x)
    with urllib.request.urlopen(CINES, timeout=60) as r: cine = {x["w"]: x for x in json.load(r).get("pelis", []) if isinstance(x, dict) and x.get("w")}
    todos = set(cat) | set(cine)
    for q, n in ((f"?f wdt:P31 wd:Q11424 ; wikibase:sitelinks ?sl . FILTER(?sl >= 32)", 150 if LIGHT else 2600), (f"?f wdt:P31 wd:Q11424 ; wdt:P495 wd:Q29 ; wikibase:sitelinks ?sl . FILTER(?sl >= 9)", 60 if LIGHT else 500),
                 (f"?f wdt:P31 wd:Q202866 ; wikibase:sitelinks ?sl . FILTER(?sl >= 25)", 30 if LIGHT else 250),
                 # actualidad: estrenos del año y del anterior, aunque aún tengan pocas fichas
                 (f"?f wdt:P31 wd:Q11424 ; wdt:P577 ?d ; wikibase:sitelinks ?sl . FILTER(?d >= '{datetime.date.today().year - 1}-01-01T00:00:00Z'^^xsd:dateTime && ?sl >= 6)", 60 if LIGHT else 900)):
        todos |= {qid(r["f"]["value"]) for r in sparql(f"SELECT DISTINCT ?f ?sl WHERE {{ {q} }} ORDER BY DESC(?sl) LIMIT {n}")}
    print("Obras:", len(todos), flush=True)
    tmp = os.path.join(os.path.dirname(CACHE), "hechos.pickle")  # --cache: retocar preguntas sin volver a descargar
    if "--cache" in sys.argv and os.path.exists(tmp): F, ALIAS = pickle.load(open(tmp, "rb"))
    else:
        F, ALIAS = hechos(todos, {f: x["t"] for c in (cine, cat) for f, x in c.items()})
        if "--cache" in sys.argv: pickle.dump((F, ALIAS), open(tmp, "wb"))
    for f in F: F[f]["serie"] = cat.get(f, {}).get("k") == "s"
    B = Banco(F, ALIAS, mujeres({p[0] for e in F.values() for p in e["rep"][:12]})); pel, salas, titulos = {}, {}, {}; Q = []; hoy = datetime.date.today().isoformat(); semana = "%d-%d" % datetime.date.today().isocalendar()[:2]  # cada semana salen preguntas distintas
    for f, e in F.items():
        rnd = random.Random(hashlib.md5(f.encode()).hexdigest())
        if f in cat:
            C = sorted(preguntas(B, f, rnd, False), key=lambda c: c[0])
            if len(C) >= 3: pel[cat[f]["t"].lower()] = escala(C)
        elif not e["serie"] and (f in cine or e["y"] >= datetime.date.today().year - 1):  # en salas, o lo ha estado hace poco
            C = sorted(preguntas(B, f, rnd, False), key=lambda c: c[0])
            if len(C) >= 3: salas[f] = escala(C); titulos.setdefault(e["t"].lower(), f)
        if "wes" not in e: continue
        # montaje y fotografía, solo de películas muy conocidas; «¿quién sale?», lo último
        C = [c for c in preguntas(B, f, rnd, True) if e["sl"] >= 60 or not re.search("montó|montaje|fotografía", c[1])]
        azar = random.Random(semana + f); azar.shuffle(C); C.sort(key=lambda c: "sale" in c[1])
        Q += [(*c[:4], (*c[4], *temas(e))) for c in C[:3 if e["sl"] >= 60 or e["y"] >= datetime.date.today().year - 1 else 2 if e["sl"] >= 30 or e.get("pais") == {ESPANA} else 1]]
    rnd = random.Random(semana); X = cruzadas(B, rnd); rnd.shuffle(X)
    Q += X[:6000] + premios(B, rnd); vistas = set(); cin = []
    for d, q, o, dato, tg in Q:
        if q in vistas: continue
        vistas.add(q); cin.append([d, q, o, dato, sorted({x for x in tg if x})])
    rnd.shuffle(cin); niveles(cin)
    prev = json.load(open(OUT, encoding="utf8")) if os.path.exists(OUT) else {}
    print("Catálogo:", len(pel), "de", len(items), "· cine:", len(salas), "· banco:", len(cin), "preguntas")
    # Un fallo de las fuentes no puede dejar la app sin quizzes
    if not LIGHT and (len(pel) < 300 or len(cin) < 5000): sys.exit("Demasiado pocas: se conserva lo anterior")
    out = OUT.replace(".json", "_prueba.json") if LIGHT else OUT
    json.dump({"actualizado": hoy, "fuente": "Wikidata (CC0), contrastado con Wikipedia", "peliculas": pel, "cine": salas, "cine_titulos": titulos, "cinefilo": cin}, open(out, "w", encoding="utf8"), ensure_ascii=False, separators=(",", ":"))
    print("Escrito", out, os.path.getsize(out) // 1024, "KB")


if __name__ == "__main__":
    main()
