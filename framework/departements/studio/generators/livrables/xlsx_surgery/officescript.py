"""When the workbook is LOCKED on SharePoint (REST upload = 423, someone has it open): turn the changes into an Office
Script, run in Excel Online (Automatiser > Nouveau script > Créer dans l'Éditeur de code) through Claude in Chrome, in the
user's own session. The script writes inside the co-authoring session, so it works while others edit the file.
Compares, cell by cell and by address, the current SharePoint version and the target version, and prints ONE line of
TypeScript (typed as one line: the editor's auto-indent and auto-closing brackets do not break it).
Limits: cell values and formulas only (rich text is written plain: re-apply the bold title at the next full upload),
no conditional formats (the yellow highlight is applied at the next full upload).
Usage: officescript.py current.xlsx target.xlsx [Actions,Decisions,...]  > script.ts"""
import sys, json, datetime, openpyxl, warnings
warnings.filterwarnings('ignore')
cur, tgt = sys.argv[1], sys.argv[2]
sheets = sys.argv[3].split(',') if len(sys.argv) > 3 else ['Actions', 'Decisions', 'Information', 'Risks', 'Links']
A = openpyxl.load_workbook(cur); B = openpyxl.load_workbook(tgt)
EPOCH = datetime.datetime(1899, 12, 30)
def val(c):
    v = c.value
    if v is None: return ''
    if isinstance(v, datetime.datetime): return (v - EPOCH).days
    if hasattr(v, 'text'): return '=' + v.text  # array formula
    return v
ops = []
for n in sheets:
    a, b = A[n], B[n]
    for rb in b.iter_rows(min_row=7):
        for y in rb:
            x = a[y.coordinate]
            vx, vy = val(x), val(y)
            if vx != vy: ops.append([y.coordinate, vy])
    if ops and (not ops[-1] or ops[-1][0] != '#'): pass
    ops.append(['#', n])
# group ops per sheet
plan, curs = [], None
for o in ops:
    if o[0] == '#': plan.append([o[1], curs or []]); curs = None
    else: curs = (curs or []) + [o]
plan = [p for p in plan if p[1]]
print(f'function main(workbook: ExcelScript.Workbook) {{ const P = {json.dumps(plan, ensure_ascii=False)}; '
      'let n = 0; for (const [sh, cells] of P) { const ws = workbook.getWorksheet(sh); for (const [a, v] of cells) { '
      'const r = ws.getRange(a); if (typeof v === "string" && v.startsWith("=")) { r.setFormula(v); } else { r.setValue(v); } n++; } } '
      'console.log("cells written: " + n); }')
print(f'// {sum(len(p[1]) for p in plan)} cells', file=sys.stderr)
