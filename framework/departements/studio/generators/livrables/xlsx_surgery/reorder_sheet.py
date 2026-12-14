"""Rows of a register tab (Decisions, Risks, Information) put in a given order, by ID in column A; the fixed row formats
(grey, yellow: conditional formats with formula TRUE on one row) follow their row. Data rows only (7 to 200).
Usage: reorder_sheet.py in.xlsx out.xlsx <sheet file, e.g. sheet4.xml> D-205,D-198,...   (IDs not listed stay at the end)"""
import zipfile, re, sys, html, xml.dom.minidom
src, out, part, order = sys.argv[1], sys.argv[2], 'xl/worksheets/' + sys.argv[3], sys.argv[4].split(',')
z = zipfile.ZipFile(src); P = {n: z.read(n) for n in z.namelist()}
s = P[part].decode()
sst = [html.unescape(''.join(re.findall(r'<t[^>]*>(.*?)</t>', x, re.S))) for x in re.findall(r'<si>(.*?)</si>', P['xl/sharedStrings.xml'].decode(), re.S)]
def idv(x, r):
    c = re.search(r'<c r="A%d"([^>]*?)(?:/>|>(.*?)</c>)' % r, x, re.S)
    if not c: return ''
    v = re.search(r'<v>(.*?)</v>', c.group(2) or '')
    if 't="s"' in c.group(1) and v: return sst[int(v.group(1))]
    t = re.search(r'<t[^>]*>(.*?)</t>', c.group(2) or '')
    return t.group(1) if t else (v.group(1) if v else '')
head, tail = s[:s.index('<sheetData>') + 11], s[s.index('</sheetData>'):]
body = s[s.index('<sheetData>') + 11:s.index('</sheetData>')]
rows = [(int(re.search(r'<row r="(\d+)"', m.group(0)).group(1)), m.group(0)) for m in re.finditer(r'<row r="\d+"[^>]*?(?<!/)>.*?</row>|<row r="\d+"[^>]*/>', body, re.S)]
data = [(r, x, idv(x, r)) for r, x in rows if 7 <= r <= 200 and re.match(r'[A-Z]-\d+$', idv(x, r) or '')]
slots = sorted(r for r, _, _ in data)
pos = {k: i for i, k in enumerate(order)}
ranked = sorted(data, key=lambda t: (pos.get(t[2], 10 ** 6), t[0]))
mp = {old: new for (old, _, _), new in zip(ranked, slots)}
def renum(x, old, new):
    x = re.sub(r'<row r="%d"' % old, f'<row r="{new}"', x, count=1)
    return re.sub(r'(<c r="[A-Z]+)%d"' % old, r'\g<1>%d"' % new, x)
moved = {mp[r]: renum(x, r, mp[r]) for r, x, _ in data}
outrows = sorted([moved.get(r, x) for r, x in rows], key=lambda x: int(re.search(r'<row r="(\d+)"', x).group(1)))
tail = re.sub(r'(<conditionalFormatting sqref=")([A-Z]+)(\d+):([A-Z]+)(\d+)("><cfRule type="expression"[^>]*><formula>TRUE</formula>)',
              lambda m: m.group(1) + m.group(2) + str(mp.get(int(m.group(3)), int(m.group(3)))) + ':' + m.group(4) + str(mp.get(int(m.group(5)), int(m.group(5)))) + m.group(6)
              if m.group(3) == m.group(5) else m.group(0), tail)
s2 = head + ''.join(outrows) + tail
xml.dom.minidom.parseString(s2.encode()); P[part] = s2.encode()
with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zo:
    for info in z.infolist():
        zo.writestr(info, P[info.filename], compress_type=zipfile.ZIP_DEFLATED)
print(part, 'moved', sum(1 for a, b in mp.items() if a != b), 'of', len(mp))
