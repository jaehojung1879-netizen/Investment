"""Re-aggregation of public Kenneth French Data Library monthly series (202609 CRSP vintage).

Not a new strategy backtest: fixed published portfolios, no parameter choice.
Usage: download 25_Portfolios_5x5, 6_Portfolios_2x3, Portfolios_Formed_on_BE-ME,
25_Portfolios_ME_Prior_12_2, 10_Portfolios_Prior_12_2 and F-F_Research_Data_Factors CSV zips
from https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html, unzip into DIR,
then run `python -I <script> DIR`. Raw files are not committed.
"""
import sys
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
mv=table("25_Portfolios_ME_Prior_12_2.csv","Average Value Weighted Returns -- Monthly")
nf=table("25_Portfolios_ME_Prior_12_2.csv","Number of Firms in Portfolios")
dv=table("10_Portfolios_Prior_12_2.csv","Value Weight Returns -- Monthly")
de=table("10_Portfolios_Prior_12_2.csv","Average Equal Weighted Returns -- Monthly")
dn=table("10_Portfolios_Prior_12_2.csv","Number of Firms in Portfolios")
rows=open(f"{D}/F-F_Research_Data_Factors.csv",encoding='latin-1').read().splitlines(); ff={}
for r in rows:
    q=[x.strip() for x in r.split(',')]
    if len(q)==5 and q[0].isdigit() and len(q[0])==6: ff[q[0]]=float(q[1])+float(q[4])
def cg(ms,f):
    w=1
    for m in ms: w*=1+f(m)/100
    return (w**(12/len(ms))-1)*100
print("cols dv",list(dv['202609'].keys()))
series={"D10 VW (all)":lambda m:dv[m]['Hi PRIOR'],"D10 EW (all)":lambda m:de[m]['Hi PRIOR'],"BIG HiPRIOR (5x5 VW)":lambda m:mv[m]['BIG HiPRIOR'],"SMALL HiPRIOR (5x5 VW)":lambda m:mv[m]['SMALL HiPRIOR'],"ME3 PRIOR5":lambda m:mv[m]['ME3 PRIOR5']}
for a,b in [("192701","202609"),("196307","202609"),("200001","202609"),("201310","202609"),("202001","202609"),("201610","202609"),("202110","202609")]:
    ms=[m for m in sorted(dv) if a<=m<=b and m in ff and m in mv]
    M=cg(ms,lambda m:ff[m])
    print(a,b,"MKT",round(M,2)," ".join(f"{k}:{cg(ms,f)-M:+.2f}" for k,f in series.items()))
print("firms 202609: D10",dn['202609']['Hi PRIOR'],"BIG HiPRIOR",nf['202609']['BIG HiPRIOR'],"SMALL HiPRIOR",nf['202609']['SMALL HiPRIOR'])
