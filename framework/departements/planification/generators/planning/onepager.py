#!/usr/bin/env python3
"""onepager - the whole planning on ONE slide, drawn inside a reference slide of the client's deck.

The reference slide (e.g. the « PLANNING » slide of the client's weekly) gives the master, the title,
the date sticker and the legend: they are kept as they are. Everything between the header and the
legend is redrawn from planning.json, in the same style (Montserrat, colour codes, bands on the left,
sprint row, milestone row, shaded periods, today line, go-live diamonds).

    python3 onepager.py <planning.json> --template <deck.pptx> --slide 4 --out <one-slide.pptx>

planning.json keys used on top of the Gantt ones:
  lanes[].role        "sprints" | "milestones" | "golive" (other lanes are row sections)
  lanes[].band        text of the coloured band on the left ; lanes[].band_color
  item.row            row label (first item of a row) ; item.note : text after the bar
  item.note_in        text written inside the end of the bar ; item.tag : pill text for an undated row
  onepager            {title, date_label, window_end, shades:[{start, end, color, alpha, label}]}
"""
import copy
import datetime as dt
import json
import re
import sys
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

FONT = "Montserrat"
INK, GREY, MUTED, RED, ORANGE = "262626", "7A7A7A", "8C8C8C", "9E4A3F", "C46A0F"
KIND = {"spec": "DCC9B6", "build": "8B3A1E", "qa": "C29B72", "uat": "7C5A57", "green": "9FAE95", "team": "9AA8B3"}
X0, XW = 255, 680            # timeline area, in points
HEAD_TOP, BODY_BOTTOM = 45, 505
ROW_H_MAX, GAP = 11, 6


def D(s):
    return dt.date.fromisoformat(s)


def kind_of(it, lane):
    l = (it.get("label", "") + " " + it.get("team", "")).lower()
    if "(spec" in l:
        return "spec"
    if "(build" in l or "clean-up" in l or "atomic" in l:
        return "build"
    if any(k in l for k in ("analytics", "seo", "webperf")):
        return "green"
    if "onboard" in l:
        return "team"
    if "uat" in l or "design" in l or "components" in l:
        return "uat"
    return "qa"


class Canvas:
    def __init__(self, slide):
        self.s = slide

    def _plain(self, shp):
        shp.shadow.inherit = False
        sppr = shp._element.spPr
        if sppr.find(qn("a:effectLst")) is None:
            sppr.append(sppr.makeelement(qn("a:effectLst"), {}))
        return shp

    def rect(self, x, y, w, h, color, radius=None, alpha=None):
        shp = self.s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,
                                      Pt(x), Pt(y), Pt(max(w, .5)), Pt(h))
        if radius:
            shp.adjustments[0] = radius
        shp.fill.solid()
        shp.fill.fore_color.rgb = RGBColor.from_string(color)
        if alpha is not None:
            clr = shp._element.spPr.find(qn("a:solidFill"))[0]
            a = clr.makeelement(qn("a:alpha"), {"val": str(int(alpha * 1000))})
            clr.append(a)
        shp.line.fill.background()
        shp.text_frame.text = ""
        return self._plain(shp)

    def diamond(self, cx, cy, size, color):
        shp = self.s.shapes.add_shape(MSO_SHAPE.DIAMOND, Pt(cx - size / 2), Pt(cy - size / 2), Pt(size), Pt(size))
        shp.fill.solid()
        shp.fill.fore_color.rgb = RGBColor.from_string(color)
        shp.line.fill.background()
        return self._plain(shp)

    def line(self, x1, y1, x2, y2, color, w=.75):
        c = self.s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Pt(x1), Pt(y1), Pt(x2), Pt(y2))
        c.line.color.rgb = RGBColor.from_string(color)
        c.line.width = Pt(w)
        return c

    def text(self, x, y, w, h, runs, size=6, color=INK, bold=False, align="l", anchor="m"):
        tb = self.s.shapes.add_textbox(Pt(x), Pt(y), Pt(w), Pt(h))
        tf = tb.text_frame
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.word_wrap = True
        tf.vertical_anchor = {"m": MSO_ANCHOR.MIDDLE, "t": MSO_ANCHOR.TOP, "b": MSO_ANCHOR.BOTTOM}[anchor]
        if isinstance(runs, str):
            runs = [(runs, {})]
        runs = strike_runs(runs)
        lines = [[]]
        for txt, st in runs:
            parts = txt.split("\n")
            for k, part in enumerate(parts):
                if k:
                    lines.append([])
                lines[-1].append((part, st))
        for i, ln in enumerate(lines):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]
            for txt, st in ln:
                r = p.add_run()
                r.text = txt
                f = r.font
                f.name = FONT
                f.size = Pt(st.get("size", size))
                f.bold = st.get("bold", bold)
                f.color.rgb = RGBColor.from_string(st.get("color", color))
                if st.get("strike"):
                    r._r.get_or_add_rPr().set("strike", "sngStrike")
        return tb


def strike_runs(runs):
    """« ~~old~~ new » in a label: the old text is struck through (a renamed item stays readable)."""
    out = []
    for txt, st in runs:
        for k, part in enumerate(txt.split("~~")):
            if part:
                out.append((part, {**st, "strike": True} if k % 2 else st))
    return out


def keep_only(prs, index):
    """Drop every slide but the reference one (1-based)."""
    ids = prs.slides._sldIdLst
    for k, sid in reversed(list(enumerate(list(ids), 1))):
        if k != index:
            prs.part.drop_rel(sid.rId)
            ids.remove(sid)
    return prs.slides[0]


def clear_body(slide, date_label):
    """Remove the data shapes of the reference slide; keep header, sticker and legend."""
    for shp in list(slide.shapes):
        top = shp.top / 12700 if shp.top is not None else 0
        txt = shp.text_frame.text.strip() if shp.has_text_frame else ""
        if date_label and top < HEAD_TOP and re.fullmatch(r"[A-Z][a-z]+ \d{1,2}", txt):
            p = shp.text_frame.paragraphs[0]
            for r in p.runs[1:]:
                r._r.getparent().remove(r._r)
            if p.runs:
                p.runs[0].text = date_label
            continue
        if HEAD_TOP <= top < BODY_BOTTOM - 2 or txt.lower() == "today":
            shp._element.getparent().remove(shp._element)


def render(data, template, slide_no, out):
    prs = Presentation(template)
    slide = keep_only(prs, slide_no)
    clear_body(slide, data.get("onepager", {}).get("date_label"))
    y = draw_body(Canvas(slide), data)
    prs.save(out)
    return y


def draw_body(c, data):
    """Everything between the header and the legend, on any canvas (PPTX Canvas or SvgCanvas)."""
    op = data.get("onepager", {})
    start = D(data["start"])
    end = D(op["window_end"]) if op.get("window_end") else start + dt.timedelta(weeks=int(data.get("weeks", 20)))
    days = (end - start).days + 1
    X = lambda d: X0 + XW * ((D(d) if isinstance(d, str) else d) - start).days / days  # noqa: E731
    X1 = lambda d: X(D(d) + dt.timedelta(days=1))  # noqa: E731  (end of that day)
    today = D(op.get("today") or dt.date.today().isoformat())

    lanes = data["lanes"]
    sections = [ln for ln in lanes if not ln.get("role")]
    golive = next((ln for ln in lanes if ln.get("role") == "golive"), None)

    # shaded periods (Christmas, final environments) behind everything
    for sh in op.get("shades", []):
        c.rect(X(sh["start"]), 116, X1(sh["end"]) - X(sh["start"]), BODY_BOTTOM - 6 - 116, sh["color"], alpha=sh.get("alpha"))
        if sh.get("label"):
            c.text(X(sh["start"]), 490, X1(sh["end"]) - X(sh["start"]), 10, sh["label"], size=5.5, color=MUTED, align="c")

    # months
    m = dt.date(start.year, start.month, 1)
    while m <= end:
        nxt = (m.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        a, b = max(m, start), min(nxt, end + dt.timedelta(days=1))
        lab = (MONTHS_FR[m.month - 1] if op.get("lang") == "fr" else m.strftime("%b").upper()) + (f" {m.year}" if m.month == 1 else "")
        c.text(X(a) + 2, 56, X(b) - X(a), 14, lab, size=8, bold=True)
        if m > start:
            c.line(X(m), 56, X(m), BODY_BOTTOM, "E6E1DB", .75)
        m = nxt
    c.line(X0, 72, X0 + XW, 72, "D9D2CB", .75)

    # sprints
    for ln in lanes:
        if ln.get("role") == "sprints":
            for k, it in enumerate(ln["rows"][0]):
                if D(it["start"]) > end:
                    continue
                a, b = X(it["start"]), min(X1(it["end"]), X0 + XW)
                c.text(a, 74, b - a, 10, it["label"], size=6, color=GREY, align="c")
                if k:
                    c.line(a, 75, a, 82, "D9D2CB", .5)

    # milestones row
    c.text(25, 92, 72, 17, ui(data, "MILESTONES"), size=6.5, bold=True)
    c.line(X0, 100, X0 + XW, 100, "D9D2CB", .75)
    ms = [it for ln in lanes if ln.get("role") == "milestones" for row in ln["rows"] for it in row]
    ms = sorted(ms, key=lambda i: i["date"])
    slot_end = {"up": 0, "down": 0}
    for k, it in enumerate(ms):
        x = X(it["date"])
        red = it.get("red", "go / no-go" in it["label"] or "Merge" in it["label"])
        c.diamond(x, 99.5, 7, RED if red else INK)
        txt = D(it["date"]).strftime("%d/%m") + " " + it["label"]
        need = min(len(txt) * 2.45, 108)
        slot = "up" if slot_end["up"] <= slot_end["down"] else "down"
        if slot_end[slot] > x - 3:
            slot = "down" if slot == "up" else "up"
        w = need
        if len(txt) * 2.45 > need:  # wrap on two lines
            w = max(66, len(txt) * 2.45 / 2 + 6)
        w = min(w, X0 + XW - (x - 3))
        y = 81 if slot == "up" else 102
        c.text(x - 3, y, w, 13, [(D(it["date"]).strftime("%d/%m") + " ", {"bold": True, "color": RED if red else INK}),
                                 (it["label"], {})], size=5.5, anchor="b" if slot == "up" else "t")
        slot_end[slot] = x - 3 + w + 2

    # rows: the line height shrinks when the planning has more lines than the body holds; a highlighted lane (a
    # proposal) keeps tall lines so that its labels stay readable
    y = 120
    rows_all = []
    zoom = bool(op.get("zoom"))  # a zoomed planning (fewer lines, shorter period) gets taller, more readable lines
    HL_H = 28 if zoom else 22

    def day_scale(y):
        """every working day numbered, Mondays in bold with a light vertical line across the lines above"""
        d = start
        while d <= end:
            if d.weekday() < 5:
                a, b = X(d), X(d + dt.timedelta(days=1))
                mon = d.weekday() == 0
                c.text(a - 3, y + 1, b - a + 6, 7, d.strftime("%d"), size=6, color=INK if mon else GREY, bold=mon, align="c")
                c.line(a, 116, a, y, "C9BFB4" if mon else "E3DCD4", .6 if mon else .35)  # one line per day
            d += dt.timedelta(days=1)
        c.line(X0, y + .5, X0 + XW, y + .5, "D9D2CB", .5)
        return y + 10
    n_hl = sum(len(sec["rows"]) for sec in sections if sec.get("highlight"))
    n_rows = sum(len(sec["rows"]) for sec in sections if not sec.get("highlight")) + (len(golive["rows"]) if golive else 0)
    ROW_H = min(ROW_H_MAX, (BODY_BOTTOM - 18 - y - GAP * len(sections) - HL_H * n_hl - (112 if op.get("callout") else 0))
                / max(1, n_rows))
    for sec in sections:
        rows = sec["rows"] + (golive["rows"] if golive and sec is sections[-1] else [])
        hl = bool(sec.get("highlight"))
        rh = HL_H if hl else ROW_H
        if hl:  # a proposal to discuss: tinted background across the whole lane
            c.rect(100, y - 2, 838, rh * len(rows) + 2, sec["highlight"], radius=.3)
        c.rect(25, y, 72, rh * len(rows) - 2, sec.get("band_color", "5E4644"), radius=.3)
        c.text(28, y, 66, rh * len(rows) - 2, sec.get("band", sec["name"]).upper() if "\n" not in sec.get("band", "")
               else [(sec["band"].split("\n")[0], {"bold": True}), ("\n" + sec["band"].split("\n")[1], {"bold": False, "size": 5})],
               size=6.5, color="FFFFFF", bold=True, align="c")
        for row in rows:
            rows_all.append((y, row, sec))
            first = row[0]
            name = first.get("row_op") or first.get("row") or re.sub(r" \((spec|build)[^)]*\)", "", first.get("label", ""))
            if zoom:  # short line names on a zoomed planning: details in brackets stay on the full one
                name = re.sub(r"\s*\([^)]*\)", "", name)
            starts = [X(i.get("start") or i.get("date")) for i in row if i.get("start") or i.get("date")]
            lw = max(144, min(starts or [X0]) - 112) if len(name) > 40 else 144
            c.text(108, y, lw, rh, name, size=7.2 if hl else min(6.8, ROW_H * .62), bold=hl)
            k_out = 0
            for it in row:
                t = it["type"]
                if t == "bar":
                    a, b = X(it["start"]), X1(it["end"])
                    bh = 7 if hl else 6 * ROW_H / ROW_H_MAX
                    by = y + (rh - bh) / 2
                    col = it.get("color") or KIND[kind_of(it, sec["name"])]
                    c.rect(a, by, b - a, bh, col, radius=.5)
                    if it.get("in_label"):  # text in the bar when it fits, else beside it, above / below in turn
                        lab, sz = it["in_label"], (7.4 if zoom and hl else 5.6)  # bigger on a zoomed proposal
                        if len(lab) * sz * .56 + 4 <= b - a:
                            c.text(a, by, b - a, bh, lab, size=sz, color="FFFFFF", bold=True, align="c")
                        else:
                            ty = by - 7.5 if k_out % 2 == 0 else by + bh + .5
                            c.text(a - 2, ty, 60, 7, lab, size=sz, color=col, bold=True)
                            k_out += 1
                    if it.get("note_in"):
                        c.text(b - 30, y + 2.5, 29, 6, it["note_in"], size=5, color=INK, align="r")
                    if it.get("note") and it.get("note_side") == "l":
                        c.text(a - 77, y + 2, 74, 7, it["note"], size=6, color=GREY, align="r")
                    elif it.get("note"):
                        c.text(b + 3, y + 2, 187, 7, it["note"], size=6, color=GREY)
                elif t == "span":  # « end of UAT » mark, then a line up to the go-live with the number of days
                    a, b = X1(it["start"]), X(it["end"])
                    mid = y + rh / 2
                    c.rect(a - 1, y + 2, 2, rh - 4, it.get("color", INK))
                    c.line(a, mid, b, mid, it.get("color", INK), .8)
                    c.rect(b - 1, mid - 2.5, 2, 5, it.get("color", INK))
                    if it.get("in_label"):
                        c.text(a + 3, mid + 1, b - a - 4, 7, it["in_label"], size=5.6, color=it.get("color", INK), bold=True, align="c")
                    gap = (D(it["end"]) - D(it["start"])).days
                    c.text(a, mid - 8.5, b - a, 7, f"{gap} " + ui(data, "days"), size=5.6, color=it.get("color", INK), bold=True, align="c")
                elif t == "milestone":
                    x = X(it["date"])
                    gl = golive and row in golive["rows"]
                    c.diamond(x, y + 5.5, 9 if gl else 7, RED if gl else INK)
                    if it.get("note") and gl:
                        c.text(x - 64, y + 1.5, 58, 8, it["note"], size=6.8, color=RED, bold=True, align="r")
                    elif it.get("note"):  # one note for several points goes after the last one
                        pts = [i for i in row if i["type"] == "milestone"]
                        single = sum(1 for i in pts if i.get("note")) == 1
                        xs = max(X(i["date"]) for i in pts) if single else x
                        c.text(xs + 6, y + 1.5, 187, 8, it["note"], size=6, color=GREY)
                    elif it.get("side") == "r" and it.get("label"):
                        c.text(x + 6, y + 2, min(127, 958 - x - 6), 6, it["label"], size=5.5, color=GREY)
                elif t == "note":
                    tag = it.get("tag")
                    x = X(it["date"])
                    if tag:
                        c.rect(x, y + 1, 44, 9, "F3DEDA" if tag != "N/A" else "ECE8E3", radius=.3)
                        c.text(x, y + 1, 44, 9, tag, size=5.5, color="C00000" if tag != "N/A" else MUTED, bold=True, align="c")
                    if it.get("note"):
                        c.text(x + 49, y + 1, 187, 9, it["note"], size=6, color=GREY)
            c.line(104, y + rh - .5, 935, y + rh - .5, "F1EEEA", .4)
            y += rh
        if hl and zoom and op.get("days", True):
            y = day_scale(y + 2)
        y += GAP

    # day scale under the lines of a zoomed planning (and under its proposal lane)
    if zoom and op.get("days", True):
        y = day_scale(y)

    # today line
    if start <= today <= end:
        x = X(today)
        c.line(x, 72, x, BODY_BOTTOM - 2, ORANGE, 1)
        c.text(x - 28, BODY_BOTTOM - 2, 57, 6, ui(data, "today"), size=5.5, color=ORANGE, bold=True, align="c")
    if op.get("callout"):
        top = y + 14  # under the last line, across the timeline, when the zoom leaves room; else top right
        box = op.get("callout_box") or ((100, top, 838, min(112, BODY_BOTTOM - 10 - top)) if BODY_BOTTOM - 10 - top >= 80
                                        else (X0 + XW - 330, 122, 330, 118))
        draw_callout(c, op["callout"], box, fr=op.get("lang") == "fr")
    return y


# ---------------------------------------------------------------- SVG (HTML dossier)
LEGEND = [("bar", KIND["spec"], "Spec"), ("bar", KIND["build"], "Build"), ("bar", KIND["qa"], "QA"),
          ("bar", KIND["uat"], "Design & UAT"), ("dot", "E8A33D", "Spec ends"), ("tag", "F3DEDA", "Not planned yet"),
          ("diamond", RED, "Go-live")]


def _esc(t):
    return str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class SvgCanvas:
    """Same drawing calls as Canvas, written as SVG in points (viewBox 960 x 540)."""

    def __init__(self):
        self.o = []

    def rect(self, x, y, w, h, color, radius=None, alpha=None):
        r = f' rx="{min(w, h) * radius:.2f}"' if radius else ""
        op = f' fill-opacity="{alpha / 100:.2f}"' if alpha is not None else ""
        self.o.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{max(w, .5):.2f}" height="{h:.2f}"{r} fill="#{color}"{op}/>')

    def diamond(self, cx, cy, size, color):
        h = size / 2
        self.o.append(f'<polygon points="{cx:.2f},{cy - h:.2f} {cx + h:.2f},{cy:.2f} {cx:.2f},{cy + h:.2f} {cx - h:.2f},{cy:.2f}" fill="#{color}"/>')

    def line(self, x1, y1, x2, y2, color, w=.75):
        self.o.append(f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="#{color}" stroke-width="{w}"/>')

    def text(self, x, y, w, h, runs, size=6, color=INK, bold=False, align="l", anchor="m"):
        if isinstance(runs, str):
            runs = [(runs, {})]
        runs = strike_runs(runs)
        spans = "".join(
            f'<span style="font-size:{st.get("size", size)}px;font-weight:{700 if st.get("bold", bold) else 400};'
            f'color:#{st.get("color", color)}{";text-decoration:line-through" if st.get("strike") else ""}">{_esc(t)}</span>' for t, st in runs)
        ai = {"m": "center", "t": "flex-start", "b": "flex-end"}[anchor]
        ta = {"l": "left", "c": "center", "r": "right"}[align]
        self.o.append(f'<foreignObject x="{x:.2f}" y="{y:.2f}" width="{max(w, 1):.2f}" height="{max(h, 1):.2f}" overflow="visible">'
                      f'<div xmlns="http://www.w3.org/1999/xhtml" style="display:flex;align-items:{ai};height:100%;'
                      f'white-space:pre-wrap;line-height:1.15"><div style="width:100%;text-align:{ta}">{spans}</div></div></foreignObject>')


UI_FR = {"MILESTONES": "JALONS", "today": "aujourd'hui", "WHAT CHANGES": "CE QUI CHANGE", "OPEN": "OUVERT",
         "Environments: ": "Environnements : ", "To define": "À définir", "no gain": "aucun gain", "days": "jours",
         "Spec": "Spec", "Build": "Build", "QA": "QA", "Design & UAT": "Design et UAT", "Spec ends": "Fin de spec",
         "Not planned yet": "Pas encore planifié", "Go-live": "Go-live"}
MONTHS_FR = ["JANV.", "FÉVR.", "MARS", "AVR.", "MAI", "JUIN", "JUIL.", "AOÛT", "SEPT.", "OCT.", "NOV.", "DÉC."]


def ui(data, t):
    """A word drawn by the generator itself, in the planning's language (« onepager.lang », set by view)."""
    return UI_FR.get(t, t) if (data.get("onepager") or {}).get("lang") == "fr" else t


def _translate(o, m):
    """Exact-match translation of every text of the planning (labels, notes, bands, callout) from planning.json « i18n »."""
    if isinstance(o, dict):
        return {k: _translate(v, m) for k, v in o.items()}
    if isinstance(o, list):
        return [_translate(v, m) for v in o]
    if isinstance(o, tuple):
        return tuple(_translate(v, m) for v in o)
    return m.get(o, o) if isinstance(o, str) else o


def _actions(mdir):
    """Actions of deliverables.yml (one flow mapping per line): {id: {due, revised, status, sub, name}}."""
    out = {}
    f = Path(mdir) / "deliverables.yml"
    if not f.exists():
        return out
    for line in f.read_text(encoding="utf-8").splitlines():
        m = re.search(r'\bid: "([A-Z]-\d+)"', line)
        if not m:
            continue
        g = lambda k: (re.search(r'\b%s: "((?:[^"\\]|\\.)*)"' % k, line) or [None, None])[1]  # noqa: E731
        st = re.search(r'\bstatus: ([a-z_]+)', line)
        out[m.group(1)] = {"due": g("due"), "revised": g("revised"), "sub": g("sub"), "name": g("name"),
                           "status": st.group(1) if st else None}
    return out


def _ddmm(v, a, z):
    """« 14/12 » -> date, the year chosen so that it falls in the planning window [a, z] (or closest to it)."""
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})", str(v or ""))
    if not m:
        return None
    d, mo = int(m.group(1)), int(m.group(2))
    cands = [dt.date(y, mo, d) for y in (a.year - 1, a.year, a.year + 1, z.year + 1)]
    inside = [c for c in cands if a - dt.timedelta(days=60) <= c <= z + dt.timedelta(days=60)]
    return min(inside or cands, key=lambda c: abs((c - a).days))


def bind(data, mdir):
    """Planning items bound to the actions file, so that the one-pager shows the same dates as the action slides:
      item.from_action "A-072"   milestone: date = revised (or baseline) date of the action ; bar: end = that date
      item.from_action_start     bar: start = date of this other action
      item.from_qa 2             bar: QA on Dev test of phase 2, from its action for two weeks, stopped the working day
                                 before the switch to STG Live (P-015), as on the QA slide
    planning.json is not changed: it stays the reference for everything else. Returns (bound data, list of changes)."""
    acts = _actions(mdir)
    if not acts:
        return data, []
    data = copy.deepcopy(data)
    a0 = D(data["start"]); z0 = D((data.get("onepager") or {}).get("window_end") or data["start"]) + dt.timedelta(days=120)
    items = {it.get("id"): it for ln in data["lanes"] for row in ln["rows"] for it in row if it.get("id")}
    hol = {dt.date(2026, 12, 25), dt.date(2027, 1, 1)} | {D(h) for h in data.get("holidays", []) if isinstance(h, str)}
    stg = items.get("P-015", {}).get("date")
    changes = []
    def when(aid):
        x = acts.get(aid) or {}
        return _ddmm(x.get("revised") or x.get("due"), a0, z0)
    def setd(it, key, d, why):
        if d and it.get(key) != d.isoformat():
            changes.append((it.get("id"), it.get("label"), key, it.get(key), d.isoformat(), why))
            it[key] = d.isoformat()
    for it in items.values():
        if it.get("from_action"):
            d = when(it["from_action"])
            setd(it, "date" if it.get("type") in ("milestone", "note") else "end", d, it["from_action"])
        if it.get("from_action_start"):
            setd(it, "start", when(it["from_action_start"]), it["from_action_start"])
        if it.get("from_qa"):
            n = int(it["from_qa"])
            aid = next((k for k, x in acts.items() if x.get("sub") == f"Phase {n}" and str(x.get("name", "")).startswith("QA on Dev test")), None)
            st = when(aid) if aid else None
            if not st:
                continue
            en = st + dt.timedelta(days=14)
            if stg and en >= D(stg):
                en = D(stg) - dt.timedelta(days=1)
            while en.weekday() >= 5 or en in hol:
                en -= dt.timedelta(days=1)
            setd(it, "start", st, aid); setd(it, "end", en, aid)
    return data, changes


def check(data, mdir):
    """Where planning.json and the actions file disagree (bound items), as lines to show the user."""
    _, ch = bind(data, mdir)
    return [f"{i} « {l} »: {k} {o or '-'} in planning.json, {n} from {w}" for i, l, k, o, n, w in ch]



def view(data, sl=None):
    """The planning as a slide shows it: {"hide_lanes": [lane names], "date_label": "December 7"} from the slide spec
    (a meeting deck can leave out a lane, e.g. the checkpoints, without touching planning.json)."""
    sl = sl or {}
    if not any(sl.get(k) for k in ("hide_lanes", "hide_items", "date_label", "start", "window_end", "callout", "lang")):
        return data
    import copy
    data = copy.deepcopy(data)
    for ln in data["lanes"]:  # red milestones decided on the source wording, before any translation
        if ln.get("role") == "milestones":
            for row in ln["rows"]:
                for it in row:
                    it.setdefault("red", "go / no-go" in it.get("label", "") or "Merge" in it.get("label", ""))
    if sl.get("hide_lanes"):
        data["lanes"] = [ln for ln in data["lanes"] if ln.get("name") not in sl["hide_lanes"]]
    if sl.get("hide_items"):  # items replaced by another lane on this slide (planning.json keeps them, the Gantt is the reference)
        for ln in data["lanes"]:
            rows = []
            for row in ln["rows"]:
                kept = [it for it in row if it.get("id") not in sl["hide_items"]]
                if kept and row and row[0].get("row") and kept[0] is not row[0] and not kept[0].get("row"):
                    kept[0] = dict(kept[0], row=row[0]["row"])  # the line keeps its name
                if kept:
                    rows.append(kept)
            ln["rows"] = rows
        data["lanes"] = [ln for ln in data["lanes"] if ln.get("role") or ln["rows"]]
    if sl.get("date_label"):
        data.setdefault("onepager", {})["date_label"] = sl["date_label"]
    if sl.get("callout") == "proposal":  # computed before the zoom crops anything
        data.setdefault("onepager", {})["callout"] = proposal_callout(data, sl.get("lang", "en"))
    if sl.get("start") or sl.get("window_end"):  # zoom on a shorter period: items outside are left out, the others cut
        a = D(sl.get("start") or data["start"])
        z = D(sl.get("window_end") or data.get("onepager", {}).get("window_end") or data["start"])
        data["start"] = a.isoformat()
        data.setdefault("onepager", {})["window_end"] = z.isoformat()
        data["onepager"]["zoom"] = True
        data["onepager"]["shades"] = [dict(sh, start=max(D(sh["start"]), a).isoformat()) for sh in data["onepager"].get("shades", [])
                                      if D(sh["end"]) >= a and D(sh["start"]) <= z]
        for ln in data["lanes"]:
            rows = []
            for row in ln["rows"]:
                kept = []
                for it in row:
                    s0, e0 = D(it.get("start") or it.get("date")), D(it.get("end") or it.get("date"))
                    if e0 < a or s0 > z:
                        continue
                    if it.get("start") and s0 < a:
                        it = dict(it, start=a.isoformat())
                    kept.append(it)
                if kept:
                    if row and kept[0] is not row[0] and row[0].get("row") and not kept[0].get("row"):
                        kept[0] = dict(kept[0], row=row[0]["row"])  # the line keeps its name
                    rows.append(kept)
            ln["rows"] = rows
        data["lanes"] = [ln for ln in data["lanes"] if ln.get("role") or ln["rows"]]
    if sl.get("lang") == "fr":  # French deck: texts from planning.json « i18n.fr », generator words from UI_FR
        m = (data.get("i18n") or {}).get("fr") or {}
        data["lanes"] = _translate(data["lanes"], m)
        data["onepager"] = _translate(data.get("onepager", {}), m)
        data["onepager"]["lang"] = "fr"
    return data


def proposal_callout(data, lang="en"):
    """Per House: days between the end of UAT and the go-live, in the current plan (UAT bar of the final environments)
    and in the proposal (« end of UAT » span), with the difference; plus what changes, the constraints, the
    environments and the open points, written in the proposal lane of planning.json (« callout »)."""
    fr = lang == "fr"
    items = [it for ln in data["lanes"] for row in ln["rows"] for it in row]
    gl = [it for ln in data["lanes"] if ln.get("role") == "golive" for row in ln["rows"] for it in row if it.get("entity")]
    lines = []
    for g in gl:
        ent = g["entity"]
        keys = {ent, ent.replace(" + ", " and "), "BV + AMQ" if ent == "AMQ + BV" else ent}
        base = [it for it in items if it.get("type") == "bar" and it.get("label", "").startswith("UAT in STG Live")
                and it.get("entity") in keys]
        prop = [it for it in items if it.get("type") == "span" and any(it.get("label", "").startswith(k) for k in keys)]
        go = D(g["date"])
        b_days = (go - D(base[0]["end"])).days if base else None
        p_days = (go - D(prop[0]["start"])).days if prop else None
        lines.append((ent, go, b_days, p_days, None if b_days is None or p_days is None else p_days - b_days))
    lane = next((ln for ln in data["lanes"] if ln.get("highlight")), {})
    co = dict(lane.get("callout") or {})
    co.update({"title": "Proposition : QA et UAT par maison" if fr else "Proposal: QA and UAT per House", "lines": lines,
               "head": ("Maison", "Go-live", "Plan actuel", "Proposition", "Écart") if fr else
                       ("House", "Go-live", "Current plan", "Proposal", "Gain"),
               "note": ("Jours entre la fin de l'UAT et le go-live, go-live inchangé" if fr else
                        "Days between the end of UAT and the go-live, go-live unchanged")})
    return co


def draw_callout(c, co, box, fr=False):
    """Proposal panel under a zoomed planning: what changes (and the constraints), the days of margin gained per
    House before the go-live, the environments and the open points. Text from the proposal lane, never invented."""
    x, y, w, h = box
    c.rect(x, y, w, h, "FBF1DC", radius=.06)
    c.rect(x, y, 4, h, "B8975A")
    pad = 12
    c.text(x + pad, y + 6, w - 2 * pad, 14, co["title"], size=10.5, bold=True, anchor="t")
    if co.get("source"):
        c.text(x + pad, y + 8, w - 2 * pad, 10, co["source"], size=6.5, color=GREY, align="r", anchor="t")
    top = y + 24
    # column 1: what changes, then the constraints
    w1 = (w - 2 * pad) * .42
    yy = top
    c.text(x + pad, yy, w1, 9, UI_FR["WHAT CHANGES"] if fr else "WHAT CHANGES", size=6, color=GREY, bold=True, anchor="t")
    yy += 10
    for t in co.get("changes", []):
        c.text(x + pad, yy, w1 - 6, 9, "- " + t, size=7, anchor="t")
        yy += 9
    for t in co.get("constraints", []):
        c.text(x + pad, yy, w1 - 6, 9, "- " + t, size=7, color=GREY, anchor="t")
        yy += 9
    # column 2: margin before the go-live, per House
    x2, w2 = x + pad + w1 + 8, (w - 2 * pad) * .36
    cols = [0, .2, .4, .62, .82]
    c.text(x2, top, w2, 9, co["note"].upper(), size=6, color=GREY, bold=True, anchor="t")
    hy = top + 11
    for k, t in enumerate(co["head"]):
        c.text(x2 + w2 * cols[k], hy, w2 * .2, 9, t, size=6.5, color=GREY, anchor="t")
    c.line(x2, hy + 10, x2 + w2, hy + 10, "D9D2CB", .75)
    yy = hy + 13
    tbd, dw, ng = ("À définir", "jours", "aucun gain") if fr else ("To define", "days", "no gain")
    for ent, go, b, p, g in co["lines"]:
        vals = [ent, go.strftime("%d/%m"), f"{b} {dw}" if b is not None else tbd, f"{p} {dw}" if p is not None else tbd,
                (f"+{g} {dw}" if g > 0 else (ng if g == 0 else f"{g} {dw}")) if g is not None else tbd]
        for k, t in enumerate(vals):
            c.text(x2 + w2 * cols[k], yy, w2 * .21, 10, t, size=8, bold=k in (0, 4),
                   color=RED if k == 4 and g is not None and g <= 0 else INK, anchor="t")
        yy += 12
    if co.get("env"):
        c.text(x2, yy + 3, w2, 9, [("Environnements : " if fr else "Environments: ", {"bold": True}), (co["env"], {})], size=6.8, anchor="t")
    # column 3: open points
    x3 = x2 + w2 + 10
    w3 = x + w - pad - x3
    c.text(x3, top, w3, 9, "OUVERT" if fr else "OPEN", size=6, color=GREY, bold=True, anchor="t")
    yy = top + 10
    for t in co.get("open", []):
        c.text(x3, yy, w3, 18, "- " + t, size=7, anchor="t")
        yy += 18

def draw_frame(c, data):
    """Header, date sticker, body and legend: the full slide on a blank canvas (no client template)."""
    op = data.get("onepager", {})
    c.rect(0, 0, 960, 540, "FFFFFF")
    c.text(28, 14, 600, 29, op.get("title", "PLANNING"), size=24, anchor="t")
    if op.get("date_label"):
        c.rect(870.3, 21.9, 69, 21.1, "262626", radius=.25)
        c.text(870.3, 21.9, 69, 21.1, op["date_label"], size=7, color="FFFFFF", bold=True, align="c")
    bottom = draw_body(c, data)
    x = 25
    for kind, color, label in LEGEND:
        if kind == "bar":
            c.rect(x, 516.5, 18.7, 5.8, color, radius=.5)
            w = 18.7
        elif kind == "dot":
            c.rect(x, 516.1, 6.5, 6.5, color, radius=.5)
            w = 6.5
        elif kind == "tag":
            c.rect(x, 515.4, 18.7, 7.9, color, radius=.3)
            w = 18.7
        else:
            c.diamond(x + 3.6, 519.4, 7.2, color)
            w = 7.2
        label = ui(data, label)
        c.text(x + w + 4, 514, 90, 10.8, label, size=6.5)
        x += w + 8 + len(label) * 3.6
    return bottom


def svg(data):
    """The whole one-slide planning as an SVG string (HTML dossier)."""
    c = SvgCanvas()
    draw_frame(c, data)
    return ('<svg class="onepager" viewBox="0 0 960 540" xmlns="http://www.w3.org/2000/svg" '
            'style="display:block;width:100%;height:100%;font-family:var(--sans, Montserrat, Arial, sans-serif)">'
            + "".join(c.o) + "</svg>")
