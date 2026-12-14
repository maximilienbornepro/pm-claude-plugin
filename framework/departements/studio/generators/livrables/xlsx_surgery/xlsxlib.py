"""Surgical edits on the SharePoint actions workbook (xlsx), at the XML level: the file is never regenerated.
Usage in a patch script:
    from xlsxlib import Book
    b = Book(src)
    b.set_cells('Actions', 'A-031', [('F', 'rich', (title, desc)), ('L', 's', impact), ('I', 'num', 46366)])
    b.new_row('Actions', tpl_id='A-057', values={...})   # fills the first empty pre-formatted row
    b.save(out)
Cell kinds: 's' text, 'num' number (Excel date serial: 09/12/2026 = 46365), 'rich' (bold title + normal description),
'empty', or a callable (ref, style) -> XML. Rows are found by their ID in column A."""
import zipfile, re, html, xml.dom.minidom

E = lambda t: html.escape(t, quote=False)
RB = '<rPr><b/><sz val="10"/><color rgb="FF2B2B2B"/><rFont val="Montserrat"/></rPr>'
RN = '<rPr><sz val="10"/><color rgb="FF2B2B2B"/><rFont val="Montserrat"/></rPr>'
inl = lambda ref, s, t: f'<c r="{ref}" s="{s}" t="inlineStr"><is><t xml:space="preserve">{E(t)}</t></is></c>'
rich = lambda ref, s, ti, de: (f'<c r="{ref}" s="{s}" t="inlineStr"><is><r>{RB}<t xml:space="preserve">{E(ti)}</t></r>'
                               f'<r>{RN}<t xml:space="preserve">{E(chr(10) + de)}</t></r></is></c>')
num = lambda ref, s, v: f'<c r="{ref}" s="{s}"><v>{v}</v></c>'
CELL = r'<c r="%s"(?:[^>]*?/>|(?:\s[^>]*?)?(?<!/)>.*?</c>)'


def setc(x, ref, new):
    x2, n = re.subn(CELL % ref, new, x, count=1, flags=re.S)
    assert n == 1, ref
    return x2


def sty(x, ref):
    return re.search(r'<c r="%s"[^>]*?\ss="(\d+)"' % ref, x).group(1)


def getrow(s, r):
    return re.search(r'<row r="%d"(?:[^>]*/>|[^>]*>.*?</row>)' % r, s, re.S).group(0)


class Book:
    def __init__(self, src):
        self.z = zipfile.ZipFile(src)
        self.P = {n: self.z.read(n) for n in self.z.namelist()}
        self.raw = re.findall(r'<si>(.*?)</si>', self.P['xl/sharedStrings.xml'].decode(), re.S)
        wb = self.P['xl/workbook.xml'].decode(); rels = self.P['xl/_rels/workbook.xml.rels'].decode()
        self.SH = {nm: 'xl/' + re.search(r'Id="%s"[^>]*Target="([^"]+)"' % rid, rels).group(1)
                   for nm, rid in re.findall(r'<sheet name="([^"]+)"[^>]*r:id="(rId\d+)"', wb)}

    def txt(self, x):
        return html.unescape(''.join(re.findall(r'<t[^>]*>(.*?)</t>', x, re.S)))

    def sheet(self, name):
        return self.P[self.SH[name]].decode()

    def put(self, name, s):
        self.P[self.SH[name]] = s.encode()

    def rowmap(self, s):
        d = {}
        for m in re.finditer(r'<row r="(\d+)"[^>]*>(.*?)</row>', s, re.S):
            r = int(m.group(1))
            a = re.search(r'<c r="A%d"[^>]*?(?:t="s"[^>]*><v>(\d+)</v>|t="inlineStr"[^>]*><is><t[^>]*>([^<]*)</t>)' % r, m.group(2))
            if a:
                d[self.txt(self.raw[int(a.group(1))]) if a.group(1) else html.unescape(a.group(2))] = r
        return d

    def cell_text(self, x, ref):
        c = re.search(CELL % ref, x, re.S).group(0)
        if 't="s"' in c:
            return self.txt(self.raw[int(re.search(r'<v>(\d+)</v>', c).group(1))])
        return self.txt(c)

    def get_text(self, sheet, ident, col):
        s = self.sheet(sheet); r = self.rowmap(s)[ident]
        return self.cell_text(getrow(s, r), f'{col}{r}')

    def set_cells(self, sheet, ident, cells):
        s = self.sheet(sheet); r = self.rowmap(s)[ident]; x = getrow(s, r); y = x
        for col, kind, val in cells:
            ref = f'{col}{r}'; st = sty(y, ref)
            new = (rich(ref, st, *val) if kind == 'rich' else num(ref, st, val) if kind == 'num'
                   else f'<c r="{ref}" s="{st}"/>' if kind == 'empty' else val(ref, st) if callable(kind) or kind == 'raw'
                   else inl(ref, st, val))
            if kind == 'raw': new = val(ref, st)
            y = setc(y, ref, new)
        self.put(sheet, s.replace(x, y, 1)); return r

    def decision_link(self, ident):
        """Column M formula of the Actions tab, pointing at decision `ident` (copied from an existing link)."""
        s = self.sheet('Actions')
        f = re.search(r'<f>([^<]*HYPERLINK[^<]*?)</f>', s).group(1)
        old = re.search(r'D-\d+', f).group(0)
        return lambda ref, st: f'<c r="{ref}" s="{st}" t="str"><f>{f.replace(old, ident)}</f><v></v></c>'

    def free_rows(self, sheet, first=7, last=140):
        used = set(self.rowmap(self.sheet(sheet)).values())
        return [r for r in range(first, last + 1) if r not in used]

    @staticmethod
    def fix_arrays(s):
        """A row cloned from another keeps the array formula of its source (ref="K34" in K35): overlapping arrays
        make Excel « repair » the workbook. Each array formula is put back on its own cell and row."""
        def fix(m):
            col, row, attrs, ref, form = m.groups()
            if ref == col + row: return m.group(0)
            src = re.match(r'[A-Z]+(\d+)$', ref).group(1)
            form = re.sub(r'(?<![$A-Z])([A-Z]{1,3})%s(?!\d)' % src, lambda k: k.group(1) + row, form)
            return f'<c r="{col}{row}"{attrs}><f t="array" ref="{col}{row}">{form}</f>'
        return re.sub(r'<c r="([A-Z]+)(\d+)"([^>]*)><f t="array" ref="([A-Z]+\d+)">(.*?)</f>', fix, s)

    def save(self, out, drop_calcchain=True):
        for k in self.P:
            if re.match(r'xl/worksheets/sheet\d+\.xml$', k): self.P[k] = self.fix_arrays(self.P[k].decode()).encode()
            if k.endswith('.xml'): xml.dom.minidom.parseString(self.P[k])
        if drop_calcchain:  # a stale calcChain makes Excel « repair » the workbook
            self.P['[Content_Types].xml'] = re.sub(rb'<Override[^>]*calcChain[^>]*/>', b'', self.P['[Content_Types].xml'])
            self.P['xl/_rels/workbook.xml.rels'] = re.sub(rb'<Relationship[^>]*calcChain[^>]*/>', b'', self.P['xl/_rels/workbook.xml.rels'])
        with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zo:
            for info in self.z.infolist():
                if drop_calcchain and info.filename == 'xl/calcChain.xml': continue
                zo.writestr(info, self.P[info.filename], compress_type=zipfile.ZIP_DEFLATED)
