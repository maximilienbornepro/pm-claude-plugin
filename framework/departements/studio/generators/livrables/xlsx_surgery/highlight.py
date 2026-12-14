"""Pale yellow highlight of the cells changed in this update (previous highlight removed).
spec JSON: {"Actions": {"D-001": "row" | ["L","K"]}, "Links": {"row:70": "row"}, ...}"""
import zipfile,re,sys,html,json,xml.dom.minidom
src,out,spec=sys.argv[1],sys.argv[2],json.load(open(sys.argv[3]))
z=zipfile.ZipFile(src); P={n:z.read(n) for n in z.namelist()}
raw=re.findall(r'<si>(.*?)</si>',P['xl/sharedStrings.xml'].decode(),re.S)
txt=lambda x: html.unescape(''.join(re.findall(r'<t[^>]*>(.*?)</t>',x,re.S)))
st=P['xl/styles.xml'].decode()
dx=re.search(r'<dxfs count="(\d+)">(.*?)</dxfs>',st,re.S)
items=re.findall(r'<dxf>.*?</dxf>|<dxf/>',dx.group(2),re.S)
YEL='FFFFF9C4'
yels=[k for k,x in enumerate(items) if YEL in x and '<font' not in x and '<border' not in x]
hid=yels[0] if yels else None
if hid is None:
    items.append(f'<dxf><fill><patternFill patternType="solid"><fgColor rgb="{YEL}"/><bgColor rgb="{YEL}"/></patternFill></fill></dxf>'); hid=len(items)-1
    st=st[:dx.start()]+f'<dxfs count="{len(items)}">'+''.join(items)+'</dxfs>'+st[dx.end():]; P['xl/styles.xml']=st.encode()
wb=P['xl/workbook.xml'].decode(); rels=P['xl/_rels/workbook.xml.rels'].decode()
SH={nm:'xl/'+re.search(r'Id="%s"[^>]*Target="([^"]+)"'%rid,rels).group(1) for nm,rid in re.findall(r'<sheet name="([^"]+)"[^>]*r:id="(rId\d+)"',wb)}
for name,f in SH.items():
    s=P[f].decode()
    # drop the previous highlight of this sheet
    for yid in (yels or [hid]):
        s=re.sub(r'<conditionalFormatting sqref="[^"]*"><cfRule type="expression" dxfId="%d"[^>]*><formula>TRUE</formula></cfRule></conditionalFormatting>'%yid,'',s)
    want=spec.get(name)
    if want:
        lastcol=re.search(r'<dimension ref="[A-Z]+\d+:([A-Z]+)\d+"',s).group(1)
        rows={}
        for m in re.finditer(r'<row r="(\d+)"[^>]*>(.*?)</row>',s,re.S):
            r=int(m.group(1)); a=re.search(r'<c r="A%d"[^>]*?(?:t="s"[^>]*><v>(\d+)</v>|t="inlineStr"[^>]*><is><t[^>]*>([^<]*)</t>)'%r,m.group(2))
            if a: rows.setdefault(txt(raw[int(a.group(1))]) if a.group(1) else html.unescape(a.group(2)),[]).append(r)
        refs=[]
        for key,cols in want.items():
            rs=[int(key[4:])] if key.startswith('row:') else rows.get(key,[])
            assert rs,(name,key)
            for r in rs:
                refs+= [f'A{r}:{lastcol}{r}'] if cols=='row' else [f'{c}{r}' for c in cols]
        s=re.sub(r'(<cfRule [^>]*priority=")(\d+)"',lambda m:m.group(1)+str(int(m.group(2))+1)+'"',s)
        cf=f'<conditionalFormatting sqref="{" ".join(refs)}"><cfRule type="expression" dxfId="{hid}" priority="1"><formula>TRUE</formula></cfRule></conditionalFormatting>'
        m=re.search(r'<conditionalFormatting|<dataValidations|<hyperlinks|<printOptions|<pageMargins',s)
        s=s[:m.start()]+cf+s[m.start():]
    xml.dom.minidom.parseString(s.encode()); P[f]=s.encode()
with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as zo:
    for info in z.infolist(): zo.writestr(info,P[info.filename],compress_type=zipfile.ZIP_DEFLATED)
print('highlight dxf',hid,'sheets',list(spec))
