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
    return s if isinstance(s, dt.date) else dt.date.fromisoformat(s)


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
                if st.get("italic"):
                    f.italic = True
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
    if op.get("mondays"):  # every Monday numbered, a light line across the body: each date can be read on the grid
        d = start + dt.timedelta(days=(7 - start.weekday()) % 7)
        while d <= end:
            x = X(d)
            if d.day > 3:  # leave the month name alone
                c.text(x - 6, 64, 12, 7, d.strftime("%d"), size=5.2, color=GREY, align="c")
            c.line(x, 116, x, BODY_BOTTOM - 6, "EEE9E3", .4)
            d += dt.timedelta(days=7)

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
                    elif it.get("note") and it.get("note_side") == "l":
                        c.text(x - 82, y + 1.5, 76, 8, it["note"], size=6, color=GREY, align="r")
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



def _span_txt(a, b):
    """11/12 → « 11/12 » ; 11 to 24/12 → « 11-24/12 » ; 28/12 to 11/01 → « 28/12-11/01 »."""
    a = a if isinstance(a, dt.date) else D(a); b = b if isinstance(b, dt.date) else D(b)
    if a == b:
        return a.strftime("%d/%m")
    return f'{a.strftime("%d")}-{b.strftime("%d/%m")}' if a.month == b.month else f'{a.strftime("%d/%m")}-{b.strftime("%d/%m")}'


def apply_layout(data, layout):
    """A cleaner view of the same planning, described in the slide spec: lanes of rows that point at planning items by id
    (dates stay those of planning.json, bound to the actions). Each row:
      {"row": "Name", "ids": [...], "merge": [{"ids": [...], "label": "QA", "kind": "qa"}], "dates": true,
       "spec_in_name": "P-030"}
    merge: several items drawn as ONE bar from the first start to the last end (QA + bugfix, UAT + TNR...);
    dates: every bar carries its dates (« QA 21-27/01 »), every milestone its day (« 21/12 Demo 1 »);
    spec_in_name: the end of that spec bar is added to the row name (« Login + OTP · spec 09/12 »).
    A lane {"role": "milestones", "ids": [...]} keeps only those milestones; sprints and go-lives lanes are kept."""
    items = {it.get("id"): it for ln in data["lanes"] for row in ln["rows"] for it in row if it.get("id")}
    keep_roles = {ln.get("role"): ln for ln in data["lanes"] if ln.get("role")}
    lanes = []
    for L in layout:
        if L.get("role") == "milestones":
            lanes.append({"name": "Milestones", "role": "milestones", "rows": [[dict(items[i]) for i in L["ids"] if i in items]]})
            continue
        if L.get("role") in keep_roles:
            lanes.append(keep_roles[L["role"]]); continue
        rows = []
        for R in L["rows"]:
            row = []
            for i in R.get("ids", []):
                if i not in items:
                    continue
                it = dict(items[i])
                for k in ("row", "row_op"):
                    it.pop(k, None)
                if R.get("dates"):
                    lab = R.get("labels", {}).get(i, "")
                    side = R.get("place", {}).get(i)
                    if it["type"] == "bar" and "(spec" not in it.get("label", ""):
                        txt = (lab + " " if lab else "") + _span_txt(it["start"], it["end"])
                        it.pop("note", None); it.pop("note_in", None); it.pop("in_label", None)
                        if side:
                            it["note"], it["note_side"] = txt, side
                        else:
                            it["in_label"] = txt
                    elif it["type"] in ("milestone", "note"):
                        it["note"] = _span_txt(it["date"], it["date"]) + (" " + lab if lab else "")
                        if side:
                            it["note_side"] = side
                row.append(it)
            for g in R.get("merge", []):
                parts = [items[i] for i in g["ids"] if i in items and items[i].get("start")]
                if not parts:
                    continue
                a = min(p["start"] for p in parts); b = max(p["end"] for p in parts)
                txt = (g.get("label", "") + " " + _span_txt(a, b)).strip() if R.get("dates", True) else g.get("label", "")
                bar = {"type": "bar", "start": a, "end": b, "label": g.get("label", ""), "color": KIND.get(g.get("kind", "qa"))}
                if g.get("place"):
                    bar.update(note=txt, note_side=g["place"])
                else:
                    bar["in_label"] = txt
                row.append(bar)
            if not row:
                continue
            row.sort(key=lambda it: it.get("start") or it.get("date"))
            if R.get("one_note"):  # close points: one text after the last one
                pts = [it for it in row if it["type"] == "milestone" and it.get("note")]
                if len(pts) > 1:
                    joined = " · ".join(it["note"] for it in pts)
                    for it in pts:
                        it.pop("note", None)
                    pts[-1]["note"] = joined
            name = R.get("row", "")
            if R.get("spec_in_name") in items:
                name += " · spec " + D(items[R["spec_in_name"]]["end"]).strftime("%d/%m")
            row[0] = dict(row[0], row=name)
            rows.append(row)
        lane = {k: v for k, v in L.items() if k != "rows"}
        lane["rows"] = rows
        lanes.append(lane)
    out = dict(data); out["lanes"] = lanes
    return out



def view(data, sl=None):
    """The planning as a slide shows it: {"hide_lanes": [lane names], "date_label": "December 7"} from the slide spec
    (a meeting deck can leave out a lane, e.g. the checkpoints, without touching planning.json)."""
    sl = sl or {}
    if not any(sl.get(k) for k in ("precise", "layout", "mondays", "hide_lanes", "hide_items", "date_label", "start", "window_end", "callout", "lang")):
        return data
    import copy
    data = copy.deepcopy(data)
    for ln in data["lanes"]:  # red milestones decided on the source wording, before any translation
        if ln.get("role") == "milestones":
            for row in ln["rows"]:
                for it in row:
                    it.setdefault("red", "go / no-go" in it.get("label", "") or "Merge" in it.get("label", ""))
    if sl.get("layout"):  # cleaner view: rows rebuilt from the planning items, dates written on each element
        data = apply_layout(data, sl["layout"])
    if sl.get("precise"):  # precise view: day by day, captions with the dates (draw_precise)
        data.setdefault("onepager", {})["precise"] = sl["precise"]
    if sl.get("mondays"):
        data.setdefault("onepager", {})["mondays"] = True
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

# ---------------------------------------------------------------- precise view (one slide, day by day)
PCOL = {"spec": "E3D5C6", "build": "8B3A1E", "qa": "C9A27E", "QA": "C9A27E", "QA bugfix": "C27A55", "UAT": "7A5C58",
        "UAT bugfix": "A0461F", "TNR": "9AA0A6", "release": "A77BC2", "green": "9FAE95", "design": "9C807B", "uat": "7A5C58",
        "team": "9AA8B3", "point": "262626"}
ENV_BLUE = "2E6DA4"
PLEGEND_FR = {"UAT / demo": "UAT / démo", "QA bugfix": "Bugfix QA", "UAT bugfix": "Bugfix UAT", "Release": "Release",
              "Analytics, SEO, WebPerf": "Analytics, SEO, WebPerf", "Milestone": "Jalon", "Go-live": "Go-live"}
PLEGEND = [("spec", "Spec"), ("build", "Build"), ("QA", "QA"), ("QA bugfix", "QA bugfix"), ("UAT", "UAT / demo"),
           ("UAT bugfix", "UAT bugfix"), ("TNR", "TNR"), ("release", "Release"), ("green", "Analytics, SEO, WebPerf")]


def _merge_ranges(bars):
    """Bars of one kind -> « 21-25/01, 28/01-02/02 » (segments 3 days apart or less are joined)."""
    segs = []
    for x in sorted(bars, key=lambda b: b["start"]):
        if segs and (D(x["start"]) - segs[-1][1]).days <= 3:
            segs[-1][1] = max(segs[-1][1], D(x["end"]))
        else:
            segs.append([D(x["start"]), D(x["end"])])
    return ", ".join(_span_txt(a, z) for a, z in segs)


class _Scaled:
    """Canvas whose texts are scaled (precise view of a shorter period)."""
    def __init__(self, c, f):
        self.c, self.f = c, f

    def text(self, *a, **k):
        k["size"] = k.get("size", 6) * self.f
        return self.c.text(*a, **k)

    def __getattr__(self, n):
        return getattr(self.c, n)


def _in_bar(c, x, y, w, h, lab, color):
    """The element's name written in its bar when it fits (white on dark colours, ink on light ones)."""
    if not lab or w < len(lab) * 2.9 * getattr(c, "f", 1) + 4:
        return False
    light = color in ("E3D5C6", "C9A27E", "9FAE95", "9AA0A6", "A77BC2")
    c.text(x, y - .3, w, h + .6, lab, size=4.9, color=INK if light else "FFFFFF", bold=True, align="c")
    return True


def draw_precise(c, data):
    """The planning as one precise slide: square group column, one tick per day, Mondays dated, bars without text,
    the dates of each row on a caption line in the bar colours (as on the QA slide), key dates in the top bar."""
    op = data.get("onepager", {}); P = op["precise"]; fr = op.get("lang") == "fr"
    fs = float(P.get("scale", 1))  # text and row scale: a slide on a shorter period gets bigger text
    X0 = P.get("x0", 255); XW = 935 - X0  # timeline area of this slide (wider name column when scaled)
    c = _Scaled(c, fs)
    clean = bool(P.get("clean"))  # one text per element, in its bar; days numbered at the top; no caption lines
    start = D(data["start"])
    end = D(op["window_end"]) if op.get("window_end") else start + dt.timedelta(weeks=int(data.get("weeks", 20)))
    days = (end - start).days + 1
    X = lambda d: X0 + XW * ((D(d) if isinstance(d, str) else d) - start).days / days  # noqa: E731
    X1 = lambda d: X(D(d) + dt.timedelta(days=1))  # noqa: E731
    today = D(op.get("today") or dt.date.today().isoformat())
    items = {it.get("id"): it for ln in data["lanes"] for row in ln["rows"] for it in row if it.get("id")}
    hl = next((ln for ln in data["lanes"] if ln.get("highlight")), {"rows": []})
    house_rows = {row[0].get("row"): row for row in hl["rows"] if row and row[0].get("row")}
    on_sprints = P.get("milestones_on") == "sprints"  # milestones drawn on the sprint bar, no top bar
    TOP, AXIS = (78 if on_sprints else 116), BODY_BOTTOM - 13

    m = dt.date(start.year, start.month, 1)
    while m <= end:
        nxt = (m.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        a, b = max(m, start), min(nxt, end + dt.timedelta(days=1))
        lab = (MONTHS_FR[m.month - 1] if fr else m.strftime("%b").upper()) + (f" {m.year}" if m.month == 1 else "")
        c.text(X(a) + 2, 42.5 if P.get("sprint_header") else 46, X(b) - X(a), 11, lab, size=7.5, bold=True)
        if m > start:  # clean view: the month is marked in the header only, the sprint lines carry the body
            c.line(X(m), 46, X(m), 72 if clean else AXIS, "DDD6CE", .6)
        m = nxt
    for ln in data["lanes"]:
        if ln.get("role") == "sprints":
            for k, it in enumerate(ln["rows"][0]):
                if D(it["start"]) > end:
                    continue
                a, b = max(X(it["start"]), X0), min(X1(it["end"]), X0 + XW)
                if P.get("sprint_header"):  # one band of sprint blocks under the months, a separator at each start
                    c.rect(a + .4, 55.5, b - a - .8, 7.5, "F1E4D2" if k % 2 == 0 else "F8F0E6")
                    c.text(a, 55.5, b - a, 7.5, it["label"], size=5.4, color="B0753F", bold=True, align="c")
                    if k and X(it["start"]) >= X0:
                        c.line(a, 54.5, a, 64, "C98A4B", .7)
                    continue
                c.text(a, 58, b - a, 8, it["label"], size=5.3, color=GREY, align="c")
                if k:
                    c.line(a, 59, a, 65, "D9D2CB", .5)

    # top bar: key dates; labels alternate below / above the line, each tied to its diamond by a stroke
    LY = 90 if clean else 76
    if not on_sprints:
        c.text(25, LY - 6, 70, 10, ("JALONS" if fr else "KEY DATES"), size=6.5, bold=True)
        c.line(X0, LY, X0 + XW, LY, "D9D2CB", .6)
    ms = [] if on_sprints else sorted((dict(items[i]) for i in P.get("milestones", []) if i in items), key=lambda i: i.get("date") or i.get("start"))
    slots = ([LY + 4, LY - 12.5, LY + 11, LY - 19.5, LY + 18] if clean else [81, 81 + 7.5 * fs, 81 + 15 * fs])
    slot_end = [0] * len(slots)
    for it in ms:
        d = it.get("date") or it.get("start")
        x = X(d)
        red = it.get("golive") or "go-live" in it.get("label", "").lower() or "go / no-go" in it.get("label", "")
        col = RED if red else INK
        c.diamond(x, LY, 6.5, col)
        lab = P.get("labels", {}).get(it["id"]) or it.get("label", "")
        tbc = lab.startswith("*")  # a milestone still to confirm: in italics, in quotes
        if tbc:
            lab = "« " + lab[1:].strip() + " »"
            col = GREY
        txt = D(d).strftime("%d/%m") + " " + lab
        w = len(txt) * 3.05 * fs + 6
        tx = min(x - 1.5, 952 - w)  # near the right edge, the text ends at the edge
        lv = next((k for k in range(len(slots)) if slot_end[k] < tx - 2), min(range(len(slots)), key=lambda k: slot_end[k]))
        y = slots[lv]
        if y > LY:
            c.line(x, LY + 3, x, y + 1, "B8AFA5", .45)
        else:
            c.line(x, LY - 3, x, y + 6.5, "B8AFA5", .45)
        c.text(tx, y, w, 7, [(D(d).strftime("%d/%m") + " ", {"bold": True, "color": col}), (lab, {"color": col, "italic": tbc})], size=5.3)
        slot_end[lv] = tx + w
    # rows: nominal heights, scaled to the room left
    H = {"pair": 9.0 * fs, "bars": 15.0 * fs, "bars2": 21.0 * fs, "house": 16.0 * fs, "sprints": (36.0 if on_sprints else 14.0) * fs}
    def kind_h(r):
        if r["t"] == "bars" and len(r.get("lines", [])) > 1:
            return H["bars2"]
        return H[r["t"]]
    gap = 4 * fs
    SH = 27.0 * fs  # timeline strip at the top of a group: its own day scale and the group's milestones
    def sh_of(g):  # a strip with milestones needs room for their labels, a bare day scale much less
        return SH if g["strip"].get("ids") else SH * .5
    total = (sum(kind_h(r) for g in P["groups"] for r in g["rows"]) + gap * (len(P["groups"]) - 1)
             + sum(sh_of(g) for g in P["groups"] if g.get("strip")))
    k = min(1.6 if clean else 1.15, (AXIS - 4 - TOP) / total)
    yy = TOP  # group bands first, then the shaded periods and the Monday lines, then the rows on top
    for gi, g in enumerate(P["groups"]):
        if g.get("strip"):
            yy += sh_of(g) * k
        gh = sum(kind_h(r) for r in g["rows"]) * k
        if gi % 2 == 0 and not clean:
            c.rect(25, yy - 1, 910, gh + 2, "F4F0EA")
        if clean and gi:  # groups separated by a thin line, the sprints carry the background
            c.line(25, yy - 2, X0 + XW, yy - 2, "CFC6BC", .6)
        c.rect(25, yy - 1, 2.5, gh + 2, g.get("color", "5E4644"))
        yy += gh + gap * k
    for sh in op.get("shades", []):
        if sh.get("label"):
            c.rect(X(sh["start"]), TOP - 2, X1(sh["end"]) - X(sh["start"]), AXIS - TOP + 2, sh["color"], alpha=55)
            c.text(X(sh["start"]), AXIS - 8, X1(sh["end"]) - X(sh["start"]), 7, sh["label"], size=5.2, color=MUTED, align="c")
    d = start
    while d <= end:
        if d.weekday() == 0:
            c.line(X(d), TOP - 2, X(d), AXIS, "E6DFD7", .35)
        d += dt.timedelta(days=1)
    if clean:  # one band per sprint, alternating, across the whole body: what each sprint holds is visible
        for ln in data["lanes"]:
            if ln.get("role") == "sprints":
                for k2, sp_ in enumerate(ln["rows"][0]):
                    if D(sp_["end"]) < start or D(sp_["start"]) > end:
                        continue
                    a_, z_ = X(max(D(sp_["start"]), start)), min(X1(sp_["end"]), X0 + XW)
                    if k2 % 2 == 0:
                        c.rect(a_, TOP - 2, z_ - a_, AXIS - TOP + 2, "F3EBDF")
                    yy_ = TOP - 2  # dotted line at each sprint change
                    while yy_ < AXIS:
                        c.line(a_, yy_, a_, min(yy_ + 1.2, AXIS), "9C8E80", .6); yy_ += 3
                    if not P.get("sprint_header"):
                        c.text(a_ + 1, AXIS - 8, z_ - a_ - 2, 7, sp_["label"], size=5.4, color="A2968A", bold=True, align="c")
    if clean:  # every day numbered under the sprints, weekends lightly shaded
        d = start
        while d <= end:
            c.text(X(d) - 2, 64, X1(d) - X(d) + 4, 6, d.strftime("%d"), size=3.6, color=INK if d.weekday() == 0 else (MUTED if d.weekday() >= 5 else GREY),
                   bold=d.weekday() == 0, align="c")
            d += dt.timedelta(days=1)
    def strip(y, h, spec):
        """A timeline between two groups: line, one tick per day, Mondays dated, the group's milestones above."""
        mid = y + h * (.72 if spec.get("ids") else .35)
        if spec.get("ids"):
            c.rect(X0, y + 1, XW, h - 2, "FFFFFF")
        c.line(X0, mid, X0 + XW, mid, "BFB6AC", .5)
        if spec.get("title"):
            c.text(98, mid - 6, 150, 7, spec["title"], size=5.4, color=GREY, bold=True)
        d = start
        while d <= end:
            x = X(d)
            if d.weekday() == 0:
                c.line(x, mid, x, mid + 2.6, INK, .45)
                c.text(x - 8, mid + 2.4, 16, 5, d.strftime("%d/%m"), size=4.2, color=GREY, align="c")
            elif d.weekday() < 5:
                c.line(x, mid, x, mid + 1.3, "9C948B", .25)
            d += dt.timedelta(days=1)
        pts = sorted((dict(items[i], _id=i) for i in spec.get("ids", []) if i in items), key=lambda i: i.get("date") or i.get("start"))
        lvl = [0, 0]
        for it in pts:
            dd = it.get("date") or it.get("start")
            x = X(dd)
            lab = spec.get("labels", {}).get(it["_id"]) or it.get("label", "")
            red = "go-live" in lab.lower() or "go / no-go" in lab.lower()
            col = RED if red else (PCOL["release"] if it.get("type") == "bar" else INK)
            c.diamond(x, mid, 5.5, col)
            w = len(D(dd).strftime("%d/%m") + " " + lab) * 2.75 * fs + 4
            tx = min(x - 1, X0 + XW + 18 - w)
            lv = 0 if lvl[0] < tx - 3 else (1 if lvl[1] < tx - 3 else (0 if lvl[0] <= lvl[1] else 1))
            ty = mid - 8.5 * fs - lv * 7.5 * fs
            if lv:
                c.line(x, mid - 2.5, x, ty + 6, "D9D2CB", .35)
            c.text(tx, ty, w, 7, [(D(dd).strftime("%d/%m") + " ", {"bold": True, "color": col}), (lab, {"color": col})], size=5.3)
            lvl[lv] = tx + w

    y = TOP
    for gi, g in enumerate(P["groups"]):
        if g.get("strip"):
            strip(y, sh_of(g) * k, g["strip"])
            y += sh_of(g) * k
        gh = sum(kind_h(r) for r in g["rows"]) * k
        c.text(31, y + 1, 64, 8, g["name"], size=6.6, bold=True, anchor="t")
        if g.get("sub"):
            c.text(31, y + 9 * fs, 64, 7, g["sub"], size=5.2, color=ENV_BLUE, anchor="t")
        for r in g["rows"]:
            rh = kind_h(r) * k
            t = r["t"]
            if t == "sprints":  # the sprints as blocks: what each one holds is read below it
                c.text(98, y, 150, rh, r.get("name", "Sprints"), size=6.2, bold=True, anchor="m")
                for ln in data["lanes"]:
                    if ln.get("role") == "sprints":
                        for k2, sp_ in enumerate(ln["rows"][0]):
                            if D(sp_["end"]) < start or D(sp_["start"]) > end:
                                continue
                            a_, z_ = X(max(D(sp_["start"]), start)), min(X1(sp_["end"]), X0 + XW)
                            col = "D9CCBE" if k2 % 2 == 0 else "E9E0D5"
                            by_ = (y + rh - 10 * fs) if on_sprints else (y + rh / 2 - 3.5)
                            c.rect(a_ + .6, by_, z_ - a_ - 1.2, 7, col)
                            txt = sp_["label"] + "  " + _span_txt(max(D(sp_["start"]), start), min(D(sp_["end"]), end))
                            if (z_ - a_) > len(txt) * 2.9 * fs + 4:
                                c.text(a_ + .6, by_ - .3, z_ - a_ - 1.2, 7.6, [(sp_["label"] + "  ", {"bold": True, "color": "5E4E43"}),
                                       (txt.split("  ", 1)[1], {"color": "7D6E62"})], size=4.9, align="c")
                            else:
                                c.text(a_ + .6, by_ - .3, z_ - a_ - 1.2, 7.6, sp_["label"], size=4.9, color="5E4E43", bold=True, align="c")
                if on_sprints:  # the milestones on the sprint bar: diamond on the day, label above with a stroke
                    by_ = y + rh - 10 * fs
                    pts = sorted((dict(items[i]) for i in P.get("milestones", []) if i in items), key=lambda i: i.get("date") or i.get("start"))
                    c.line(X0, by_ - 4.5, X0 + XW, by_ - 4.5, "B8AFA5", .5)
                    slots = [by_ - 12 * fs, by_ - 18.5 * fs, by_ - 25 * fs]
                    slot_end = [0] * len(slots)
                    for it in pts:
                        dd = it.get("date") or it.get("start")
                        x = X(dd)
                        lab = P.get("labels", {}).get(it["id"]) or it.get("label", "")
                        red = "go-live" in lab.lower() or "go / no-go" in lab.lower()
                        colm = RED if red else INK
                        w = len(D(dd).strftime("%d/%m") + " " + lab) * 3.05 * fs + 6
                        tx = min(x - 1.5, 952 - w)
                        lv = next((k3 for k3 in range(len(slots)) if slot_end[k3] < tx - 2), min(range(len(slots)), key=lambda k3: slot_end[k3]))
                        ty = slots[lv]
                        c.line(x, by_ - 6, x, ty + 6.5 * fs, "8C7F72", .5)
                        c.line(x, by_, x, by_ + 7, "8C7F72", .4)  # the day marked on the sprint block
                        c.diamond(x, by_ - 4.5, 5.5, colm)
                        c.text(tx, ty, w, 7, [(D(dd).strftime("%d/%m") + " ", {"bold": True, "color": colm}), (lab, {"color": colm})], size=5.3)
                        slot_end[lv] = tx + w
                c.line(98, y + rh - .3, X0 + XW, y + rh - .3, "ECE6DF", .3)
                y += rh
                continue
            if t == "pair":
                c.text(98, y, X0 - 98 - 76, rh, r["name"], size=5.8, anchor="m")
                sp, bd = items.get(r.get("spec")), items.get(r.get("build"))
                cap = []
                if sp:
                    c.rect(X(sp["start"]), y + rh / 2 - 2.6, X1(sp["end"]) - X(sp["start"]), 5.2, PCOL["spec"])
                    cap.append(("spec", "→ " + D(sp["end"]).strftime("%d/%m")))
                if bd:
                    bw = X1(bd["end"]) - X(bd["start"])
                    c.rect(X(bd["start"]), y + rh / 2 - 3, bw, 6, PCOL["build"])
                    cap.append(("build", _span_txt(bd["start"], bd["end"])))
                if r.get("demo"):  # the demo that shows this feature: black tick on its day, label on the right
                    dm = r["demo"]; dx = X(dm["date"])
                    c.line(dx, y + .8, dx, y + rh - .8, INK, 1.4)
                    c.text(dx + 2.5, y, 120, rh, dm["label"], size=5.2, color=INK, anchor="m")
                if clean:  # spec end in the light bar, build dates in the build bar
                    if sp:
                        sx = X(sp["start"])
                        lim = X(bd["start"]) if bd and X(bd["start"]) > sx else X1(sp["end"])
                        stx = "spec " + D(sp["end"]).strftime("%d/%m")
                        if P.get("spec_dates") and lim - sx > len(stx) * 2.6 * fs + 4:
                            c.text(sx + 2, y + rh / 2 - 3, lim - sx - 4, 6, stx, size=4.6, color=GREY)
                    cap = []
                cx = X0 - 74
                for kk, txt in cap:
                    c.rect(cx, y + rh / 2 - 1.6, 3.2, 3.2, PCOL[kk])
                    c.text(cx + 4.5, y, 40, rh, txt, size=5.2, color=INK, anchor="m")
                    cx += 6 + len(txt) * 2.7 * fs
            else:
                ny = (y + rh / 2 - (6.5 if r.get("sub") else 3.5)) if clean else y + (2 if t != "house" else 1)
                c.text(98, ny, 150, 8, r["name"], size=6.2 if t == "house" else 5.8, bold=t == "house", anchor="t")
                if r.get("sub"):
                    c.text(98, ny + 7.5 * fs, 150, 7, r["sub"], size=5.2, color=ENV_BLUE, anchor="t")
                cap = []  # (colour key or "point"/"golive", label, dates, x)
                lines = r.get("lines") or []
                if t == "house":
                    row = house_rows.get(r["row"], [])
                    bars = [b for b in row if b.get("type") == "bar"]
                    by = y + rh / 2 - 3 if clean else y + rh - 7.5
                    BACK = {"Bugfix QA": "QA bugfix", "Bugfix UAT": "UAT bugfix", "Correctifs QA": "QA bugfix", "Correctifs UAT": "UAT bugfix"}
                    for b in bars:  # French deck: labels translated, colours keyed on the English ones
                        b["in_label"] = BACK.get(b.get("in_label"), b.get("in_label"))
                    for b in bars:
                        kk = b.get("in_label") or "QA"
                        bw = X1(b["end"]) - X(b["start"])
                        c.rect(X(b["start"]), by, bw, 6, PCOL.get(kk, PCOL["qa"]))
                        short = {"QA bugfix": "Fix", "UAT bugfix": "Fix"}.get(kk, kk)
                        if not (clean and _in_bar(c, X(b["start"]), by, bw, 6, short + " " + _span_txt(b["start"], b["end"]), PCOL.get(kk, PCOL["qa"]))):
                            _in_bar(c, X(b["start"]), by, bw, 6, short, PCOL.get(kk, PCOL["qa"]))
                    for kk in ("QA", "QA bugfix", "TNR", "UAT", "UAT bugfix"):
                        bb = [b for b in bars if (b.get("in_label") or "") == kk]
                        if bb:
                            lab = {"QA bugfix": "Bugfix QA", "UAT bugfix": "Bugfix UAT"}.get(kk, kk) if fr else kk
                            cap.append((kk, lab, _merge_ranges(bb), min(X(b["start"]) for b in bb)))
                    gl = items.get(r.get("golive"))
                    if gl:
                        gx = X(gl["date"])
                        c.diamond(gx, by + 3, 7.5, RED)
                        c.text(gx + 5, by - 1.5, 60, 8, [("Go-live ", {"color": RED}), (D(gl["date"]).strftime("%d/%m"), {"bold": True, "color": RED})], size=5.8)
                else:
                    nl = max(1, len(lines))
                    for li, line in enumerate(lines):
                        by = (y + rh / 2 - nl * 3.6 + li * 7.2) if clean else y + rh - 7.5 - (nl - 1 - li) * 6.5
                        for e in line:
                            if "ids" in e:  # several items drawn as one bar
                                parts = [items[i] for i in e["ids"] if i in items]
                                if not parts:
                                    continue
                                a0 = min(p_["start"] for p_ in parts); z0 = max(p_["end"] for p_ in parts)
                                it = {"type": "bar", "start": a0, "end": z0}
                            elif "start" in e:  # a dated block written in the slide spec (ex. a training batch)
                                bx = X(e["start"]); bw = X1(e.get("end", e["start"])) - bx
                                c.rect(bx, by, bw, 5.5, PCOL.get(e.get("kind", "UAT"), PCOL["qa"]))
                                c.text(bx + bw + 2, by - .8, 90, 7, e.get("label", ""), size=5, color=INK)
                                continue
                            else:
                                it = items.get(e["id"])
                                if not it:
                                    continue
                            kk = e.get("kind") or ("build" if "(build" in it.get("label", "") else "qa")
                            lab = e.get("label", "")
                            short = e.get("short", lab)
                            if it["type"] == "bar":
                                bw = X1(it["end"]) - X(it["start"])
                                c.rect(X(it["start"]), by, bw, 5.5, PCOL.get(kk, PCOL["qa"]))
                                full = ((lab + " ") if lab else "") + _span_txt(it["start"], it["end"])
                                if clean:
                                    if not _in_bar(c, X(it["start"]), by, bw, 5.5, full, PCOL.get(kk, PCOL["qa"])):
                                        _in_bar(c, X(it["start"]), by, bw, 5.5, short or lab, PCOL.get(kk, PCOL["qa"]))
                                else:
                                    _in_bar(c, X(it["start"]), by, bw, 5.5, short, PCOL.get(kk, PCOL["qa"]))
                                cap.append((kk, lab, _span_txt(it["start"], it["end"]), X(it["start"])))
                            else:
                                d = it.get("date")
                                c.diamond(X(d), by + 2.8, 5.5, PCOL["point"] if kk != "golive" else RED)
                                if short and len(short) <= 20:
                                    if X(d) + 4 + len(short) * 2.6 * k > X0 + XW + 15:  # near the right edge: label on the left
                                        c.text(X(d) - 64, by - .5, 60, 6.5, short, size=4.8, color=INK, align="r")
                                    else:
                                        c.text(X(d) + 4, by - .5, 60, 6.5, short, size=4.8, color=INK)
                                cap.append(("point", lab, D(d).strftime("%d/%m"), X(d)))
                # caption line above the bars, from the first element, in date order
                cap.sort(key=lambda e: e[3])
                if cap and not clean:
                    widths = [8 + len((e[1] + " " + e[2]).strip()) * 2.6 * fs for e in cap]
                    pos, cx = [], X0 + 1
                    for e, w in zip(cap, widths):  # above its own element when there is room
                        cx = max(cx, e[3]); pos.append(cx); cx += w
                    lim = X0 + XW + 18  # then pushed back from the right edge if the line overflows
                    for i in range(len(pos) - 1, -1, -1):
                        lim = min(pos[i], lim - widths[i]); pos[i] = max(X0 + 1, lim)
                    cy = y + 1
                    for (kk, lab, dates, ex), w, cx in zip(cap, widths, pos):
                        if kk == "point":
                            c.diamond(cx + 1.8, cy + 3.3, 3.6, PCOL["point"])
                        else:
                            c.rect(cx, cy + 1.7, 3.2, 3.2, PCOL.get(kk, PCOL["qa"]))
                        c.text(cx + 4.5, cy, w, 7, [((lab + " ") if lab else "", {"color": GREY}), (dates, {"bold": True, "color": INK})], size=5.2)
            c.line(98, y + rh - .3, X0 + XW, y + rh - .3, "ECE6DF", .3)
            y += rh
        y += gap * k

    # day axis: one tick per day, Mondays dated, a light line on each Monday
    c.line(X0, AXIS, X0 + XW, AXIS, "BFB6AC", .5)
    d = start
    while d <= end:
        x = X(d)
        if d.weekday() == 0:
            c.line(x, AXIS, x, AXIS + 3.5, INK, .5)
            c.text(x - 9, AXIS + 3.5, 18, 6, d.strftime("%d/%m"), size=4.8, color=INK, align="c")
        else:
            c.line(x, AXIS, x, AXIS + (1.8 if d.weekday() < 5 else 1), "9C948B" if d.weekday() < 5 else "D3CCC4", .3)
        d += dt.timedelta(days=1)
    # dashed line on the key switches (STG Live), today line
    for i in P.get("dashed", []):
        it = items.get(i)
        if it:
            x = X(it.get("date") or it.get("start")); yy = TOP - 2
            while yy < AXIS:
                c.line(x, yy, x, min(yy + 2.5, AXIS), ENV_BLUE, .6); yy += 4.5
    if start <= today <= end:
        x = X(today)
        c.line(x, 66, x, AXIS, ORANGE, .9)
        c.text(x - 20, AXIS + 9.5, 40, 6, ui(data, "today"), size=5.2, color=ORANGE, bold=True, align="c")
    return y


def draw_frame_precise(c, data):
    op = data.get("onepager", {})
    c.rect(0, 0, 960, 540, "FFFFFF")
    c.text(28, 14, 600, 29, (op.get("precise") or {}).get("title") or op.get("title", "PLANNING"), size=24, anchor="t")
    if op.get("date_label"):
        c.rect(870.3, 21.9, 69, 21.1, "262626")
        c.text(870.3, 21.9, 69, 21.1, op["date_label"], size=7, color="FFFFFF", bold=True, align="c")
    bottom = draw_precise(c, data)
    x = 25
    for kk, label in PLEGEND + [("point", "Milestone"), ("golive", "Go-live")]:
        if kk == "point":
            c.diamond(x + 3, 519.4, 6, INK); w = 6
        elif kk == "golive":
            c.diamond(x + 3, 519.4, 7, RED); w = 7
        else:
            c.rect(x, 516.6, 10, 5.6, PCOL[kk]); w = 10
        label = PLEGEND_FR.get(label, label) if op.get("lang") == "fr" else label
        c.text(x + w + 3, 514, 110, 10.8, label, size=6)
        x += w + 9 + len(label) * 3.2
    return bottom



def draw_frame(c, data):
    """Header, date sticker, body and legend: the full slide on a blank canvas (no client template)."""
    op = data.get("onepager", {})
    if op.get("precise"):
        return draw_frame_precise(c, data)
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
