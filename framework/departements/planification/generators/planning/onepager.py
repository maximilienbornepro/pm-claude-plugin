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
ROW_H, GAP = 11, 6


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
        return tb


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
        lab = m.strftime("%b").upper() + (f" {m.year}" if m.month == 1 else "")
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
    c.text(25, 92, 72, 17, "MILESTONES", size=6.5, bold=True)
    c.line(X0, 100, X0 + XW, 100, "D9D2CB", .75)
    ms = [it for ln in lanes if ln.get("role") == "milestones" for row in ln["rows"] for it in row]
    ms = sorted(ms, key=lambda i: i["date"])
    slot_end = {"up": 0, "down": 0}
    for k, it in enumerate(ms):
        x = X(it["date"])
        red = "go / no-go" in it["label"] or "Merge" in it["label"]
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

    # rows
    y = 120
    rows_all = []
    for sec in sections:
        rows = sec["rows"] + (golive["rows"] if golive and sec is sections[-1] else [])
        c.rect(25, y, 72, ROW_H * len(rows) - 2, sec.get("band_color", "5E4644"), radius=.3)
        c.text(28, y, 66, ROW_H * len(rows) - 2, sec.get("band", sec["name"]).upper() if "\n" not in sec.get("band", "")
               else [(sec["band"].split("\n")[0], {"bold": True}), ("\n" + sec["band"].split("\n")[1], {"bold": False, "size": 5})],
               size=6.5, color="FFFFFF", bold=True, align="c")
        for row in rows:
            rows_all.append((y, row, sec))
            first = row[0]
            name = first.get("row") or re.sub(r" \((spec|build)[^)]*\)", "", first.get("label", ""))
            starts = [X(i.get("start") or i.get("date")) for i in row if i.get("start") or i.get("date")]
            lw = max(144, min(starts or [X0]) - 112) if len(name) > 40 else 144
            c.text(108, y, lw, ROW_H, name, size=6.8)
            for it in row:
                t = it["type"]
                if t == "bar":
                    a, b = X(it["start"]), X1(it["end"])
                    c.rect(a, y + 2.5, b - a, 6, KIND[kind_of(it, sec["name"])], radius=.5)
                    if it.get("note_in"):
                        c.text(b - 30, y + 2.5, 29, 6, it["note_in"], size=5, color=INK, align="r")
                    if it.get("note") and it.get("note_side") == "l":
                        c.text(a - 77, y + 2, 74, 7, it["note"], size=6, color=GREY, align="r")
                    elif it.get("note"):
                        c.text(b + 3, y + 2, 187, 7, it["note"], size=6, color=GREY)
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
            c.line(104, y + ROW_H - .5, 935, y + ROW_H - .5, "F1EEEA", .4)
            y += ROW_H
        y += GAP

    # today line
    if start <= today <= end:
        x = X(today)
        c.line(x, 72, x, BODY_BOTTOM - 2, ORANGE, 1)
        c.text(x - 28, BODY_BOTTOM - 2, 57, 6, "today", size=5.5, color=ORANGE, bold=True, align="c")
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
        spans = "".join(
            f'<span style="font-size:{st.get("size", size)}px;font-weight:{700 if st.get("bold", bold) else 400};'
            f'color:#{st.get("color", color)}">{_esc(t)}</span>' for t, st in runs)
        ai = {"m": "center", "t": "flex-start", "b": "flex-end"}[anchor]
        ta = {"l": "left", "c": "center", "r": "right"}[align]
        self.o.append(f'<foreignObject x="{x:.2f}" y="{y:.2f}" width="{max(w, 1):.2f}" height="{max(h, 1):.2f}" overflow="visible">'
                      f'<div xmlns="http://www.w3.org/1999/xhtml" style="display:flex;align-items:{ai};height:100%;'
                      f'white-space:pre-wrap;line-height:1.15"><div style="width:100%;text-align:{ta}">{spans}</div></div></foreignObject>')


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
