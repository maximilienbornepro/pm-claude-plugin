"""Couture charter (L1, chosen on 12/12/2026): white slides, thin sans serif, black hairlines, small tracked capitals,
large thin numerals, red only for what is late or critical; black slides for the cover and key messages.
Every date carries its context (« validation expected by », « delivery planned on »...). Data comes from the same
sources as the dossier (deliverables.yml, Jira snapshot through kpi_data, the staffing rows of the meeting deck).

Usage: couture.py <mission> --deck <deck.json> --pptx out.pptx
deck.json: {"base": "synchro-delivery.json", "title": "...", "sub": "...", "slides": [{"kind": "cover"|"contents"|
"staffing"|"design_grid"|"build", ...}]}"""
import sys, json, re, datetime as dt, argparse
from pathlib import Path
from pptx import Presentation
from pptx.util import Emu, Pt
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR

sys.path.insert(0, str(Path(__file__).parent))
import dossier as DS  # noqa: E402

W, H = 13.333, 7.5
FONT, FONT_L = "Helvetica Neue", "Helvetica Neue Light"
INK, GREY, MID, LINE, WHITE, RED = "0A0A0A", "6E6E6E", "8A8A8A", "D4D4D4", "FFFFFF", "A3261E"
MX = 0.75  # side margin (inches)


def rgb(h):
    return RGBColor.from_string(h)


def I(v):
    return Emu(int(v * 914400))


class Deck:
    def __init__(self):
        self.p = Presentation()
        self.p.slide_width, self.p.slide_height = I(W), I(H)
        self.n = 0

    def slide(self, dark=False):
        s = self.p.slides.add_slide(self.p.slide_layouts[6])
        self.n += 1
        if dark:
            self.rect(s, 0, 0, W, H, INK)
        return s

    def rect(self, s, x, y, w, h, fill=None, line=None, lw=.75, shape=MSO_SHAPE.RECTANGLE):
        sh = s.shapes.add_shape(shape, I(x), I(y), I(w), I(h))
        if fill:
            sh.fill.solid(); sh.fill.fore_color.rgb = rgb(fill)
        else:
            sh.fill.background()
        if line:
            sh.line.color.rgb = rgb(line); sh.line.width = Pt(lw)
        else:
            sh.line.fill.background()
        sh.shadow.inherit = False
        return sh

    def line(self, s, x1, y1, x2, y2, color=INK, w=.5):
        c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, I(x1), I(y1), I(x2), I(y2))
        c.line.color.rgb = rgb(color); c.line.width = Pt(w)
        # no theme effect on a hairline: drop the connector style (it brings a shadow) and set an empty effect list
        st = c._element.find("{http://schemas.openxmlformats.org/presentationml/2006/main}style")
        if st is not None:
            c._element.remove(st)
        sp = c._element.spPr
        if sp.find("{http://schemas.openxmlformats.org/drawingml/2006/main}effectLst") is None:
            from lxml import etree
            sp.append(etree.SubElement(sp, "{http://schemas.openxmlformats.org/drawingml/2006/main}effectLst"))
        return c

    def text(self, s, x, y, w, h, runs, size=12, color=INK, light=True, caps=False, track=0, align="l", anchor="t", line=1.1):
        """runs: str, or list of paragraphs, each a str or a list of (text, {size, color, bold, light}) runs."""
        tb = s.shapes.add_textbox(I(x), I(y), I(w), I(h)); tf = tb.text_frame
        tf.word_wrap = True
        for m in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
            setattr(tf, m, 0)
        tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
        paras = runs if isinstance(runs, list) else [runs]
        for k, para in enumerate(paras):
            p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
            p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]
            p.line_spacing = line
            for t, o in ([(para, {})] if isinstance(para, str) else para):
                r = p.add_run(); r.text = t.upper() if (o.get("caps", caps)) else t
                f = r.font; f.size = Pt(o.get("size", size)); f.color.rgb = rgb(o.get("color", color))
                f.name = o.get("font") or (FONT if (o.get("bold") or not o.get("light", light)) else FONT_L)
                f.bold = bool(o.get("bold"))
                if o.get("strike"):
                    r._r.get_or_add_rPr().set("strike", "sngStrike")
                sp = o.get("track", track)
                if sp:
                    r._r.get_or_add_rPr().set("spc", str(int(sp * 100)))
        return tb

    def frame(self, s, section, source, dark=False):
        """Top line: section label left, source right, hairline; footer: KORE and page number."""
        fg = WHITE if dark else INK
        self.text(s, MX, .45, 6, .3, section, size=8, color=MID if dark else INK, caps=True, track=2.6, light=False)
        if source:
            self.text(s, W / 2, .45, W / 2 - MX, .3, source, size=8, color=MID, caps=True, track=1.6, align="r")
        self.line(s, MX, .82, W - MX, .82, "3A3A3A" if dark else fg, .5)
        self.text(s, MX, H - .45, 3, .25, "KORE", size=7, color=MID, caps=True, track=2.4)
        self.text(s, W - MX - 1, H - .45, 1, .25, f"{self.n:02d}", size=7, color=MID, align="r", track=2.4)

    def title(self, s, t, dark=False, y=1.05):
        self.text(s, MX, y, W - 2 * MX, .7, t, size=26, color=WHITE if dark else INK)


# ── slides ──────────────────────────────────────────────────────────────────────────────────────────────────
def _dated(text, size, color=INK):
    """one paragraph where every date (dd/mm) is in bold, the rest in regular weight: dates must read at a glance"""
    out = []
    for k, part in enumerate(re.split(r"(\d{2}/\d{2})", text)):
        if part:
            out.append((part, {"size": size, "color": color, "bold": bool(k % 2), "light": False}))
    return [out]


def k_cover(D, sl, ctx):
    """Black cover: the client wordmark large, the project name, the meeting, the House logos small at the bottom
    and the owner of the presentation with a contact."""
    s = D.slide(dark=True)
    br = Path(ctx["mdir"]) / "brand"
    if sl.get("brand") and (br / "kering_cover_bg.jpg").exists():  # Kering charter (weekly template): photo, logo, Montserrat
        s.shapes.add_picture(str(br / "kering_cover_bg.jpg"), 0, 0, I(W), I(H))
        s.shapes.add_picture(str(br / "kering_logo_white.png"), I(4.66), I(3.0), I(4.02), I(1.76))
        D.text(s, 0, 5.0, W, .5, [[(sl.get("title", "KORE"), {"size": 24, "font": "Montserrat", "caps": True})]], color=WHITE, align="c")
        D.text(s, 0, 5.6, W, .4, [[(sl.get("sub", ""), {"size": 14, "font": "Montserrat", "caps": True})]], color=WHITE, align="c")
        if sl.get("owner"):
            D.text(s, W - MX - 5, 6.75, 5, .4, [[(sl["owner"], {"size": 8, "font": "Montserrat", "color": WHITE})]], align="r")
        return
    if sl.get("client"):
        D.text(s, MX, 1.2, 8, 1.0, sl["client"], size=44, color=WHITE, track=18, light=False)
    D.text(s, MX, 3.3, 11, 1.3, sl.get("title", "KORE"), size=60, color=WHITE, track=4)
    D.line(s, MX, 4.55, MX + 3.2, 4.55, WHITE, .5)
    D.text(s, MX, 4.75, 9, .4, sl.get("sub", ""), size=10, color=WHITE, caps=True, track=2.6)
    logos = Path(ctx["mdir"]) / "logos"; x = MX
    for h in sl.get("houses", []):
        lp = logos / f"{h}_white.png"
        if not lp.exists():
            continue
        from PIL import Image
        iw, ih = Image.open(lp).size
        hh = .16; ww = min(1.3, hh * iw / ih); hh = ww * ih / iw
        s.shapes.add_picture(str(lp), I(x), I(6.0 + (.16 - hh) / 2), I(ww), I(hh)); x += ww + .45
    if sl.get("owner"):
        D.text(s, W - MX - 5, 5.85, 5, .5, [[("Presentation owner", {"size": 7, "color": MID, "caps": True, "track": 1.6})],
                                         [(sl["owner"], {"size": 9, "color": WHITE})]], align="r", line=1.3)
    D.text(s, W - MX - 1, H - .45, 1, .25, f"{D.n:02d}", size=7, color=MID, align="r", track=2.4)


def k_contents(D, sl, ctx):
    s = D.slide()
    D.frame(s, "Contents", "")
    D.title(s, sl.get("title", "Agenda"))
    items = ctx["toc"]
    y = 2.05; step = min(.95, (H - 1.0 - y) / max(1, len(items)))
    for k, (t, d) in enumerate(items, 1):
        D.text(s, MX, y, 1, .5, f"{k:02d}", size=22, color=MID)
        D.text(s, MX + 1.1, y + .05, 7, .5, t, size=18)
        if d:
            D.text(s, MX + 8.4, y + .12, W - MX - (MX + 8.4), .4, d, size=10, color=GREY, align="r")
        y += step


def k_staffing(D, sl, ctx):
    """One flat-colour box per area (light grey; pale red when someone is missing): what the area covers in one sentence,
    the owner in a black pastille with initials, the team in small pastilles with their names, then the coming change
    with its date (red when it is a risk)."""
    s = D.slide()
    D.frame(s, "Organization", sl.get("src", ""))
    D.title(s, sl.get("title", "Organization and staffing"))
    rows = sl["rows"]
    ncol = -(-len(rows) // 2); gx, gy = .2, .2
    cw = (W - 2 * MX - (ncol - 1) * gx) / ncol
    top = 1.9; avail = H - .75 - top - gy
    rhs = (avail * .54, avail * .46)  # the first row holds the bigger teams (development, platform)

    def ini(nm):
        w_ = [x for x in re.sub(r"\(.*?\)", "", nm).replace("+", "").split() if x[:1].isalpha()]
        return ("".join(x[0] for x in w_[:2]) or "?").upper()
    if sl.get("grid"):  # explicit columns: [[area, height share], ...]; a list of areas in one cell splits it side by side
        byarea = {r["area"]: r for r in rows}
        ncol = len(sl["grid"]); cw = (W - 2 * MX - (ncol - 1) * gx) / ncol; tot = H - .75 - top
        for ci, col in enumerate(sl["grid"]):
            x0 = MX + ci * (cw + gx); y0 = top
            hs = [f * (tot - (len(col) - 1) * gy) for _, f in col]
            for (cell, _), hh in zip(col, hs):
                names = cell if isinstance(cell, list) else [cell]
                sw = (cw - (len(names) - 1) * gx) / len(names)
                for ni, nm in enumerate(names):
                    _staff_tile(D, s, byarea[nm], x0 + ni * (sw + gx), y0, sw, hh, ini)
                y0 += hh + gy
        return
    for k, r in enumerate(rows):
        x = MX + (k % ncol) * (cw + gx); y = top + (k // ncol) * (rhs[0] + gy); rh = rhs[k // ncol]
        ppl = r.get("people", [])
        gap = r.get("gap") or any(p[1] == "gap" for p in ppl)
        D.rect(s, x, y, cw, rh, "F7E4E1" if gap else "F2F2F2")
        px = x + .22
        D.text(s, px, y + .14, cw - .44, .25, r["area"], size=7.5, caps=True, track=1.6, light=False, color=RED if gap else INK)
        role = r.get("role", "")
        if role and not role.endswith("."):
            role += "."
        D.text(s, px, y + .36, cw - .44, .4, role, size=7.2, color=GREY, line=1.05)
        owner = [p[0] for p in ppl if p[1] == "owner"]
        others = [p for p in ppl if p[1] != "owner"]
        yy = y + .72
        if owner:
            D.rect(s, px, yy, .36, .36, INK, None, shape=MSO_SHAPE.OVAL)
            D.text(s, px, yy, .36, .36, ini(owner[0]), size=8.5, color=WHITE, light=False, align="c", anchor="m")
            D.text(s, px + .46, yy - .01, cw - .9, .25, owner[0], size=11.5, light=False)
            D.text(s, px + .46, yy + .19, cw - .9, .2, "Owner", size=7, color=GREY)
            yy += .43
        if r.get("teams"):  # named sub-teams, one paragraph each, in a single box so that the lines flow
            paras = [[(t[0] + ": ", {"size": 7, "light": False}), (t[1], {"size": 7, "color": INK})] for t in r["teams"]]
            D.text(s, px, yy, cw - .44, 1.0, paras, line=1.25)
            new_ = [i for i, t in enumerate(r["teams"]) if len(t) > 2 and t[2]]
            if new_:  # newcomers to the team: pale yellow highlight on their line, as in the actions file
                from pptx.oxml.ns import qn
                from lxml import etree
                tf = s.shapes[-1].text_frame
                for i in new_:
                    for run in tf.paragraphs[i].runs:
                        rpr = run._r.get_or_add_rPr()
                        for old_ in rpr.findall(qn("a:highlight")): rpr.remove(old_)
                        hl = etree.SubElement(rpr, qn("a:highlight")); etree.SubElement(hl, qn("a:srgbClr")).set("val", "FFF2A8")
                        for tag in ("a:uLnTx", "a:uLn", "a:uFillTx", "a:uFill", "a:latin", "a:ea", "a:cs", "a:sym", "a:hlinkClick", "a:hlinkMouseOver", "a:rtl", "a:extLst"):
                            for el in rpr.findall(qn(tag)): rpr.remove(el); rpr.append(el)
            others = []
        for i, (nm, tag) in enumerate(others[:6]):
            cx = px + (i % 2) * ((cw - .44) / 2); cy = yy + (i // 2) * .21
            col = RED if tag == "gap" else INK
            D.rect(s, cx, cy, .2, .2, WHITE, col, .75, MSO_SHAPE.OVAL)
            D.text(s, cx, cy, .2, .2, "!" if tag == "gap" else ini(nm), size=5.5, color=col, light=False, align="c", anchor="m")
            lab = nm
            D.text(s, cx + .25, cy + .01, (cw - .44) / 2 - .27, .2, lab, size=7, color=col if tag == "gap" else INK)
        ch = (r.get("changes") or [])[:1]
        for c in ch:  # the coming change, in a darker band that belongs to the box: a title, then a dated sentence
            risk = c.get("risk")
            by = y + rh - .55
            D.rect(s, x, by, cw, .55, "EFCFCB" if risk else "E4E4E4")
            D.text(s, px, by + .07, 1.6, .18, "To watch" if risk else "Coming change", size=6, caps=True, track=1.4, light=False, color=RED if risk else GREY)
            t_ = c["t"] if c["t"].endswith(".") else c["t"] + "."
            D.text(s, px, by + .22, cw - .44, .32, t_, size=7.2, line=1.05, color=RED if risk else INK)

def _staff_tile(D, s, r, x, y, cw, rh, ini):
    """One area of the staffing grid: label, what it covers, owner pastille, then each team with a small avatar per
    person, and the coming change in a band at the bottom. Narrow tiles drop the sentence and use smaller type."""
    ppl = r.get("people", [])
    gap = r.get("gap") or any(p[1] == "gap" for p in ppl)
    narrow = cw < 2
    if rh < 1.1:  # short and wide: area and owner on the left, the coming change in a band on the right
        D.rect(s, x, y, cw, rh, "F7E4E1" if gap else "F2F2F2")
        lw = cw * .56; px = x + .18
        D.text(s, px, y + .1, lw - .1, .2, r["area"], size=6.8, caps=True, track=1.0, light=False, color=RED if gap else INK)
        owner = [p_[0] for p_ in ppl if p_[1] == "owner"]
        yy = y + .33
        if owner:
            D.rect(s, px, yy, .28, .28, INK, None, shape=MSO_SHAPE.OVAL)
            D.text(s, px, yy, .28, .28, ini(owner[0]), size=7, color=WHITE, light=False, align="c", anchor="m")
            D.text(s, px + .36, yy + .03, lw - .55, .2, owner[0], size=8.5, light=False)
            if r.get("teams"):
                lab, names = r["teams"][0]
                D.text(s, px, yy + .34, lw - .25, .2, [[(lab + " ", {"size": 6.3, "color": GREY}), (names, {"size": 6.3})]], line=1.0)
        else:
            for nm, tag in ppl[:1]:
                D.rect(s, px, yy, .28, .28, WHITE, RED, .75, MSO_SHAPE.OVAL)
                D.text(s, px, yy, .28, .28, "!", size=7, color=RED, light=False, align="c", anchor="m")
                D.text(s, px + .36, yy + .04, lw - .6, .2, nm, size=8.5, color=RED)
        for c in (r.get("changes") or [])[:1]:
            risk = c.get("risk"); bx = x + lw
            D.rect(s, bx, y, cw - lw, rh, "EFCFCB" if risk else "E4E4E4")
            D.text(s, bx + .14, y + .1, cw - lw - .28, .18, "To watch" if risk else "Coming change", size=6, caps=True, track=1.4, light=False, color=RED if risk else GREY)
            t_ = c["t"] if c["t"].endswith(".") else c["t"] + "."
            D.text(s, bx + .14, y + .27, cw - lw - .28, rh - .3, t_, size=6.8, line=1.05, color=RED if risk else INK)
        return
    D.rect(s, x, y, cw, rh, "F7E4E1" if gap else "F2F2F2")
    px = x + (.16 if narrow else .22); iw = cw - 2 * (px - x)
    D.text(s, px, y + .12, iw, .3, r["area"], size=7 if narrow else 7.5, caps=True, track=1.4, light=False, color=RED if gap else INK, line=1.05)
    yy = y + (.46 if narrow else .36)
    role = r.get("role", "")
    if role and not narrow and not r.get("hide_role"):
        D.text(s, px, yy, iw, .4, role if role.endswith(".") else role + ".", size=7.2, color=GREY, line=1.05)
        yy += .38
    owner = [p[0] for p in ppl if p[1] == "owner"]
    if owner:
        d = .3 if narrow else .36
        D.rect(s, px, yy, d, d, INK, None, shape=MSO_SHAPE.OVAL)
        D.text(s, px, yy, d, d, ini(owner[0]), size=7.5 if narrow else 8.5, color=WHITE, light=False, align="c", anchor="m")
        D.text(s, px + d + .1, yy - .02 if not narrow else yy + .03, iw - d - .1, .4 if narrow else .25, owner[0], size=8.5 if narrow else 11.5, light=False, line=1.0)
        if not narrow:
            D.text(s, px + d + .1, yy + .19, iw - d - .1, .2, "Owner", size=7, color=GREY)
        yy += (.5 if narrow else .48)
    newt = {t[0] for t in r.get("teams", []) if len(t) > 2 and t[2]}  # teams that just joined: pale yellow band
    teams = [(t[0], [n.strip() for n in re.split(r",\s*(?![^()]*\))", t[1])]) for t in r.get("teams", [])]
    if narrow and teams:  # no room for avatars: one short line of names
        D.text(s, px, yy, iw, .32, [[(teams[0][0] + " ", {"size": 6.5, "color": GREY}), (", ".join(teams[0][1]), {"size": 6.5})]], line=1.05)
        yy += .34; teams = []
    loose = [p for p in ppl if p[1] != "owner"]
    if loose:
        teams.append(("", [p[0] + ("|gap" if p[1] == "gap" else "") for p in loose]))
    one = r.get("one_per_line") or narrow
    for lab, names in teams:
        if lab in newt:
            per_ = 1 if one else 2
            D.rect(s, px - .06, yy - .03, iw + .12, .18 + -(-len(names) // per_) * .23 + .02, "FFF2A8")
        if lab:
            D.text(s, px, yy, iw, .16, lab + ("  (new)" if lab in newt else ""), size=6, caps=True, track=1.2, light=False, color=GREY)
            yy += .18
        per = 1 if one else 2; cwid = iw / per
        for i, nm in enumerate(names):
            isgap = nm.endswith("|gap"); nm = nm.replace("|gap", "")
            m = re.match(r"(.*?)\s*\((.*)\)$", nm); base, tag = (m.group(1), m.group(2)) if m else (nm, "")
            cx = px + (i % per) * cwid; cy = yy + (i // per) * .23
            col = RED if isgap else INK
            D.rect(s, cx, cy, .2, .2, WHITE, col, .75, MSO_SHAPE.OVAL)
            D.text(s, cx, cy, .2, .2, "!" if isgap else ini(base), size=5.5, color=col, light=False, align="c", anchor="m")
            runs = [[(base, {"size": 7, "color": col})] + ([("  " + tag, {"size": 6.5, "color": GREY})] if tag else [])]
            D.text(s, cx + .26, cy + .01, cwid - .28, .2, runs)
        yy += -(-len(names) // per) * .23 + .06
    for c in (r.get("changes") or [])[:1]:
        risk = c.get("risk"); bh = .72 if narrow else .55
        by = y + rh - bh
        D.rect(s, x, by, cw, bh, "EFCFCB" if risk else "E4E4E4")
        D.text(s, px, by + .07, iw, .18, "To watch" if risk else "Coming change", size=6, caps=True, track=1.4, light=False, color=RED if risk else GREY)
        t_ = c["t"] if c["t"].endswith(".") else c["t"] + "."
        D.text(s, px, by + .22, iw, bh - .25, t_, size=7 if narrow else 7.2, line=1.05, color=RED if risk else INK)


def k_design_grid(D, sl, ctx):
    """One row per House, one column per step up to the specifications; a dot per cell: full = validated,
    half = awaiting the House validation, empty = to come; the date always says what it is."""
    s = D.slide()
    D.frame(s, "Design", sl.get("src", "Actions file"))
    D.title(s, sl.get("title", "Where each House stands, step by step"))
    spec = sl["from_design"]; mdir = ctx["mdir"]
    items = DS.deliv_by_id(mdir)
    today = ctx["today"]
    cols = ["Flows", "Lot 1 mockups", "Lot 1 components", "Lot 2 mockups", "Lot 2 components", "Specifications"]
    ok = ("done", "validated", "components_available")
    waiting = ("presented", "design_done", "partially_validated", "in_correction")
    x0 = MX + 1.9; cw = (W - MX - x0) / len(cols); y0 = 2.05; rh = .98
    for j, c in enumerate(cols):
        D.text(s, x0 + j * cw, y0, cw - .1, .3, c, size=8, caps=True, track=1.6, light=False)
    D.line(s, MX, y0 + .38, W - MX, y0 + .38, INK, .5)
    names = spec.get("names", {})
    flows = next((e for e in spec.get("extra", []) if e.get("pos") == "first"), {"cells": {}})

    def as_date(v):
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})", str(v or "").strip())
        if not m:
            return None
        cands = [dt.date(y, int(m.group(2)), int(m.group(1))) for y in (today.year - 1, today.year, today.year + 1)]
        return min(cands, key=lambda d: abs((d - today).days))
    for i, (house, ids) in enumerate(spec["houses"].items()):
        y = y0 + .55 + i * rh
        D.text(s, MX, y + .05, 1.8, .4, names.get(house, house), size=13, light=False)
        cells = []
        fc = flows["cells"].get(house, {})
        ft = fc.get("t", "")
        fdate = re.search(r"(\d{1,2}/\d{1,2})", ft)
        cells.append(("ok" if fc.get("tag") == "ok" else "wait" if ft else "todo", fdate.group(1) if fdate else "", False, "flows"))
        for n, aid in enumerate(ids[:5]):
            it = items.get(aid) or {}
            st = it.get("status"); raw = str(it.get("revised") or it.get("due") or "")
            k = "ok" if st in ok else "wait" if st in waiting else "todo"
            d = as_date(raw)
            cells.append((k, raw if d else "", bool(d and d < today and k != "ok"), "comp" if n in (1, 3) else "spec" if n == 4 else "mock"))
        for j, (k, raw, late, typ) in enumerate(cells):
            cx = x0 + j * cw
            col = RED if late else INK
            if k == "ok":
                D.rect(s, cx, y + .1, .2, .2, INK, None, shape=MSO_SHAPE.OVAL); lab = "Validated"
            elif k == "wait":
                D.rect(s, cx, y + .1, .2, .2, None, col, .75, MSO_SHAPE.OVAL)
                D.rect(s, cx, y + .1, .1, .2, col, None)  # left half filled
                lab = "Awaiting validation"
            else:
                D.rect(s, cx, y + .1, .2, .2, None, MID, .75, MSO_SHAPE.OVAL); lab = "To come"
            if k == "ok":
                when = ""
            elif not raw:
                when = "date to define"
            elif k == "wait":
                when = f"validation expected by {raw}"
            elif typ == "comp":
                when = f"delivery in Figma expected by {raw}"
            elif typ == "spec":
                when = f"presentation planned by {raw}"
            else:
                when = f"ready for validation by {raw}"
            if late:
                when += ", late"
            D.text(s, cx + .32, y + .04, cw - .4, .8, [[(lab, {"size": 10, "color": INK if k != "todo" else GREY})],
                                                     [(when, {"size": 8, "color": col if late else GREY})]], line=1.1)
        D.line(s, MX, y + .85, W - MX, y + .85, LINE, .5)
    ly = min(y0 + .55 + len(spec["houses"]) * rh + .05, H - 1.0)
    for k, (lab, kind) in enumerate((("Validated", "ok"), ("Awaiting the House validation", "wait"), ("To come", "todo"))):
        lx = MX + k * 3.1
        if kind == "ok":
            D.rect(s, lx, ly + .05, .14, .14, INK, None, shape=MSO_SHAPE.OVAL)
        elif kind == "wait":
            D.rect(s, lx, ly + .05, .14, .14, None, INK, .75, MSO_SHAPE.OVAL); D.rect(s, lx, ly + .05, .07, .14, INK)
        else:
            D.rect(s, lx, ly + .05, .14, .14, None, MID, .75, MSO_SHAPE.OVAL)
        D.text(s, lx + .25, ly, 2.8, .3, lab, size=8, caps=True, track=1.4, color=GREY)


def k_build(D, sl, ctx):
    """Dev done, moved to QA, done: three large thin figures over the total, then one thin bar per phase."""
    s = D.slide()
    k = DS.kpi_data({"part": "build"}, ctx["mdir"], "en")
    snap = dt.date.fromisoformat(k["day"]).strftime("%d/%m")
    D.frame(s, "Build", f"Jira KORE, snapshot of {snap}")
    D.title(s, sl.get("title", "Build progress"))
    tot = k["tot"]; qa = (k.get("curve") or [{}])[-1].get("qa", 0)
    figs = [("Dev done", k["devdone"], "developed, before QA"), ("Moved to QA", qa, "in QA or beyond"), ("Done", k["fin"], "validated and closed")]
    fw = (W - 2 * MX - 2 * .5) / 3
    for i, (lab, v, sub) in enumerate(figs):
        x = MX + i * (fw + .5)
        D.text(s, x, 2.0, fw, .3, lab, size=8, caps=True, track=2, light=False)
        D.text(s, x, 2.3, fw, 1.0, [[(str(v), {"size": 54}), (f" / {tot}", {"size": 18, "color": MID})]])
        D.rect(s, x, 3.45, fw, .03, LINE)
        D.rect(s, x, 3.45, max(.001, fw * v / max(1, tot)), .03, INK)
        D.text(s, x, 3.55, fw, .3, f"{round(100 * v / max(1, tot))}%, {sub}", size=9, color=GREY)
    y = 4.25; side = sl.get("side"); sw = 3.3 if side else 0
    rx = W - MX - sw  # right edge of the phase block
    D.text(s, MX, y, 6, .3, "Tickets per phase", size=8, caps=True, track=2, light=False)
    D.line(s, MX, y + .32, rx - (.4 if side else 0), y + .32, INK, .5)
    bx = MX + 2.5; bw = rx - (.4 if side else 0) - bx - 3.0
    bugs = sl.get("bugs", {}); notes = sl.get("phase_notes", {})
    for i, p in enumerate(k["phases"]):  # one line per phase, with the QA follow-up indented under it
        ct, cd, cv, cq = p["tot"], p["done"], p.get("dev", 0), p.get("qa", 0)
        yy = y + .45 + i * .5
        late = p.get("late")
        D.text(s, MX, yy - .03, 2.4, .4, [[(p["n"], {"size": 10.5, "light": False})],
                                          [(f"on Dev test environment by {p['due']}", {"size": 7.5, "color": RED if late else GREY})]], line=1.0)
        D.rect(s, bx, yy + .06, bw, .14, "E6E6E6")
        D.rect(s, bx, yy + .06, max(.001, bw * cd / max(1, ct)), .14, INK)
        if cv:
            D.rect(s, bx + bw * cd / max(1, ct), yy + .06, bw * cv / max(1, ct), .14, MID)
        if cq:
            D.rect(s, bx, yy + .06, bw * cq / max(1, ct), .14, "1E6B3A")
        D.text(s, bx + bw + .15, yy - .04, .7, .3, f"{round(100 * cd / max(1, ct))}%", size=12)
        D.text(s, bx + bw + .85, yy - .03, 2.2, .22, f"{cd} of {ct} developed", size=9, light=False)
        nb = bugs.get(p["n"], 0)
        D.text(s, bx + bw + 1.0, yy + .15, 2.1, .2, f"{cq} tested in QA, {nb} anomal{'y' if nb == 1 else 'ies'} raised", size=7.5, color=GREY)
        if notes.get(p["n"]):
            D.text(s, bx, yy + .22, bw + .75, .2, notes[p["n"]], size=6.8, color=GREY)
    D.text(s, MX, y + .45 + len(k["phases"]) * .5 - .05, 8, .25, [[("Bar: ", {"size": 7.5, "color": GREY}), ("developed", {"size": 7.5}), ("   in development", {"size": 7.5, "color": MID}),
                                           ("   tested in QA", {"size": 7.5, "color": "1E6B3A"}), ("   still to start", {"size": 7.5, "color": "A0A0A0"})]])
    if side:  # a scope without Jira tickets (the microservices): an estimate, said as such
        D.rect(s, rx, y, sw, H - .75 - y, "F2F2F2")
        D.text(s, rx + .25, y + .15, sw - .5, .25, side["title"], size=8, caps=True, track=2, light=False)
        D.text(s, rx + .25, y + .45, sw - .5, .9, f"{side['pct']}%", size=44)
        D.rect(s, rx + .25, y + 1.4, sw - .5, .04, "D9D9D9")
        D.rect(s, rx + .25, y + 1.4, (sw - .5) * side["pct"] / 100, .04, INK)
        D.text(s, rx + .25, y + 1.6, sw - .5, 1.2, side["text"], size=8.5, color=INK, line=1.15)


def k_upcoming(D, sl, ctx):
    """Vertical timeline of the coming days: a dot per date on a thin line, the date large, what happens, and what the
    date means (planned on, validation expected by...)."""
    s = D.slide()
    D.frame(s, sl.get("section", "Key dates"), sl.get("src", ""))
    D.title(s, sl.get("title", "Coming up"))
    items = sl["items"]; n = len(items)
    y0 = 2.05; step = min(.62, (H - 1.0 - y0) / max(1, n))
    lx = MX + 1.55
    D.line(s, lx + .06, y0 + .08, lx + .06, y0 + (n - 1) * step + .08, INK, .5)
    for i, it in enumerate(items):
        y = y0 + i * step
        hot = it.get("hot"); done = it.get("done")
        big = 12 if n <= 11 else 11
        col = MID if done else RED if hot else INK
        D.text(s, MX, y - .04, 1.35, .4, it["d"], size=big + 4, color=col, align="r")
        if done:  # done this week: an empty dot, the title struck through, then whether it came on time
            D.rect(s, lx, y + .02, .13, .13, WHITE, MID, .75, MSO_SHAPE.OVAL)
        else:
            D.rect(s, lx, y + .02, .13, .13, col, None, shape=MSO_SHAPE.OVAL)
        ow = 1.7 if any(i_.get("who") for i_ in items) else 0
        D.text(s, lx + .45, y - .03, W - MX - lx - .45 - ow, .5, [[(it["t"], {"size": big, "light": False, "color": col, "strike": bool(done)}),
                                                             ("   " + it.get("ctx", ""), {"size": 9, "color": RED if it.get("late") else GREY})]])
        if it.get("who"):
            D.text(s, W - MX - ow + .1, y - .01, ow - .1, .3, it["who"], size=9, color=MID if done else INK, light=False, align="r")


def k_roadmap(D, sl, ctx):
    """Black key-message slide: a large figure of days, one sentence, and a frise of the major milestones."""
    s = D.slide(dark=True)
    D.frame(s, sl.get("section", "Road to go-live"), sl.get("src", ""), dark=True)
    today = ctx["today"]
    tgt = dt.date.fromisoformat(sl["target"])
    D.text(s, MX, 1.25, 3.2, 1.6, str((tgt - today).days), size=96, color=WHITE)
    D.text(s, MX + 3.3, 1.75, 7, 1.0, sl["message"], size=22, color=WHITE)
    ms = sl["milestones"]
    a = dt.date.fromisoformat(sl["from"]); b = dt.date.fromisoformat(sl["to"])
    X = lambda d: MX + .1 + (W - 2 * MX - .4) * (d - a).days / max(1, (b - a).days)  # noqa: E731
    ly = 4.55
    D.line(s, MX, ly, W - MX, ly, WHITE, .5)
    tx = X(today)
    D.rect(s, tx - .06, ly - .06, .12, .12, WHITE, None, shape=MSO_SHAPE.OVAL)
    D.text(s, tx - .2, ly - .45, 1.5, .3, "Today", size=8, color=MID, caps=True, track=1.6)
    for i, m in enumerate(ms):
        d = dt.date.fromisoformat(m["d"]); x = X(d); lv = m.get("lv", "up" if i % 2 == 0 else "down")
        big = m.get("golive")
        r = .2 if big else .13
        D.rect(s, x - r / 2, ly - r / 2, r, r, WHITE if big else INK, WHITE, .75, MSO_SHAPE.OVAL)
        ty = {"up": ly - .85, "up2": ly - 1.55, "down": ly + .3, "down2": ly + 1.0}[lv]
        D.text(s, x - .9, ty, 1.8, .8, [[(d.strftime("%d/%m"), {"size": 12, "light": not big, "color": WHITE})],
                                       [(m["t"], {"size": 8, "color": "BFBFBF"})]], align="c", line=1.05)


def k_critical(D, sl, ctx):
    """Critical path to a go-live: one column per real milestone along a line, the date large, a state dot (green, orange,
    red; the go-live as a large black dot), the milestone and one sentence on what it takes to pass it."""
    s = D.slide()
    D.frame(s, sl.get("section", "Road to go-live"), sl.get("src", ""))
    D.title(s, sl["title"])
    COL = {"ok": "1E6B3A", "watch": "D69E2E", "risk": RED}
    if sl.get("countdown"):
        tgt = dt.date.fromisoformat(sl["countdown"])
        D.text(s, W - MX - 4, 1.2, 4, .5, [[(str((tgt - ctx["today"]).days), {"size": 26}), ("  days left", {"size": 10, "color": GREY})]], align="r")
    items = sl["items"]; n = len(items)
    cw = (W - 2 * MX) / n; ly = 3.45
    D.line(s, MX, ly, W - MX, ly, INK, .5)
    for i, it in enumerate(items):
        x = MX + i * cw
        gl = it.get("golive")
        D.text(s, x, 2.55, cw - .15, .6, it["d"], size=24, color=INK)
        r = .26 if gl else .18
        D.rect(s, x, ly - r / 2, r, r, INK if gl else COL[it["state"]], None, shape=MSO_SHAPE.OVAL)
        D.text(s, x, 3.75, cw - .2, .55, it["t"], size=12.5, light=False, line=1.05)
        D.text(s, x, 4.35, cw - .25, 2.0, it["note"], size=10, color=GREY, line=1.2)
    lg = [("ok", "On track"), ("watch", "To watch"), ("risk", "At risk")]
    for j, (k, lab) in enumerate(lg):
        xx = MX + j * 1.3
        D.rect(s, xx, H - 1.25, .13, .13, COL[k], None, shape=MSO_SHAPE.OVAL)
        D.text(s, xx + .2, H - 1.29, 1.1, .2, lab, size=7.5, color=GREY)


def k_houses(D, sl, ctx):
    """Which House goes live first: one tile per option (House logos, a state dot, what it means), then the reasons of
    the current choice in three tiles (product, technical, design), then a band with the risk raised and how it is
    covered, next to the open points."""
    s = D.slide()
    D.frame(s, sl.get("section", "Order of the Houses"), sl.get("src", ""))
    D.title(s, sl["title"])
    logos = Path(ctx["mdir"]) / "logos"; gx = .2; y0 = 1.85
    COL = {"ok": "1E6B3A", "watch": "D69E2E", "no": "8C8C8C"}
    opts = sl["options"]; n = len(opts); cw = (W - 2 * MX - (n - 1) * gx) / n; oh = 1.6
    for i, o in enumerate(opts):
        x = MX + i * (cw + gx); px = x + .22; iw = cw - .44; col = COL[o["state"]]
        if o["state"] == "ok":  # the current plan stands out: white tile, green frame
            D.rect(s, x, y0, cw, oh, WHITE, col, 1.5)
        else:
            D.rect(s, x, y0, cw, oh, "F2F2F2")
        D.text(s, px, y0 + .14, 1.2, .2, f"Option {i + 1}", size=7, caps=True, track=1.6, light=False, color=GREY)
        if o.get("tag"):  # status pill, top right
            pw = .25 + .065 * len(o["tag"])
            D.rect(s, x + cw - .22 - pw, y0 + .12, pw, .2, col, None, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
            D.text(s, x + cw - .22 - pw, y0 + .12, pw, .2, o["tag"], size=7, color=WHITE, light=False, align="c", anchor="m")
        lx = px
        for h in o["houses"]:
            lp = logos / f"{h}.png"
            if lp.exists():
                from PIL import Image
                a_, b_ = Image.open(lp).size
                ww = min(1.15, .15 * a_ / b_); hh = ww * b_ / a_
                s.shapes.add_picture(str(lp), I(lx), I(y0 + .45 + (.15 - hh) / 2), I(ww), I(hh)); lx += ww + .25
        D.text(s, px, y0 + .7, iw, .25, o["h"], size=11, light=False)
        if o.get("seq"):
            D.text(s, px, y0 + .98, iw, .22, o["seq"], size=8.3, light=False)
        D.text(s, px, y0 + (1.2 if o.get("seq") else .98), iw, .5, o["t"], size=8, color=GREY, line=1.1)
    y1 = y0 + oh + .15; rs = sl["reasons"]; rw = (W - 2 * MX - (len(rs) - 1) * gx) / len(rs); rh = 1.75
    for i, (h, pts) in enumerate(rs):
        x = MX + i * (rw + gx); px = x + .25; iw = rw - .5
        D.rect(s, x, y1, rw, rh, "F2F2F2")
        D.text(s, px, y1 + .18, iw, .22, h, size=7.5, caps=True, track=1.6, light=False)
        y = y1 + .45
        for pt in pts:
            D.rect(s, px, y + .07, .07, .07, INK, None, shape=MSO_SHAPE.OVAL)
            D.text(s, px + .17, y, iw - .17, .5, pt, size=8.4, line=1.08)
            y += .1 + .145 * max(1, -(-len(pt) // int((iw - .17) * 21)))
    y2 = y1 + rh + .15; bh = H - .75 - y2; lw = (W - 2 * MX) * .64
    D.rect(s, MX, y2, lw, bh, "F2F2F2")
    D.text(s, MX + .25, y2 + .15, 4, .2, sl.get("risk_h", "Analysis"), size=7, caps=True, track=1.4, light=False, color=GREY)
    D.text(s, MX + .25, y2 + .36, lw - .5, bh - .4, [[(c_, {"size": 8.6})] for c_ in ([sl["risk"]] if isinstance(sl["risk"], str) else sl["risk"])], line=1.15)
    x = MX + lw + gx; ow = W - MX - x
    D.rect(s, x, y2, ow, bh, "E4E4E4")
    D.text(s, x + .25, y2 + .15, 2.5, .2, "Open points", size=7, caps=True, track=1.4, light=False, color=GREY)
    D.text(s, x + .25, y2 + .36, ow - .5, bh - .4, [[(q, {"size": 8.6})] for q in sl["open"]], line=1.2)


def k_build_phases(D, sl, ctx):
    """Build progress on the model of « Where each House stands on the design »: one card per phase with its sprint, an
    overall progress line (development and QA together) in the header, then two columns of elements, each with a
    pictogram, a pastille, the state and its date: on the left the build (development, QA with anomalies), on the right
    the milestones (Dev test, demo, UAT training, STG Live). Green done or confirmed, orange in progress, grey to come."""
    s = D.slide()
    k = DS.kpi_data({"part": "build"}, ctx["mdir"], "en")
    snap = dt.date.fromisoformat(k["day"]).strftime("%d/%m")
    D.frame(s, "Build", f"Jira KORE, snapshot of {snap}")
    D.title(s, sl.get("title", "Build progress"))
    meta = sl.get("phases", {}); bugs = sl.get("bugs", {})
    GREEN, ORANGE, GREYD = "1E6B3A", "D98E04", "A6A6A6"
    gx, gy = .3, .25; cw = (W - 2 * MX - gx) / 2; top = 1.7
    band = sl.get("band")
    okta = sl.get("okta")
    bh = 1.05 if okta else (.5 if band else 0)
    ch = (H - .65 - top - gy - bh) / 2

    def dot(x, y, col):
        if col == GREEN:
            _check(D, s, x, y + .01)
        else:
            D.rect(s, x + .02, y + .03, .13, .13, col, None, shape=MSO_SHAPE.OVAL)

    def status(sx, y, col, st):
        dot(sx, y, col)
        D.text(s, sx + .21, y - .03, 2.0, .22, st, size=8.5, light=False, color={GREEN: GREEN, ORANGE: "B87700"}.get(col, GREY))

    def bar_row(x, y, w, icon, lab, col, st, pct):
        """build element, as on the design slide: pictogram and name, then status, and under it the bar with its percentage"""
        icon(D, s, x, y)
        D.text(s, x + .33, y - .01, .75, .22, lab, size=6.8, color=GREY)
        sx = x + 1.05; sw = w - 1.05
        status(sx, y, col, st)
        bw_ = sw - .21 - .45
        D.rect(s, sx + .21, y + .25, bw_, .05, "EDEDED")
        D.rect(s, sx + .21, y + .25, max(.02, bw_ * pct / 100), .05, GREEN if pct == 100 else INK)
        D.text(s, sx + .21 + bw_ + .05, y + .14, .4, .2, f"{pct}%", size=7.5, light=False, align="r")

    def mile_row(x, y, w, lab, col, st, sub):
        """milestone, as on the design slide: environment pictogram and name, status, and under it the date"""
        _icon_deploy(D, s, x, y)
        D.text(s, x + .33, y - .01, .75, .22, lab, size=6.8, color=GREY)
        sx = x + 1.05
        status(sx, y, col, st)
        D.text(s, sx + .21, y + .17, w - 1.3, .2, _dated(sub, 7))

    def phase_rows(p, m):
        """per phase: overall %, development and QA (colour, state, %), Dev test and STG Live milestones"""
        ct, cd, cq = p["tot"], p["done"], p.get("qa", 0)
        if m.get("dev_done"):
            cd = ct
        pd = round(100 * cd / max(1, ct)); pq = m.get("qa_pct", round(100 * cq / max(1, ct)))
        ov = round(((100 * cd / max(1, ct)) + m.get("qa_pct", 100 * cq / max(1, ct))) / 2)
        dcol = GREEN if pd == 100 else ORANGE if cd or p.get("dev") else GREYD
        qcol = GREEN if pq == 100 else ORANGE if pq else GREYD
        lab = {GREEN: "Done", ORANGE: "In progress"}
        if m.get("on_devtest"):
            dv = (GREEN, "Available", f"Since {m['on_devtest']}.")
        elif m.get("soon"):
            dv = (ORANGE, "In progress", f"Planned on {p['due']}.")
        else:
            dv = (GREYD, "To do", f"Planned on {p['due']}.")
        return {"ov": ov, "dev": (dcol, lab.get(dcol, "To do"), pd), "qa": (qcol, m.get("qa_label") or lab.get(qcol, "To do"), pq),
                "devtest": dv, "stg": (GREYD, "To do", f"Planned on {m.get('stg', 'a date to define')}.")}

    def cell_bar(sx, y, w, col, st, pct):
        status(sx, y, col, st)
        bw_ = w - .21 - .45
        D.rect(s, sx + .21, y + .25, bw_, .05, "EDEDED")
        D.rect(s, sx + .21, y + .25, max(.02, bw_ * pct / 100), .05, GREEN if pct == 100 else INK)
        D.text(s, sx + .21 + bw_ + .05, y + .14, .4, .2, f"{pct}%", size=7.5, light=False, align="r")

    def cell_mile(sx, y, w, col, st, sub):
        status(sx, y, col, st)
        D.text(s, sx + .21, y + .17, w - .21, .2, _dated(sub, 7))

    def overall(x, y, w, ov):
        D.text(s, x, y - .02, .7, .2, "Overall", size=6, caps=True, track=1, color=GREY)
        bw_ = w - .7 - .45
        D.rect(s, x + .7, y + .05, bw_, .06, "EDEDED")
        D.rect(s, x + .7, y + .05, max(.02, bw_ * ov / 100), .06, GREEN if ov == 100 else INK)
        D.text(s, x + w - .45, y - .04, .45, .22, f"{ov}%", size=9, align="r")

    layout = sl.get("layout")
    phases4 = [(p, meta.get(p["n"], {})) for p in k["phases"][:4]]
    rows_def = [("Build", [("dev", "Development", _icon_blocks, "bar"), ("qa", "QA", _icon_doc, "bar")]),
                ("Milestones", [("devtest", "On Dev test", _icon_deploy, "mile"), ("stg", "On STG Live", _icon_deploy, "mile")])]
    bottom = H - .65 - bh
    if layout == "columns":  # one column per phase, build then milestones stacked
        g = .2; cw4 = (W - 2 * MX - 3 * g) / 4
        for i, (p, m) in enumerate(phases4):
            r = phase_rows(p, m)
            x = MX + i * (cw4 + g); y = top; ix = x + .18; iw = cw4 - .36
            D.rect(s, x, y, cw4, bottom - top - .1, None, LINE, .75)
            D.text(s, ix, y + .12, iw, .35, [[(m.get("name", p["n"]), {"size": 14, "light": False}), ("   " + m.get("sprint", ""), {"size": 8, "color": GREY})]])
            D.text(s, ix, y + .48, iw, .32, m.get("scope", ""), size=6.5, color=GREY, line=1.05)
            overall(ix, y + .86, iw, r["ov"])
            yy = y + 1.12
            for sec, items_ in rows_def:
                D.line(s, ix, yy, ix + iw, yy, INK, .5)
                D.text(s, ix, yy + .07, iw, .22, sec, size=7, caps=True, track=2, light=False)
                yy += .34
                for j, (key, lab, ic, kind) in enumerate(items_):
                    if j % 2 == 0:
                        D.rect(s, ix - .06, yy - .08, iw + .12, .48, "F3F3F3")
                    ic(D, s, ix, yy)
                    D.text(s, ix + .32, yy - .01, .72, .22, lab, size=6.3, color=GREY)
                    (cell_bar if kind == "bar" else cell_mile)(ix + 1.0, yy, iw - 1.0, *r[key])
                    yy += .5
                yy += .06
    elif layout == "matrix":  # phases as columns, the build and milestone steps as rows
        lw = 2.0; g = .15; cw4 = (W - 2 * MX - lw - 4 * g) / 4; y = top
        for i, (p, m) in enumerate(phases4):
            r = phase_rows(p, m); x = MX + lw + g + i * (cw4 + g)
            D.text(s, x, y, cw4, .35, [[(m.get("name", p["n"]), {"size": 14, "light": False}), ("   " + m.get("sprint", ""), {"size": 8, "color": GREY})]])
            D.text(s, x, y + .36, cw4, .32, m.get("scope", ""), size=6.5, color=GREY, line=1.05)
            overall(x, y + .74, cw4, r["ov"])
        D.text(s, MX, y + .72, lw, .22, "Development and QA together.", size=6, color=GREY)
        yy = y + 1.02
        rh = min(.5, (bottom - yy - 2 * .34 - .1) / 4)
        for sec, items_ in rows_def:
            D.line(s, MX, yy, W - MX, yy, INK, .5)
            D.text(s, MX, yy + .07, W - 2 * MX, .22, sec, size=7.5, caps=True, track=2, light=False)
            yy += .34
            for j, (key, lab, ic, kind) in enumerate(items_):
                if j % 2 == 0:
                    D.rect(s, MX, yy - .08, W - 2 * MX, rh, "F3F3F3")
                ic(D, s, MX + .05, yy)
                D.text(s, MX + .4, yy - .01, lw - .4, .22, lab, size=7, color=GREY)
                for i, (p, m) in enumerate(phases4):
                    (cell_bar if kind == "bar" else cell_mile)(MX + lw + g + i * (cw4 + g), yy, cw4 - .1, *phase_rows(p, m)[key])
                yy += rh
    for i, p in enumerate(k["phases"][:4] if not layout else []):
        m = meta.get(p["n"], {})
        x = MX + (i % 2) * (cw + gx); y = top + (i // 2) * (ch + gy)
        D.rect(s, x, y, cw, ch, None, LINE, .75)
        D.text(s, x + .3, y + .14, 3, .4, [[(m.get("name", p["n"]), {"size": 15, "light": False}), ("   " + m.get("sprint", ""), {"size": 9, "color": GREY})]])
        ct, cd, cq = p["tot"], p["done"], p.get("qa", 0)
        if m.get("dev_done"):  # development finished and delivered on Dev test, whatever Jira still shows
            cd = ct
        ov = round(((100 * cd / max(1, ct)) + m.get("qa_pct", 100 * cq / max(1, ct))) / 2)
        bx = x + cw - 3.25
        D.text(s, bx, y + .12, 1.3, .2, "Overall", size=6, caps=True, track=1, color=GREY)
        D.rect(s, bx + 1.3, y + .19, 1.1, .06, "EDEDED")
        D.rect(s, bx + 1.3, y + .19, max(.02, 1.1 * ov / 100), .06, GREEN if ov == 100 else INK)
        D.text(s, bx + 2.4, y + .1, .5, .22, f"{ov}%", size=9, align="r")
        D.text(s, bx, y + .3, 2.9, .2, "Development and QA together, ticket by ticket.", size=6, color=GREY)
        D.line(s, x + .3, y + .55, x + cw - .3, y + .55, INK, .5)
        lw = (cw - .6 - .3) / 2
        lx, rx = x + .3, x + .3 + lw + .3; ly = y + .63
        D.text(s, lx, ly, lw, .25, [[("Build   ", {"size": 8, "caps": True, "track": 2, "light": False}), (m.get("scope", ""), {"size": 7.5, "color": GREY})]])
        D.text(s, rx, ly, lw, .25, "Milestones", size=8, caps=True, track=2, light=False)
        D.line(s, lx + lw + .15, ly, lx + lw + .15, y + ch - .15, "EDEDED", .5)
        pd = round(100 * cd / max(1, ct)); pq = m.get("qa_pct", round(100 * cq / max(1, ct)))
        dcol = GREEN if pd == 100 else ORANGE if cd or p.get("dev") else GREYD
        qcol = GREEN if pq == 100 else ORANGE if pq else GREYD
        lab = {GREEN: "Done", ORANGE: "In progress"}
        r1, r2 = ly + .42, ly + .95
        BAND = "F3F3F3"  # alternating rows: build column grey then white, milestones column white then grey
        D.rect(s, lx - .08, r1 - .1, lw + .1, .5, BAND)
        D.rect(s, rx - .08, r2 - .1, lw + .1, .5, BAND)
        bar_row(lx, r1, lw, _icon_blocks, "Development", dcol, lab.get(dcol, "To do"), pd)
        bar_row(lx, r2, lw, _icon_doc, "QA", qcol, m.get("qa_label") or lab.get(qcol, "To do"), pq)
        if m.get("on_devtest"):
            mile_row(rx, r1, lw, "On Dev test", GREEN, "Available", f"Since {m['on_devtest']}.")
        elif m.get("soon"):
            mile_row(rx, r1, lw, "On Dev test", ORANGE, "In progress", f"Planned on {p['due']}.")
        else:
            mile_row(rx, r1, lw, "On Dev test", GREYD, "To do", f"Planned on {p['due']}.")
        mile_row(rx, r2, lw, "On STG Live", GREYD, "To do", f"Planned on {m.get('stg', 'a date to define')}.")
    if okta:  # Okta per House: configuration milestones, not progress
        by = H - .65 - bh + .12
        D.line(s, MX, by, W - MX, by, "D98E04", .75)
        D.text(s, MX, by + .1, 4, .22, okta.get("label", "Okta on Dev test"), size=8, caps=True, track=2, light=False, color="B87700")
        D.text(s, MX, by + .34, 5.3, .5, okta["text"], size=13, light=False, line=1.1)
        if okta.get("sub"):
            D.text(s, MX, by + .64, 4.75, .35, okta["sub"], size=8, color=GREY, line=1.05)
        if okta.get("warn"):  # a blocking point on top of Okta, in red
            D.text(s, MX, by + .62, 5.4, .35, okta["warn"], size=8, light=False, color=RED, line=1.1)
        logos = Path(ctx["mdir"]) / "logos"
        from PIL import Image
        hx = MX + (5.0 if any(h_.get("rows") for h_ in okta["houses"]) else 5.7); hw = (W - MX - hx) / len(okta["houses"])
        for j, h_ in enumerate(okta["houses"]):
            x = hx + j * hw
            lp = logos / f"{h_['h']}.png"
            if lp.exists():
                iw, ih = Image.open(lp).size
                ww = min(hw - .2, .14 * iw / ih)
                s.shapes.add_picture(str(lp), I(x), I(by + .14), I(ww), I(ww * ih / iw))
            if h_.get("rows"):  # one line per dependency (Okta, microservices): name, pastille, state with its date
                for j, (lab, st, txt) in enumerate(h_["rows"]):
                    ry = by + .42 + j * .25
                    col = {"done": GREEN, "tbc": ORANGE, "late": RED}.get(st, GREYD)
                    D.text(s, x, ry - .01, .6, .2, lab, size=6.3, color=GREY)
                    dot(x + .6, ry, col)
                    D.text(s, x + .81, ry - .02, hw - .84, .22, _dated(txt, 7.5, {GREEN: GREEN, ORANGE: "B87700", RED: RED}.get(col, INK)))
                continue
            col = {"done": GREEN, "tbc": ORANGE}.get(h_["st"], GREYD)
            dot(x, by + .45, col)
            D.text(s, x + .21, by + .42, hw - .3, .22, h_["lab"], size=8.5, light=False, color={GREEN: GREEN, ORANGE: "B87700"}.get(col, GREY))
            D.text(s, x + .21, by + .62, hw - .3, .2, h_["sub"], size=6.8, light=False)
    elif band:
        by = H - .65 - .45
        D.line(s, MX, by, W - MX, by, "D98E04", .75)
        D.text(s, MX, by + .1, 1.6, .25, band[0], size=8, caps=True, track=2, light=False, color="B87700")
        D.text(s, MX + 1.7, by + .08, W - 2 * MX - 1.7, .35, band[1], size=8.5, line=1.15)


def _icon_deploy(D, s, x, y, col=INK):
    """pictogram for an environment delivery: a window with an upward arrow"""
    D.rect(s, x, y, .26, .19, None, col, .75, MSO_SHAPE.ROUNDED_RECTANGLE)
    D.line(s, x, y + .05, x + .26, y + .05, col, .75)
    D.line(s, x + .13, y + .08, x + .13, y + .17, col, .9)
    D.line(s, x + .09, y + .115, x + .13, y + .08, col, .9)
    D.line(s, x + .17, y + .115, x + .13, y + .08, col, .9)


def _icon_flag(D, s, x, y, col=INK):
    """pictogram for a go-live: a flag"""
    D.line(s, x + .05, y - .02, x + .05, y + .21, col, .9)
    D.rect(s, x + .05, y - .02, .17, .11, None, col, .75)


def k_house_agenda(D, sl, ctx):
    """Demos, trainings, UAT and go-lives in three cards: « All Houses » for the sessions held together (demos), then
    one card per pair of Houses that share their trainings, with both logos. One element per line, as on the build
    slide: pictogram, date in bold with its time, session, what it covers; green check = invitation sent, grey = planned."""
    s = D.slide()
    D.frame(s, sl.get("section", "Demos and trainings"), sl.get("src", ""))
    D.title(s, sl["title"])
    logos = Path(ctx["mdir"]) / "logos"
    groups = sl["groups"]; n = len(groups)
    gx = .3; cw = (W - 2 * MX - gx * (n - 1)) / n; top = 1.7
    band = sl.get("band")
    ch = H - .65 - top - (.6 if band else .1)
    ICON = {"demo": _icon_play, "training": _icon_people, "uat": _icon_screen, "golive": _icon_flag}
    from PIL import Image
    for k, g in enumerate(groups):
        x = MX + k * (cw + gx); y = top
        D.rect(s, x, y, cw, ch, None, LINE, .75)
        if g.get("logos"):
            lx = x + .3
            for h_ in g["logos"]:
                lp = logos / f"{h_}.png"
                if lp.exists():
                    iw, ih = Image.open(lp).size
                    ww = min(1.45, .17 * iw / ih)
                    s.shapes.add_picture(str(lp), I(lx), I(y + .22), I(ww), I(ww * ih / iw))
                    lx += ww + .25
        else:
            D.text(s, x + .3, y + .14, cw - .6, .35, g["title"], size=15, light=False)
        if g.get("sub"):
            D.text(s, x + .3, y + .5, cw - .6, .22, g["sub"], size=7, color=GREY)
        D.line(s, x + .3, y + .78, x + cw - .3, y + .78, INK, .5)
        rows = g["rows"]
        rh = min(.66, (ch - .95) / max(1, len(rows)))
        ry = y + .95 - rh
        for r_, it in enumerate(rows):
            ry += rh + ((.07 + .085 * -(-len(rows[r_ - 1]["warn"]) // int((cw - 1.1) * 14.5))) if r_ and rows[r_ - 1].get("warn") else 0)  # room for the red stake of the row above
            ICON[it["k"]](D, s, x + .3, ry + .02)
            D.text(s, x + .72, ry - .04, cw - 1.3, .25, it["t"], size=9.5, light=False, color=INK)
            D.text(s, x + .72, ry + .19, cw - 1.3, .22, [[(it["d"], {"size": 8.5, "light": False, "bold": True}), ((", " + it["h"]) if it.get("h") else "", {"size": 8.5, "color": INK})]])
            if it.get("sub"):
                D.text(s, x + .72, ry + .36, cw - 1.1, .22, it["sub"], size=7, color=GREY)
            if it.get("warn"):  # the stake of this session, in red under it
                D.text(s, x + .72, ry + .54, cw - 1.1, .4, it["warn"], size=7, color=RED, light=False, line=1.05)
            if it.get("st") == "done":
                _check(D, s, x + cw - .5, ry + .0)
            elif it.get("st") == "planned":
                D.rect(s, x + cw - .48, ry + .02, .13, .13, "A6A6A6", None, shape=MSO_SHAPE.OVAL)
    if band:
        by = H - .65 - .45
        D.line(s, MX, by, W - MX, by, INK, .5)
        D.text(s, MX, by + .1, 1.6, .25, band[0], size=8, caps=True, track=2, light=False)
        D.text(s, MX + 1.7, by + .08, W - 2 * MX - 1.7, .35, band[1], size=8.5, line=1.15)


def k_validation_grid(D, sl, ctx):
    """What each House has validated: one row per House (logo), one column per element to validate; a dot per cell,
    full = validated, half = presented or awaiting validation, empty = not validated yet; a short line under each dot.
    The count of validated cells is given large on the right of the title, a band says what it means."""
    s = D.slide()
    D.frame(s, sl.get("section", "Validations"), sl.get("src", ""))
    D.title(s, sl["title"])
    cols, rows = sl["cols"], sl["rows"]
    n_ok = sum(1 for r in rows for c in r["cells"] if c[0] == "ok"); n_all = sum(len(r["cells"]) for r in rows)
    D.text(s, W - MX - 3.2, 1.05, 3.2, .6, [[(f"{n_ok}", {"size": 30, "color": RED}), (f"  of {n_all}", {"size": 14, "color": GREY})]], align="r")
    D.text(s, W - MX - 3.2, 1.62, 3.2, .2, sl.get("count_label", "elements validated by the Houses"), size=7, caps=True, track=1.4, color=GREY, align="r")
    logos = Path(ctx["mdir"]) / "logos"
    from PIL import Image
    x0 = MX + 1.95; cw = (W - MX - x0) / len(cols); y0 = 2.05
    band = sl.get("band")
    rh = min(1.0, (H - .75 - (y0 + .5) - (.6 if band else .1)) / len(rows))
    for j, c in enumerate(cols):
        D.text(s, x0 + j * cw, y0, cw - .1, .32, c, size=7.5, caps=True, track=1.4, light=False, line=1.05)
    D.line(s, MX, y0 + .4, W - MX, y0 + .4, INK, .5)
    for i, r in enumerate(rows):
        y = y0 + .55 + i * rh
        lp = logos / f"{r['h']}.png"
        if lp.exists():
            iw, ih = Image.open(lp).size
            ww = min(1.6, .17 * iw / ih)
            s.shapes.add_picture(str(lp), I(MX), I(y + .1), I(ww), I(ww * ih / iw))
        for j, (k, txt) in enumerate(r["cells"]):
            cx = x0 + j * cw
            if k == "ok":
                D.rect(s, cx, y + .1, .2, .2, "1E6B3A", None, shape=MSO_SHAPE.OVAL)
            elif k == "wait":
                D.rect(s, cx, y + .1, .2, .2, None, "D98E04", .9, MSO_SHAPE.OVAL); D.rect(s, cx, y + .1, .1, .2, "D98E04", None)
            else:
                D.rect(s, cx, y + .1, .2, .2, None, MID, .75, MSO_SHAPE.OVAL)
            lab = {"ok": "Validated", "wait": "Not validated yet"}.get(k, "Not validated")
            D.text(s, cx + .3, y + .04, cw - .38, .25, lab, size=8.5, light=False, color={"ok": "1E6B3A", "wait": "B87700"}.get(k, GREY))
            D.text(s, cx + .3, y + .25, cw - .38, rh - .3, _dated(txt, 6.8, GREY) if txt else "", line=1.05)
        D.line(s, MX, y + rh - .08, W - MX, y + rh - .08, LINE, .5)
    if band:
        by = H - .65 - .5
        D.line(s, MX, by, W - MX, by, RED, .75)
        D.text(s, MX, by + .1, 1.3, .25, band[0], size=8, caps=True, track=2, light=False, color=RED)
        D.text(s, MX + 1.4, by + .07, W - 2 * MX - 1.4, .4, band[1], size=10, light=False, line=1.1)


def k_divider(D, sl, ctx):
    """Section divider (before the appendix): black slide, the section name large."""
    s = D.slide(dark=True)
    br = Path(ctx["mdir"]) / "brand"
    if sl.get("brand") and (br / "kering_divider.jpg").exists():  # Kering charter: grey panel left, photo right
        D.rect(s, 0, 0, 4.514, H, "F2F2F2")
        s.shapes.add_picture(str(br / "kering_divider.jpg"), I(4.514), 0, I(W - 4.514), I(H))
        D.text(s, 0, 3.4, 4.514, .7, [[(sl.get("title", "Appendix"), {"size": 36, "font": "Montserrat Light", "caps": True})]], color=INK, align="c")
        return
    D.text(s, MX, 3.2, 11, 1.2, sl.get("title", "Appendix"), size=54, color=WHITE, track=4)
    if sl.get("client"):
        D.text(s, MX, 1.2, 8, .8, sl["client"], size=30, color=WHITE, track=14, light=False)
    D.text(s, W - MX - 1, H - .45, 1, .25, f"{D.n:02d}", size=7, color=MID, align="r", track=2.4)


def k_decisions(D, sl, ctx):
    """Latest decisions: a number in thin figures, the date with its context, the decision in one sentence."""
    s = D.slide()
    D.frame(s, "Decisions", sl.get("src", ""))
    D.title(s, sl.get("title", "Latest decisions"))
    items = sl["items"]; ncol = 2; gx = .6
    cw = (W - 2 * MX - gx) / ncol; rows = -(-len(items) // ncol); rh = min(1.15, (H - 1.1 - 2.05) / max(1, rows))
    for k, it in enumerate(items):
        x = MX + (k % ncol) * (cw + gx); y = 2.05 + (k // ncol) * rh
        D.line(s, x, y, x + cw, y, LINE, .5)
        D.text(s, x, y + .12, .7, .6, f"{k + 1:02d}", size=20, color=MID)
        D.text(s, x + .75, y + .12, cw - .75, rh - .15, [[("Decided on " + it["d"], {"size": 8, "color": GREY, "caps": True, "track": 1.4})],
                                                        [(it["t"], {"size": 11})]], line=1.15)


def k_slips(D, sl, ctx):
    """Slipped actions as flat-colour tiles: the state at the top right, the action, the planned date struck through and
    the new date large, why it moved, then the owner in a pastille in a darker band at the bottom."""
    s = D.slide()
    D.frame(s, "Actions to watch", sl.get("src", ""))
    D.title(s, sl.get("title", "What has slipped"))
    items = sl["items"]; n = len(items); gx = .2
    cw = (W - 2 * MX - (n - 1) * gx) / max(1, n); y = 1.95; th = H - .75 - y
    ST = {"done": ("1E6B3A", "F2F2F2"), "validated": ("1E6B3A", "F2F2F2"), "in progress": ("D69E2E", "F2F2F2"), "to do": (MID, "F2F2F2")}
    for k, it in enumerate(items):
        x = MX + k * (cw + gx); px = x + .25; iw = cw - .5
        dot, fill = ST.get(it.get("status", "").lower(), (MID, "F2F2F2"))
        D.rect(s, x, y, cw, th, fill)
        D.rect(s, px, y + .22, .13, .13, dot, None, shape=MSO_SHAPE.OVAL)
        D.text(s, px + .2, y + .17, iw, .22, it.get("status", ""), size=7, caps=True, track=1.4, light=False, color=dot)
        D.text(s, px, y + .55, iw, .9, it["t"], size=12, light=False, line=1.1)
        tb = D.text(s, px, y + 1.55, iw, .25, "Planned by " + it["from"], size=8.5, color=GREY)
        for r in tb.text_frame.paragraphs[0].runs:
            r.font._rPr.set("strike", "sngStrike")
        D.text(s, px, y + 1.8, iw, .7, it["to"], size=34)
        D.text(s, px, y + 2.6, iw, 1.2, it.get("ctx", ""), size=8.5, color=INK, line=1.15)
        by = y + th - .62
        D.rect(s, x, by, cw, .62, "E4E4E4" if fill == "F2F2F2" else "EFCFCB")
        nm = it["owner"]; ini = "".join(w[0] for w in nm.split()[:2]).upper()
        D.rect(s, px, by + .15, .32, .32, INK, None, shape=MSO_SHAPE.OVAL)
        D.text(s, px, by + .15, .32, .32, ini, size=7.5, color=WHITE, light=False, align="c", anchor="m")
        D.text(s, px + .42, by + .12, iw - .42, .4, [[(nm, {"size": 9.5, "light": False})], [("Owner", {"size": 7, "color": GREY})]], line=1.05)


def k_design_cards(D, sl, ctx):
    """One card per House (2 x 2, same layout to compare): a header with the count of validated steps, then one row
    per deliverable with a 4-stage track: in progress, presented, in correction, validated. The current stage is the
    last filled dot, named on the right with its date and what the date means."""
    s = D.slide()
    D.frame(s, "Design", sl.get("src", "Actions file"))
    D.text(s, MX, 1.0, W - 2 * MX, .6, sl.get("title", "Where each House stands on the design"), size=22)
    spec = sl["from_design"]; mdir = ctx["mdir"]; today = ctx["today"]
    items = DS.deliv_by_id(mdir)
    STAGES = ["In progress", "Presented", "In correction", "Validated"]
    stage_of = {"to_do": 0, "to_present": 0, "in_progress": 0, "design_done": 1, "presented": 1, "in_correction": 2,
                "partially_validated": 2, "done": 3, "validated": 3, "components_available": 3}
    rows_lab = ["Flows", "Lot 1 mockups", "Lot 1 components", "Lot 2 mockups", "Lot 2 components", "Specifications"]

    def as_date(v):
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})", str(v or "").strip())
        if not m:
            return None
        c = [dt.date(y, int(m.group(2)), int(m.group(1))) for y in (today.year - 1, today.year, today.year + 1)]
        return min(c, key=lambda d: abs((d - today).days))
    flows = next((e for e in spec.get("extra", []) if e.get("pos") == "first"), {"cells": {}})
    names = spec.get("names", {})
    gx, gy = .3, .25
    cw = (W - 2 * MX - gx) / 2; top = 1.7; ch = (H - .65 - top - gy) / 2
    step = .62
    for k, (house, ids) in enumerate(spec["houses"].items()):
        x = MX + (k % 2) * (cw + gx); y = top + (k // 2) * (ch + gy)
        D.rect(s, x, y, cw, ch, None, LINE, .75)
        rows = []
        fc = flows["cells"].get(house, {}); ft = fc.get("t", "")
        fd = re.search(r"(\d{1,2}/\d{1,2})", ft)
        rows.append((3 if fc.get("tag") == "ok" else 1 if ft else 0, fd.group(1) if fd else "", "flows"))
        for n, aid in enumerate(ids[:5]):
            it = items.get(aid) or {}
            raw = str(it.get("revised") or it.get("due") or "")
            rows.append((stage_of.get(it.get("status"), 0), raw if as_date(raw) else "", "comp" if n in (1, 3) else "spec" if n == 4 else "mock"))
        nval = sum(1 for r in rows if r[0] == 3)
        D.text(s, x + .25, y + .15, cw - 3, .4, names.get(house, house), size=15, light=False)
        D.text(s, x + cw - 2.75, y + .17, 2.5, .4, [[(f"{nval}", {"size": 15}), (f" / {len(rows)} validated", {"size": 8, "color": GREY})]], align="r")
        D.line(s, x + .25, y + .58, x + cw - .25, y + .58, INK, .5)
        tx = x + 1.55
        for j, st in enumerate(STAGES):  # stage names above the dots
            D.text(s, tx + j * step - .3, y + .66, .72, .2, st, size=5.5, caps=True, track=.6, color=GREY, align="c")
        rh = (ch - 1.0) / len(rows)
        for i, (stg, raw, typ) in enumerate(rows):
            ry = y + .92 + i * rh
            d = as_date(raw); late = bool(d and d < today and stg < 3)
            col = RED if late else INK
            D.text(s, x + .25, ry - .04, 1.3, .25, rows_lab[i], size=8.5)
            D.line(s, tx + .06, ry + .06, tx + .06 + 3 * step, ry + .06, LINE, .75)
            if stg:
                D.line(s, tx + .06, ry + .06, tx + .06 + stg * step, ry + .06, col, 1.25)
            for j in range(4):
                cx = tx + j * step
                if j <= stg:
                    D.rect(s, cx, ry, .12, .12, col, None, shape=MSO_SHAPE.OVAL)
                else:
                    D.rect(s, cx, ry, .12, .12, "FFFFFF", MID, .75, MSO_SHAPE.OVAL)
            if stg == 3:
                when = "in Figma" if typ == "comp" else ""
            elif not raw:
                when = "date to define"
            elif stg in (1, 2):
                when = f"validation by {raw}"
            elif typ == "comp":
                when = f"in Figma by {raw}"
            elif typ == "spec":
                when = f"presented by {raw}"
            else:
                when = f"presented by {raw}"
            if late:
                when += ", late"
            D.text(s, tx + 3 * step + .35, ry - .05, cw - (tx - x) - 3 * step - .55, .25,
                   [[(STAGES[stg], {"size": 8.5, "light": False, "color": col if stg else GREY}), (("  " + when) if when else "", {"size": 7.5, "color": RED if late else GREY})]])


def k_decisions_big(D, sl, ctx):
    """Key decisions, 4 or 5 at most, on a black slide: on the left the date and who carries it, on the right the
    decision as a large headline with one line of detail."""
    s = D.slide(dark=True)
    D.frame(s, "Decisions", sl.get("src", ""), dark=True)
    D.text(s, MX, 1.0, W - 2 * MX, .6, sl.get("title", "What we decided"), size=22, color=WHITE)
    items = sl["items"][:5]; n = len(items)
    top = 1.95; rh = (H - .7 - top) / n
    for k, it in enumerate(items):
        y = top + k * rh
        D.line(s, MX, y, W - MX, y, "3A3A3A", .5)
        D.text(s, MX, y + .18, 2.4, .5, it["d"], size=24, color=WHITE)
        D.text(s, MX, y + .62, 2.4, .3, "Decided on", size=7, caps=True, track=1.6, color=MID)
        hy = y + .14
        if it.get("who"):  # the stake first, in red capitals, so that the reader sees what is at play
            D.text(s, MX + 2.9, y + .14, 4, .25, it["who"], size=8, caps=True, track=1.8, light=False, color="E06A5F")
            hy = y + .36
        D.text(s, MX + 2.9, hy, W - 2 * MX - 2.9, rh - .4,
               [[(it["t"], {"size": 20, "color": WHITE})], [(it.get("why", ""), {"size": 10, "color": MID})]], line=1.05)


def k_design_status(D, sl, ctx):
    """One card per House: one row per deliverable with a coloured status label (validated in green, presented,
    in correction, in progress), the delay in working days against the planned date, and the latest date in large
    with what it means (validation by, in Figma by...)."""
    s = D.slide()
    D.frame(s, "Design", sl.get("src", "Actions file"))
    D.text(s, MX, 1.0, W - 2 * MX, .6, sl.get("title", "Where each House stands on the design"), size=22)
    spec = sl["from_design"]; mdir = ctx["mdir"]; today = ctx["today"]
    items = DS.deliv_by_id(mdir)
    ST = {"ok": ("Validated", "E3F1E7", "1E6B3A"), "pres": ("Presented", "E7EEF8", "1F4E8C"),
          "corr": ("In correction", "FBF0DC", "8A5A00"), "prog": ("In progress", "EFEFEF", "555555"),
          "fig": ("In Figma", "E3F1E7", "1E6B3A")}
    kind_of = {"done": "ok", "validated": "ok", "components_available": "fig", "presented": "pres", "design_done": "pres",
               "in_correction": "corr", "partially_validated": "corr"}
    labels = ["Flows", "Lot 1 mockups", "Lot 1 components", "Lot 2 mockups", "Lot 2 components", "Specifications"]

    def as_date(v):
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})", str(v or "").strip())
        if not m:
            return None
        c = [dt.date(y, int(m.group(2)), int(m.group(1))) for y in (today.year - 1, today.year, today.year + 1)]
        return min(c, key=lambda d: abs((d - today).days))

    def wd(a, b):  # working days from a to b
        n, d, sgn = 0, a, 1 if b >= a else -1
        while d != b:
            d += dt.timedelta(days=sgn)
            if d.weekday() < 5:
                n += sgn
        return n
    flows = next((e for e in spec.get("extra", []) if e.get("pos") == "first"), {"cells": {}})
    names = spec.get("names", {})
    gx, gy = .3, .25
    cw = (W - 2 * MX - gx) / 2; top = 1.7; ch = (H - .65 - top - gy) / 2
    for k, (house, ids) in enumerate(spec["houses"].items()):
        x = MX + (k % 2) * (cw + gx); y = top + (k // 2) * (ch + gy)
        D.rect(s, x, y, cw, ch, None, LINE, .75)
        rows = []
        fc = flows["cells"].get(house, {}); ft = fc.get("t", "")
        fd = re.search(r"(\d{1,2}/\d{1,2})", ft)
        rows.append(("ok" if fc.get("tag") == "ok" else "pres" if ft else "prog", "", fd.group(1) if fd else "", "mock"))
        for n, aid in enumerate(ids[:5]):
            it = items.get(aid) or {}
            rows.append((kind_of.get(it.get("status"), "prog"), str(it.get("due") or ""), str(it.get("revised") or it.get("due") or ""),
                         "comp" if n in (1, 3) else "spec" if n == 4 else "mock"))
        nval = sum(1 for r in rows if r[0] in ("ok", "fig"))
        D.text(s, x + .25, y + .15, cw - 3, .4, names.get(house, house), size=15, light=False)
        D.text(s, x + cw - 2.75, y + .17, 2.5, .4, [[(f"{nval}", {"size": 15}), (f" / {len(rows)} validated", {"size": 8, "color": GREY})]], align="r")
        D.line(s, x + .25, y + .58, x + cw - .25, y + .58, INK, .5)
        rh = (ch - .75) / len(rows)
        for i, (kd, base, cur, typ) in enumerate(rows):
            ry = y + .7 + i * rh
            lab, bg, fg = ST[kd]
            done = kd in ("ok", "fig")
            D.text(s, x + .25, ry + .03, 1.45, .3, labels[i], size=9)
            pill = D.rect(s, x + 1.75, ry + .02, 1.05, .23, bg, None, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
            pill.adjustments[0] = .5
            D.text(s, x + 1.75, ry + .055, 1.05, .2, lab, size=7.5, color=fg, light=False, align="c")
            dcur, dbase = as_date(cur), as_date(base)
            if done:
                delay, dcol = "", GREY
            else:
                slip = wd(dbase, dcur) if (dbase and dcur and dcur > dbase) else 0
                over = wd(dcur, today) if (dcur and dcur < today) else 0
                tot = slip + over
                delay = f"{tot} days late" if tot > 0 else "on time" if dcur else ""
                dcol = RED if tot > 0 else GREY
            D.text(s, x + 2.95, ry + .05, 1.3, .25, delay, size=8, color=dcol, light=dcol != RED)
            if not done:
                what = ("validation by" if kd in ("pres", "corr") else "in Figma by" if typ == "comp" else
                        "presented by" if typ == "spec" else "presented by")
                big = cur if dcur else "to define"
                late = bool(dcur and dcur < today)
                D.text(s, x + cw - 2.45, ry + .06, 1.15, .25, what, size=7, color=GREY, align="r", caps=True, track=.8)
                D.text(s, x + cw - 1.25, ry - .04 if dcur else ry + .05, 1.0, .35, big, size=15 if dcur else 9, color=RED if late or (delay and dcol == RED) else INK, align="r")
            if i < len(rows) - 1:
                D.line(s, x + .25, ry + rh - .04, x + cw - .25, ry + rh - .04, "EDEDED", .5)


def k_design_simple(D, sl, ctx):
    """One card per House: a row of coloured tiles, one per deliverable (the colour is the status), then one line only:
    the next deadline in large, what it is, and the delay if any. The colour legend is given once."""
    s = D.slide()
    D.frame(s, "Design", sl.get("src", "Actions file"))
    D.text(s, MX, 1.0, W - 2 * MX, .6, sl.get("title", "Where each House stands on the design"), size=22)
    spec = sl["from_design"]; mdir = ctx["mdir"]; today = ctx["today"]
    items = DS.deliv_by_id(mdir)
    COL = {"ok": ("2E7D4F", "FFFFFF", "Validated"), "pres": ("3B6FB6", "FFFFFF", "Presented, awaiting validation"),
           "corr": ("D08A1E", "FFFFFF", "In correction"), "prog": ("EDEDED", "555555", "In progress")}
    kind_of = {"done": "ok", "validated": "ok", "components_available": "ok", "presented": "pres", "design_done": "pres",
               "in_correction": "corr", "partially_validated": "corr"}
    short = ["Flows", "Lot 1\nmockups", "Lot 1\ncomponents", "Lot 2\nmockups", "Lot 2\ncomponents", "Specs"]
    long_ = ["flows", "lot 1 mockups", "lot 1 components", "lot 2 mockups", "lot 2 components", "specifications"]

    def as_date(v):
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})", str(v or "").strip())
        if not m:
            return None
        c = [dt.date(y, int(m.group(2)), int(m.group(1))) for y in (today.year - 1, today.year, today.year + 1)]
        return min(c, key=lambda d: abs((d - today).days))

    def wd(a, b):
        n, d = 0, a
        while d < b:
            d += dt.timedelta(days=1)
            if d.weekday() < 5:
                n += 1
        return n
    for j, key in enumerate(("ok", "pres", "corr", "prog")):  # legend, once
        bg, fg, lab = COL[key]
        lx = MX + j * 2.6
        D.rect(s, lx, H - .62, .14, .14, bg)
        D.text(s, lx + .22, H - .65, 2.3, .25, lab, size=8, color=GREY)
    flows = next((e for e in spec.get("extra", []) if e.get("pos") == "first"), {"cells": {}})
    names = spec.get("names", {})
    gx, gy = .3, .3
    cw = (W - 2 * MX - gx) / 2; top = 1.75; ch = (H - .8 - top - gy) / 2
    for k, (house, ids) in enumerate(spec["houses"].items()):
        x = MX + (k % 2) * (cw + gx); y = top + (k // 2) * (ch + gy)
        D.rect(s, x, y, cw, ch, None, LINE, .75)
        rows = []
        fc = flows["cells"].get(house, {}); ft = fc.get("t", "")
        fd = re.search(r"(\d{1,2}/\d{1,2})", ft)
        rows.append(("ok" if fc.get("tag") == "ok" else "pres" if ft else "prog", "", fd.group(1) if fd else ""))
        for aid in ids[:5]:
            it = items.get(aid) or {}
            rows.append((kind_of.get(it.get("status"), "prog"), str(it.get("due") or ""), str(it.get("revised") or it.get("due") or "")))
        nval = sum(1 for r in rows if r[0] == "ok")
        D.text(s, x + .3, y + .2, cw - 3, .4, names.get(house, house), size=16, light=False)
        D.text(s, x + cw - 2.8, y + .23, 2.5, .4, [[(f"{nval}", {"size": 16}), (f" / {len(rows)} validated", {"size": 9, "color": GREY})]], align="r")
        tw = (cw - .6 - 5 * .08) / 6
        for i, (kd, base, cur) in enumerate(rows):
            bg, fg, _ = COL[kd]
            tx = x + .3 + i * (tw + .08)
            D.rect(s, tx, y + .75, tw, .62, bg)
            D.text(s, tx + .03, y + .75, tw - .06, .62, short[i], size=7.5, color=fg, light=False, align="c", anchor="m", line=1.0)
        # the one line: the first open deliverable with a date (earliest), its deadline, the delay
        nxt = None
        for i, (kd, base, cur) in enumerate(rows):
            d = as_date(cur)
            if kd != "ok" and d and (nxt is None or d < nxt[0]):
                nxt = (d, i, kd, as_date(base))
        if nxt:
            d, i, kd, b = nxt
            what = ("validation of the " if kd in ("pres", "corr") else "") + long_[i] + ("" if kd in ("pres", "corr") else " expected")
            late = max(0, wd(b, d) if b and d > b else 0) + (wd(d, today) if d < today else 0)
            D.text(s, x + .3, y + 1.6, 1.7, .6, d.strftime("%d/%m"), size=30, color=RED if late else INK)
            D.text(s, x + 2.05, y + 1.7, cw - 2.4, .6, [[("Next deadline: ", {"size": 9, "color": GREY}), (what, {"size": 10})],
                                                       [((f"{late} working days late" if late else "on time"), {"size": 9, "color": RED if late else GREY, "light": not late})]], line=1.2)


def k_design_steps(D, sl, ctx):
    """One block per House, its deliverables one below the other. For each: the steps already reached with a check
    (presented, validated, available in Figma), then the current step in plain words (in correction, awaiting
    validation) with its date and what the date means."""
    s = D.slide()
    D.frame(s, "Design", sl.get("src", "Actions file"))
    D.text(s, MX, 1.0, W - 2 * MX, .6, sl.get("title", "Where each House stands on the design"), size=22)
    spec = sl["from_design"]; mdir = ctx["mdir"]; today = ctx["today"]
    items = DS.deliv_by_id(mdir)
    labels = ["Flows", "Lot 1 mockups", "Lot 1 components", "Lot 2 mockups", "Lot 2 components", "Specifications"]
    GREEN = "1E6B3A"

    def steps(status, date, typ):
        """-> (done steps, current step, date context)"""
        if typ == "comp":
            if status in ("components_available", "done", "validated"):
                return (["Ready for the developers"], "", "")
            return ([], "In design", f"ready for the developers by {date}" if date else "date to define")
        if typ == "spec":
            if status in ("done", "validated"):
                return (["Presented", "Validated"], "", "")
            if status == "presented":
                return (["Presented"], "Awaiting validation", f"by {date}" if date else "")
            return ([], "Not presented yet", f"session planned by {date}" if date else "date to define")
        if status in ("done", "validated"):
            return (["Presented", "Validated"], "", "")
        if status == "partially_validated":
            return (["Presented", "Partially validated"], "In correction", f"validation expected by {date}" if date else "")
        if status == "in_correction":
            return (["Presented"], "In correction", f"validation expected by {date}" if date else "")
        if status in ("presented", "design_done"):
            return (["Presented" if status == "presented" else "Design done"], "Awaiting validation", f"by {date}" if date else "")
        return ([], "In design", f"presentation planned by {date}" if date else "date to define")
    flows = next((e for e in spec.get("extra", []) if e.get("pos") == "first"), {"cells": {}})
    names = spec.get("names", {})
    gx, gy = .6, .3
    cw = (W - 2 * MX - gx) / 2; top = 1.75; ch = (H - .7 - top - gy) / 2
    for k, (house, ids) in enumerate(spec["houses"].items()):
        x = MX + (k % 2) * (cw + gx); y = top + (k // 2) * (ch + gy)
        D.line(s, x, y, x + cw, y, INK, .75)
        D.text(s, x, y + .12, cw, .4, names.get(house, house), size=16, light=False)
        fc = flows["cells"].get(house, {}); ft = fc.get("t", "")
        fd = re.search(r"(\d{1,2}/\d{1,2})", ft)
        rows = [((["Presented", "Validated"], "", "") if fc.get("tag") == "ok" else
                 (["Presented"], "Awaiting validation", f"by {fd.group(1)}" if fd else "") if ft else ([], "In design", ""))]
        for n, aid in enumerate(ids[:5]):
            it = items.get(aid) or {}
            raw = str(it.get("revised") or it.get("due") or "")
            date = raw if re.fullmatch(r"\d{1,2}/\d{1,2}", raw) else ""
            rows.append(steps(it.get("status"), date, "comp" if n in (1, 3) else "spec" if n == 4 else "mock"))
        rh = (ch - .6) / len(rows)
        for i, (done, cur, when) in enumerate(rows):
            ry = y + .6 + i * rh
            D.text(s, x, ry, 1.6, .3, labels[i], size=10, color=INK)
            runs = []
            for d in done:
                runs += [("\u2713 ", {"size": 10, "color": GREEN, "light": False}), (d + "    ", {"size": 10, "color": GREEN})]
            if cur:
                runs += [(cur, {"size": 10, "light": False, "color": INK if done or cur != "In design" else GREY})]
                if when:
                    runs += [("  " + when, {"size": 8.5, "color": GREY})]
            D.text(s, x + 1.7, ry, cw - 1.7, .3, [runs])
            if i < len(rows) - 1:
                D.line(s, x, ry + rh - .06, x + cw, ry + rh - .06, "EDEDED", .5)


def _icon_screen(D, s, x, y, col=INK):
    """pictogram for a detail design: a screen with two content lines"""
    D.rect(s, x, y, .26, .19, None, col, .75, MSO_SHAPE.ROUNDED_RECTANGLE)
    D.line(s, x + .05, y + .07, x + .2, y + .07, col, .75)
    D.line(s, x + .05, y + .12, x + .15, y + .12, col, .75)


def _icon_blocks(D, s, x, y, col=INK):
    """pictogram for components: four small blocks"""
    for dx in (0, .14):
        for dy in (0, .1):
            D.rect(s, x + dx, y + dy, .11, .08, None, col, .75)


def _check(D, s, x, y, ok=True):
    if ok:
        D.rect(s, x, y, .17, .17, "1E6B3A", None, shape=MSO_SHAPE.OVAL)
        D.text(s, x, y + .005, .17, .17, "\u2713", size=7.5, color=WHITE, light=False, align="c", anchor="m")
    else:
        D.rect(s, x, y, .17, .17, None, MID, .75, MSO_SHAPE.OVAL)


def k_design_lots(D, sl, ctx):
    """One card per House with its logo: lot 1 and lot 2 side by side (each saying what it covers, with two elements:
    detail design and finalised components), then the specifications of the House as a third element under the lots.
    Each element: the steps reached with a green check, then the current step and its date."""
    s = D.slide()
    D.frame(s, "Design", sl.get("src", "Actions file"))
    D.text(s, MX, 1.0, W - 2 * MX, .6, sl.get("title", "Where each House stands on the design"), size=22)
    spec = sl["from_design"]; mdir = ctx["mdir"]; today = ctx["today"]
    items = DS.deliv_by_id(mdir)
    lots = sl.get("lots", {"1": "Sign-in and account creation", "2": "Thank-you page, upgrade badge, emails"})
    lots_h = sl.get("lots_house", {})
    logos = Path(mdir) / "logos"

    def design_state(st, date):
        if st in ("done", "validated"):
            return (["Presented", "Validated"], "", "")
        if st == "partially_validated":
            return (["Presented"], "Partially validated", f"by {date}" if date else "")
        if st == "in_correction":
            return (["Presented"], "In correction", f"validation by {date}" if date else "")
        if st == "presented":
            return (["Presented"], "Awaiting validation", f"by {date}" if date else "")
        if st == "design_done":
            return (["Design done"], "Awaiting validation", f"by {date}" if date else "")
        return (["In progress"], "To present and validate", f"by {date}" if date else "date to define")  # under way, orange

    def comp_state(st, date):
        if st in ("components_available", "done", "validated"):
            return (["Available"], "", "")
        return (["In progress"], "Expected", f"by {date}" if date else "date to define")  # being finalised, checked

    def date_of(it):
        raw = str(it.get("revised") or it.get("due") or "")
        return raw if re.fullmatch(r"\d{1,2}/\d{1,2}", raw) else ""

    def spec_state(st, date, house=""):
        if st in ("done", "validated"):
            return (["Presented", "Validated"], "", "")
        if st in ("presented", "in_correction", "partially_validated"):
            return (["In validation"], "Presented", f"on {date}" if date else "")
        if (sl.get("spec_override") or {}).get(house):  # state given by the deck (status point or call)
            return tuple(sl["spec_override"][house])
        if house in (sl.get("specs_not_planned") or {}):  # this House does not validate the specifications
            return (["Not planned"], sl["specs_not_planned"][house], "")
        if house in sl.get("specs_in_validation", []):  # being prepared, presentation planned
            return (["In progress"], "To present", f"on {date}" if date else "")
        return (["To do"], "Presentation", "date to define")

    def status(x, y, w, state):
        """the status beside the element: a pastille and the step reached on the first line, what comes next under it"""
        done, cur, when = state
        cap = lambda t: (t[:1].upper() + t[1:]) if t else t  # noqa: E731
        if done and done[-1] == "Not planned":  # not planned: grey, with the reason under it
            D.rect(s, x + .02, y + .03, .13, .13, "A6A6A6", None, shape=MSO_SHAPE.OVAL)
            D.text(s, x + .21, y - .02, w - .21, .22, "Not planned", size=8, color=GREY, light=False)
            if cur:
                D.text(s, x + .21, y + .15, w + .2, .22, cur, size=6.3, color=GREY)
            return
        if done and done[-1] in ("In progress", "In validation", "In design", "To do"):  # under way orange, to do red
            todo = done[-1] == "To do"
            D.rect(s, x + .02, y + .03, .13, .13, RED if todo else "D98E04", None, shape=MSO_SHAPE.OVAL)
            D.text(s, x + .21, y - .02, w - .21, .22, done[-1], size=8, color=RED if todo else "B87700", light=False)
            sub = cap(f"{cur} {when}".strip())
            if sub:
                D.text(s, x + .21, y + .15, w + .2, .22, _dated(sub + ".", 6.3 if len(sub) < 30 else 5.6))
            return
        if done:
            _check(D, s, x, y + .01)
            D.text(s, x + .21, y - .02, w - .21, .22, done[-1], size=8, color="1E6B3A", light=False)
            sub = cap(f"{cur} {when}".strip()) if cur else ("Presented and validated" if len(done) > 1 else "")
        else:
            _check(D, s, x, y + .01, ok=False)
            D.text(s, x + .21, y - .02, w - .21, .22, cur, size=8, light=False)
            sub = cap(when)
        if sub:
            if any(c_.isdigit() for c_ in sub):
                D.text(s, x + .21, y + .15, w + .2, .22, _dated(sub + ".", 6.3))
            else:
                D.text(s, x + .21, y + .15, w + .2, .22, sub + ".", size=6.3, color=GREY)

    def row(x, y, w, icon, lab, state, labw=1.0):
        """element on the left (pictogram and name), its status aligned on the same line to the right"""
        icon(D, s, x, y)
        D.text(s, x + .33, y - .01, labw, .22, lab, size=6.8, color=GREY)
        status(x + .33 + labw, y, w - .33 - labw, state)
    gx, gy = .3, .25
    cw = (W - 2 * MX - gx) / 2; top = 1.7
    unb = sl.get("unblock")
    ch = (H - .65 - top - gy - (.62 if unb else 0)) / 2
    for k, (house, ids) in enumerate(spec["houses"].items()):
        x = MX + (k % 2) * (cw + gx); y = top + (k // 2) * (ch + gy)
        D.rect(s, x, y, cw, ch, None, LINE, .75)
        tg = (sl.get("targets") or {}).get(house)
        if tg:  # initial and target date of the design, in a pill under the logo: orange if late, green if no impact
            txt, late = (tg, "Initial" in tg) if isinstance(tg, str) else tg
            pc = RED if late else "1E6B3A"
            D.rect(s, x + .3, y + .36, .2 + .042 * len(txt), .15, pc, None, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
            D.text(s, x + .3, y + .36, .2 + .042 * len(txt), .15, txt, size=6.3, color=WHITE, light=False, align="c", anchor="m")
        lp = logos / f"{house}.png"
        if lp.exists():
            from PIL import Image
            iw, ih = Image.open(lp).size
            hh = .2; ww = min(1.7, hh * iw / ih)
            s.shapes.add_picture(str(lp), I(x + .3), I(y + (.12 if tg else .18)), I(ww), I(ww * ih / iw))
        else:
            D.text(s, x + .3, y + .14, 3, .35, house, size=15, light=False)
        # two progress lines in the header: design delivered (detail design presented or beyond, components available)
        # and validation by the House (detail designs and specifications validated)
        st_ = lambda i: (items.get(i) or {}).get("status")  # noqa: E731
        shown = ("presented", "in_correction", "partially_validated", "design_done", "validated", "done")
        des = [st_(ids[0]) in shown, st_(ids[1]) in ("components_available", "done"), st_(ids[2]) in shown, st_(ids[3]) in ("components_available", "done")]
        val = [st_(ids[0]) in ("validated", "done", "components_available"), st_(ids[2]) in ("validated", "done", "components_available")]
        if len(ids) > 4:
            val.append(st_(ids[4]) in ("validated", "done"))
        bx = x + cw - 3.25
        forced = (sl.get("design_pct") or {}).get(house)  # a figure given by the project lead overrides the computed one
        for j, (lab, flags) in enumerate((("Design progress", des), ("Validation progress", val))):
            pct = round(100 * sum(flags) / max(1, len(flags)))
            if j == 0 and forced is not None:
                pct = forced
            if j == 1 and (sl.get("validation_pct") or {}).get(house) is not None:
                pct = sl["validation_pct"][house]
            yy = y + .15 + j * .19
            D.text(s, bx, yy - .03, 1.3, .2, lab, size=6, caps=True, track=1, color=GREY)
            D.rect(s, bx + 1.3, yy + .04, 1.1, .06, "EDEDED")
            D.rect(s, bx + 1.3, yy + .04, max(.02, 1.1 * pct / 100), .06, "1E6B3A" if pct == 100 else INK)
            D.text(s, bx + 2.4, yy - .05, .5, .22, f"{pct}%", size=9, align="r")
        D.line(s, x + .3, y + .55, x + cw - .3, y + .55, INK, .5)
        lw = (cw - .6 - .3) / 2
        for li, (mi, ci) in enumerate(((0, 1), (2, 3))):
            lx = x + .3 + li * (lw + .3); ly = y + .63
            D.text(s, lx, ly, lw, .25, [[(f"Lot {li + 1}   ", {"size": 8, "caps": True, "track": 2, "light": False}), (lots_h.get(house, {}).get(str(li + 1), lots[str(li + 1)]), {"size": 8, "color": GREY})]])
            m = items.get(ids[mi]) or {}; c = items.get(ids[ci]) or {}
            ov = (sl.get("override") or {}).get(house, {})  # statuses given by the design lead override the actions file
            D.rect(s, lx - .06, ly + (.26 if li == 0 else .68), lw + .06, .4, "F3F3F3")  # alternating rows, inverted per lot
            row(lx, ly + .36, lw, _icon_screen, "Detail design", tuple(ov[f"l{li + 1}d"]) if f"l{li + 1}d" in ov else design_state(m.get("status"), date_of(m)))
            row(lx, ly + .78, lw, _icon_blocks, "Finalised components", tuple(ov[f"l{li + 1}c"]) if f"l{li + 1}c" in ov else comp_state(c.get("status"), date_of(c)))
            if li == 0:
                D.line(s, lx + lw + .15, ly, lx + lw + .15, ly + 1.15, "EDEDED", .5)
        # the specifications of the House: one more element, under the two lots
        sp = (items.get(ids[4]) if len(ids) > 4 else None) or {}
        D.line(s, x + .3, y + 1.78, x + cw - .3, y + 1.78, "EDEDED", .5)
        row(x + .3, y + 1.86, cw - .6, _icon_doc, "Specifications", spec_state(sp.get("status"), date_of(sp), house))
    if unb:  # what is being done to unblock the validations, under the four cards
        uy = H - .65 - .56
        D.line(s, MX, uy, W - MX, uy, RED, .75)
        D.text(s, MX, uy + .1, 1.3, .25, "To unblock", size=8, caps=True, track=2, light=False, color=RED)
        big, small = (unb, "") if isinstance(unb, str) else unb
        D.text(s, MX + 1.4, uy + .06, W - 2 * MX - 1.4, .3, big, size=12, light=False, color=INK)
        if small:
            D.text(s, MX + 1.4, uy + .32, W - 2 * MX - 1.4, .22, small, size=8, color=GREY)



def _icon_image(D, s, x, y, col=INK):
    """pictogram for the images department: a frame with a small mountain"""
    D.rect(s, x, y, .26, .19, None, col, .75)
    D.rect(s, x + .04, y + .07, .12, .09, None, col, .75, MSO_SHAPE.ISOSCELES_TRIANGLE)
    D.rect(s, x + .17, y + .04, .04, .04, None, col, .75, MSO_SHAPE.OVAL)


def _icon_copy(D, s, x, y, col=INK):
    """pictogram for the copy deck: a card with « Aa »"""
    D.rect(s, x, y, .26, .19, None, col, .75)
    D.text(s, x, y - .015, .26, .19, "Aa", size=6.5, color=col, align="c", anchor="m")


def _step_status(D, s, x, y, w, state, sz=8, sub_sz=6.3):
    """status of one design step: pastille or check, the step reached, what comes next under it.
    green check = done, orange = under way, red = to do, grey = not planned or to confirm"""
    if state is None:  # the step does not apply to this House
        return
    done, cur, when = state
    cap = lambda t: (t[:1].upper() + t[1:]) if t else t  # noqa: E731
    last = done[-1] if done else ""
    grey = last in ("Not planned", "To confirm")
    if grey or last in ("In progress", "In validation", "To do"):
        col, tc = (("A6A6A6", GREY) if grey else (RED, RED) if last == "To do" else ("D98E04", "B87700"))
        D.rect(s, x + .02, y + .03, .12, .12, col, None, shape=MSO_SHAPE.OVAL)
        D.text(s, x + .2, y - .02, w - .2, .22, last, size=sz, color=tc, light=False)
        sub = cap(f"{cur} {when}".strip())
    elif done:
        _check(D, s, x, y + .01)
        D.text(s, x + .2, y - .02, w - .2, .22, last, size=sz, color="1E6B3A", light=False)
        sub = cap(f"{cur} {when}".strip()) if cur else ("Presented and validated" if len(done) > 1 else "")
    else:
        _check(D, s, x, y + .01, ok=False)
        D.text(s, x + .2, y - .02, w - .2, .22, cur, size=sz, light=False)
        sub = cap(when)
    if sub:
        if any(c_.isdigit() for c_ in sub):
            D.text(s, x + .2, y + .14, w - .2, .22, _dated(sub + ".", sub_sz))
        else:
            D.text(s, x + .2, y + .14, w - .2, .22, sub + ".", size=sub_sz, color=GREY)


def k_design_houses(D, sl, ctx):
    """Where each House stands on the design, with more steps per lot (detail design, images department validation,
    finalised components) and the specifications. Two layouts, same data:
    - layout "columns": one column per House (logo, target pill, two progress bars), lots stacked under it;
    - layout "matrix": Houses as columns, steps as rows, so each step reads across the four Houses.
    Data: houses {code: name}, lots {"1": text}, lots_house {code: {"1": text}}, steps [[key, label, icon]],
    states {code: {"l1d": [done, cur, when], ..., "spec": [...]}}, targets, design_pct, validation_pct, unblock."""
    s = D.slide()
    D.frame(s, "Design", sl.get("src", "Actions file"))
    D.text(s, MX, 1.0, W - 2 * MX, .6, sl.get("title", "Where each House stands on the design"), size=22)
    logos = Path(ctx["mdir"]) / "logos"
    houses = sl["houses"]; lots = sl["lots"]; lots_h = sl.get("lots_house", {})
    icons = {"screen": _icon_screen, "blocks": _icon_blocks, "image": _icon_image, "doc": _icon_doc, "copy": _icon_copy}
    gsteps = sl.get("global_steps", [["spec", "Specifications", "doc"]])
    steps = sl.get("steps", [["d", "Detail design", "screen"], ["img", "Images department validation", "image"], ["c", "Finalised components", "blocks"]])
    states = sl["states"]; unb = sl.get("unblock")
    tconf = (["To confirm"], "", "")
    bottom = H - .65 - (.62 if unb else 0)

    def logo(x, y, house, hh=.17, maxw=1.5):
        lp = logos / f"{house}.png"
        if lp.exists():
            from PIL import Image
            iw, ih = Image.open(lp).size
            ww = min(maxw, hh * iw / ih)
            s.shapes.add_picture(str(lp), I(x), I(y), I(ww), I(ww * ih / iw))
        else:
            D.text(s, x, y - .04, 3, .3, houses[house], size=13, light=False)

    def pill(x, y, house):
        tg = (sl.get("targets") or {}).get(house)
        if not tg:
            return
        txt, late = tg
        pw = .18 + .04 * len(txt)
        D.rect(s, x, y, pw, .15, RED if late else "1E6B3A", None, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
        D.text(s, x, y, pw, .15, txt, size=6, color=WHITE, light=False, align="c", anchor="m")

    def bars(x, y, w, house, lab_w=1.15):
        for j, (lab, key) in enumerate((("Design", "design_pct"), ("Validation", "validation_pct"))):
            pct = (sl.get(key) or {}).get(house, 0); yy = y + j * .17
            D.text(s, x, yy - .03, lab_w, .2, lab, size=5.8, caps=True, track=1, color=GREY)
            bw = w - lab_w - .45
            D.rect(s, x + lab_w, yy + .04, bw, .05, "EDEDED")
            D.rect(s, x + lab_w, yy + .04, max(.02, bw * pct / 100), .05, "1E6B3A" if pct == 100 else INK)
            D.text(s, x + w - .45, yy - .05, .45, .2, f"{pct}%", size=8, align="r")

    def state(house, key):
        hs = states.get(house, {})
        if key in hs and hs[key] is None:
            return None
        v = hs.get(key)
        return tuple(v) if v else tconf

    if sl.get("layout", "columns") == "columns":
        g = .2; cw = (W - 2 * MX - 3 * g) / 4; top = 1.72
        nrow = 2 * len(steps) + len(gsteps)
        rh = min(.42, (bottom - top - 1.0 - 2 * .36 - .12 - .3 - .1) / nrow)
        for k, house in enumerate(houses):
            x = MX + k * (cw + g); y = top
            D.rect(s, x, y, cw, bottom - top - .05, None, LINE, .75)
            ix = x + .18; iw = cw - .36
            logo(ix, y + .14, house)
            pill(ix, y + .4, house)
            bars(ix, y + .66, iw, house)
            yy = y + 1.0
            for li in ("1", "2"):
                D.line(s, ix, yy, ix + iw, yy, INK, .5)
                D.text(s, ix, yy + .07, iw, .22, [[(f"Lot {li}  ", {"size": 7, "caps": True, "track": 2, "light": False}), (lots_h.get(house, {}).get(li, lots[li]), {"size": 6.5, "color": GREY})]])
                yy += .3; band = 0
                for key, lab, ic in steps:
                    st_ = state(house, f"l{li}{key}")
                    if st_ is None:  # step that does not apply to this House: no empty row
                        continue
                    if band % 2 == 0:
                        D.rect(s, ix - .06, yy - .05, iw + .12, rh, "F3F3F3")
                    band += 1
                    icons[ic](D, s, ix, yy)
                    D.text(s, ix + .32, yy - .03, .72, .32, lab, size=6, color=GREY)
                    _step_status(D, s, ix + 1.05, yy, iw - 1.05, st_, sz=7.5, sub_sz=5.6)
                    yy += rh
                yy += .06
            # specifications and copy deck: for every lot, in their own section at the bottom of the card
            gy = bottom - .05 - .12 - .3 - len(gsteps) * rh
            D.rect(s, x + .01, gy - .06, cw - .02, bottom - .05 - gy + .05, "FAFAFA")
            D.line(s, ix, gy, ix + iw, gy, INK, .75)
            D.text(s, ix, gy + .07, iw, .22, [[("All lots  ", {"size": 7, "caps": True, "track": 2, "light": False}), (sl.get("global_label", "Specifications and copy deck"), {"size": 6.5, "color": GREY})]])
            yy = gy + .32
            for key, lab, ic in gsteps:
                icons[ic](D, s, ix, yy)
                D.text(s, ix + .32, yy - .03, .72, .32, lab, size=6, color=GREY)
                _step_status(D, s, ix + 1.05, yy, iw - 1.05, state(house, key), sz=7.5, sub_sz=5.6)
                yy += rh
    else:  # matrix
        lx = MX; lw = 2.35; g = .12; cw = (W - 2 * MX - lw - 4 * g) / 4; top = 1.72
        for k, house in enumerate(houses):
            x = lx + lw + g + k * (cw + g)
            logo(x, top, house, hh=.17, maxw=1.6)
            pill(x, top + .27, house)
            bars(x, top + .5, cw, house, lab_w=.8)
        y = top + .9
        D.line(s, MX, y, W - MX, y, INK, .5)
        nrow = 2 * len(steps) + len(gsteps)
        rh = min(.4, (bottom - y - 3 * .28 - .15) / nrow)
        y += .04
        for li in ("1", "2"):
            if li == "2":
                D.line(s, MX, y + .01, W - MX, y + .01, INK, .5)
            D.text(s, lx, y + .04, W - 2 * MX, .22, [[(f"Lot {li}  ", {"size": 7.5, "caps": True, "track": 2, "light": False}), (lots[li], {"size": 7, "color": GREY})]])
            for k, house in enumerate(houses):
                alt = lots_h.get(house, {}).get(li)
                if alt:
                    D.text(s, lx + lw + g + k * (cw + g), y + .05, cw, .2, alt, size=6, color=GREY)
            y += .28
            for si, (key, lab, ic) in enumerate(steps):
                if si % 2 == 0:
                    D.rect(s, MX, y - .04, W - 2 * MX, rh, "F3F3F3")
                icons[ic](D, s, lx + .05, y)
                D.text(s, lx + .4, y - .01, lw - .4, .25, lab, size=7, color=GREY)
                for k, house in enumerate(houses):
                    st_ = state(house, f"l{li}{key}")
                    if st_ is None:  # does not apply to this House: said, so the grid has no hole
                        st_ = (["Not planned"], sl.get("na_note", {}).get(key, "Not applicable to this House"), "")
                    _step_status(D, s, lx + lw + g + k * (cw + g), y, cw, st_, sz=7.5, sub_sz=5.8)
                y += rh
        y += .08
        D.rect(s, MX, y - .02, W - 2 * MX, .3 + len(gsteps) * rh, "FAFAFA")
        D.line(s, MX, y - .02, W - MX, y - .02, INK, .75)
        D.text(s, lx, y + .04, W - 2 * MX, .22, [[("All lots  ", {"size": 7.5, "caps": True, "track": 2, "light": False}), (sl.get("global_label", "Specifications and copy deck"), {"size": 7, "color": GREY})]])
        y += .28
        for si, (key, lab, ic) in enumerate(gsteps):
            if si % 2 == 0:
                D.rect(s, MX, y - .04, W - 2 * MX, rh, "F3F3F3")
            icons[ic](D, s, lx + .05, y)
            D.text(s, lx + .4, y - .01, lw - .4, .25, lab, size=7, color=GREY)
            for k, house in enumerate(houses):
                _step_status(D, s, lx + lw + g + k * (cw + g), y, cw, state(house, key), sz=7.5, sub_sz=5.8)
            y += rh
    if unb:
        uy = H - .65 - .56
        D.line(s, MX, uy, W - MX, uy, RED, .75)
        D.text(s, MX, uy + .1, 1.3, .25, "To unblock", size=8, caps=True, track=2, light=False, color=RED)
        big, small = (unb, "") if isinstance(unb, str) else unb
        D.text(s, MX + 1.4, uy + .06, W - 2 * MX - 1.4, .3, big, size=12, light=False, color=INK)
        if small:
            D.text(s, MX + 1.4, uy + .32, W - 2 * MX - 1.4, .22, small, size=8, color=GREY)


def k_tech_rows(D, sl, ctx):
    """Technical follow-up in the couture style: one line per topic, grouped by domain (taken from technical.yml),
    with the topic, a status pill, the situation, the lever and the due date. Paginates on its own: one slide per
    page of about 7.5 inches of rows, the title repeated with « (continued) »."""
    import yaml as _y
    items = _y.safe_load((Path(ctx["mdir"]) / sl.get("source", "technical.yml")).read_text(encoding="utf-8"))["items"]
    lang = ctx.get("lang", "en")
    f = (lambda it, k: it.get(f"{k}_fr") or it.get(k, "")) if lang == "fr" else (lambda it, k: it.get(k, ""))  # noqa: E731
    only = sl.get("domains")
    items = [it for it in items if not only or it.get("domain") in only]
    ST = {"decided": ("Decided", "1E6B3A"), "under_control": ("Under control", "1E6B3A"), "in_progress": ("In progress", "D98E04"),
          "under_discussion": ("Under discussion", "8C8C8C"), "to_define": ("To define", "A6A6A6"), "to_do": ("To do", "A6A6A6"),
          "at_risk": ("At risk", RED), "blocked": ("Blocked", RED)}
    cols = [("Topic", 2.1), ("Status", 1.15), ("Situation", 4.6), ("Lever", 2.95), ("Due", 1.03)]
    top0 = 1.95; bottom = H - .75

    def est(it):  # estimated height of a row from its longest text
        lines = 1
        for (k, w) in (("situation", 4.6), ("lever", 2.95), ("topic", 2.1)):
            t = f(it, k) or ""
            per = int(w * (15 if k == "topic" else 21))
            lines = max(lines, -(-len(t.replace("\n- ", "; ").lstrip("- ")) // per))
        return .14 + lines * .13

    pages, cur, h, dom = [], [], 0, None
    for it in items:
        need = est(it) + (.32 if it.get("domain") != dom else 0)
        if cur and h + need > bottom - top0:
            pages.append(cur); cur, h, dom = [], 0, None
            need = est(it) + .32
        cur.append(it); h += need; dom = it.get("domain")
    if cur:
        pages.append(cur)
    for pi, page in enumerate(pages):
        s = D.slide()
        D.frame(s, sl.get("section", "Technical follow-up"), sl.get("src", "technical.yml"))
        D.title(s, sl.get("title", "Technical situation") + ("" if pi == 0 else " (continued)"))
        x = MX; y = top0 - .3
        for name, w in cols:
            D.text(s, x, y, w, .2, name, size=6.5, caps=True, track=1.5, color=GREY)
            x += w
        D.line(s, MX, top0 - .06, W - MX, top0 - .06, INK, .5)
        y = top0; dom = None
        for it in page:
            if it.get("domain") != dom:
                dom = it.get("domain")
                D.text(s, MX, y + .02, W - 2 * MX, .22, f(it, "domain"), size=7.5, caps=True, track=2, light=False)
                y += .32
            rh = est(it); x = MX
            D.text(s, x, y, cols[0][1] - .15, rh, f(it, "topic"), size=8, light=False, line=1.05); x += cols[0][1]
            lab, col = ST.get(it.get("status"), (it.get("status", ""), GREY))
            if lang == "fr":
                lab = {"Decided": "Décidé", "Under control": "Maîtrisé", "In progress": "En cours", "Under discussion": "En discussion",
                       "To define": "À définir", "To do": "À faire", "At risk": "À risque", "Blocked": "Bloqué"}.get(lab, lab)
            pw = .2 + .055 * len(lab)
            D.rect(s, x, y + .01, pw, .17, col, None, shape=MSO_SHAPE.ROUNDED_RECTANGLE)
            D.text(s, x, y + .01, pw, .17, lab, size=6.3, color=WHITE, light=False, align="c", anchor="m"); x += cols[1][1]
            D.text(s, x, y, cols[2][1] - .2, rh, (f(it, "situation") or "").lstrip("- ").replace("\n- ", "; "), size=7, line=1.08); x += cols[2][1]
            D.text(s, x, y, cols[3][1] - .2, rh, f(it, "lever") or "", size=7, color=GREY, line=1.08); x += cols[3][1]
            due = f(it, "due") or ""
            D.text(s, x, y, cols[4][1], rh, _dated(due, 7.5) if any(c.isdigit() for c in due) else due, size=7.5)
            y += rh
            D.line(s, MX, y - .04, W - MX, y - .04, "EDEDED", .5)

def _icon_doc(D, s, x, y, col=INK):
    """pictogram for a specification: a page with three text lines"""
    D.rect(s, x + .03, y - .03, .18, .24, None, col, .75)
    for k, w_ in enumerate((.11, .11, .07)):
        D.line(s, x + .07, y + .03 + k * .055, x + .07 + w_, y + .03 + k * .055, col, .75)


def _icon_play(D, s, x, y, col=INK):
    """pictogram for a demo: a screen with a play triangle"""
    D.rect(s, x, y, .26, .19, None, col, .75, MSO_SHAPE.ROUNDED_RECTANGLE)
    D.rect(s, x + .1, y + .05, .08, .09, col, None, shape=MSO_SHAPE.ISOSCELES_TRIANGLE).rotation = 90


def _icon_people(D, s, x, y, col=INK):
    """pictogram for a training: two people"""
    for dx in (0, .13):
        D.rect(s, x + dx + .03, y - .01, .08, .08, None, col, .75, MSO_SHAPE.OVAL)
        D.rect(s, x + dx, y + .09, .14, .1, None, col, .75, MSO_SHAPE.ROUNDED_RECTANGLE)


def _icon_env(D, s, x, y, col=INK):
    """pictogram for an environment: a stack of two servers"""
    for dy in (0, .1):
        D.rect(s, x, y + dy, .26, .08, None, col, .75, MSO_SHAPE.ROUNDED_RECTANGLE)
        D.rect(s, x + .2, y + dy + .025, .03, .03, col, None, shape=MSO_SHAPE.OVAL)


def k_focus(D, sl, ctx):
    """One topic in four flat-colour tiles (estimate, QA, staging, what is left): a small caps heading, one large figure
    with what it means, then short lines each led by a small dot (bold lead, grey detail). A tile marked « alert » is pale
    red. The risks go in a red band at the bottom."""
    s = D.slide()
    D.frame(s, sl.get("section", ""), sl.get("src", ""))
    D.title(s, sl.get("title", ""))
    cols = sl["cols"]; gx = .2; n = len(cols)
    cw = (W - 2 * MX - (n - 1) * gx) / n; y0 = 1.95
    bh = .5 if sl.get("watch") else 0
    th = H - .75 - y0 - (bh + .2 if bh else 0)
    for i, c in enumerate(cols):
        x = MX + i * (cw + gx); px = x + .25; iw = cw - .5
        al = c.get("alert")
        D.rect(s, x, y0, cw, th, "F7E4E1" if al else "F2F2F2")
        D.text(s, px, y0 + .2, iw, .25, c["h"], size=7.5, caps=True, track=1.6, light=False, color=RED if al else INK)
        D.text(s, px, y0 + .45, iw, .6, c.get("big", ""), size=26, color=RED if al else INK)
        D.text(s, px, y0 + 1.1, iw, .5, c.get("sub", ""), size=8, color=GREY, line=1.1)
        y = y0 + 1.6
        for lead, rest in c.get("items", []):
            D.rect(s, px, y + .07, .07, .07, RED if al else INK, None, shape=MSO_SHAPE.OVAL)
            D.text(s, px + .17, y, iw - .17, .62, [[(lead + " ", {"size": 8.3, "light": False}), (rest, {"size": 7.8, "color": GREY})]], line=1.08)
            y += .1 + .145 * max(1, -(-(len(lead) + len(rest) + 1) // int((iw - .17) * 19)))
    if bh:
        wy = H - .75 - bh
        D.rect(s, MX, wy, W - 2 * MX, bh, "EFCFCB")
        D.text(s, MX + .25, wy + .1, 1.4, .2, "To watch", size=7, caps=True, track=1.4, light=False, color=RED)
        D.text(s, MX + 1.6, wy + .08, W - 2 * MX - 1.85, bh - .1, [[(w_, {"size": 8.2, "color": RED})] for w_ in sl["watch"]], line=1.2)


def k_envplan(D, sl, ctx):
    """Gantt on the model of the planning deck (Planning_Kering_KORE.pptx), kept quiet: months and week dates on top,
    no grid, one lane per line (optional group headers), bars and diamonds, a red « Today » line. Under it, optional
    cards (one per environment) with one state pastille per line: in place, expected on a date, open."""
    s = D.slide()
    D.frame(s, sl.get("section", "Tests"), sl.get("src", ""))
    D.title(s, sl.get("title", ""))
    d = lambda v: dt.date.fromisoformat(v)  # noqa: E731
    a, z = d(sl["from"]), d(sl["to"])
    lw_ = sl.get("label_w", 2.3); lx = MX + lw_; gx0, gx1 = lx, W - MX - .2
    X = lambda day: gx0 + (gx1 - gx0) * (day - a).days / max(1, (z - a).days)  # noqa: E731
    top = sl.get("top", 1.8); lh = sl.get("lane_h", .38)
    co = sl.get("cards_only")  # cards alone, the planning being on the slide before
    for m in ([] if co else sl.get("months", [])):
        D.text(s, X(d(m[0])), top - .05, 1.5, .22, m[1], size=8, caps=True, track=2, light=False)
    k = a + dt.timedelta(days=(7 - a.weekday()) % 7)
    while k <= z and not co:  # week dates only, no grid line
        D.text(s, X(k) - .3, top + .15, .6, .2, k.strftime("%d/%m"), size=6.5, color=MID, align="c")
        k += dt.timedelta(days=7)
    if not co:
        D.line(s, MX, top + .38, W - MX, top + .38, INK, .5)
    day_lines = sl.get("days")
    if day_lines:  # one thin line per day, its number on top, so that every date can be read on the chart
        k = a
        while k <= z:
            D.text(s, X(k) - .1, top + .4, .2, .14, str(k.day), size=4.6, color=MID if k.weekday() < 5 else "BBBBBB", align="c")
            k += dt.timedelta(days=1)
        top += .14
        yend = top + .48 + sum(.35 if ln.get("group") else lh for ln in sl["lanes"])
        k = a
        while k <= z:  # drawn first, so that the bars stay whole on top of them
            D.line(s, X(k), top + .36, X(k), yend, "F0F0F0" if k.weekday() < 5 else "E2E2E2", .4)
            k += dt.timedelta(days=1)
    if sl.get("sprints"):  # sprint band under the dates: real sprints dark grey, projected ones light grey
        sy = top + .4
        for nm, a1, z1, proj in sl["sprints"]:
            x0, x1 = max(gx0, X(d(a1))), min(gx1, X(d(z1) + dt.timedelta(days=1)))
            if x1 <= x0:
                continue
            D.rect(s, x0 + .01, sy, x1 - x0 - .02, .17, "E4E4E4" if proj else "9A9A9A")
            D.text(s, x0, sy, x1 - x0, .17, nm, size=6.3, color=GREY if proj else WHITE, light=False, align="c", anchor="m")
        top += .22
    y = top + .48
    yl = y + sum(.35 if ln.get("group") else lh for ln in sl["lanes"])
    for al in ([] if co else sl.get("alerts", [])):  # a red thread: a slip to plan for, with the window it may take
        ax0 = X(d(al["date"])); ax1 = X(d(al.get("end", al["date"])) + dt.timedelta(days=1))
        if al.get("end"):
            D.rect(s, ax0, y - .04, ax1 - ax0, yl - y + .04, "FBEBCC")
        ln_ = D.line(s, ax0, y - .04, ax0, yl + .02, "D98E04", 1.25)
        ln_.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    for ln in sl["lanes"]:
        if ln.get("group"):
            # group header in the label column only, plain type, wrapping on two lines when needed
            if y > top + .5:  # a hairline and some air separate two groups
                y += .08
                D.line(s, MX, y - .04, W - MX, y - .04, LINE, .5)
            D.text(s, MX, y + .02, lw_ - .05, .34, ln["group"], size=8.5, light=False, line=1.05)
            y += .27
            continue
        D.text(s, MX, y, lw_ - .1, .2, ln["name"], size=8.5, light=False)
        if ln.get("sub"):
            D.text(s, MX, y + .15, lw_ - .15, .3, ln["sub"], size=7, color=GREY, line=1.05)  # a sentence, may take two lines
        if ln.get("note"):  # no date yet: say it on the chart
            D.text(s, gx0 + .05, y + .02, 4, .2, ln["note"], size=6.8, color=GREY)
        for it in ln["items"]:
            col = {"ink": INK, "grey": "9A9A9A", "light": "CFCFCF", "red": RED, "green": "1E6B3A", "mid": "5A5A5A", "orange": "D98E04"}.get(it.get("c", "ink"), INK)
            if it.get("date"):
                cx = X(d(it["date"]))
                D.rect(s, cx - .06, y + .05, .12, .12, col, None, .75, MSO_SHAPE.DIAMOND)
                lab = it.get("label", "")
                lc = "B87700" if it.get("c") == "orange" else col if it.get("c") in ("red", "green") else GREY
                if it.get("side") == "l":
                    D.text(s, cx - 2.3, y + .17, 2.25, .2, lab, size=6.8, color=lc, align="r")
                else:
                    D.text(s, cx - .06, y + .17, 2.4, .2, lab, size=6.8, color=lc)
            else:
                x0, x1 = X(d(it["start"])), X(d(it["end"]) + dt.timedelta(days=1))
                x0, x1 = x0 + .025, x1 - .025  # a small gap between two bars that follow each other
                D.rect(s, x0, y + .07, max(.04, x1 - x0), .08, col)
                if it.get("label"):
                    D.text(s, x0, y + .17, max(1.6, x1 - x0 + .5), .2, it["label"], size=6.8, color=GREY)
        y += lh
    t = ctx["today"]
    if co:
        y = top - .2
    elif a <= t <= z:
        D.line(s, X(t), top + .36, X(t), y, RED, .75)
        D.text(s, X(t) - .5, y, 1.0, .2, "Today, " + t.strftime("%d/%m"), size=7, color=RED, align="c")
    for al in ([] if co else sl.get("alerts", [])):  # the reason of the red thread, under the chart, from the line
        D.text(s, X(d(al["date"])) + .05, y, W - MX - X(d(al["date"])) - .05, .3, al["label"], size=7, color="B87700", light=False, line=1.05)
    cards = sl.get("cards", [])
    if cards:  # one card per environment, one pastille per line
        n = len(cards); gap = .3; cw = (W - 2 * MX - (n - 1) * gap) / n
        lb = sl.get("legend_bottom")
        y0 = y + (.2 if (sl.get("legend_top") or lb) else .45); ch = H - (.95 if lb else .7) - y0
        # legend above the cards, beside the title when space is short, or centred under the cards
        ly0 = H - .82 if lb else (1.32 if sl.get("legend_top") else y0 - .3)
        for i, c in enumerate(cards):
            x = MX + i * (cw + gap)
            D.rect(s, x, y0, cw, ch, None, LINE, .75)
            D.text(s, x + .22, y0 + .16, cw - .4, .25, c["h"], size=8, caps=True, track=2, light=False)
            D.text(s, x + .22, y0 + .38, cw - .4, .22, c.get("sub", ""), size=7.5, color=GREY)
            yy = y0 + sl.get("card_top", .66)
            own = any(r.get("o") or r.get("by") for r in c["rows"])  # owner and latest date, in two columns on the right
            ow, bw = (1.25, .62) if own else (0, 0)
            tw = cw - .7 - (ow + bw + .15 if own else 0)
            if own:  # column heads on the line of the card title
                D.text(s, x + cw - .2 - bw - ow, y0 + .17, ow, .2, "Owner", size=6, caps=True, track=1.5, color=GREY)
                D.text(s, x + cw - .2 - bw, y0 + .17, bw, .2, "By", size=6, caps=True, track=1.5, color=GREY)
            for r in c["rows"]:
                st = r.get("s", "wait")
                if own:
                    D.text(s, x + cw - .2 - bw - ow, yy - .01, ow - .05, .25, r.get("o", "To confirm"), size=7.5, light=False)
                    by = r.get("by", "To confirm")
                    D.text(s, x + cw - .2 - bw, yy - .01, bw, .25, _dated(by, 7.5) if any(ch_.isdigit() for ch_ in by) else by, size=7.5)
                if st == "ok":
                    _check(D, s, x + .22, yy + .01)
                elif st == "miss":  # missing, to obtain: an exclamation mark in the circle, not red
                    D.rect(s, x + .22, yy + .01, .17, .17, None, INK, 1, MSO_SHAPE.OVAL)
                    D.text(s, x + .22, yy + .01, .17, .17, "!", size=7.5, color=INK, light=False, align="c", anchor="m")
                elif st == "open":
                    D.rect(s, x + .22, yy + .01, .17, .17, None, RED, 1, MSO_SHAPE.OVAL)
                    D.text(s, x + .22, yy + .01, .17, .17, "!", size=7.5, color=RED, light=False, align="c", anchor="m")
                else:
                    _check(D, s, x + .22, yy + .01, ok=False)
                D.text(s, x + .5, yy - .02, tw, .25, [[(r["t"], {"size": 8.5, "light": False}),
                                                         ((" " + r["d"]) if r.get("d") else "", {"size": 7.5, "color": RED if st == "open" else GREY})]])
                nl = -(-(len(r["t"]) + len(r.get("d", ""))) // int(tw * 25))
                yy += sl.get("card_row", .27) + .12 * max(0, nl - 1)
        lg = [("ok", "in place"), ("wait", "expected on the date shown"), ("miss", "missing, to obtain")]
        if any(r.get("s") == "open" for c in cards for r in c["rows"]):
            lg.append(("open", "open, no date or owner"))
        lx_ = (W - 1.55 * len(lg)) / 2 + .2 if lb else W - MX - 1.55 * len(lg)
        for j, (st, lab) in enumerate(lg):
            xx = lx_ + j * 1.55
            if st == "ok":
                _check(D, s, xx, ly0)
            elif st == "open":
                D.rect(s, xx, ly0, .17, .17, None, RED, 1, MSO_SHAPE.OVAL)
            elif st == "miss":
                D.rect(s, xx, ly0, .17, .17, None, INK, 1, MSO_SHAPE.OVAL)
                D.text(s, xx, ly0, .17, .17, "!", size=7.5, color=INK, light=False, align="c", anchor="m")
            else:
                _check(D, s, xx, ly0, ok=False)
            D.text(s, xx + .22, ly0 - .01, 1.4, .2, lab, size=7, color=GREY)

def k_progress_rows(D, sl, ctx):
    """One line per workstream, on the model of « Progress per feature » (planning deck): the workstream and one sentence,
    a progress bar with its percentage, and a state pastille (green done, orange in progress, red not started or blocked).
    Optional group headers."""
    s = D.slide()
    D.frame(s, sl.get("section", "Overview"), sl.get("src", ""))
    D.title(s, sl.get("title", "Main workstreams"))
    COL = {"done": "1E6B3A", "progress": "D98E04", "blocked": RED, "todo": "A6A6A6"}
    lg = [("done", "Done"), ("progress", "In progress"), ("todo", "Not started")]
    for j, (k, lab) in enumerate(lg):
        xx = W - MX - 4.3 + j * 1.25
        D.rect(s, xx, 1.33, .13, .13, COL[k], None, shape=MSO_SHAPE.OVAL)
        D.text(s, xx + .2, 1.29, 1.6, .2, lab, size=7, color=GREY)
    rk = sl.get("risk_col")
    nx, bx, bw, px, dx = (MX, MX + 6.3, 2.2, MX + 8.5, MX + 9.45) if rk else (MX, MX + 6.6, 2.6, MX + 9.35, MX + 10.2)
    rx = MX + 10.75
    cmp = sl.get("compact"); y = 1.6 if cmp else 1.85
    fs, ns, gh = (8.5, 7.2, .24) if cmp else (9.5, 8, .3)
    D.text(s, bx, y, bw, .2, "Progress", size=7, caps=True, track=1.5, color=GREY)
    D.text(s, dx, y, 2, .2, "State", size=7, caps=True, track=1.5, color=GREY)
    if rk:
        D.text(s, rx, y, 2, .2, "Risk", size=7, caps=True, track=1.5, color=GREY)
    D.line(s, MX, y + .24, W - MX, y + .24, INK, .5)
    y += .34
    rows = sl["rows"]; nrow = sum(1 for r in rows if not r.get("group")); ng = len(rows) - nrow
    tight = sl.get("tight_groups", []); grp = None
    small = [r for r in rows if not r.get("group") and r.get("_g") in tight]
    for r in rows:  # tag each row with its group, for the tight groups
        if r.get("group"):
            grp = r["group"]
        else:
            r["_g"] = grp
    n_small = sum(1 for r in rows if not r.get("group") and r.get("_g") in tight)
    n_lev = sum(1 for r in rows if r.get("lever"))
    LEV = sl.get("lever_h", .32)  # extra height of a lever line under an at-risk workstream
    rh = min(.42, (H - .75 - y - ng * gh - n_lev * LEV - n_small * -0.0) / max(1, nrow))
    rs = sl.get("tight_h", .27)  # rows of the tight groups
    rh = min(.42, (H - .75 - y - ng * gh - n_lev * LEV - n_small * rs) / max(1, nrow - n_small))
    for r in rows:
        if r.get("group"):
            D.text(s, MX, y + .04, 5, .2, r["group"], size=7, caps=True, track=2, light=False, color=GREY)
            y += gh
            continue
        row_h = rs if r.get("_g") in tight else rh
        D.text(s, nx, y, 6.4, rh, [[(r["name"] + "  ", {"size": fs, "light": False}), (r.get("note", ""), {"size": ns, "color": GREY})]], line=1.1)
        p = max(0, min(100, r["pct"]))
        D.rect(s, bx, y + .07, bw, .09, "EDEDED")
        D.rect(s, bx, y + .07, max(.02, bw * p / 100), .09, "1E6B3A" if p == 100 else INK)
        D.text(s, px, y - .02, .8, .25, f"{p}%", size=fs + .5, align="r")
        st = r.get("state", "progress")
        D.rect(s, dx, y + .04, .14, .14, COL[st], None, shape=MSO_SHAPE.OVAL)
        D.text(s, dx + .22, y, 2.2, .25, {"done": "Done", "progress": "In progress", "blocked": "Blocked", "todo": "Not started"}[st], size=fs - .5)
        if rk and r.get("risk"):
            RC = {"on_track": ("1E6B3A", "On track"), "watch": ("D98E04", "To watch"), "at_risk": (RED, "At risk")}[r["risk"]]
            if r["risk"] == "on_track":  # a small green check
                D.rect(s, rx + .01, y + .025, .15, .15, RC[0], None, shape=MSO_SHAPE.OVAL)
                D.text(s, rx + .01, y + .03, .15, .14, "\u2713", size=6.5, color=WHITE, light=False, align="c", anchor="m")
            if r["risk"] != "on_track":  # a small warning triangle, filled red when at risk, outlined orange to watch
                at = r["risk"] == "at_risk"
                D.rect(s, rx, y + .015, .17, .15, RC[0] if at else None, None if at else RC[0], .75, MSO_SHAPE.ISOSCELES_TRIANGLE)
                D.text(s, rx, y + .04, .17, .13, "!", size=6, color=WHITE if at else RC[0], light=False, align="c", anchor="m")
            D.text(s, rx + .25, y, 1.6, .25, RC[1], size=fs - .5, color=RC[0], light=r["risk"] == "on_track")
        if r.get("lever"):  # why it is at risk and the lever, under the line
            why, how = r["lever"]
            D.rect(s, MX, y + row_h - .07, W - 2 * MX, LEV - .06, "FBEDEB")
            D.text(s, MX + .1, y + row_h - .05, W - 2 * MX - .2, LEV - .08,
                   [[("Why  ", {"size": 7, "caps": True, "track": 1.2, "color": RED, "light": False}), (why + "   ", {"size": 7.3, "color": INK}),
                     ("Lever  ", {"size": 7, "caps": True, "track": 1.2, "color": RED, "light": False}), (how, {"size": 7.3, "color": INK})]], line=1.05)
            y += LEV
        D.line(s, MX, y + row_h - .06, W - MX, y + row_h - .06, "F0F0F0", .5)
        y += row_h
    if sl.get("note"):
        D.text(s, MX, H - .78, W - 2 * MX, .2, sl["note"], size=7, color=GREY)


KINDS = {"cover": k_cover, "contents": k_contents, "staffing": k_staffing, "design_grid": k_design_grid, "build": k_build, "upcoming": k_upcoming, "roadmap": k_roadmap, "critical": k_critical, "houses": k_houses, "build_phases": k_build_phases, "house_agenda": k_house_agenda, "divider": k_divider, "decisions": k_decisions, "slips": k_slips, "design_cards": k_design_cards, "decisions_big": k_decisions_big, "design_status": k_design_status, "design_simple": k_design_simple, "design_steps": k_design_steps, "design_lots": k_design_lots, "design_houses": k_design_houses, "tech_rows": k_tech_rows, "focus": k_focus, "envplan": k_envplan, "progress_rows": k_progress_rows, "validation_grid": k_validation_grid}
TOC = {"staffing": "Organization and staffing", "design_grid": "Design per House", "design_cards": "Design per House", "design_status": "Design per House", "design_simple": "Design per House", "design_steps": "Design per House", "design_lots": "Design per House", "build": "Build progress", "upcoming": "Coming up", "roadmap": "Road to go-live", "critical": "Critical path to go-live", "houses": "Order of the Houses", "build_phases": "Build progress", "house_agenda": "Demos and trainings", "divider": "Appendix", "decisions": "Latest decisions", "decisions_big": "What we decided", "slips": "What has slipped", "focus": "MFE and microservices", "envplan": "Testing environments", "progress_rows": "Main workstreams", "validation_grid": "Validations per House"}


def _toc(slides):
    """Agenda lines: every slide except the cover and the agenda, up to the appendix divider (named once)."""
    out = []
    for sl in slides:
        if sl["kind"] in ("cover", "contents") or sl.get("toc") is False or sl.get("hidden"):
            continue
        out.append((sl.get("toc") or TOC.get(sl["kind"], sl.get("title", "")), sl.get("toc_d", "")))
        if sl["kind"] == "divider":
            break
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mission"); ap.add_argument("--deck", required=True); ap.add_argument("--pptx", required=True)
    ap.add_argument("--today")
    a = ap.parse_args()
    root = Path(__file__).resolve().parents[5]
    mdir = None
    for cand in (Path.cwd() / "profiles" / a.mission, root / "profiles" / a.mission):
        if cand.exists():
            mdir = cand; break
    deck = json.loads((mdir / "dossier" / a.deck).read_text(encoding="utf-8"))
    ctx = {"mdir": mdir, "today": dt.date.fromisoformat(a.today) if a.today else dt.date.today(),
           "toc": _toc(deck["slides"])}
    D = Deck()
    for sl in deck["slides"]:
        KINDS[sl["kind"]](D, sl, ctx)
        if sl.get("hidden"):  # kept in the deck as an alternative layout, hidden in the slideshow
            D.p.slides[-1]._element.set("show", "0")
    D.p.save(a.pptx)
    print("ok :", a.pptx, f"({D.n} slides)")


if __name__ == "__main__":
    main()
