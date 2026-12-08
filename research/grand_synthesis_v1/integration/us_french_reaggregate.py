"""Re-aggregation of public Kenneth French Data Library monthly series (202609 CRSP vintage).

Not a new strategy backtest: fixed published portfolios, no parameter choice.
Usage: download 25_Portfolios_5x5, 6_Portfolios_2x3, Portfolios_Formed_on_BE-ME,
25_Portfolios_ME_Prior_12_2, 10_Portfolios_Prior_12_2 and F-F_Research_Data_Factors CSV zips
from https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html, unzip into DIR,
then run `python -I <script> DIR`. Raw files are not committed.
"""
import sys,statistics as st
D=sys.argv[1]
def table(fn,title,nth=0):
    rows=open(f"{D}/{fn}",encoding='latin-1').read().splitlines()
    i=[k for k,r in enumerate(rows) if r.strip().startswith(title)][nth]
    hdr=[h.strip() for h in rows[i+1].split(',')]; out={}
    for r in rows[i+2:]:
        p=[x.strip() for x in r.split(',')]
        if len(p)<2 or not p[0].isdigit(): break
        out[p[0]]=dict(zip(hdr[1:],[float(x) for x in p[1:]]))
    return out
p25=table("25_Portfolios_5x5.csv","Average Value Weighted Returns -- Monthly")
p6=table("6_Portfolios_2x3.csv","Average Value Weighted Returns -- Monthly")
bm=table("Portfolios_Formed_on_BE-ME.csv","Value Weight Returns -- Monthly")
mv=table("25_Portfolios_ME_Prior_12_2.csv","Average Value Weighted Returns -- Monthly")
dv=table("10_Portfolios_Prior_12_2.csv","Value Weight Returns -- Monthly")
rows=open(f"{D}/F-F_Research_Data_Factors.csv",encoding='latin-1').read().splitlines(); ff={}
for r in rows:
    q=[x.strip() for x in r.split(',')]
    if len(q)==5 and q[0].isdigit() and len(q[0])==6: ff[q[0]]=float(q[1])+float(q[4])
S={"MKT":lambda m:ff[m],
 "V5 BIG HiBM(5x5)":lambda m:p25[m]['BIG HiBM'],
 "V2 BIG HiBM(2x3)":lambda m:p6[m]['BIG HiBM'],
 "V BM Hi30":lambda m:bm[m]['Hi 30'],
 "M BIG HiPRIOR(5x5)":lambda m:mv[m]['BIG HiPRIOR'],
 "M D10 VW":lambda m:dv[m]['Hi PRIOR'],
 "VM 50/50(2x3V+BIGmom)":lambda m:0.5*p6[m]['BIG HiBM']+0.5*mv[m]['BIG HiPRIOR']}
months=[m for m in sorted(ff) if m in p25 and m in mv and m in dv and m>="192701" and m<="202609"]
def wealth(ms,f):
    w=1
    for m in ms: w*=1+f(m)/100
    return w
def cagr(ms,f): return (wealth(ms,f)**(12/len(ms))-1)*100
def mdd(ms,f):
    w=1;pk=1;dd=0
    for m in ms:
        w*=1+f(m)/100; pk=max(pk,w); dd=min(dd,w/pk-1)
    return dd*100
names=list(S)
print("## windows (CAGR %, diff vs MKT pp)")
for lab,a,b in [("1927-01~2026-09","192701","202609"),("1963-07~2026-09","196307","202609"),("2000-01~2026-09","200001","202609"),("2013-01~2026-09","201301","202609"),("최근120m 2016-10~2026-09","201610","202609"),("최근60m 2021-10~2026-09","202110","202609"),("2020-01~2026-09","202001","202609")]:
    ms=[m for m in months if a<=m<=b]; M=cagr(ms,S["MKT"])
    print("|",lab,"|",f"{M:.2f}","|"," | ".join(f"{cagr(ms,S[n]):.2f} ({cagr(ms,S[n])-M:+.2f})" for n in names[1:]),"|")
print("## yearly 2000-2026 total return % ; W/L vs MKT")
for y in range(2000,2027):
    ms=[m for m in months if m.startswith(str(y))]
    M=(wealth(ms,S["MKT"])-1)*100
    cells=[]
    for n in names[1:]:
        r=(wealth(ms,S[n])-1)*100; cells.append(f"{r:.1f}{'W' if r>M else 'L'}")
    print("|",y,"|",f"{M:.1f}","|"," | ".join(cells),"|")
print("## events: cum return %, rel (wealth ratio-1) %, MDD in window %, months to regain pre-event peak from window start")
ev=[("1997-07~1998-12 아시아·LTCM","199707","199812"),("2000-03~2002-09 닷컴","200003","200209"),("2007-10~2009-02 금융위기","200710","200902"),("2020-02~2020-03 코로나 급락","202002","202003"),("2020-04~2020-12 반등","202004","202012"),("2022-01~2022-12 긴축","202201","202212"),("2023-01~2026-09 AI·반도체","202301","202609")]
for lab,a,b in ev:
    ms=[m for m in months if a<=m<=b]
    out=[]
    for n in names:
        w=wealth(ms,S[n]); wm=wealth(ms,S["MKT"])
        # recovery: from window start wealth=1, months after start until wealth>=1 again after first dropping below
        after=[m for m in months if m>=a]; ww=1; below=False; rec=None
        for i,m in enumerate(after):
            ww*=1+S[n](m)/100
            if ww<1 and m<=b: below=True  # only a loss that occurs inside the event window counts
            if below and ww>=1: rec=i+1; break
        out.append(f"{(w-1)*100:.1f} / {(w/wm-1)*100:+.1f} / {mdd(ms,S[n]):.1f} / {rec if below else 0}")
    print("|",lab,"|"," | ".join(out),"|")
print("## holding horizons, 1963-07~2026-09 overlapping: share of windows beating MKT, median rel %ann, worst rel %ann")
ms=[m for m in months if m>="196307"]
for h in [6,12,24,36,48,60]:
    cells=[]
    for n in names[1:]:
        rels=[]
        for i in range(len(ms)-h+1):
            w=wealth(ms[i:i+h],S[n]); wm=wealth(ms[i:i+h],S["MKT"])
            rels.append(((w/wm)**(12/h)-1)*100)
        cells.append(f"{sum(r>0 for r in rels)/len(rels)*100:.0f}% / {st.median(rels):+.1f} / {min(rels):+.1f}")
    print("|",h,"|"," | ".join(cells),"|")
print("## same, 2000-01~2026-09")
ms=[m for m in months if m>="200001"]
for h in [6,12,24,36,48,60]:
    cells=[]
    for n in names[1:]:
        rels=[]
        for i in range(len(ms)-h+1):
            w=wealth(ms[i:i+h],S[n]); wm=wealth(ms[i:i+h],S["MKT"])
            rels.append(((w/wm)**(12/h)-1)*100)
        cells.append(f"{sum(r>0 for r in rels)/len(rels)*100:.0f}% / {st.median(rels):+.1f} / {min(rels):+.1f}")
    print("|",h,"|"," | ".join(cells),"|")
print("names",names)
