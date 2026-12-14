"""What changed between two versions of the workbook (values only), by ID in column A: run it on the SharePoint
version against the last one we published, BEFORE any upload, to rebase on the edits made by others in Excel.
Usage: diff_xlsx.py old.xlsx new.xlsx"""
import sys, openpyxl, warnings
warnings.filterwarnings('ignore')
A, B = (openpyxl.load_workbook(p) for p in sys.argv[1:3])
for n in B.sheetnames:
    if n not in A.sheetnames: print('NEW SHEET', n); continue
    if n == 'Links':
        la = {(r[0].value, r[1].value) for r in A[n].iter_rows() if r[0].value}
        lb = {(r[0].value, r[1].value) for r in B[n].iter_rows() if r[0].value}
        for x in sorted(lb - la, key=str): print('Links +', x)
        for x in sorted(la - lb, key=str): print('Links -', x)
        continue
    ka = {r[0].value: r for r in A[n].iter_rows() if r[0].value}
    for rb in B[n].iter_rows():
        k = rb[0].value
        if not k: continue
        ra = ka.get(k)
        if ra is None: print(n, 'NEW', k); continue
        for x, y in zip(ra, rb):
            vx, vy = str(x.value), str(y.value)
            if vx != vy and not vx.startswith('<openpyxl'): print(n, k, y.column_letter, repr(vx[:160]), '->', repr(vy[:160]))
    kb = {r[0].value for r in B[n].iter_rows() if r[0].value}
    for k in ka:
        if k not in kb: print(n, 'REMOVED', k)
