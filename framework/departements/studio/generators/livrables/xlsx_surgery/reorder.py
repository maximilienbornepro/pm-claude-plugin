"""Actions tab back to the source order (deliverables.yml): rows moved by ID; notes follow; conditional formats stay
(an Excel sort moved the cells but not the formats, so the original order puts them back in line)."""
import zipfile, re, sys, html, xml.dom.minidom
src, out, ymlp = sys.argv[1:4]
order = re.findall(r'id: "([AD]-\d+)"', open(ymlp, encoding='utf-8').read())
z = zipfile.ZipFile(src); P = {n: z.read(n) for n in z.namelist()}
s = P['xl/worksheets/sheet1.xml'].decode()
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
data = [(r, x, idv(x, r)) for r, x in rows if 7 <= r <= 140 and idv(x, r)]
slots = sorted(r for r, _, _ in data)  # the rows that hold an action, in sheet order
pos = {k: i for i, k in enumerate(order)}
ranked = sorted(data, key=lambda t: (pos.get(t[2], 10 ** 6), t[0]))  # unknown IDs (new lines) keep their relative place at the end
mp = {old: new for (old, _, _), new in zip(ranked, slots)}
def renum(x, old, new):
    x = re.sub(r'<row r="%d"' % old, f'<row r="{new}"', x, count=1)
    return re.sub(r'(<c r="[A-Z]+)%d"' % old, r'\g<1>%d"' % new, x)
moved = {mp[r]: renum(x, r, mp[r]) for r, x, _ in data}
outrows = [moved.get(r, x) for r, x in rows]
outrows = sorted(outrows, key=lambda x: int(re.search(r'<row r="(\d+)"', x).group(1)))
s2 = head + ''.join(outrows) + tail
xml.dom.minidom.parseString(s2.encode()); P['xl/worksheets/sheet1.xml'] = s2.encode()
for k in ('xl/comments1.xml', 'xl/threadedComments/threadedComment1.xml'):
    if k in P:
        P[k] = re.sub(r'ref="([A-Z]+)(\d+)"', lambda m: f'ref="{m.group(1)}{mp.get(int(m.group(2)), int(m.group(2)))}"', P[k].decode()).encode()
if 'xl/drawings/vmlDrawing1.vml' in P:
    v = P['xl/drawings/vmlDrawing1.vml'].decode()
    def sh(m):
        x = m.group(0); o = int(re.search(r'<x:Row>(\d+)</x:Row>', x).group(1)); n = mp.get(o + 1, o + 1) - 1; d = n - o
        x = re.sub(r'<x:Row>\d+</x:Row>', f'<x:Row>{n}</x:Row>', x)
        return re.sub(r'<x:Anchor>([^<]*)</x:Anchor>', lambda a: '<x:Anchor>' + ', '.join(str(int(t) + d) if i in (2, 6) else t.strip() for i, t in enumerate(a.group(1).split(','))) + '</x:Anchor>', x)
    P['xl/drawings/vmlDrawing1.vml'] = re.sub(r'<v:shape\b.*?</v:shape>', lambda m: sh(m) if '<x:Row>' in m.group(0) else m.group(0), v, flags=re.S).encode()
with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zo:
    for info in z.infolist():
        zo.writestr(info, P[info.filename], compress_type=zipfile.ZIP_DEFLATED)
moved_n = sum(1 for a, b in mp.items() if a != b)
print('rows put back in the source order:', moved_n, 'moved of', len(mp), '| not in the source:', [i for _, _, i in data if i not in pos])
