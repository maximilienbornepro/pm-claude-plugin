"""pptx_render - dossier.json -> PowerPoint natif, éditable à la main et relisible par pptx_sync.

Règles d'édition (pour que les retouches à la main remontent dans dossier.json puis le HTML) :
- titre de chaque slide = espace réservé de titre (plan, sommaire, accessibilité) ; légende = espace
  réservé de texte ; sur-titre, sources, valeurs = zones de texte nommées `dx:<rôle>` ;
- tableaux = tableaux PowerPoint natifs (`dx:table`) ;
- barres d'avancement = deux formes, `dx:track:<i>` (rail) et `dx:bar:<i>` (remplissage) : étirer la barre
  change le pourcentage ;
- burn-down = graphique natif (Données du graphique modifiables) ;
- Gantt, jalons, matrice des risques = formes nommées que l'on déplace ou étire ;
- weekly = vraies puces à niveaux.
La slide est retrouvée par le nom de son titre : `dx:slide:<id>`.
"""
from __future__ import annotations

import importlib.util
import datetime as _dt
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / "framework" / "lib"))
import slides as S  # noqa: E402
from pptx.chart.data import XyChartData  # noqa: E402
from pptx.enum.chart import XL_CHART_TYPE, XL_TICK_LABEL_POSITION  # noqa: E402
from pptx.enum.shapes import MSO_SHAPE  # noqa: E402
from pptx.enum.dml import MSO_LINE_DASH_STYLE  # noqa: E402
from pptx.opc.constants import RELATIONSHIP_TYPE as RT  # noqa: E402
from pptx.oxml.ns import qn  # noqa: E402
from pptx.util import Pt  # noqa: E402
from lxml import etree  # noqa: E402

X0, XW = 6.0, 88.0
FOOT_Y = 52.4
EXT = (".xlsx", ".pptx", ".drawio", ".html", ".md", ".json", ".yml")
# Shared geometry (pptx_sync inverts it)
GANTT = dict(gx_off=16.0, gw_off=17.0, lane_h=3.7, lane_h_dense=2.4)
CHART_INNER = dict(x=.06, y=.08, w=.92, h=.78)  # plot area inside the chart frame (fractions)



# Chrome labels follow the deck's language (deck["lang"]: "fr" by default, "en" for English deliverables).
LANG = "fr"
_EN = {"Probabilité": "Likelihood", "Probabilité ↑": "Likelihood ↑", "Impact": "Impact", "Source": "Source",
       "Sommaire": "Contents", "Dossier projet": "Project file", "Dossier projet · Sommaire": "Project file · Contents"}


def _t(fr):
    return _EN.get(fr, fr) if LANG == "en" else fr


def slide_ids(deck):
    """Stable id per slide: its `id`, else cover / section-<k>."""
    out, k = [], 0
    for sl in deck["slides"]:
        if sl.get("id"):
            out.append(sl["id"])
        elif sl["kind"] == "cover":
            out.append("cover")
        else:
            k += 1
            out.append(f"section-{k}")
    return out


def agenda(deck):
    """[(section title, num, [(slide id, title)])] ; content before the first section goes under « Synthèse »."""
    ids = slide_ids(deck)
    out, cur = [], ["Summary" if str(deck.get("lang", "")).startswith("en") else "Synthèse", "", []]
    for sid, sl in zip(ids, deck["slides"]):
        if sl["kind"] == "cover":
            continue
        if sl["kind"] == "section":
            if cur[2]:
                out.append(tuple(cur))
            cur = [sl["title"].replace("\n", " "), sl.get("num", ""), []]
        elif sl.get("agenda", True):
            t = sl.get("title", "")
            t = t.split(" - ", 1)[1] if " - " in t else t   # title without the « Section - » prefix
            if not cur[2] or cur[2][-1][1] != t:  # one entry for slides that repeat (Scope 1/4, 2/4…)
                cur[2].append((sid, t))
    if cur[2]:
        out.append(tuple(cur))
    return out


# ── chrome ────────────────────────────────────────────────────────────────────
def chrome(D, s, sl, deck, n, dark):
    project = sl.get("project") or deck.get("project", "")
    if dark:
        if sl["kind"] != "cover":
            D.picture(s, D.logo("dark"), 8, 3.4, h=4.2)
    else:
        lg = D.logo("light")
        if lg and lg.exists():
            from PIL import Image
            iw, ih = Image.open(lg).size
            D.picture(s, lg, 96 - 1.15 * iw / ih, 3.2, h=1.15)
    gray = "6D6862" if dark else "gris"
    left = project if deck.get("footer_section") is False else f"{project} · {sl.get('section', '')}"
    D.text(s, 4, FOOT_Y, 30, 1.2, left, size=.85, color=gray, caps=True, spacing=3.2, name="dx:foot")
    D.text(s, 86, FOOT_Y, 10, 1.2, f"{n:02d}", size=.85, color=gray, align="r", spacing=.2, name="dx:num")
    if sl.get("src"):
        first = sl["src"].split(" · ")[0].strip()
        link = sl.get("src_url") or (first if Path(first).suffix in EXT else None)  # src_url: e.g. the Notion page
        D.text(s, 22, FOOT_Y, 56, 1.2, [[(f"{_t('Source')} · {sl['src']} ↗", {"link": link})]], size=.85, color="encre", align="c",
               spacing=1.2, name="dx:src")


def header(D, s, sl, sid):
    D.text(s, X0, 4.4, 80, 1.2, sl.get("eyebrow", ""), size=.95, color="gris", caps=True, spacing=4.5, name="dx:eyebrow")
    D.placeholder(s, 0, X0, 5.9, 80, 3.0, sl.get("title", ""), size=2.4, color="encre", name=f"dx:slide:{sid}")
    cap = sl.get("cap", "")
    lines = S.est_lines(cap, 82, .98)
    D.placeholder(s, 1, X0, 9.4, 82, lines * 1.55, cap, size=.98, color="cap", line=1.25, name="dx:cap")
    return 9.4 + lines * 1.52 + 1.6


def legend(D, s, items, y):
    x = X0
    for kind, label in items:
        k, _, v = kind.partition(":")
        if k == "st":
            D.oval(s, x + .4, y + .55, .38, S.STATUS[v]); x += 1.2
        elif k == "pill":
            D.rect(s, x, y + .2, .75, .75, S.PILL[v][0]); x += 1.2
        elif k == "raci":
            D.rect(s, x, y + .2, .75, .75, S.RACI[v][0]); x += 1.2
        elif k in ("line", "dash"):
            D.line(s, x, y + .6, x + 1.8, y + .6, color=v, w=1.5, dash=(k == "dash")); x += 2.3
        elif k == "star":
            D.text(s, x, y, 1, 1.2, "★", size=.9, color="or"); x += 1.1
        elif k == "badge":
            D.oval(s, x + .45, y + .55, .45, "noir"); x += 1.3
        D.text(s, x, y + .05, 40, 1.2, label, size=.72, color="gris", caps=True, spacing=1.8)
        x += len(label) * .62 + 2.2


# ── tables ────────────────────────────────────────────────────────────────────
def cell_of(v, colspec, size, total=False):
    align = colspec.get("align", "l")
    fill, runs, overlay = None, [], None
    if not isinstance(v, dict):
        v = {"t": str(v)}
    t = v.get("t", "")
    color = v.get("c") or ("gris" if v.get("muted") else ("3A3633" if v.get("light") else "encre"))
    if "pill" in v:
        fill, fg = S.PILL[v["pill"]]
        runs = [(t, {"caps": True, "spacing": 1.6, "size": size * .76, "color": fg, "font": S.F_REG})]
    elif "title" in v:  # a title in bold ink, then its description in grey, smaller (one cell, two levels of reading)
        runs = [(v["title"], {"color": "encre", "font": S.F_REG, "bold": True})]
        if v.get("sub"):
            runs.append(("\n" + v["sub"], {"color": "texte", "size": size * .9}))
    elif "tag" in v:  # status as a coloured dot then the label, no cell fill (lighter than a pill in dense tables)
        dc = S.PILL[v["tag"]][0] if v["tag"] != "afaire" else S.C["taupe"]
        runs = [("● ", {"color": dc, "size": size * 1.05}), (t, {"color": "encre", "font": S.F_REG})]
    elif "dot" in v:
        runs = [("● ", {"color": S.LEVEL[v["dot"]], "size": size * 1.1}), (t, {"color": color})]
    elif "raci" in v:
        fill, fg = S.RACI.get(v["raci"]) or S.RACI[v["raci"][0]]  # "A/R" takes the colours of A
        runs, align = [(v["raci"], {"color": fg, "font": S.F_REG})], "c"
    elif "heat" in v:
        h = v["heat"]
        fill = S.HEAT.get(h, S.C["taupe"] if h < 2 else S.C["ardoise"])
        runs, align = [(t, {"color": "gris" if h == 0 else "encre"})], "c"
    elif "st" in v:
        runs, align = [("●", {"color": S.STATUS[v["st"]], "size": size * 1.5})], "c"
    elif "bar" in v:
        runs, align, overlay = [(f"{v['bar']} %", {})], "r", ("bar", v["bar"])
    elif "stack" in v:
        overlay = ("stack", v["stack"])
    else:
        runs = [(p, {"color": color, "bold": b or total, **({"link": v["link"]} if v.get("link") else {})})
                for p, b in S.runs_of(t)] if t else []
        if v.get("star"):
            runs.append(("  ★", {"color": "or"}))
    if v.get("bg") and not fill:  # tinted cell (ex. the problem of a late action)
        fill = v["bg"]
    if v.get("hl") and not fill:  # highlighted row (ex. meeting still to create)
        fill = S.C["sable"]
    cell = {"runs": runs, "align": v.get("align", align), "fill": fill}
    if total:
        cell["tline"] = ("encre", 1.0); cell["bline"] = None
    return cell, overlay


def render_table(D, s, tab, y, size=.95, small=False, x=None, w=None, row_lines=None):
    x = X0 if x is None else x
    w = XW if w is None else w
    cols = tab["cols"]
    size = min(size, .88) if small else size
    if tab.get("dense"):  # a full list on one slide (contacts): smaller text, tight rows
        size, small = min(size, .7), True
    rows, overlays = [], []
    cur = tab.get("current_col")
    for i, r in enumerate(tab["rows"]):
        row = []
        for j, v in enumerate(r):
            c, ov = cell_of(v, cols[j], size)
            row.append(c)
            if ov:
                overlays.append((i, j, ov))
        rows.append(row)
    for key in ("total", "total2"):
        if tab.get(key):
            rows.append([cell_of(v, cols[j], size, total=(key == "total"))[0] for j, v in enumerate(tab[key])])
            if key == "total2":
                for c in rows[-1]:
                    for k, (t, o) in enumerate(c["runs"]):
                        c["runs"][k] = (t, dict(o, color="gris", bold=False))
                    c["bline"] = None
    head = not tab.get("nohead")
    gf, tops, heights, lefts, widths = D.table(s, x, y, w, cols, rows, size=size, head=head,
                                               row_pad=.35 if tab.get("dense") else .55 if small else .8, name="dx:table")
    if head:
        for j, c in enumerate(cols):
            cell = gf.table.cell(0, j)
            if c.get("key"):
                p = cell.text_frame.paragraphs[0]
                r = p.add_run(); r.text = "● "; r.font.color.rgb = S.rgb(S.PILL[c["key"]][0]); r.font.size = Pt(S.pt_of(size))
                p.runs[0]._r.addprevious(p.runs[-1]._r)
            if cur is not None and j == cur:
                from pptx.enum.text import MSO_ANCHOR
                cell.fill.solid(); cell.fill.fore_color.rgb = S.rgb("noir")
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                cell.margin_top = cell.margin_bottom = S.cq(.45)
                gf.table.rows[0].height = S.cq(2.6)
                for r in cell.text_frame.paragraphs[0].runs:
                    r.font.color.rgb = S.rgb("blanc")
    off = 1 if head else 0
    for i, j, (k, v) in overlays:
        top, h = tops[i + off], heights[i + off]
        cx, cw = lefts[j] + .8, widths[j] - 1.6
        if k == "bar":
            bw = cw * .58
            D.rect(s, cx, top + h / 2 - .42, bw, .84, "voile", name=f"dx:track:{i}")
            D.rect(s, cx, top + h / 2 - .42, max(bw * v / 100, .15), .84, "encre", name=f"dx:bar:{i}")
        elif k == "stack":
            xx = cx
            for key, frac in v:
                if frac > 0:
                    D.rect(s, xx, top + h / 2 - .3, cw * frac, .6, S.PILL[key][0], name=f"dx:stack:{i}:{key}"); xx += cw * frac
    return tops[-1] + heights[-1]


# ── slide kinds ───────────────────────────────────────────────────────────────
def k_table(D, s, sl, y):
    y = render_table(D, s, sl["table"], y, small=sl.get("small"), size=sl.get("size", .95))
    if sl.get("note"):
        D.text(s, X0, y + 1, 80, 1.4, sl["note"], size=.88, color="gris", name="dx:note"); y += 2.4
    return y


def tiles(D, s, items, x, y, w, h, vsize=4.4, vertical=False):
    for i, t in enumerate(items):
        fill = t.get("c", "sable")
        fg = "blanc" if fill in ("noir", "bordeaux") else "encre"
        tx, ty = (x, y + i * h) if vertical else (x + i * w, y)
        D.rect(s, tx, ty, w, h, fill, name=f"dx:tile:{i}")
        D.text(s, tx + 1.8, ty + 1.6, w - 3.6, 1.2, t["k"], size=.75, color=fg, caps=True, spacing=3.4, font=S.F_REG, name=f"dx:tile:{i}:k")
        D.text(s, tx + 1.8, ty + h - vsize * 1.05 - (2.4 if t.get("s") else 1.2), w - 3.6, vsize * 1.2, t["v"], size=vsize, color=fg,
               font=S.F_THIN, name=f"dx:tile:{i}:v")
        if t.get("s"):
            D.text(s, tx + 1.8, ty + h - 2.4, w - 3.6, 1.2, t["s"], size=.9, color=fg, name=f"dx:tile:{i}:s")


def k_tiles_table(D, s, sl, y):
    tiles(D, s, sl["tiles"], X0, y, XW / 4, 10.5)
    return render_table(D, s, sl["table"], y + 12.5, small=True)


def k_progress(D, s, sl, y):
    y0 = y + 2
    D.text(s, X0, y0, 30, 12, [[(sl["kpi"], {"size": 11, "font": S.F_THIN}), (sl.get("unit", ""), {"size": 2.6})]], size=11, line=.9, name="dx:kpi")
    D.text(s, X0, y0 + 12.5, 30, 4, sl.get("lead", ""), size=1.25, color="texte", line=1.3, name="dx:lead")
    bx, bw = 42, 50
    yy = y0 + .5
    for i, b in enumerate(sl["bars"]):
        D.text(s, bx, yy + .3, 8, 1.4, b["l"], size=.92, caps=True, spacing=2.4, name=f"dx:plabel:{i}")
        tx = bx + 9.5
        D.rect(s, tx, yy, bw - 15, 1.9, "voile", name=f"dx:track:{i}")
        D.rect(s, tx, yy, max((bw - 15) * b["p"] / 100, .15), 1.9, b["c"], name=f"dx:bar:{i}")
        if not b.get("time"):
            mx = tx + (bw - 15) * b.get("exp", sl["expected"]) / 100  # per-bar expected mark when given
            D.line(s, mx, yy - .45, mx, yy + 2.35, color="bordeaux", w=1, name=f"dx:expected:{i}")
        D.text(s, tx + bw - 14, yy + .1, 6, 1.6, b.get("v") or f"{b['p']} %", size=1.4, align="r", name=f"dx:pval:{i}")
        yy += 3.6 if not b.get("time") else 5.2
        if b.get("time"):
            D.text(s, tx, yy - 2.4, 40, 1.2, f"Trait bordeaux : avancement attendu à date ({sl['expected']} %)", size=.82, color="gris")
    end = max(yy, y0 + 17)
    if sl.get("timeline"):
        end = strip(D, s, sl["timeline"], end + 2)
    if sl.get("jira"):
        end = jira_band(D, s, sl["jira"], end + 1.2)
    return end


JIRA_COL = {"new": "filet", "ready": "taupe", "dev": "ardoise", "review": "or", "done": "sauge"}


def jira_band(D, s, J, y):
    """Blocks of the Jira project summary under the progress slide: tickets per status (stacked bar + figures),
    per priority, done / total per epic. Same data as the summary page of the Jira project."""
    head = lambda x, w, t: D.text(s, x, y, w, 1.3, t, size=.82, caps=True, spacing=2.4, color="gris", name="dx:jira:h")  # noqa: E731
    # status
    sx, sw = X0, 40
    head(sx, sw, J["heads"][0])
    tot = max(1, sum(g["n"] for g in J["status"]))
    x = sx
    for i, g in enumerate(J["status"]):
        w = sw * g["n"] / tot
        if w > 0:
            D.rect(s, x, y + 1.8, w, 1.5, JIRA_COL[g["g"]], name=f"dx:jira:seg:{i}")
        x += w
    cw = sw / len(J["status"])
    for i, g in enumerate(J["status"]):
        cx = sx + i * cw
        D.rect(s, cx, y + 4.05, .7, .7, JIRA_COL[g["g"]], name=f"dx:jira:key:{i}")
        D.text(s, cx + 1, y + 3.7, cw - 1, 1.4, [[(str(g["n"]) + " ", {"bold": True}), (g["l"], {})]], size=.85, name=f"dx:jira:leg:{i}")
    # priority, one line under the statuses
    runs = [(J["heads"][1] + "   ", {"color": "gris"})]
    for p in J["prio"]:
        runs += [(f'{p["n"]} ', {"bold": True}), (p["l"] + "   ", {})]
    D.text(s, sx, y + 5.25, sw, 1.3, [runs], size=.85, name="dx:jira:prio")
    # epics, two columns
    ex = sx + sw + 4
    ew = X0 + XW - ex
    head(ex, ew, J["heads"][2])
    half = (len(J["epics"]) + 1) // 2
    colw = ew / 2
    for i, e in enumerate(J["epics"]):
        cx, cy = ex + (i // half) * colw, y + 1.7 + (i % half) * 1.3
        D.text(s, cx, cy, colw - .5, 1.3, [[(f'{e["d"]}/{e["t"]} ', {"bold": True}), (e["l"], {})]], size=.85, name=f"dx:jira:epic:{i}")
    return y + max(6.6, 1.7 + half * 1.3)


def strip(D, s, tl, y):
    """Milestones strip (planning one-pager look): sprint names, axis, diamonds, « dd/mm Label » above / below."""
    X = lambda f: X0 + XW * f  # noqa: E731
    for i, sp in enumerate(tl.get("sprints", [])):
        D.line(s, X(sp["a"]), y, X(sp["a"]), y + 1.6, color="filet", w=.5, name=f"dx:tl:sep:{i}")
        D.text(s, X(sp["a"]), y, X(sp["b"]) - X(sp["a"]), 1.4, sp["label"], size=.8, color="gris", align="c", name=f"dx:tl:sprint:{i}")
    ay = y + 6.2
    D.line(s, X0, ay, X0 + XW, ay, color="filet", w=.5, name="dx:tl:axis")
    if tl.get("today") is not None:
        D.line(s, X(tl["today"]), y + 1.8, X(tl["today"]), ay + 4.6, color="or", w=1, name="dx:tl:today")
    for i, it in enumerate(tl["items"]):
        x, col = X(it["x"]), ("bordeaux" if it["golive"] else "encre")
        D.diamond(s, x, ay, .55, col, name=f"dx:tl:ms:{i}")
        ty = ay - 3.1 if i % 2 == 0 else ay + 1.1
        right = it["x"] > .85  # near the right edge: the label ends at the diamond
        D.text(s, x - 12.5 if right else x - .5, ty, 13, 1.6, [[(it["date"] + " ", {"bold": True, "color": col}), (it["label"], {"color": col})]],
               size=.9, align="r" if right else "l", name=f"dx:tl:label:{i}")
    return ay + 4


def _no_fill(el, tag):
    sp = el.find(qn(tag))
    if sp is None:
        sp = etree.SubElement(el, qn(tag))
    for ch in list(sp):
        sp.remove(ch)
    etree.SubElement(sp, qn("a:noFill"))
    ln = etree.SubElement(sp, qn("a:ln")); etree.SubElement(ln, qn("a:noFill"))


def chart(D, s, c, x, y, w, h, big=True):
    """Burn-down as a NATIVE XY chart (data editable in PowerPoint) + named overlays for today / markers."""
    (x0, x1), (y0, y1) = c["x"], c["y"]
    fi = CHART_INNER
    gx, gy, gw, gh = x, y + 1.0, w, h - 1.0
    px = lambda d: gx + gw * (fi["x"] + fi["w"] * (d - x0) / (x1 - x0))  # noqa: E731
    py = lambda v: gy + gh * (fi["y"] + fi["h"] * (1 - (v - y0) / (y1 - y0)))  # noqa: E731
    ex = px(c["elapsed"])
    D.rect(s, px(x0), py(y1), ex - px(x0), py(y0) - py(y1), "voile2", name="dx:elapsed")
    fs = .72 if big else .78
    D.text(s, px(x0), y + .2, ex - px(x0), 1.2, c.get("elapsed_label", ""), size=fs, color="gris", caps=True, spacing=2.2, align="c", name="dx:elapsed_label")
    if c.get("remain_label"):
        D.text(s, ex, y + .2, px(x1) - ex, 1.2, c["remain_label"], size=fs, color="gris", caps=True, spacing=2.2, align="c", name="dx:remain_label")
    cd = XyChartData()
    for name, key in (("Réel", "real"), ("Idéal", "ideal"), ("Tendance", "trend")):
        ser = cd.add_series(name)
        for a, b in c[key]:
            ser.add_data_point(a, b)
    gf = s.shapes.add_chart(XL_CHART_TYPE.XY_SCATTER_LINES_NO_MARKERS, S.cq(gx), S.cq(gy), S.cq(gw), S.cq(gh), cd)
    gf.name = "dx:chart"
    ch = gf.chart
    ch.has_legend = False
    ch.font.name = S.F_LIGHT; ch.font.size = Pt(S.pt_of(.72)); ch.font.color.rgb = S.rgb("gris")
    style = {"Réel": ("noir", 2.2, False), "Idéal": ("taupe", 1.0, True), "Tendance": ("noir", 1.2, True)}
    for ser in ch.plots[0].series:
        colr, wd, dash = style[ser.name]
        ser.smooth = False
        ln = ser.format.line
        ln.color.rgb = S.rgb(colr); ln.width = Pt(wd)
        if dash:
            ln.dash_style = MSO_LINE_DASH_STYLE.DASH
    xa, ya = ch.category_axis, ch.value_axis
    xa.minimum_scale, xa.maximum_scale = x0, x1
    xa.major_unit = c["xticks"][1][0] - c["xticks"][0][0] if len(c["xticks"]) > 1 else 1
    ya.minimum_scale, ya.maximum_scale, ya.major_unit = y0, y1, (y1 - y0) / max(1, len(c["yticks"]) - 1)
    for ax in (xa, ya):
        ax.has_major_gridlines = False
        ax.format.line.color.rgb = S.rgb("filet")
        ax.tick_labels.font.size = Pt(S.pt_of(.72)); ax.tick_labels.font.color.rgb = S.rgb("gris")
    # x labels are dates drawn below (xticks), never relative "J+n" day numbers
    xa.tick_label_position = XL_TICK_LABEL_POSITION.NONE
    cs = ch._chartSpace
    pa = cs.find(qn("c:chart")).find(qn("c:plotArea"))
    lay = pa.find(qn("c:layout"))
    if lay is None:
        lay = etree.SubElement(pa, qn("c:layout")); pa.remove(lay); pa.insert(0, lay)
    for chd in list(lay):
        lay.remove(chd)
    ml = etree.SubElement(lay, qn("c:manualLayout"))
    for tag, val in (("c:layoutTarget", "inner"), ("c:xMode", "edge"), ("c:yMode", "edge"),
                     ("c:x", fi["x"]), ("c:y", fi["y"]), ("c:w", fi["w"]), ("c:h", fi["h"])):
        etree.SubElement(ml, qn(tag)).set("val", str(val))
    _no_fill(pa, "c:spPr")
    sp = cs.find(qn("c:spPr"))
    if sp is None:
        sp = etree.Element(qn("c:spPr")); cs.find(qn("c:chart")).addnext(sp)
    for chd in list(sp):
        sp.remove(chd)
    etree.SubElement(sp, qn("a:noFill")); ln = etree.SubElement(sp, qn("a:ln")); etree.SubElement(ln, qn("a:noFill"))
    for i, (d, lab) in enumerate(c.get("xticks", [])):
        D.text(s, px(d) - 2.5, py(y0) + .5, 5, 1.1, lab, size=.72, color="gris", align="c", name=f"dx:xtick:{i}")
    for d, lab in c.get("xdates", []):
        D.text(s, px(d) - 2, py(y0) + 2.0, 4, 1.1, lab, size=.66, color="gris", align="c")
    for i, sp in enumerate(c.get("sprints", [])):  # sprint boundaries, names along the bottom of the plot
        D.line(s, px(sp["b"]), py(y1), px(sp["b"]), py(y0), color="voile", w=.6, name=f"dx:sprint:{i}")
        D.text(s, px(sp["a"]), py(y0) - 1.5, px(sp["b"]) - px(sp["a"]), 1.2, sp["label"], size=.66, color="taupe", align="c",
               name=f"dx:sprint_label:{i}")
    for i, v in enumerate(c.get("vlines", [])):
        X = px(v["x"])
        D.line(s, X, py(y1), X, py(y0), color=v["c"], w=1.1, name=f"dx:vline:{i}")
        right = X > px(x0) + (px(x1) - px(x0)) * .8  # near the right edge the label sits left of its line
        D.text(s, X - 18.3 if right else X + .3, py(y1) + .4 + 1.4 * (i % 3), 18, 1.2, v["label"], size=.72, color=v["c"] if v["c"] != "sauge" else "ardoise",
               caps=True, spacing=1.6, align="r" if right else "l", name=f"dx:vlabel:{i}")
    t = c["today"]
    D.line(s, ex, py(y1), ex, py(y0), color="bordeaux", w=1, name="dx:today")
    D.oval(s, ex, py(t["y"]), .45, "bordeaux", name="dx:today_dot")
    D.text(s, ex + .8, py(t["y"]) - 1.6, 22, 1.3, t["label"], size=.95 if big else 1.0, color="bordeaux", name="dx:today_label")
    if c.get("end_label"):
        D.text(s, px(x1) - 30, py(y1) + 5.0, 30, 1.3, c["end_label"], size=.9, color="ardoise", align="r", name="dx:end_label")


def k_burndown(D, s, sl, y):
    h = 50.3 - y
    chart(D, s, sl["chart"], X0, y, XW, h - 2)
    legend(D, s, sl.get("legend", []), y + h - 1.4)
    return y + h


def k_sprint(D, s, sl, y):
    th = (FOOT_Y - 2 - y) / 3
    tiles(D, s, sl["tiles"], X0, y, 28, th, vsize=3.2, vertical=True)
    chart(D, s, sl["chart"], X0 + 30, y, XW - 30, FOOT_Y - 2 - y, big=False)
    return FOOT_Y - 2


def gantt_geom(y, days):
    gx, gw = X0 + GANTT["gx_off"], XW - GANTT["gw_off"]
    return gx, gw, (lambda d: gx + gw * d / days)


def k_gantt(D, s, sl, y):
    g = sl["gantt"]
    gx, gw, px = gantt_geom(y, g["days"])
    GW = 11.0 if g.get("grouped") else 0.0   # phase column on the left (overview)
    if GW:
        gx = X0 + GW + GANTT["gx_off"] - 2
        gw = XW - (gx - X0) - 1
        px = (lambda d: gx + gw * d / g["days"])
    n_l = max(len(g["lanes"]), 1)   # lane pitch: the Gantt fills the slide height
    LH = max(GANTT["lane_h_dense"], min(5.2, (FOOT_Y - y - 9.5) / n_l))
    BH = 1.2 if LH < 2.8 else 1.6 if LH < 4 else 2.0
    if g.get("xs"):  # whole planning on one slide
        LH = (FOOT_Y - y - 8.5) / n_l
        BH = LH * .5
    n = len(g["lanes"])
    for i, sh in enumerate(g.get("shades", [])):  # holidays band, labelled under the lanes
        a, b = px(max(sh["a"], 0)), px(min(sh["b"], g["days"]))
        if b > a:
            D.rect(s, a, y + 2.6, b - a, .6 + n * LH, "EBDDCF", name=f"dx:shade:{i}")
            D.text(s, a - 3, y + 3.4 + n * LH, b - a + 6, 1.1, sh.get("label", ""), size=.7, color="bordeaux", caps=True,
                   spacing=1.6, align="c", name=f"dx:shade_label:{i}")
    for d, lab in g["months"]:
        D.text(s, px(d), y, 12, 1.2, lab, size=.75, color="gris", caps=True, spacing=2.4)
        if d:
            D.line(s, px(d), y, px(d), y + 2.4 + n * LH, color="filet")
    weekly = len(g["weeks"]) > 12
    for d, lab in g["weeks"]:
        if weekly:  # one label per Monday, centred on a tick, and a faint weekly line
            D.text(s, px(d) - 2, y + 1.3, 4, .9, lab, size=.5, color="gris", align="c")
            D.line(s, px(d), y + 2.3, px(d), y + 2.4 + n * LH, color="voile")
        else:
            D.text(s, px(d), y + 1.4, 4, 1, lab, size=.66, color="gris")
    ly = y + 3.2
    for i, ln in enumerate(g["lanes"]):
        bt = ly + (LH - BH) / 2 - (.1 if g.get("xs") else .3)
        if GW and (i == 0 or g["lanes"][i - 1].get("grp") != ln.get("grp")):  # phase cell spanning its lines
            n_g = 1
            while i + n_g < len(g["lanes"]) and g["lanes"][i + n_g].get("grp") == ln.get("grp"):
                n_g += 1
            k_g = len({x.get("grp") for x in g["lanes"][:i]})
            D.rect(s, X0, ly + .05, GW - .8, LH * n_g - .1, "EFE8DD" if k_g % 2 == 0 else "F6F1EA", name=f"dx:lane_grp:{i}")
            D.text(s, X0 + .4, ly, GW - 1.2, LH * n_g, ln.get("grp", ""), size=.6, font=S.F_REG, name=f"dx:lane_grp_t:{i}")
        D.text(s, X0 + GW, bt - .1, GANTT["gx_off"] - 1.5, BH + .4, ln["n"],
               size=.5 if g.get("xs") else .75 if g.get("dense") else .85, caps=True, spacing=1.4, name=f"dx:lane_name:{i}")
        if "segs" in ln or "ms" in ln or "note" in ln:  # detailed lane (not round-tripped by --sync)
            for j, sg in enumerate(ln.get("segs", [])):
                D.rect(s, px(sg["a"]), bt, max(px(sg["b"]) - px(sg["a"]), .3), BH, sg.get("c", "taupe"), name=f"dx:seg:{i}:{j}")
            for j, d in enumerate(ln.get("ms", [])):
                D.diamond(s, px(d), bt + BH / 2, .3 if g.get("xs") else .45, "encre", name=f"dx:lane_ms:{i}:{j}")
            if ln.get("note"):
                D.text(s, px(ln["note"]["d"]), bt - .1, 40, BH + .4, ln["note"]["t"], size=.5 if g.get("xs") else .72, color="bordeaux",
                       name=f"dx:lane_note:{i}")
        else:
            D.rect(s, px(ln["a"]), bt, px(ln["b"]) - px(ln["a"]), BH, "sable", name=f"dx:lane:{i}")
            D.rect(s, px(ln["a"]), bt, max(px(ln["done"]) - px(ln["a"]), .1), BH, ln["c"], name=f"dx:done:{i}")
        D.line(s, X0, ly + LH - (.1 if g.get("xs") else .5), X0 + XW, ly + LH - (.1 if g.get("xs") else .5), color="voile")
        ly += LH
    if 0 <= g["today"]["d"] <= g["days"]:
        t = px(g["today"]["d"])
        D.line(s, t, y + 2.4, t, ly + .4, color="bordeaux", w=1, name="dx:today")
        D.text(s, t + .4, ly + 1.6, 20, 1.2, g["today"]["label"], size=.72, color="bordeaux", caps=True, spacing=1.8, name="dx:today_label")
    for i, m in enumerate(g["milestones"]):
        X = px(m["d"])
        D.diamond(s, X, ly + 1.0, .55, m["c"], name=f"dx:ms:{i}")
        D.text(s, X - 10.8, ly + 1.8, 10, 1.2, m["label"], size=.72, color=m["c"], caps=True, spacing=1.8, align="r", name=f"dx:mslabel:{i}")
    return ly + 3.4


def k_milestones(D, s, sl, y):
    ly = y + 9
    D.line(s, X0 + 1, ly, X0 + XW - 1, ly, color="encre", w=.75, name="dx:msline")
    D.rect(s, X0 + 1, ly - .55, (XW - 2) * sl["elapsed"], 1.1, "encre", name="dx:mselapsed")
    for i, it in enumerate(sl["items"]):
        X = X0 + 1 + (XW - 2) * it["p"]
        if it["shape"] == "dot":
            D.oval(s, X, ly, .7, it["c"], name=f"dx:ms:{i}")
        else:
            D.diamond(s, X, ly, .8, it["c"], name=f"dx:ms:{i}")
        al = "r" if it["p"] > .9 else "c"
        xx = X - 15 if al == "c" else X - 30 + .8
        off = 0 if i % 2 == 0 else 3.4   # alternate two label levels so neighbouring labels never overlap
        D.text(s, xx, ly - 4.2 - off, 30, 1.3, it["top"], size=.85, color="gris", caps=True, spacing=2.6, align=al, name=f"dx:mstop:{i}")
        D.text(s, xx, ly + 2.2 + off, 30, 1.8, it["date"], size=1.35, align=al, name=f"dx:msdate:{i}")
    return ly + 6


def k_meteo(D, s, sl, y):
    n = len(sl["domains"])
    gap, h = .5, 11
    w = (XW - gap * (n - 1)) / n
    for i, d in enumerate(sl["domains"]):
        x = X0 + i * (w + gap)
        fill, fg = S.PILL[d["st"]]
        D.rect(s, x, y, w, h, fill, name=f"dx:dom:{i}")
        D.text(s, x + 1.4, y + 1.5, w - 2.8, 1.2, d["k"], size=.75, color=fg, caps=True, spacing=3.2, font=S.F_REG, name=f"dx:dom:{i}:k")
        D.text(s, x + 1.4, y + 3.8, w - 2.8, 4.5, d["v"], size=1.05, color=fg, line=1.3, name=f"dx:dom:{i}:v")
        bw = w - 2.8
        light = fg in ("blanc", "FFFFFF")
        D.rect(s, x + 1.4, y + h - 1.9, bw, .55, "FFFFFF" if light else "D3CABD", name=f"dx:track:{i}")
        D.rect(s, x + 1.4, y + h - 1.9, max(bw * d["closed"], .1), .55, "blanc" if light else "encre", name=f"dx:bar:{i}")
    legend(D, s, sl.get("legend", []), y + h + 2)
    return y + h + 4


MATRIX = dict(dx=3.0, dy=1.6, cw=9.2, ch=5.3, gap=.35)


def k_matrix(D, s, sl, y):
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
    M = MATRIX
    mx, my, cw, ch, gap = X0 + M["dx"], y + M["dy"], M["cw"], M["ch"], M["gap"]
    for r in range(4):
        for c in range(4):
            cx, cy = mx + c * (cw + gap), my + r * (ch + gap)
            D.rect(s, cx, cy, cw, ch, S.LEVEL[sl["grid"][r][c]], name=f"dx:cell:{r}:{c}")
    for r in range(4):
        for c in range(4):
            ids = sl["chips"].get(f"{r},{c}", [])
            cx, cy = mx + c * (cw + gap), my + r * (ch + gap)
            for k, cid in enumerate(ids):
                ox = (k - (len(ids) - 1) / 2) * 2.9
                chip = D.oval(s, cx + cw / 2 + ox, cy + ch / 2, 1.3, "blanc", name=f"dx:chip:{cid}")
                tf = chip.text_frame
                for m in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
                    setattr(tf, m, 0)
                tf.vertical_anchor = MSO_ANCHOR.MIDDLE
                p = tf.paragraphs[0]; p.alignment = PP_ALIGN.CENTER
                rr = p.add_run(); rr.text = cid; rr.font.size = Pt(S.pt_of(.72)); rr.font.name = S.F_REG; rr.font.color.rgb = S.rgb("encre")
    gh = 4 * ch + 3 * gap
    D.text(s, mx, my + gh + .5, 4 * cw + 3 * gap, 1.2, _t("Impact"), size=.78, color="gris", caps=True, spacing=2.4, align="c")
    D.text(s, mx, my - 1.6, 20, 1.2, _t("Probabilité ↑"), size=.72, color="gris", caps=True, spacing=1.8)
    lx, lw = X0 + 44, XW - 44
    yy = y
    for i, it in enumerate(sl["top"]):
        D.text(s, lx, yy + .2, 4, 1.2, it["id"], size=.88, color="gris", spacing=1.6, name=f"dx:top:{i}:id")
        D.text(s, lx + 4.4, yy, lw - 14, 1.6, it["t"], size=1.22, name=f"dx:top:{i}:t")
        D.text(s, lx + 4.4, yy + 1.9, lw - 14, 1.4, it["lev"], size=.88, color="gris", name=f"dx:top:{i}:lev")
        fg = "blanc" if it["lvl"] == "l4" else "encre"
        D.rect(s, lx + lw - 8.5, yy + .1, 8.5, 1.7, S.LEVEL[it["lvl"]], name=f"dx:top:{i}:pill")
        D.text(s, lx + lw - 8.5, yy + .45, 8.5, 1.1, it["lt"], size=.72, color=fg, caps=True, spacing=1.8, align="c", font=S.F_REG, name=f"dx:top:{i}:lt")
        D.line(s, lx, yy + 4.6, lx + lw, yy + 4.6, color="filet")
        yy += 5.6
    return max(my + gh + 2, yy)


def k_diagram(D, s, sl, y):
    from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
    g = sl["diagram"]
    avail_h = (FOOT_Y - 1.2 - y) - (2.2 if sl.get("legend") else 0)
    k = min(XW / g["w"], avail_h / g["h"])
    ox = X0 + (XW - g["w"] * k) / 2
    P = lambda a, b: (ox + a * k, y + b * k)  # noqa: E731
    for i, ln in enumerate(g["links"]):
        dash = ln.get("dash", False)
        color = ln.get("c") or ("gris" if dash else "encre")
        sh = D.poly(s, [P(a, b) for a, b in ln["p"]], color=color, w=1, dash=dash, start=ln.get("start", False), end=ln.get("end", False))
        sh.name = f"dx:link:{i}"
    for i, (lx, ly, t) in enumerate(g.get("labels", [])):
        X, Y = P(lx, ly)
        D.text(s, X, Y - .9, 24, 1.2, t, size=.78, color="ardoise", name=f"dx:label:{i}")
    for i, b in enumerate(g["boxes"]):
        X, Y = P(b["x"], b["y"])
        w, h = b["w"] * k, b["h"] * k
        fill = b.get("fill")
        line = (b.get("color") if b.get("color") not in (None, "encre") else "encre") if b.get("outline") else None
        box = D.rect(s, X, Y, w, h, fill, line=line, lw=1.1, name=f"dx:box:{i}")
        fg = b.get("color", "encre")
        tf = box.text_frame
        for m in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
            setattr(tf, m, 0)
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE; tf.word_wrap = True
        p = tf.paragraphs[0]; p.alignment = PP_ALIGN.CENTER
        r = p.add_run(); r.text = b["n"]; r.font.size = Pt(S.pt_of(1.15)); r.font.name = S.F_LIGHT; r.font.color.rgb = S.rgb(fg)
        if b.get("s"):
            p2 = tf.add_paragraph(); p2.alignment = PP_ALIGN.CENTER
            r2 = p2.add_run(); r2.text = b["s"]; r2.font.size = Pt(S.pt_of(.8)); r2.font.name = S.F_LIGHT; r2.font.color.rgb = S.rgb(fg)
        if b.get("badge") is not None:
            D.oval(s, X + w - .9, Y + .9, .65, "or" if fill == "noir" else "noir", name=f"dx:badge:{i}")
            D.text(s, X + w - 1.55, Y + .4, 1.3, 1, str(b["badge"]), size=.72, color="blanc", align="c", font=S.F_REG, name=f"dx:badge:{i}:n")
    if sl.get("legend"):
        legend(D, s, sl["legend"], FOOT_Y - 3.0)
    return FOOT_Y - 1


def k_gate(D, s, sl, y):
    D.text(s, X0, y, 22, 9, [[(sl["kpi"], {"size": 8.4, "font": S.F_THIN}), (sl["of"], {"size": 3.4, "color": "gris"})]], size=8.4, line=.9, name="dx:kpi")
    D.text(s, X0, y + 10, 22, 3, sl["lead"], size=1.2, color="texte", name="dx:lead")
    return render_table(D, s, sl["table"], y, small=True, x=X0 + 26, w=XW - 26)


def weekly_paras(items):
    """Theme line = level 0 (bold label + text) ; sub-points = level 1 with a real « – » bullet."""
    paras = []
    for it in items:
        runs = [(it["b"] + (" " if it.get("t") else ""), {"bold": True, "size": 1.2})]
        if it.get("t"):
            runs.append((it["t"], {"size": 1.2}))
        paras.append({"runs": runs, "level": 0})
        for sub in it.get("sub", []):
            paras.append({"runs": [(sub, {"size": 1.12, "font": S.F_LIGHT, "color": "3A3633"})], "level": 1, "bullet": "–", "indent": 1.4})
    return paras


def k_sprint_status(D, s, sl, y):
    """« Where we stand »: a band of sprints (done / now / next) under the title, then one block per topic with
    its title, optional step markers (1 2 3 4) and short sentences as bullet points; an optional closing message."""
    FILL = {"done": ("1A1A1A", "blanc"), "now": ("B8975A", "blanc"), "next": ("E9DFD1", "texte")}
    sp = sl["sprints"]
    n, gap = len(sp), .35
    bw = (XW - gap * (n - 1)) / n
    for i, it in enumerate(sp):
        bg, fg = FILL.get(it.get("state", "next"), FILL["next"])
        x = X0 + i * (bw + gap)
        D.rect(s, x, y, bw, 3.6, bg, name=f"dx:sprint:{i}")
        D.text(s, x + .9, y + .45, bw - 1.8, 1.3, it["l"], size=1.05, color=fg, font=S.F_REG, name=f"dx:sprintl:{i}")
        D.text(s, x + .9, y + 1.85, bw - 1.8, 1.3, it.get("s", ""), size=.78, color=fg, name=f"dx:sprints:{i}")
    y += 5.6
    bl = sl["blocks"]
    m, g2 = len(bl), 2.6
    cw = (XW - g2 * (m - 1)) / m
    bottom = y
    for j, b in enumerate(bl):
        x = X0 + j * (cw + g2)
        D.text(s, x, y, cw, 1.6, b["h"], size=1.25, font=S.F_REG, color="encre", name=f"dx:blockh:{j}")
        D.line(s, x, y + 1.9, x + cw, y + 1.9, "encre", .8)
        yy = y + 2.6
        if b.get("steps"):
            for k, st in enumerate(b["steps"]):
                bg, fg = FILL["done"] if st.get("done") else FILL["next"]
                D.rect(s, x + k * 2.2, yy, 1.7, 1.5, bg, name=f"dx:step:{j}:{k}")
                D.text(s, x + k * 2.2, yy + .1, 1.7, 1.3, str(st["l"]), size=.75, color=fg, font=S.F_REG, align="c")
            if b.get("steps_note"):
                D.text(s, x + len(b["steps"]) * 2.2 + .4, yy + .15, cw - len(b["steps"]) * 2.2, 1.3, b["steps_note"], size=.72, color="gris")
            yy += 2.4
        paras = [{"runs": [(t_, {"size": 1.08, "font": S.F_LIGHT, "color": "3A3633"})], "level": 1, "bullet": "–", "indent": 1.2}
                 for t_ in b.get("lines", [])]
        nl = sum(S.est_lines(t_, cw * 1.05, 1.08) for t_ in b.get("lines", []))
        h = nl * 1.6 + .6
        D.text(s, x, yy, cw, h, paras, size=1.08, line=1.25, para_space=4, name=f"dx:blockb:{j}")
        bottom = max(bottom, yy + h)
    if sl.get("note"):
        ny = min(bottom + 2.4, FOOT_Y - 5.2)
        D.rect(s, X0, ny, XW, 3.4, "F1ECE5", name="dx:note:bg")
        D.rect(s, X0, ny, .35, 3.4, "B8975A")
        D.text(s, X0 + 1.4, ny, XW - 2.4, 3.4, [[(sl["note"]["b"] + " ", {"font": S.F_REG}), (sl["note"]["t"], {})]], size=1.0, anchor="m", name="dx:note")
        bottom = ny + 3.4
    return bottom


def k_sections(D, s, sl, y):
    """Text page: one band per section, its title on the left, its sentences as bullet points on the right, a thin
    rule between bands. For « where we stand » style slides: easy to read, no empty header."""
    lw, gap = 17, 2.5
    rx, rw = X0 + lw + gap, XW - lw - gap
    y += .4
    for i, it in enumerate(sl["items"]):
        if i:
            D.line(s, X0, y - 1.1, X0 + XW, y - 1.1, "filet", .6)
        D.text(s, X0, y, lw, 1.6, it["b"], size=1.2, font=S.F_REG, color="encre", name=f"dx:sec:{i}")
        if it.get("lead"):
            D.text(s, X0, y + 1.8, lw, 3, it["lead"], size=.85, color="gris", name=f"dx:seclead:{i}")
        paras = []  # a line starting with ">" is a second-level bullet under the previous one
        for t_ in it.get("sub", []):
            if t_.startswith(">"):
                paras.append({"runs": [(t_[1:].strip(), {"size": 1.05, "font": S.F_LIGHT, "color": "3A3633"})], "level": 2, "bullet": "◦", "indent": 1.4, "left": 1.6})
            else:
                paras.append({"runs": [(t_, {"size": 1.1, "font": S.F_LIGHT, "color": "3A3633"})], "level": 1, "bullet": "–", "indent": 1.4})
        n = sum(S.est_lines(t_.lstrip("> "), rw * 1.15, 1.1) for t_ in it.get("sub", []))  # est_lines is cautious: real lines are longer
        h = max(n * 1.62 + .3, 2.4 + (2.4 if it.get("lead") else 0))
        D.text(s, rx, y, rw, h, paras, size=1.1, line=1.25, para_space=2, name=f"dx:secbody:{i}")
        y += h + 1.9
    return y


def k_weekly(D, s, sl, y):
    ws = sl.get("widths") or [.36, .29, .35]  # one column with [1] gives a plain list of bullet points
    x, bottom = X0, y
    for i, (c, wf) in enumerate(zip(sl["cols"], ws)):
        w = XW * wf - 2.4
        hl = S.est_lines(c["h"].upper(), w, .78 * 2.0)
        D.text(s, x, y, w, 1.2 * hl, c["h"], size=.78, caps=True, spacing=3.0, font=S.F_REG, name=f"dx:whead:{i}")
        hy = y + 1.3 * hl + .7
        D.line(s, x, hy, x + w, hy, color="encre", w=.9)
        paras = weekly_paras(c["items"])
        n = sum(S.est_lines("".join(t for t, _ in p["runs"]), w - 1, 1.16) for p in paras)
        D.text(s, x, hy + .8, w, n * 1.8 + 2, paras, size=1.16, line=1.25, para_space=3, name=f"dx:wcol:{i}")
        bottom = max(bottom, hy + .8 + n * 1.8)
        x += XW * wf
    return bottom


def k_mail(D, s, sl, y):
    D.text(s, X0, y, 20, 1, "Objet", size=.72, color="gris", caps=True, spacing=3)
    D.text(s, X0, y + 1.2, XW, 1.4, sl["obj"], size=1.08, font=S.F_REG, name="dx:obj")
    D.line(s, X0, y + 2.9, X0 + XW, y + 2.9, color="encre", w=.9)
    yy = y + 3.6
    D.text(s, X0, yy, XW, 3, sl["intro"], size=1.05, para_space=2, name="dx:intro")
    yy += 3.6
    w = XW / 2 - 1.4
    for i, sj in enumerate(sl["subjects"]):
        cx = X0 + (i % 2) * (XW / 2 + 1.4)
        cy = yy + (i // 2) * 6.2
        D.text(s, cx, cy, w, 6, [[(sj["h"], {"bold": True, "size": 1.1})], sj["s"], sj["n"]], size=1.02, line=1.25, para_space=1, name=f"dx:subj:{i}")
    yy += ((len(sl["subjects"]) + 1) // 2) * 6.2 + .4
    paras = []
    for p in sl["closing"]:
        paras.extend(p.split("\n"))
    D.text(s, X0, yy, XW, 5, paras, size=1.02, para_space=2, name="dx:closing")
    return yy + 5


def k_archi(D, s, sl, y, mdir):
    sys.path.insert(0, str(ROOT / "framework" / "departements" / "studio" / "generators" / "archi"))
    import dossier_skin as K  # noqa: E402
    import svg2pptx  # noqa: E402
    model = json.loads((mdir / sl["model"]).read_text(encoding="utf-8"))
    pal = {k: v.lstrip("#") for k, v in K.SKIN.items()}
    svg2pptx.render(D, s, K.overview_svg(model), X0, y, XW, FOOT_Y - 2.6 - y, pal, tempfile.mkdtemp())
    if sl.get("link"):
        D.text(s, X0, FOOT_Y - 2.4, 60, 1.2, [[(sl.get("link_label", "Vue interactive et sous-vues ↗"), {"link": sl["link"]})]],
               size=.8, color="encre", caps=True, spacing=2.2, name="dx:archi_link")
    return FOOT_Y - 1


def _kpi_tl(D, s, K, top, a_iso, z_iso, rows, bottom_pad=0):
    """Timeline block: sprints, phase deliveries (diamonds), STG Live deployment, today; then the lines asked:
    "qa" (progressive QA per phase on Dev test) and "houses" (QA / UAT / bugfix / go-live per House on STG Live).
    Every line is a light band across the width, its label on the left. Returns the bottom."""
    import datetime as _dt
    fr = K["fr"]; d = lambda v: _dt.date.fromisoformat(str(v))  # noqa: E731
    A, Z = d(a_iso), d(z_iso); TX0, TX1 = 19.0, 94.0
    span = (Z - A).days
    X = lambda v: TX0 + (TX1 - TX0) * ((d(v) if isinstance(v, str) else v) - A).days / span  # noqa: E731
    one = (TX1 - TX0) / span
    COL = {"QA": "C9A27E", "QA bugfix": "C27A55", "UAT": "7A5C58", "UAT bugfix": "A0461F", "TNR": "9AA0A6"}
    COLFR = {"QA bugfix": "Bugfix QA", "UAT bugfix": "Bugfix UAT", "TNR": "TNR (code KORE retiré)"}
    BLUE, RED = "2F5D8A", "B3261E"
    rt = top + 1.4
    if "rel" in rows:  # sprint bar with the releases (MEP), the freeze and the defreeze
        sps = [sp for sp in K["sprints"] if TX0 <= X(sp["a"]) < TX1]
        for k, sp in enumerate(sps):
            a, b = max(X(sp["a"]), TX0), min(X(sp["b"]) + one, TX1)
            D.rect(s, a, rt + 1.3, b - a - .08, 1.2, "5E5752" if k % 2 == 0 else "8A8580")
            D.text(s, a, rt + 1.3, b - a, 1.2, sp["l"], size=.6, color="blanc", align="c", font=S.F_REG)
        fz = K.get("freeze")
        if fz:
            a, b = max(X(fz["a"]), TX0), min(X(fz["b"]), TX1)
            D.rect(s, a, rt + 2.6, b - a, .9, "D9C9C0")
            D.text(s, a, rt + 2.55, b - a, 1, ("Freeze : code KORE sur STG Live, pas de MEP" if fr else "Freeze: KORE code on STG Live, no release"),
                   size=.56, color="7A1F23", align="c", font=S.F_REG)
            D.text(s, b + .2, rt + 2.55, 10, 1, "Defreeze" if fr else "Defreeze", size=.56, color="7A1F23", font=S.F_REG)
        for ri, r in enumerate(K.get("releases", [])):
            x = X(r["d"])
            if TX0 <= x <= TX1 + 2:
                D.line(s, x, rt + 1.1, x, rt + 3.6, RED, 1.2)
                who = " + ".join(h["name"] for h in K.get("houses", []) if h.get("golive") == r["d"])  # the House going live with it
                runs = [("MEP " if fr else "Release ", {"color": RED}), (d(r["d"]).strftime("%d/%m"), {"bold": True, "color": RED}),
                        ("  " + r["l"].replace("TB ", "TB"), {"color": "gris"})]
                if who:
                    runs.append(((" : go-live " if fr else ": go-live ") + who, {"bold": True, "color": "encre"}))
                w_, ly_ = 22, rt - .05 - (ri % 2) * 1.1  # two levels, so that neighbouring releases never overlap
                D.text(s, x - w_ - .2, ly_, w_, 1.1, [runs], size=.6, align="r", font=S.F_REG)  # the label ends on its line
                D.line(s, x, ly_ + .55, x, rt + 1.1, RED, .6)
        D.text(s, X0, rt + 1.35, 12.5, 1.1, "Sprints et MEP" if fr else "Sprints and releases", size=.7, color="gris")
        top = rt + 3.4
    my = top + 1.5
    y = my + 2.6
    lines = []
    if "qa" in rows and K.get("qa"):
        hq = 3.6 + (2.1 if K.get("uat_sessions") else 0)  # a line under the QA bars for the House UAT sessions
        lines.append(("qa", y, hq)); y += hq
    if "houses" in rows:
        hh = 3.2 if K.get("uat_sessions") else 3.9  # tighter House lines when the UAT sessions take a line
        for h in K["houses"]:
            lines.append((h, y, hh)); y += hh
    bottom = y
    for i, (_, ry, rh) in enumerate(lines):
        D.rect(s, X0, ry, TX1 - X0, rh - .15, "F1ECE5" if i % 2 == 0 else "F7F4EF", name="dx:kpi:band")
    for sp in K["sprints"]:
        a, b = max(X(sp["a"]), TX0), min(X(sp["b"]) + one, TX1)
        if b <= TX0 or a >= TX1:
            continue
        if "rel" not in rows:  # the sprint bar already names them
            D.text(s, a, top, b - a, 1, sp["l"], size=.6, color="gris", align="c", name="dx:kpi:sprint")
        D.line(s, a, top + 1.1, a, bottom, "E3DCD4", .4)
    D.text(s, X0, my + .2, 12.5, 1.1, "Livraison des phases" if fr else "Phase deliveries", size=.7, color="gris")
    for m in K["ms"]:
        x = X(m["d"])
        if TX0 <= x <= TX1:
            D.rect(s, x - .35, my + .25, .7, .7, "1A1A1A", shape=MSO_SHAPE.DIAMOND)
            D.text(s, x - 3, my + 1, 6, 1, f'{m["l"]} {d(m["d"]).strftime("%d/%m")}', size=.6, align="c", font=S.F_REG)
    be = K.get("build_end")
    if be and TX0 <= X(be) <= TX1 and "houses" not in rows:
        x = X(be); D.line(s, x, my, x, max(bottom, my + 2.4), RED, .8)
        D.text(s, x - 12.3, my - .1, 12, 1, (f'Fin du build {d(be).strftime("%d/%m")}' if fr else f'End of build {d(be).strftime("%d/%m")}'),
               size=.6, color=RED, font=S.F_REG, align="r")
    if K.get("stg") and TX0 <= X(K["stg"]) <= TX1:
        x = X(K["stg"]); D.line(s, x, my, x, max(bottom, my + 2.4), BLUE, .8, dash=True)
        D.text(s, x + .3, my + (1.1 if "houses" not in rows else 0), 16, 1,
               (f'{d(K["stg"]).strftime("%d/%m")} déploiement STG Live' if fr else f'{d(K["stg"]).strftime("%d/%m")} STG Live deployment'),
               size=.6, color=BLUE, font=S.F_REG)
    today = d(K["day"])
    if A <= today <= Z:
        xt = X(today); D.line(s, xt, top + 1, xt, max(bottom, my + 2.4), "E8A33D", 1)
        D.text(s, xt - 4, top - 1.1, 8, .9, "aujourd'hui" if fr else "today", size=.6, color="E8A33D", align="c", font=S.F_REG)

    def label(ry, name, env):
        D.text(s, X0 + .6, ry + .45, 12.5, 1.3, name, size=.95, font=S.F_REG)
        D.text(s, X0 + .6, ry + 1.75, 12.5, 1.1, env, size=.64, color=BLUE, font=S.F_REG)
    for what, ry, rh in lines:
        if what == "qa":
            label(ry, "QA par phase" if fr else "QA per phase", "Dev test (realm TEST)" if fr else "Dev test (TEST realm)")
            for k, q in enumerate(K["qa"]):
                a, z = max(X(q["a"]), TX0), min(X(q["b"]) + one, TX1)
                if z <= TX0:
                    continue
                yy = ry + .45 + (k % 2) * 1.35
                D.rect(s, a, yy, max(z - a, .4), 1.1, "C9A27E")
                lab_ = f'{q["l"]}  {d(q["a"]).strftime("%d/%m")} → {d(q["b"]).strftime("%d/%m")}'
                if z - a >= len(lab_) * .3 + .6:
                    D.text(s, a, yy, max(z - a, .4), 1.1, lab_, size=.58, color="blanc", align="c", font=S.F_REG)
                else:  # short bar: the label goes right of it
                    D.text(s, z + .3, yy, 8, 1.1, lab_, size=.58, color="8A6A4A", anchor="m", font=S.F_REG)
            us = [u for u in K.get("uat_sessions", []) if TX0 <= X(u["d"]) <= TX1]
            if us:  # House UAT sessions on Dev test, under the QA bars: a mark per session, then one line per phase
                uy = ry + 3.25
                D.text(s, X0 + .6, uy - .05, 12.5, 1.0, "UAT + training maisons" if fr else "House UAT + training", size=.64, color="7A5C58", font=S.F_REG)
                for u in us:
                    D.rect(s, X(u["d"]), uy, max(one, .5), .9, "7A5C58")
                phases_ = []
                for u in us:
                    if u.get("phase") not in phases_:
                        phases_.append(u.get("phase"))
                for j, ph in enumerate(phases_):  # each label next to its own marks: the last phase on the right, the others under
                    grp = [u for u in us if u.get("phase") == ph]
                    runs = [((f"Fin {ph} : " if fr else f"End of {ph}: ") if ph else "", {"bold": True})]
                    for k_, u in enumerate(grp):
                        runs += [(("   " if k_ else "") + u.get("house", "") + " ", {"bold": True}),
                                 (d(u["d"]).strftime("%d/%m") + (f' {u["slot"]}' if u.get("slot") else ""), {})]
                    last_ = j == len(phases_) - 1
                    lx_ = (max(X(u["d"]) for u in grp) + max(one, .5) + .4) if last_ else min(X(u["d"]) for u in grp)
                    ly_ = uy - .05 if last_ else uy + 1.0
                    tb_ = D.text(s, lx_, ly_, 40, 1.0, [runs], size=.56, color="7A5C58", anchor="m", font=S.F_REG)
                    if tb_ is not None:
                        tb_.text_frame.word_wrap = False
            continue
        h = what
        label(ry, h["name"], "STG Live")
        by = ry + 1.35
        for b in h["bars"]:
            a, z = X(b["a"]), X(b["b"]) + one
            if z <= TX0:
                continue
            D.rect(s, max(a, TX0), by, max(z - max(a, TX0), .35), 1.15, COL.get(b["k"], "D9D3CA"))
        # the dates on one line above the bars, from the first bar: a colour key, the phase, its dates (no wrap)
        if h["dates"]:
            KFR = {"QA bugfix": "Bugfix QA", "UAT bugfix": "Bugfix UAT"}
            runs = []
            for j, (kind, txt) in enumerate(h["dates"]):
                runs += [(("     " if j else "") + "■ ", {"color": COL.get(kind, "D9D3CA"), "size": .7}),
                         ((KFR.get(kind, kind) if fr else kind) + " ", {"color": "gris"}), (txt, {"bold": True})]
            n_ = sum(len(t) for t, _ in runs)
            w_ = n_ * .36 + 1
            x0 = min(X(min(b["a"] for b in h["bars"])), TX1 - w_)
            tb_ = D.text(s, x0, by - 1.3, w_, 1.1, [runs], size=.62)
            if tb_ is not None:
                tb_.text_frame.word_wrap = False
        if h.get("golive"):
            xg = X(h["golive"])
            D.rect(s, xg - .5, by + .1, 1.0, 1.0, RED, shape=MSO_SHAPE.DIAMOND)
            right = xg + 9 > TX1 + 1
            D.text(s, xg - 10.7 if right else xg + .7, by - .05, 10, 1.2,
                   [[("Go-live ", {"color": RED}), (d(h["golive"]).strftime("%d/%m"), {"bold": True, "color": RED})]],
                   size=.72, font=S.F_REG, align="r" if right else "l")
    # day scale: a tick per working day, the date of each Monday, a light line across the lines on Mondays
    dsy = bottom + .1
    dd_ = A
    while dd_ <= Z:
        if dd_.weekday() < 5:
            x = X(dd_)
            if TX0 <= x <= TX1:
                mon = dd_.weekday() == 0
                D.line(s, x, dsy, x, dsy + (.55 if mon else .3), "8A8580" if mon else "C9BFB4", .5 if mon else .35)
                if mon:
                    D.line(s, x, top + 1.1, x, bottom, "EDE7DF", .3)
                    D.text(s, x - 1.6, dsy + .5, 3.2, .8, dd_.strftime("%d/%m"), size=.5, color="texte", align="c", font=S.F_REG)
        dd_ += _dt.timedelta(days=1)
    D.line(s, TX0, dsy, TX1, dsy, "C9BFB4", .4)
    bottom = dsy + 1.4
    if "houses" in rows:
        hy = bottom + .2; lx = TX0
        for k, c in COL.items():
            lab = COLFR.get(k, k) if fr else {"TNR": "TNR (KORE code removed)"}.get(k, k)
            D.rect(s, lx, hy + .25, 1.4, .7, c); D.text(s, lx + 1.8, hy, 12, 1.1, lab, size=.62, color="gris"); lx += 2.4 + len(lab) * .4
        D.rect(s, lx, hy + .2, .8, .8, RED, shape=MSO_SHAPE.DIAMOND); D.text(s, lx + 1.4, hy, 6, 1.1, "Go-live", size=.62, color="gris")
        if K.get("uat_sessions"):
            lx += 6.5
            D.rect(s, lx, hy + .25, .6, .7, "7A5C58")
            D.text(s, lx + 1.0, hy, 24, 1.1, ("Session UAT + training maisons sur Dev test (proposition)" if fr else "House UAT + training session on Dev test (proposal)"), size=.62, color="gris")
        bottom = hy + 1.4
    return max(bottom, my + 2.6)


def _kpi_head(D, s, x, y, w, title, msg=""):
    """Block title of the KPI slides: the title in ink, a short gold rule, then one line saying what to read."""
    D.text(s, x, y - .3, w, 1.5, title, size=1.15, color="encre", font=S.F_REG, name="dx:kpi:head")
    D.line(s, x, y + 1.3, x + 3, y + 1.3, "or", 1.2)
    if msg:
        D.text(s, x, y + 1.5, w, 1.1, msg, size=.66, color="texte", name="dx:kpi:msg")
    return y + (2.7 if msg else 1.8)


def _kpi_tiles(D, s, tiles, y, w=11):
    for i, (k, v, sub, c) in enumerate(tiles):
        x = X0 + i * w
        D.text(s, x, y, w - .5, 1, k, size=.68, color="gris", caps=True, spacing=2)
        D.text(s, x, y + 1.1, w - .5, 2.4, v, size=1.9, color=c, font=S.F_LIGHT)
        D.text(s, x, y + 3.6, w - .2, 1.6, sub, size=.62, color="texte")


def k_kpi(D, s, sl, y):
    """Two meeting slides from the same data. part "build": key figures, phase deliveries on the sprints, progress per
    phase (with where it can be tested), tickets done per week, progress per feature in small. part "qa": progressive QA
    per phase on Dev test, QA / UAT / bugfix per House on STG Live, bugs per phase (fake data until the first Bug)."""
    K = sl["kpi_data"]; fr = K["fr"]; RED = "B3261E"
    part = K.get("part", "build")
    if part == "qa":
        tiles = [("Bugs ouverts (exemple)" if fr else "Bugs open (example)", "7" if not K["bugs"] else str(K["bugs_open"]),
                  ("données fictives, remplacées dès les premiers bugs" if fr else "fake data, replaced by the first real bugs") if not K["bugs"]
                  else (f'{K["bugs"]} remontés' if fr else f'{K["bugs"]} raised'), "C9B8B0" if not K["bugs"] else RED)]
        if K.get("qa"):
            q0 = K["qa"][0]
            tiles.append(("Début de la QA" if fr else "QA starts", q0["a"][8:10] + "/" + q0["a"][5:7],
                          ("phase 1 sur Dev test" if fr else "phase 1 on Dev test"), "encre"))
        if K.get("stg"):
            tiles.append(("STG Live", K["stg"][8:10] + "/" + K["stg"][5:7], ("déploiement, puis QA et UAT par maison" if fr else
                                                                            "deployment, then QA and UAT per House"), "encre"))
        gls = sorted(h["golive"] for h in K["houses"] if h.get("golive"))
        if gls:
            tiles.append(("Premier go-live" if fr else "First go-live", gls[0][8:10] + "/" + gls[0][5:7],
                          next(h["name"] for h in K["houses"] if h.get("golive") == gls[0]), RED))
        _kpi_tiles(D, s, tiles, y, w=12)
        tl = _kpi_tl(D, s, K, y + 6.0, "2026-12-07", "2027-03-21", ("qa", "houses"))
        y2 = tl + .4
        bx2, bw2 = X0, 46
        _kpi_head(D, s, bx2, y2, bw2, "Bugs remontés par phase" if fr else "Bugs raised per phase",
                  ("exemple : pas encore de bug dans Jira" if fr else "example: no bug in Jira yet") if not K["bugs"] else
                  (f'{K["bugs_open"]} ouverts sur {K["bugs"]}' if fr else f'{K["bugs_open"]} open out of {K["bugs"]}'))
        y2 += 1.3
        fake = not K["bugs"]
        data = K.get("bug_data") or [{"p": "P1", "raised": 4, "fixed": 4, "fix": 1.5}, {"p": "P2", "raised": 8, "fixed": 1, "fix": 2.8},
                                     {"p": "P3", "raised": 3, "fixed": 0, "fix": None}, {"p": "P4", "raised": 0, "fixed": 0, "fix": None}]
        if fake:  # the example is flagged next to the title, the cards keep real colours
            tag = "EXEMPLE : données fictives, en attendant les premiers bugs" if fr else "EXAMPLE: fake data until the first bugs are logged"
            D.rect(s, bx2 + 16, y2 - .3, len(tag) * .4 + 1.6, 1.3, RED, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
            D.text(s, bx2 + 16, y2 - .3, len(tag) * .4 + 1.6, 1.3, tag, size=.66, color="blanc", align="c", font=S.F_REG)
        GREEN = "7E9A6E"
        cw, gap, cy, ch = 21.25, 1.0, y2 + 1.4, 7.0
        for k, r in enumerate(data):
            x = X0 + k * (cw + gap)
            op = r["raised"] - r["fixed"]
            D.rect(s, x, cy, cw, ch, "F1ECE5")
            D.rect(s, x, cy, .35, ch, RED if op else GREEN)
            D.text(s, x + 1.2, cy + .5, 8, 1.2, f'Phase {r["p"][1:]}', size=.8, color="gris", font=S.F_REG)
            D.text(s, x + 1.2, cy + 1.6, 8, 3, str(op), size=2.6, color=RED if op else GREEN, font=S.F_LIGHT)
            D.text(s, x + 6.2, cy + 2.6, 9, 1.2, "ouverts" if fr else "open", size=.8, color=RED if op else GREEN, font=S.F_REG)
            D.text(s, x + 12, cy + 1.55, cw - 12.6, 1.1, [[(str(r["raised"]), {"bold": True}), (" remontés" if fr else " raised", {"color": "gris"})]], size=.74)
            D.text(s, x + 12, cy + 2.75, cw - 12.6, 1.1, [[(str(r["fixed"]), {"bold": True}), (" corrigés" if fr else " fixed", {"color": "gris"})]], size=.74)
            fx = (f'{r["fix"]} j' if fr else f'{r["fix"]} d') if r["fix"] is not None else "-"
            D.text(s, x + 12, cy + 3.95, cw - 12.6, 1.1, [[(fx, {"bold": True}), (" pour corriger" if fr else " to fix", {"color": "gris"})]], size=.74)
            bx, bw = x + 1.2, cw - 2.4
            if r["raised"]:
                D.rect(s, bx, cy + 5.5, bw * r["fixed"] / r["raised"], .55, GREEN)
                D.rect(s, bx + bw * r["fixed"] / r["raised"], cy + 5.5, bw * op / r["raised"], .55, RED)
            else:
                D.rect(s, bx, cy + 5.5, bw, .55, "E3DCD4")
        ry = cy + ch
        tops, hs = [ry], [1.2]
        return tops[-1] + hs[-1]
    # ---- build
    pct = round(100 * K["done"] / max(1, K["tot"]))
    l7 = K["last7"]
    cv0 = (K.get("curve") or [{}])[-1]
    tiles = [("Dev done", f'{K["done"]} / {K["tot"]}', (f"{pct} % du build développé" if fr else f"{pct} % of the build developed"), "encre"),
             ("Passés en QA" if fr else "Moved to QA", f'{cv0.get("qa", "-")} / {K["tot"]}', ("en QA ou au-delà" if fr else "in QA or beyond"), "encre"),
             ("Terminés" if fr else "Done", f'{cv0.get("fin", "-")} / {K["tot"]}', ("validés, fermés" if fr else "validated, closed"), "encre"),
             ("7 derniers jours" if fr else "Last 7 days", ("+" + str(l7)) if l7 is not None else "-", ("passés en dev done" if fr else "moved to dev done"), "encre"),
             ("Stories fonctionnelles" if fr else "Functional stories", f'{K["stories"][0]} / {K["stories"][1]}',
              (f'tâches techniques : {K["tasks"][0]} / {K["tasks"][1]}' if fr else f'technical tasks: {K["tasks"][0]} / {K["tasks"][1]}'), "encre")]
    _kpi_tiles(D, s, tiles, y, w=10)
    tl = _kpi_tl(D, s, K, y + 6.2, "2026-11-20", "2027-03-21", ("rel",))
    py = tl + 1.4
    late = [p for p in K["phases"] if p["late"]]
    msg = ("; ".join((f'{p["n"]} en retard : {round(100 * p["done"] / max(1, p["tot"]))} % fait pour {round(100 * p["exp"])} % attendu' if fr else
                      f'{p["n"]} late: {round(100 * p["done"] / max(1, p["tot"]))} % done vs {round(100 * p["exp"])} % expected') for p in late)
           or ("aucune phase en retard" if fr else "no phase behind"))
    py = _kpi_head(D, s, X0, py, 44, "Avancement par phase" if fr else "Progress per phase", msg) + .2
    bx, bw = X0 + 5, 15
    D.text(s, bx + bw + 10.4, py - 1.1, 10, 1, "Testable sur" if fr else "Testable on", size=.6, color="gris")
    for p in K["phases"]:
        D.text(s, X0, py, 5, 1, [[(p["n"] + " ", {"bold": True}), (p["due"], {"color": "gris"})]], size=.7)
        D.rect(s, bx, py + .15, bw, .85, "ECE6DD"); D.rect(s, bx, py + .15, bw * p["done"] / max(1, p["tot"]), .85, "1A1A1A")
        if p["dev"]:
            D.rect(s, bx + bw * p["done"] / max(1, p["tot"]), py + .15, bw * p["dev"] / max(1, p["tot"]), .85, "2F5D8A")
        D.line(s, bx + bw * p["exp"], py - .1, bx + bw * p["exp"], py + 1.25, RED, 1)
        D.text(s, bx + bw + .6, py, 4.4, 1, f'{p["done"]}/{p["tot"]}', size=.68)
        D.text(s, bx + bw + 4.6, py, 6, 1, p["st"], size=.64, color=RED if p["late"] else "texte", font=S.F_REG)
        D.text(s, bx + bw + 10.4, py, 9, 1, p["env"], size=.64, color="2F5D8A" if p["env_ok"] else "gris", font=S.F_REG)
        py += 1.6
    D.rect(s, bx, py + .25, 1.2, .7, "1A1A1A"); D.text(s, bx + 1.6, py + .05, 6, 1, "Dev done", size=.6, color="gris")
    D.rect(s, bx + 7, py + .25, 1.2, .7, "2F5D8A"); D.text(s, bx + 8.6, py + .05, 9, 1, "En dev ou revue" if fr else "In dev or review", size=.6, color="gris")
    D.line(s, bx + 17.5, py + .05, bx + 17.5, py + 1.05, RED, 1); D.text(s, bx + 18.1, py + .05, 10, 1, "Attendu à date" if fr else "Expected to date", size=.6, color="gris")
    # the build tickets after development, day by day: dev done, moved to QA, to staging, done
    vx, vw, vy = 52, 18, tl + 1.4
    cv = K.get("curve") or []
    last = cv[-1] if cv else None
    msg = (f'Sur les {K["tot"]} tickets du build' if fr else f'Out of the {K["tot"]} build tickets')
    vy = _kpi_head(D, s, vx, vy, vw + 2, "Où en sont les tickets, jour par jour" if fr else "Where the tickets stand, day by day", msg) - .2
    STAGES = (("dev", "2F5D8A", "Dev done"), ("qa", "C9A27E", "QA"), ("stg", "7A5C58", "Staging"), ("fin", "1A1A1A", "Terminés" if fr else "Done"))
    if cv:
        d0 = _dt.date.fromisoformat(cv[0]["d"]); d1 = _dt.date.fromisoformat(K["build_end"])
        span = max(1, (d1 - d0).days)
        top_v = max([K["tot"]] + [c["dev"] for c in cv])
        gh, base = 6.6, vy + 7.4
        Xd = lambda d: vx + vw * (_dt.date.fromisoformat(d) - d0).days / span  # noqa: E731
        Yv = lambda v: base - gh * v / max(1, top_v)  # noqa: E731
        D.line(s, vx, base, vx + vw, base, "8A8580", .6)  # X axis
        D.line(s, vx, base, vx, Yv(top_v), "8A8580", .6)  # Y axis, graduated in tickets
        step = 25 if top_v > 60 else 10
        for v in range(0, top_v + 1, step):
            D.line(s, vx - .3, Yv(v), vx, Yv(v), "8A8580", .5)
            if v:
                D.line(s, vx, Yv(v), vx + vw, Yv(v), "ECE6DD", .4)
            D.text(s, vx - 3.2, Yv(v) - .5, 2.8, 1, str(v), size=.5, color="gris", align="r")
        dd_ = d0  # X axis: a date every Monday
        while dd_ <= d1:
            if dd_.weekday() == 0:
                D.line(s, Xd(dd_.isoformat()), base, Xd(dd_.isoformat()), base + .3, "8A8580", .5)
                D.text(s, Xd(dd_.isoformat()) - 1.5, base + .3, 3, .9, dd_.strftime("%d/%m"), size=.45, color="gris", align="c")
            dd_ += _dt.timedelta(days=1)
        D.line(s, vx, Yv(K["tot"]), vx + vw, Yv(K["tot"]), "B8AFA5", .6, dash=True)
        D.text(s, vx + vw - 10, Yv(K["tot"]) - 1.05, 10, 1, (f'{K["tot"]} tickets' if fr else f'{K["tot"]} tickets'), size=.55, color="gris", align="r")
        D.text(s, vx + vw - 8, base + 1.1, 8, 1, (f'fin du build {d1.strftime("%d/%m")}' if fr else f'end of build {d1.strftime("%d/%m")}'), size=.5, color="gris", align="r")
        for key, col, lab in STAGES:
            for a_, b_ in zip(cv, cv[1:]):
                D.line(s, Xd(a_["d"]), Yv(a_[key]), Xd(b_["d"]), Yv(b_[key]), col, 1.6)
            for c in cv:
                D.rect(s, Xd(c["d"]) - .18, Yv(c[key]) - .18, .36, .36, col, shape=MSO_SHAPE.OVAL)
            if key == "dev":
                D.text(s, Xd(cv[-1]["d"]) + .4, Yv(cv[-1][key]) - .6, 3, 1, str(cv[-1][key]), size=.6, color=col, font=S.F_REG)
        ly = base + 2.1  # legend with today's figure of each curve
        lx = vx
        for key, col, lab in STAGES:
            D.rect(s, lx, ly + .25, .5, .5, col, shape=MSO_SHAPE.OVAL)
            D.text(s, lx + .8, ly, 6, 1, [[(lab + " ", {"color": "gris"}), (str(last[key]), {"bold": True})]], size=.6)
            lx += 5.2
    # progress per feature, small, right
    fx, fw, fy = 73, 21, tl + 1.4
    started = sum(1 for a in K["areas"] if a["done"] or a["dev"])
    complete = sum(1 for a in K["areas"] if a["done"] == a["tot"])
    fy = _kpi_head(D, s, fx, fy, fw, "Par fonctionnalité" if fr else "Per feature",
                   (f'{complete} terminées, {started} démarrées sur {len(K["areas"])}' if fr else
                    f'{complete} done, {started} started out of {len(K["areas"])}')) - .2
    for a in K["areas"]:
        D.text(s, fx, fy, 10.5, .9, a["n"], size=.58)
        bx3, bw3 = fx + 10.8, 6.5
        D.rect(s, bx3, fy + .2, bw3, .55, "ECE6DD"); D.rect(s, bx3, fy + .2, bw3 * a["done"] / max(1, a["tot"]), .55, "1A1A1A")
        if a["dev"]:
            D.rect(s, bx3 + bw3 * a["done"] / max(1, a["tot"]), fy + .2, bw3 * a["dev"] / max(1, a["tot"]), .55, "2F5D8A")
        D.text(s, bx3 + bw3 + .3, fy, 3.5, .9, f'{a["done"]}/{a["tot"]}', size=.56, color="texte")
        fy += 1.05
    return max(py + 1.4, fy, base + 1.4)


def k_blocks4(D, s, sl, y):
    """Design per House for stakeholders: one block per House (2 x 2), three columns inside: validated, with the House
    (validation expected), still to come. Every line is a step (flows, mockups, components, specifications) with its date;
    a passed date on an unfinished step is in red."""
    B = sl["blocks4"]; houses = B["houses"]
    gap = 1.4; cw = (XW - gap) / 2; ch = (FOOT_Y - 1.8 - y - gap) / 2
    COL = {"ok": "4F6B4A", "house": "B8975A", "todo": "8A8F94"}
    for k, h in enumerate(houses):
        x, yy = X0 + (k % 2) * (cw + gap), y + (k // 2) * (ch + gap)
        D.rect(s, x, yy, cw, ch, "F1ECE5", name=f"dx:b4:card:{k}")
        D.rect(s, x, yy, cw, .22, "B8975A", name=f"dx:b4:filet:{k}")
        D.text(s, x + 1.2, yy + .9, cw - 2.4, 2.2, h["name"], size=1.5, color="encre", font=S.F_REG, name=f"dx:b4:house:{k}")
        colw = (cw - 2.4 - 2 * .8) / 3
        for j, g in enumerate(h["groups"]):
            cx = x + 1.2 + j * (colw + .8); gy = yy + 3.6
            D.rect(s, cx, gy + .25, .55, .55, COL[g["key"]], shape=MSO_SHAPE.OVAL, name=f"dx:b4:dot:{k}:{j}")
            D.text(s, cx + .9, gy, colw - .9, 1.1, g["label"], size=.62, color=COL[g["key"]], caps=True, spacing=1.2,
                   font=S.F_REG, name=f"dx:b4:glab:{k}:{j}")
            iy = gy + 1.7
            if not g["items"]:
                D.text(s, cx, iy, colw, 1.2, g.get("empty", "-"), size=.8, color="gris", name=f"dx:b4:none:{k}:{j}")
            for n, it in enumerate(g["items"]):
                D.text(s, cx, iy, colw, 1.2, it["t"], size=.86, color="encre", font=S.F_REG, name=f"dx:b4:it:{k}:{j}:{n}")
                if it.get("d"):
                    D.text(s, cx, iy + 1.05, colw, 1.1, it["d"], size=.7, color="B3261E" if it.get("late") else "texte",
                           name=f"dx:b4:d:{k}:{j}:{n}")
                iy += 2.55
    return y + 2 * ch + gap

def k_cards(D, s, sl, y):
    """Grid of cards (4 x 2 by default): title, what the area does, owner, and an optional « change » line in colour
    (staffing evolution). A card flagged « hl » gets a warm tint (an area without owner, a gap)."""
    cards = sl["cards"]; ncol = sl.get("cols", 4)
    # « tall » (cards of the RIDA tabs): the rows are sized for a full page, the description takes the card height and
    # the « change » line sits just above the owner
    nrow = max(-(-len(cards) // ncol), int(sl.get("rows_min", 1)))
    gap = 1.2
    cw = (XW - (ncol - 1) * gap) / ncol
    ch = (FOOT_Y - 1.6 - y - (nrow - 1) * gap) / nrow
    tall = bool(sl.get("tall"))
    t_h = 3.2 if tall else 2.4
    for k, c in enumerate(cards):
        x, yy = X0 + (k % ncol) * (cw + gap), y + (k // ncol) * (ch + gap)
        cst = sl.get("card_style")
        if cst == "editorial":  # no fill: gold filet on top, date in gold, large title, text below
            D.rect(s, x, yy, cw, .22, "B8975A", name="dx:card:filet")
            if c.get("change"):
                D.text(s, x, yy + 1.0, cw, 1.6, c["change"], size=.8, color="B8975A", font=S.F_REG, spacing=.08,
                       name="dx:card:chg")
            D.text(s, x, yy + 2.7, cw, 4.6, c["t"], size=1.65, color="encre", font=S.F_REG, line=1.05, name="dx:card:t")
            dl = len(c.get("d", ""))
            D.text(s, x, yy + 7.6, cw, ch - 7.8, c.get("d", ""), size=.86 if dl <= 420 else .72, color="texte", line=1.3,
                   name="dx:card:d")
            continue
        if cst == "date":  # sand card, the date large in taupe, the title below, then the text
            D.rect(s, x, yy, cw, ch, "E9DFD1", name="dx:card")
            if c.get("change"):
                D.text(s, x + 1.3, yy + 1.0, cw - 2.6, 3.0, c["change"], size=2.2, color="B7A99A", font=S.F_LIGHT,
                       name="dx:card:chg")
            D.text(s, x + 1.3, yy + 4.2, cw - 2.6, 4.2, c["t"], size=1.45, color="encre", font=S.F_REG, line=1.05,
                   name="dx:card:t")
            dl = len(c.get("d", ""))
            D.text(s, x + 1.3, yy + 8.6, cw - 2.6, ch - 9.2, c.get("d", ""), size=.84 if dl <= 420 * (cw / 28.5) ** 1.6 else .7, color="texte",
                   line=1.25, name="dx:card:d")
            continue
        if sl.get("header"):  # RIDA cards: black band with the title in white and the date in gold, text below on sand
            hh = 4.8
            D.rect(s, x, yy, cw, ch, "EFE8DE", name="dx:card")
            D.rect(s, x, yy, cw, hh, "0B0B0B", name="dx:card:band")
            D.rect(s, x, yy + hh, cw, .25, "B8975A", name="dx:card:filet")
            D.text(s, x + 1.1, yy + .85, cw - 2.2 - 4.6, hh - 1.2, c["t"], size=1.02, color="FFFFFF", font=S.F_REG,
                   line=1.1, anchor="m", name="dx:card:t")
            if c.get("change"):
                D.text(s, x + cw - 1.1 - 4.4, yy + .85, 4.4, hh - 1.2, c["change"], size=.86, color="B8975A",
                       font=S.F_REG, align="r", anchor="m", name="dx:card:chg")
            dl = len(c.get("d", ""))  # a long description gets a smaller size so it stays inside the card
            D.text(s, x + 1.1, yy + hh + 1.3, cw - 2.2, ch - hh - 2.3, c.get("d", ""), size=.86 if dl <= 420 else .74, color="encre",
                   line=1.25, name="dx:card:d")
            continue
        D.rect(s, x, yy, cw, ch, "F3E3DB" if c.get("hl") else "F1ECE5", name="dx:card")
        D.text(s, x + 1.1, yy + .9, cw - 2.2, t_h, c["t"], size=1.0 if tall else 1.15, color="encre", font=S.F_REG,
               line=1.1, name="dx:card:t")
        d_y = yy + .9 + t_h + .3
        no_owner = bool(sl.get("no_owner"))  # RIDA cards: no owner line, the date sits at the bottom
        d_h = (ch - (d_y - yy) - (3.0 if no_owner else 5.4)) if tall else 4.6
        D.text(s, x + 1.1, d_y if tall else yy + 3.4, cw - 2.2, d_h, c.get("d", ""), size=.82 if tall else .74, color="texte",
               line=1.2, name="dx:card:d")
        if c.get("change"):
            D.text(s, x + 1.1, (yy + ch - (2.7 if no_owner else 5.1)) if tall else yy + 7.6, cw - 2.2, 2.0 if tall else 4.2, c["change"], size=.72,
                   color=c.get("change_c", "2F5D8A"), font=S.F_REG, line=1.15, name="dx:card:chg")
        if no_owner:
            continue
        D.text(s, x + 1.1, yy + ch - 3.1, cw - 2.2, 2.6, [[(c.get("owner_l", "Owner") + "  ", {"color": "gris"}),
                                                          (c.get("owner", ""), {"bold": True, "color": "B3261E" if c.get("hl") else "encre"})]],
               size=.76, name="dx:card:o")
    return y + nrow * (ch + gap)


def _org_count(name):
    """Headcount carried by a chip: « 4 developers » counts 4, « +1 … » is pending, anything else counts 1."""
    m = re.match(r"\s*(\+?)(\d+)\s", name)
    if m:
        return (0, int(m.group(2))) if m.group(1) else (int(m.group(2)), 0)
    return 1, 0


def k_org(D, s, sl, y):
    """Organization and staffing: key figures on top, then one band per area with its headcount, the role, the people
    as same-size chips on a grid (owner dark, member light, newcomer blue, missing red; the role in brackets goes on a
    small second line) and the dated staffing changes, in red when they are a risk."""
    rows = sl["rows"]; fr = sl.get("lang") == "fr"
    RED, BLUE, GOLD = "B3261E", "2F5D8A", "B8975A"
    # figures, all computed from the rows
    seen, people, pending, gaps = set(), 0, 0, 0
    per = []
    for r in rows:
        n = pend = gap = 0
        for p in r["people"]:
            name, kind = p if isinstance(p, (list, tuple)) else (p, "")
            if kind == "gap":
                gap += 1; continue
            c, pe = _org_count(name)
            n += c; pend += pe
            key = re.sub(r"\s*\(.*", "", name).strip().lower()
            if c == 1 and key not in seen:
                seen.add(key); people += 1
            elif c > 1:
                people += c
            pending += pe
        gaps += gap
        per.append((n, pend, gap))
    changes = [c for r in rows for c in (r.get("changes") or [])]
    risks = sum(1 for c in changes if c.get("risk"))
    owners = sum(1 for r in rows if any((p[1] if isinstance(p, (list, tuple)) else "") == "owner" for p in r["people"]))
    tiles = [(("Personnes sur KORE" if fr else "People on KORE"), str(people),
              (f"+{pending} en attente de décision" if fr else f"+{pending} pending decision") if pending else "", "encre"),
             (("Domaines avec porteur" if fr else "Areas with an owner"), f"{owners}/{len(rows)}",
              ("un porteur nommé par domaine" if fr else "a named owner per area"), "encre" if owners == len(rows) else RED),
             (("Postes à pourvoir" if fr else "Open positions"), str(gaps), ("à nommer" if fr else "to name"), RED if gaps else "encre"),
             (("Évolutions du staffing" if fr else "Staffing changes"), str(len(changes)),
              (f"dont {risks} à risque, en rouge" if fr else f"{risks} of them at risk, in red"), RED if risks else "encre")]
    if sl.get("tiles"):
        _kpi_tiles(D, s, tiles, y, w=22)
        y += 5.6
    # "simple": no role nor headcount column, changes in plain text (no red); the team and changes columns widen
    simple = bool(sl.get("simple"))
    if simple:
        cols = [("Domaine" if fr else "Area", 14), None, None, ("Équipe" if fr else "Team", 40.5), ("Évolutions du staffing" if fr else "Staffing changes", 33.5)]
    else:
        cols = [("Domaine" if fr else "Area", 14), ("Rôle" if fr else "Role", 17.5), ("Eff." if fr else "Head.", 5), ("Équipe" if fr else "Team", 29.5), ("Évolutions du staffing" if fr else "Staffing changes", 22)]
    xs, x = [], X0
    for c in cols:
        xs.append(x)
        if c is None:
            continue
        h, w = c
        D.text(s, x + (.8 if x == X0 else 0), y, w, 1, h, size=.62, color="gris", caps=True, spacing=2)
        x += w
    D.line(s, X0, y + 1.2, X0 + XW, y + 1.2, "encre", 1)
    y += 1.4
    rh = (FOOT_Y - 2.4 - y) / len(rows)
    CW, CH, GAP, PER = 9.3, 1.45, .4, (4 if simple else 3)
    for i, r in enumerate(rows):
        yy = y + i * rh
        if i % 2 == 0:
            D.rect(s, X0, yy, XW, rh, "F1ECE5", name="dx:org:band")
        if r.get("gap") and not simple:
            D.rect(s, X0, yy, .35, rh, RED)
        D.text(s, X0 + .8, yy, 13, rh, r["area"], size=.86, color="encre", font=S.F_REG, anchor="m")
        n, pend, gap = per[i]
        if not simple:
            D.text(s, xs[1], yy, 17, rh, r.get("role", ""), size=.62, color="texte", anchor="m")
        if not simple:
            D.text(s, xs[2], yy, 2.6, rh, str(n), size=1.6, color="encre" if n else RED, font=S.F_LIGHT, anchor="m", align="r")
        if pend and not simple:
            D.text(s, xs[2] + 2.8, yy + rh / 2 - .9, 2.2, .9, f"+{pend}", size=.6, color=BLUE, font=S.F_REG)
        if gap and not simple:
            D.text(s, xs[2] + 2.8, yy + rh / 2 + .05, 2.2, .9, f"{gap} ⃠" if False else f"-{gap}", size=.6, color=RED, font=S.F_REG)
        ppl = r["people"]
        nl = -(-len(ppl) // PER)
        cy0 = yy + rh / 2 - (nl * CH + (nl - 1) * .3) / 2
        for k, p in enumerate(ppl):
            name, kind = p if isinstance(p, (list, tuple)) else (p, "")
            m = re.match(r"(.*?)\s*\((.*)\)\s*$", name)
            main, tag = (m.group(1), m.group(2)) if m else (name, "")
            cx = xs[3] + (k % PER) * (CW + GAP)
            cy = cy0 + (k // PER) * (CH + .3)
            fill, fg = {"owner": ("1A1A1A", "blanc"), "new": (BLUE, "blanc"), "gap": (RED, "blanc")}.get(kind, ("D9D2C9", "encre"))
            mn = re.match(r"\s*(\+?\d+)\s", main)
            if kind == "gap":
                ini = "?"
            elif mn:
                ini = mn.group(1)
            else:
                ws = [w for w in re.split(r"[\s-]+", main) if w and w[0].isalpha()]
                ini = "".join(w[0].upper() for w in ws[:2]) or "?"
            AV = CH
            D.rect(s, cx, cy, AV, AV, fill, shape=MSO_SHAPE.OVAL, name="dx:org:avatar")
            D.text(s, cx, cy, AV, AV, ini, size=.5, color=fg, font=S.F_REG, align="c", anchor="m")
            tx, tw = cx + AV + .35, CW - AV - .35
            col = RED if kind == "gap" else "encre"
            if tag:
                D.text(s, tx, cy - .05, tw, .8, main, size=.58, color=col, font=S.F_REG, anchor="m")
                D.text(s, tx, cy + .72, tw, .7, tag, size=.46, color="gris", anchor="m")
            else:
                D.text(s, tx, cy, tw, CH, main, size=.58, color=col, font=S.F_REG, anchor="m")
        ch = r.get("changes") or []
        cx = xs[4] + .4
        if ch:
            ly = yy + rh / 2 - len(ch) * 1.35 / 2
            for c in ch:
                risk = c.get("risk") and not simple
                D.text(s, cx, ly, 4.6, 1.35, c["d"], size=.56, color=RED if risk else GOLD, font=S.F_REG, anchor="m")
                D.text(s, cx + 5.1, ly, (28 if simple else 16.6), 1.35, c["t"], size=.58, color=RED if risk else "encre", anchor="m")
                ly += 1.35
        else:
            D.text(s, cx, yy, 21, rh, "Pas de changement" if fr else "No change", size=.6, color="gris", anchor="m")
    lx, ly = X0, y + len(rows) * rh + .35
    for lab, fill in ((("Porteur" if fr else "Owner"), "1A1A1A"), (("Membre" if fr else "Member"), "D9D2C9"), (("Nouveau" if fr else "New"), BLUE), (("À pourvoir" if fr else "Missing"), RED)):
        D.rect(s, lx, ly + .15, .9, .9, fill, shape=MSO_SHAPE.OVAL); D.text(s, lx + 1.3, ly, 8, 1.1, lab, size=.58, color="gris"); lx += 9
    if not simple: D.text(s, lx + 2, ly, 40, 1.1, ("Eff. = personnes dans le domaine ; +n en attente de décision, -n poste à pourvoir" if fr else
                                   "Head. = people in the area; +n pending decision, -n open position"), size=.58, color="gris")
    return ly + 1.2


def k_plan1(D, s, sl, y):
    """Planning on one slide: months and release sprints on top, then one row per stream or House; every bar and
    milestone carries its own date and short label (no numbers, no legend lookup). Tones: team (KORE team),
    house (with the Houses), gray (environments, release), golive; type tbc = dashed outline « to confirm »."""
    P = sl["plan1"]
    TX0, TX1 = 19.0, 93.0
    X = lambda f: TX0 + (TX1 - TX0) * f  # noqa: E731
    TONE = {"team": ("C9BBA8", "texte"), "house": ("7A5C58", "blanc"), "gray": ("9AA0A6", "blanc"), "golive": ("7A1F23", "blanc")}
    top = y - .4
    for i, m in enumerate(P["months"]):
        D.text(s, X(m["x"]) + .3, top, 8, 1.1, m["label"], size=.72, color="gris", caps=True, spacing=1.5, name=f"dx:p1:month:{i}")
    sy = top + 1.4
    for i, sp in enumerate(P["sprints"]):
        a, b = X(sp["a"]), X(sp["b"])
        D.rect(s, a + .05, sy, b - a - .1, 1.2, "1A1A1A" if i % 2 == 0 else "5E5752", name=f"dx:p1:sprint:{i}")
        if b - a > 3.5:  # a sprint cut by the window edge keeps its bar, not a clipped label
            D.text(s, a, sy + .05, b - a, 1.1, sp["label"], size=.62, color="blanc", align="c", font=S.F_REG)
    ry = sy + 2.3
    n = len(P["rows"])
    rh = min(3.3, (FOOT_Y - 3.2 - ry) / n)
    grid_b = ry + n * rh
    for m in P["months"]:
        D.line(s, X(m["x"]), top + 1.2, X(m["x"]), grid_b - .4, color="filet", w=.5)
    for i, r in enumerate(P["rows"]):
        cy = ry + i * rh + .75
        if r.get("sep") or i in (0,):
            D.line(s, X0, ry + i * rh - .3, TX1, ry + i * rh - .3, color="filet", w=.4)
        D.text(s, X0, cy - .6, TX0 - X0 - 1, 1.2, r["l"], size=.88, color="encre", font=S.F_REG, name=f"dx:p1:row:{i}")
        for j, it in enumerate(r["items"]):
            nm = f"dx:p1:{i}:{j}"
            col, fg = TONE.get(it["tone"], TONE["team"])
            if it["type"] in ("bar", "tbc"):
                a, b = X(it["a"]), max(X(it["b"]), X(it["a"]) + .6)
                if it["type"] == "tbc":
                    D.rect(s, a, cy - .45, b - a, .9, None, line="8A8580", lw=.8, dash=True, name=nm)
                    fg = "texte"
                else:
                    D.rect(s, a, cy - .45, b - a, .9, col, name=nm)
                lab, pos = it["lab"], it["pos"]
                if not lab:
                    continue
                if pos == "in":
                    D.text(s, a, cy - .55, b - a, 1.1, lab, size=.66, color=fg, align="c", font=S.F_REG, anchor="m")
                elif pos == "l":
                    D.text(s, a - 20.4, cy - .55, 20, 1.1, lab, size=.7, color="texte", align="r", anchor="m")
                else:
                    D.text(s, b + .4, cy - .55, 24, 1.1, lab, size=.7, color="texte", anchor="m")
                continue
            x = X(it["x"])
            big = it["type"] == "golive"
            if it["type"] == "diamond":
                D.diamond(s, x, cy, .5, col, name=nm)
            else:
                D.oval(s, x, cy, .45 if big else .32, col if it["tone"] != "team" else "8A6F55", name=nm)
            lab, pos = it["lab"], it["pos"]
            if not lab:
                continue
            opts = {"bold": True, "color": "7A1F23"} if big else {}
            sz = .8 if big else .7
            if pos == "r":
                D.text(s, x + (.8 if big else .6), cy - .55, 26, 1.1, [[(lab, opts)]], size=sz, color="texte", anchor="m")
            elif pos == "l":
                D.text(s, x - 26.6, cy - .55, 26, 1.1, [[(lab, opts)]], size=sz, color="texte", align="r", anchor="m")
            elif pos == "b":
                D.text(s, x - 8, cy + .55, 16, 1.0, lab, size=.66, color="gris", align="c")
            elif pos == "bl":
                D.text(s, x - 16.3, cy + .55, 16.6, 1.0, lab, size=.66, color="gris", align="r")
            elif pos == "br":
                D.text(s, x - .3, cy + .55, 16, 1.0, lab, size=.66, color="gris")
    if P.get("today") is not None:
        tx = X(P["today"])
        D.line(s, tx, sy - .2, tx, grid_b - .4, color="B3261E", w=1, dash=True, name="dx:p1:today")
        D.text(s, tx - 5, grid_b - .3, 10, 1, "Aujourd'hui" if P.get("fr") else "Today", size=.62, color="B3261E", align="c")
    ly = grid_b + .9
    leg = [("rect", "C9BBA8", "Équipe KORE" if P.get("fr") else "KORE team"), ("rect", "7A5C58", "Avec les maisons" if P.get("fr") else "With the Houses"),
           ("rect", "9AA0A6", "Environnements, release" if P.get("fr") else "Environments, release"), ("oval", "7A1F23", "Go-live"),
           ("dash", "8A8580", "À confirmer" if P.get("fr") else "To confirm")]
    x = TX0
    for k, c, lab in leg:
        if k == "rect":
            D.rect(s, x, ly + .15, 1.4, .7, c)
        elif k == "oval":
            D.oval(s, x + .5, ly + .5, .38, c)
        else:
            D.rect(s, x, ly + .15, 1.4, .7, None, line=c, lw=.8, dash=True)
        D.text(s, x + 1.9, ly, 16, 1, lab, size=.66, color="gris")
        x += 2.6 + len(lab) * .5
    return ly + 1.2


KINDS = {"org": k_org, "cards": k_cards, "kpi": k_kpi, "table": k_table, "tiles_table": k_tiles_table, "progress": k_progress, "burndown": k_burndown, "sprint": k_sprint,
         "gantt": k_gantt, "milestones": k_milestones, "meteo": k_meteo, "matrix": k_matrix, "diagram": k_diagram,
         "gate": k_gate, "weekly": k_weekly, "mail": k_mail, "sections": k_sections, "sprint_status": k_sprint_status, "plan1": k_plan1, "blocks4": k_blocks4}


def _jump(run, src_slide, dst_slide):
    """Internal hyperlink: clicking the run jumps to another slide."""
    rid = src_slide.part.relate_to(dst_slide.part, RT.SLIDE)
    rPr = run._r.get_or_add_rPr()
    h = etree.SubElement(rPr, qn("a:hlinkClick"))
    h.set(qn("r:id"), rid); h.set("action", "ppaction://hlinksldjump")
    S.plain_link(run)


def _agenda_cards(D, s, deck, by_id, items):
    """Contents of a deck without section slides: a grid of cards, each with the slide number, its section in small
    caps and its title; the whole card title is a link to the slide."""
    secs = {sid: sl for sid, sl in zip(slide_ids(deck), deck["slides"])}
    # numbers as shown in the slideshow: hidden slides are skipped, the contents slide is inserted second afterwards
    vis = [x for x in D.prs.slides if x._element.get("show") != "0"]
    total = len(vis)  # vis already holds the contents slide (created last, moved second afterwards)
    cards = []
    for sid, title in items:
        sl = secs.get(sid, {})
        if sid not in by_id or sl.get("hidden") or by_id[sid] not in vis:
            continue
        num = vis.index(by_id[sid]) + 2
        sec = sl.get("eyebrow") or sl.get("section") or ""
        cards.append([num, num, sec if sec != title else "", title, sid])
    starts = sorted(c[0] for c in cards)
    for c in cards:  # a card covers its continuation pages, up to the next card
        nxt = [v for v in starts if v > c[0]]
        c[1] = (nxt[0] - 1) if nxt else total
    cards = [tuple(c) for c in cards]
    n = len(cards)
    ncol = 3 if n > 6 else 2
    nrow = -(-n // ncol)
    gx, gy, gw, gh = X0, 12.0, 88.0, 38.5
    cw, ch = (gw - (ncol - 1) * 1.4) / ncol, min(8.6, (gh - (nrow - 1) * 1.2) / max(1, nrow))
    for k, (num, end, sec, title, sid) in enumerate(cards):
        c, r = k % ncol, k // ncol
        x, y = gx + c * (cw + 1.4), gy + r * (ch + 1.2)
        card = D.rect(s, x, y, cw, ch, "F1ECE5", name="dx:toc:card")
        D.rect(s, x, y, .3, ch, "or")
        if sec:
            D.text(s, x + 1.6, y + ch / 2 - 1.9, cw - 2.6, 1.1, sec, size=.68, color="gris", caps=True, spacing=2.4, name="dx:toc:sec")
        D.text(s, x + 1.6, y + ch / 2 - (.6 if sec else 1.1), cw - 2.6, 2.6, title, size=1.15, color="encre", font=S.F_REG, name="dx:toc:title")
        if card is not None:  # the whole card is the link (a hyperlink on the text hides it in some viewers)
            link = D.rect(s, x, y, cw, ch, None, name="dx:toc:link")
            (link or card).click_action.target_slide = by_id[sid]
    chrome(D, s, {"section": _t("Sommaire"), "kind": "agenda"}, deck, 2, False)
    return s


def agenda_slide(D, deck, by_id, project):
    """« Sommaire » right after the cover: sections (level 0) and their slides (level 1), each a link."""
    s = D.new(layout=1)
    eb = deck.get("agenda_eyebrow", _t("Dossier projet · Sommaire"))
    if eb:
        D.text(s, X0, 4.4, 80, 1.2, eb, size=.95, color="gris", caps=True, spacing=4.5, name="dx:eyebrow")
    D.placeholder(s, 0, X0, 5.9, 80, 3.0, _t("Sommaire"), size=2.4, color="encre", name="dx:slide:sommaire")
    groups = agenda(deck)
    if len(groups) == 1 and not any(sl["kind"] == "section" for sl in deck["slides"]):  # a meeting deck: one card per subject
        return _agenda_cards(D, s, deck, by_id, groups[0][2])
    half = (sum(len(g[2]) + 1 for g in groups) + 1) // 2
    cols, cur, n = [[], []], 0, 0
    for g in groups:
        if n >= half and cur == 0:
            cur = 1
        cols[cur].append(g); n += len(g[2]) + 1

    def paras(gs):
        out = []
        for title, num, items in gs:
            out.append({"runs": [((f"{num}  " if num else "") + title, {"size": 1.25, "font": S.F_REG})], "level": 0})
            for sid, t in items:
                out.append({"runs": [(t, {"size": 1.0, "color": "3A3633"})], "level": 1, "bullet": "–", "indent": 1.4, "left": .3})
        return out
    ph = D.placeholder(s, 1, X0, 11.5, 42, 38, paras(cols[0]), size=1.0, line=1.2, para_space=2, name="dx:agenda:0")
    tb = D.text(s, X0 + 46, 11.5, 42, 38, paras(cols[1]), size=1.0, line=1.2, para_space=2, name="dx:agenda:1")
    for frame, gs in ((ph.text_frame, cols[0]), (tb.text_frame, cols[1])):
        targets = []
        for title, num, items in gs:
            targets.append(None)
            targets.extend(sid for sid, _ in items)
        for para, sid in zip(frame.paragraphs, targets):
            if sid and sid in by_id and para.runs:
                _jump(para.runs[0], s, by_id[sid])
    chrome(D, s, {"section": _t("Sommaire"), "kind": "agenda"}, deck, 2, False)
    return s


def render(deck, mdir, out, only=None):
    global LANG
    LANG = str(deck.get("lang", "fr"))[:2]
    mdir = Path(mdir)
    S.set_fonts(deck.get("fonts"))
    D = S.Deck(mdir, deck.get("logos"))
    ids = slide_ids(deck)
    by_id, warnings = {}, []
    hid = 0  # hidden slides so far: the slideshow numbers skip them
    for n, (sid, sl) in enumerate(zip(ids, deck["slides"]), 1):
        if only and sid not in only and str(n) not in only:
            continue
        k = sl["kind"]
        num = n + (1 if n > 1 and not only else 0)  # agenda is slide 2
        num -= hid
        if sl.get("hidden"):
            hid += 1
        if k == "cover":
            s = D.new(dark=True, layout=0)
            lg = D.logo("dark")
            if lg and lg.exists():
                from PIL import Image
                iw, ih = Image.open(lg).size
                D.picture(s, lg, 50 - 10 * iw / ih / 2, 13, h=10)
            D.placeholder(s, 0, 10, 27.5, 80, 4, sl["title"], size=3.6, color="blanc", caps=True, spacing=16, align="c", name=f"dx:slide:{sid}")
            D.line(s, 47, 33.2, 53, 33.2, color="or", w=.75)
            D.placeholder(s, 1, 10, 35, 80, 2, sl["sub"], size=1.5, color="D8D2CA", spacing=.3, align="c", name="dx:sub")
            chrome(D, s, sl, deck, num, True)
        elif k == "onepager":  # the client's one-slide planning, drawn full slide from planning.json
            s = D.new(layout=6)
            path = Path(__file__).resolve().parents[3] / "planification" / "generators" / "planning" / "onepager.py"
            spec = importlib.util.spec_from_file_location("pmf_onepager", path)
            op = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(op)
            pdata = json.loads((mdir / sl.get("planning", "planning.json")).read_text(encoding="utf-8"))
            if hasattr(op, "bind"):  # dates of the bound items taken from the actions file
                pdata, drift = op.bind(pdata, mdir)
                for i, l, k, o, n, w in drift:  # the Gantt stays the reference: show where it differs from the actions
                    print(f"[planning] {i} « {l} » : {k} {o or '-'} dans planning.json, {n} d'après {w}", file=sys.stderr)
            op.draw_frame(op.Canvas(s), op.view(pdata, sl))
            by_id[sid] = s
            continue
        elif k == "section":
            s = D.new(dark=True, layout=2)
            lines = sl["title"].split("\n")
            ty = 28.1 - len(lines) * 3.1
            D.text(s, 8, ty - 4.2, 70, 1.4, sl.get("kicker", deck.get("kicker", "")), size=1, color="9A948C", caps=True, spacing=5.8, name="dx:kicker")
            D.placeholder(s, 0, 8, ty, 70, len(lines) * 6, lines, size=5, color="blanc", caps=True, spacing=11, line=1.05, name=f"dx:slide:{sid}")
            ry = ty + len(lines) * 6.3 + 1.4
            D.line(s, 8, ry, 14, ry, color="or", w=.75)
            D.placeholder(s, 1, 8, ry + 1.8, 70, 2, sl.get("sub", ""), size=1.5, color="D8D2CA", spacing=.3, name="dx:sub")
            D.text(s, 60, 18, 32, 18, sl.get("num", ""), size=16, color="1F1F1F", font=S.F_THIN, align="r", name="dx:secnum")
            chrome(D, s, sl, deck, num, True)
        else:
            s = D.new(layout=1)
            y = header(D, s, sl, sid)
            bottom = k_archi(D, s, sl, y, mdir) if k == "archi" else KINDS[k](D, s, sl, y)
            if k == "table" and sl.get("legend"):
                legend(D, s, sl["legend"], bottom + 1.2)
                bottom += 2.6
            if bottom > FOOT_Y - .6:
                warnings.append(f"{sid}: contenu estimé jusqu'à {bottom:.1f} cq (pied de page à {FOOT_Y})")
            chrome(D, s, sl, deck, num, False)
        D.drop_empty_placeholders(s)
        if sl.get("hidden") and not (only and sid in only):  # greyed in PowerPoint, skipped in the slideshow; shown when picked by --only
            s._element.set("show", "0")
        by_id[sid] = s
    if not only:
        ag = agenda_slide(D, deck, by_id, deck.get("project", ""))
        lst = D.prs.slides._sldIdLst
        el = lst[-1]; lst.remove(el); lst.insert(1, el)
        D.drop_empty_placeholders(ag)
    D.save(out)
    return warnings
