"""Re-aggregation of public Kenneth French Data Library monthly series (202609 CRSP vintage).

Not a new strategy backtest: fixed published portfolios, no parameter choice.
Usage: download 25_Portfolios_5x5, 6_Portfolios_2x3, Portfolios_Formed_on_BE-ME,
25_Portfolios_ME_Prior_12_2, 10_Portfolios_Prior_12_2 and F-F_Research_Data_Factors CSV zips
from https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/data_library.html, unzip into DIR,
then run `python -I <script> DIR`. Raw files are not committed.
"""
import sys,math
D=sys.argv[1]
def table(fn, title):
    rows=open(f"{D}/{fn}",encoding='latin-1').read().splitlines()
    i=[k for k,r in enumerate(rows) if r.strip().startswith(title)][0]
    hdr=[h.strip() for h in rows[i+1].split(',')]
    out={}
    for r in rows[i+2:]:
        p=[x.strip() for x in r.split(',')]
        if len(p)<2 or not p[0].isdigit() or len(p[0])!=6: break
        out[p[0]]=dict(zip(hdr[1:],[float(x) for x in p[1:]]))
    return out
p=table("25_Portfolios_5x5.csv","Average Value Weighted Returns -- Monthly")
rows=open(f"{D}/F-F_Research_Data_Factors.csv",encoding='latin-1').read().splitlines()
ff={}
for r in rows:
    q=[x.strip() for x in r.split(',')]
    if len(q)==5 and q[0].isdigit() and len(q[0])==6: ff[q[0]]={'mkt':float(q[1])+float(q[4]),'rf':float(q[4]),'hml':float(q[3])}
print("last month",max(p),max(ff))
def cagr(ms,key):
    w=1
    for m in ms: w*=1+key(m)/100
    return (w**(12/len(ms))-1)*100, w
def span(a,b): return [m for m in sorted(p) if a<=m<=b and m in ff]
big=lambda m:p[m]['BIG HiBM']; mk=lambda m:ff[m]['mkt']
for a,b in [("192607","202609"),("192607","201912"),("200001","201912"),("202001","202609"),("202001","202412"),("201310","202609"),("202110","202609"),("201610","202609")]:
    ms=span(a,b); cb,wb=cagr(ms,big); cm,wm=cagr(ms,mk)
    print(a,b,len(ms),f"BIG HiBM {cb:.2f} MKT {cm:.2f} diff {cb-cm:+.2f}")
# log excess share after 2020
ms=span("192607","202609")
le=lambda m: math.log(1+big(m)/100)-math.log(1+mk(m)/100)
tot=sum(le(m) for m in ms); post=sum(le(m) for m in ms if m>="202001")
print("total log excess",tot,"post2020",post,"share",post/tot)
for y in range(2020,2027):
    ms=[m for m in sorted(p) if m.startswith(str(y)) and m in ff and m<="202609"]
    cb,_=cagr(ms,big); cm,_=cagr(ms,mk)
    rb=1;rm=1
    for m in ms: rb*=1+big(m)/100; rm*=1+mk(m)/100
    print(y,len(ms),f"BIG HiBM {100*(rb-1):.2f} MKT {100*(rm-1):.2f} rel {100*(rb-rm):+.2f}")
ms=span("202001","202609")
top=sorted(ms,key=lambda m:-(big(m)-mk(m)))[:8]
print("top months", [(m,round(big(m),2),round(mk(m),2)) for m in top])
bot=sorted(ms,key=lambda m:(big(m)-mk(m)))[:6]
print("worst months", [(m,round(big(m),2),round(mk(m),2)) for m in bot])
# contribution of top-6 months to log excess 2020+
pe=sum(le(m) for m in ms); print("2020+ log excess",pe,"top6",sum(le(m) for m in top[:6]))
# decade log excess
for a,b in [("192607","193912"),("194001","195912"),("196001","197912"),("198001","199912"),("200001","201912"),("202001","202609")]:
    s=span(a,b); print(a,b,round(sum(le(m) for m in s),3), round(sum(le(m) for m in s)/tot*100,1))
