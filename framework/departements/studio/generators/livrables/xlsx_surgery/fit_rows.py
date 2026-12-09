"""Restore the column widths of Actions and the RIDA tabs, then fit every row height to its text (links included)."""
import zipfile, re, html, math, sys, xml.dom.minidom
src, out = sys.argv[1:3]
z = zipfile.ZipFile(src); P = {n: z.read(n) for n in z.namelist()}
wb = P['xl/workbook.xml'].decode(); rel = P['xl/_rels/workbook.xml.rels'].decode()
def part(name):
    rid = re.search(r'<sheet name="%s"[^>]*r:id="([^"]+)"' % re.escape(name), wb).group(1)
    return 'xl/' + re.search(r'Id="%s"[^>]*Target="([^"]+)"' % rid, rel).group(1)
W = {"Actions": [8, 12.7, 20, 24, 29, 80, 22, 20.6, 16.3, 12, 16, 40, 34, 40],
     "Decisions": [9, 12, 20, 18, 62, 20, 16, 12, 12, 36, 52],
     "Information": [9, 12, 20, 18, 62, 20, 16, 12, 52],
     "Risks": [8, 15, 42, 13, 12, 44, 60, 20, 16, 13, 13, 52]}
sst = re.findall(r'<si>(.*?)</si>', P['xl/sharedStrings.xml'].decode(), re.S)
plain = lambda x: html.unescape(''.join(re.findall(r'<t[^>]*>(.*?)</t>', x, re.S)))
def cval(c):
    if not c or '<f' in c and 't="str"' not in c and 't="inlineStr"' not in c and 't="s"' not in c: return ''
    if 't="s"' in c:
        v = re.search(r'<v>(\d+)</v>', c); return plain(sst[int(v.group(1))]) if v else ''
    if 't="inlineStr"' in c: return plain(c)
    v = re.search(r'<v>(.*?)</v>', c, re.S); return html.unescape(v.group(1)) if v else ''
# links per RIDA line (Links tab, column A)
lk = P[part("Links")].decode()
nlinks = {}
for r, inner in re.findall(r'<row r="(\d+)"[^>]*?(?<!/)>(.*?)</row>', lk, re.S):
    if int(r) < 7: continue
    a = cval((re.search(r'<c r="A%s"[^>]*?(?:/>|>.*?</c>)' % r, inner, re.S) or [None])[0])
    if a: nlinks[a] = nlinks.get(a, 0) + 1
L = lambda n: ''.join(chr(65 + n))
for name, widths in W.items():
    p = part(name); s = P[p].decode()
    hid = re.search(r'<col min="1" max="1"[^>]*hidden="1"', s) is not None
    cols = ''.join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"{" hidden=\"1\"" if i == 1 and hid else ""}/>' for i, w in enumerate(widths, 1))
    s = re.sub(r'<cols>.*?</cols>', '<cols>' + cols + '</cols>', s, flags=re.S)
    linked_col = {"Decisions": 10, "Information": 8, "Risks": 11}.get(name)  # 0-based index of « Linked actions »
    def row(m):
        r, at, inner = int(m.group(1)), m.group(2), m.group(3)
        if r < 7: return m.group(0)
        lines = 1
        for i, w in enumerate(widths):
            c = (re.search(r'<c r="%s%d"[^>]*?(?:/>|>.*?</c>)' % (L(i), r), inner, re.S) or [None])[0]
            t = cval(c)
            if t:
                cpl = max(6, w * 0.85)
                lines = max(lines, sum(max(1, math.ceil(len(x) / cpl)) for x in t.split('\n')))
        if linked_col is not None:
            idc = cval((re.search(r'<c r="A%d"[^>]*?(?:/>|>.*?</c>)' % r, inner, re.S) or [None])[0])
            n = nlinks.get(idc, 0)
            if n: lines = max(lines, n * math.ceil(62 / (widths[linked_col] * 0.85)))
        if lines == 1 and not cval((re.search(r'<c r="A%d"[^>]*?(?:/>|>.*?</c>)' % r, inner, re.S) or [None])[0]) and name == "Actions":
            return m.group(0)
        h = max(30, round(14.5 * lines + 12, 1))
        at = re.sub(r'\sht="[\d.]+"', '', at); at = re.sub(r'\scustomHeight="\d"', '', at)
        return f'<row r="{r}"{at} ht="{h}" customHeight="1">{inner}</row>'
    s = re.sub(r'<row r="(\d+)"([^>]*?)(?<!/)>(.*?)</row>', row, s, flags=re.S)
    xml.dom.minidom.parseString(s.encode()); P[p] = s.encode()
with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zo:
    for info in z.infolist():
        zo.writestr(info, P[info.filename], compress_type=zipfile.ZIP_DEFLATED)
print('widths restored and rows fitted')
