"""Grey (finished) rows of the Actions tab: the static grey conditional format is re-pointed to the rows of the given IDs
(needed after a reorder, since the format stays on the old row numbers).
Usage: grey_rows.py in.xlsx out.xlsx A-018,A-029,..."""
import re, sys, os
sys.path.insert(0, os.path.dirname(__file__))
from xlsxlib import Book
src, out, ids = sys.argv[1], sys.argv[2], [i for i in sys.argv[3].split(',') if i]
b = Book(src)
st = b.P['xl/styles.xml'].decode()
items = re.findall(r'<dxf>.*?</dxf>|<dxf/>', re.search(r'<dxfs.*?</dxfs>', st, re.S).group(0), re.S)
gids = [k for k, x in enumerate(items) if ('FF7A746E' in x and 'FFE7E5E2' in x) or ('FF7F7F7F' in x and 'FFD4D4D4' in x)]  # grey fill, darker grey text
s = b.sheet('Actions'); RM = b.rowmap(s)
m = re.search(r'<conditionalFormatting sqref="([^"]*)"><cfRule type="expression" dxfId="(%s)"[^>]*><formula>TRUE</formula></cfRule></conditionalFormatting>' % '|'.join(map(str, gids)), s)
new = m.group(0).replace(m.group(1), ' '.join(f'A{RM[i]}:N{RM[i]}' for i in ids if i in RM))
b.put('Actions', s.replace(m.group(0), new, 1)); b.save(out, drop_calcchain=False)
print('grey rows', [RM.get(i) for i in ids])
