#!/usr/bin/env python3
"""Reeldibs · preguntas escritas a mano, cada una contrastada con su ficha de Wikipedia.
Lee expertas.txt y solo deja pasar las que superan todas sus pruebas; escribe «cinefilo» en www/data/quiz.json.
Uso: python scripts/expertas.py          (con --ver enseña el texto que respalda cada prueba)
"""
import json, os, re, sys, time, urllib.parse, urllib.request
AQUI = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(AQUI, "../www/data/quiz.json")
TEMAS = {"oscar", "espana", "directores", "musica", "libros", "festivales", "animacion", "terror", "cifi", "comedia", "clasicos", "actores",
         "accion", "belico", "teoria", "tele", "actual", "d2020", "d1970", "d1980", "d1990", "d2000", "d2010"}


def fichas(lang, titulos, por=20):
    """{título pedido: texto wiki}. Va por lotes y con pausa para no cargar Wikipedia."""
    out = {}
    for i in range(0, len(titulos), por):
        b = titulos[i:i + por]; cont, acc, red = {}, {}, {}
        while True:
            q = dict(action="query", prop="revisions", rvprop="content", rvslots="main", redirects=1, titles="|".join(b), format="json", formatversion=2, maxlag=5, **cont)
            for k in range(6):
                try:
                    r = urllib.request.Request(f"https://{lang}.wikipedia.org/w/api.php", data=urllib.parse.urlencode(q).encode(),
                                               headers={"User-Agent": "ReeldibsQuiz/2.0 (https://github.com/Varelitaaaaa/reeldibs-datos)"})
                    d = json.load(urllib.request.urlopen(r, timeout=60))
                    if "query" in d: break
                    raise RuntimeError(d.get("error", {}).get("code", "sin datos"))
                except Exception as e:
                    print("  reintento Wikipedia", k + 1, str(e)[:80], flush=True); time.sleep(6 * (k + 1))
            else: raise RuntimeError("Wikipedia no responde")
            Q = d["query"]
            for r in Q.get("normalized", []) + Q.get("redirects", []): red[r["from"]] = r["to"]
            for p in Q.get("pages", []):
                if p.get("revisions"): acc[p["title"]] = p["revisions"][0]["slots"]["main"]["content"]
            if "continue" not in d: break
            cont = d["continue"]
        for t in b:
            u = t
            for _ in range(3): u = red.get(u, u)
            if u in acc: out[t] = acc[u]
        time.sleep(0.4)
    return out


def limpio(w):
    w = re.sub(r"<ref[^>]*/>|<ref.*?</ref>|<!--.*?-->", "", w, flags=re.S)
    return re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", w).replace("&nbsp;", " ").replace("''", "")


def lee():
    """Las del banco: (línea, pregunta, idioma, ficha, pruebas, película o None)"""
    peli = None
    for n, l in enumerate(open(os.path.join(AQUI, "expertas.txt"), encoding="utf8"), 1):
        l = l.rstrip("\n")
        if not l or l.startswith("#"): continue
        if l[0] == "@": peli, ficha = l[1:].split("|"); nivel = 0; continue
        if peli:
            c = l.split("|", 3); nivel += 1; ops = c[1].split(" / ")
            assert len(c) == 4 and len(set(ops)) == 4, f"línea {n}: mal escrita"
            yield n, [nivel, c[0], ops, c[2]], "en", ficha, c[3].split("&&"), peli; continue
        c = l.split("|", 6)  # la prueba puede llevar | dentro
        ops = c[2].split(" / "); temas = c[4].split(",")
        assert len(c) == 7 and len(set(ops)) == 4, f"línea {n}: mal escrita"
        assert set(temas) <= TEMAS, f"línea {n}: tema desconocido {set(temas) - TEMAS}"
        lang, t = ("es", c[5][3:]) if c[5].startswith("es:") else ("en", c[5])
        yield n, [int(c[0]), c[1], ops, c[3], temas], lang, t, c[6].split("&&"), None


def main():
    L = list(lee()); W = {}
    for g in ("en", "es"): W[g] = fichas(g, sorted({t for _, _, l, t, _, _ in L if l == g}))
    buenas, malas, pelis = [], [], {}
    for n, q, g, t, pruebas, peli in L:
        w = limpio(W[g].get(t, "")); f = [p for p in pruebas if not re.search(p, w, re.S)]
        if f or not w: malas.append(f"línea {n} «{q[1]}» · {'sin ficha ' + t if not w else 'falta ' + ' y '.join(f)}"); continue
        if peli: pelis.setdefault(peli, []).append(q)
        else: buenas.append(q + [f"https://{g}.wikipedia.org/wiki/{urllib.parse.quote(t.replace(' ', '_'))}"])
        if "--ver" in sys.argv:
            print(f"\n{n}. {q[1]} → {q[2][0]} · {q[3]}")
            for p in pruebas:
                m = re.search(p, w, re.S); print("    ·", re.sub(r"\s+", " ", w[max(0, m.start() - 110):m.end() + 110]))
    print(len(buenas), "del banco y", sum(map(len, pelis.values())), "de", len(pelis), "películas, comprobadas ·", len(malas), "fuera"); print("\n".join(malas))
    d = json.load(open(OUT, encoding="utf8")); d["cinefilo"] = buenas; d["peliculas"] = pelis; d["actualizado"] = time.strftime("%Y-%m-%d"); d["fuente"] = "Wikipedia"
    json.dump(d, open(OUT, "w", encoding="utf8", newline="\n"), ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__": main()
