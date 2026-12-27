# 무료 공시 원문(SEC XBRL)과 공개 가격으로 13개 재무 신호를 계산한다. 정의는 OSAP v2.1.0 공개 코드 기준
import numpy as np,pandas as pd,warnings
warnings.filterwarnings('ignore')
from fractions import Fraction
FS="GP RoE OperProfRD CashProd AssetGrowth Accruals ShareIss1Y NetEquityFinance BM CF RevenueSurprise EarningsSurprise DelCOA".split()
nan=np.nan; ok=lambda v:v==v; z0=lambda v:0. if v!=v else v
add=lambda a,n:(lambda q:q//12*100+q%12+1)(a//100*12+a%100-1+n); eom=lambda a:pd.Timestamp(a//100,a%100,1)+pd.offsets.MonthEnd(0)
def ym7(d): d=d-pd.Timedelta(days=7); return d.year*100+d.month      # 52·53주 결산의 귀속 월
REV=["Revenues","RevenueFromContractWithCustomerExcludingAssessedTax","SalesRevenueNet","RevenueFromContractWithCustomerIncludingAssessedTax","SalesRevenueGoodsNet","RevenuesNetOfInterestExpense"]
class Px:
    """월말 가격(현재 분할 기준)과 분할 계수. 주식 수를 바꾸지 않는 비정수 조정(기업분할)은 따로 되돌린다"""
    def __init__(s,D):
        x=pd.read_parquet(D+"/px.parquet").sort_values("ts").drop_duplicates(["t","ym"],keep="last"); s.c=x.pivot(index="ym",columns="t",values="c"); s.sp={}; s.odd={}
        for r in pd.read_parquet(D+"/splits.parquet").itertuples():
            f=Fraction(r.k).limit_denominator(100); real=abs(float(f)-r.k)<1e-6 and (min(f.numerator,f.denominator)==1 or max(f.numerator,f.denominator)<=20) and not .9<r.k<1.02
            (s.sp if real else s.odd).setdefault(r.t,[]).append((r.d.normalize(),r.k))
        s.CC={t:s.c[t] for t in s.c}
    def adj(s,t,d): return float(np.prod([k for e,k in s.sp.get(t,[]) if e>d])) if t in s.sp else 1.
    def P(s,t,ym):
        q=s.CC.get(t); v=nan if q is None or ym not in q.index else q[ym]
        for e,k in s.odd.get(t,[]):
            if e>eom(ym): v*=k
        return v
class Firm:
    def __init__(s,D,cik): s.D=D; s.g=pd.read_parquet(f"{D}/{int(cik)}.pq"); s.g["days"]=(s.g.end-s.g.start).dt.days; s.g=s.g.sort_values(["filed","accn"],kind="stable")
    def at(s,asof): 
        g=s.g[s.g.filed<=asof]; f=g[g.start.notna()]; b=g[g.start.isna()]; s.an=f[(f.days>340)&(f.days<390)&f.form.str.startswith(("10-K","20-F","40-F"))]; s.fl=f; s.bs=b
        s.A={}
        for t,e,v,fd,ac in zip(s.an.tag,s.an.end,s.an.val,s.an.filed,s.an.accn): s.A.setdefault((t,e),(v,fd,ac))
        s.B={}
        for t,e,v,fd,ac in zip(b.tag,b.end,b.val,b.filed,b.accn): s.B.setdefault((t,e),(v,fd,ac))
        return s
def unitfix(v,ref):
    """기업이 천주·백만주 단위로 잘못 신고한 주식 수를 바로잡는다 (이웃 분기 중앙값 대비)"""
    if not(ref>0 and v>0): return v
    for m in(1e3,1e6,1e-3,1e-6):
        if .5<v*m/ref<2 : return v*m
    return v
def wshares(F):
    """분기 가중평균 주식 수. 4분기는 연간×4 − 앞 세 분기 (Compustat 관행)"""
    if getattr(F,"_w",None) is not None and F._wk==len(F.fl): return F._w
    w=F.fl[F.fl.tag.isin(["WeightedAverageNumberOfSharesOutstandingBasic","WeightedAverageNumberOfShareOutstandingBasicAndDiluted"])&(F.fl.val>0)]; q=w[(w.days>75)&(w.days<105)].drop_duplicates("end",keep="first").set_index("end").val.sort_index(); y=w[(w.days>340)&(w.days<390)].drop_duplicates("end",keep="first").set_index("end").val
    if len(q): r=q.rolling(9,center=True,min_periods=1).median(); q=pd.Series([unitfix(v,m) for v,m in zip(q,r)],index=q.index)
    L=q.to_dict()
    for e,v in y.items():
        if e in L: continue
        p=[x for d,x in q.items() if 75<(e-d).days<290]; v=unitfix(v,np.median(p)) if p else v; z=4*v-sum(p) if len(p)==3 else nan; L[e]=z if .5*v<z<1.5*v else v
    F._w=pd.Series(L,index=pd.DatetimeIndex(list(L)),dtype=float).sort_index(); F._wk=len(F.fl); return F._w
def shares(F,px,t,ym,o):
    """월말 시점 주식 수(현재 분할 기준). 표지 주식 수 → 재무상태표 주식 수 → 가중평균 순. 서로 크게 어긋나면 가중평균과 가까운 값"""
    lim=eom(ym); C=[]; lo=lim-pd.Timedelta(days=200)
    q=F.bs[(F.bs.tag=="EntityCommonStockSharesOutstanding")&(F.bs.end<=lim)&(F.bs.end>lo)&(F.bs.val>0)]
    if len(q): qf=q[q.filed<=lim]; r=(qf if len(qf) else q).sort_values(["end","filed"]).iloc[-1]; C.append(("cover",r.end,r.val*px.adj(t,r.end)))   # 월말까지 공시된 표지
    q=F.bs[(F.bs.tag=="CommonStockSharesOutstanding")&(F.bs.end<=lim)&(F.bs.end>lo)&(F.bs.val>0)]
    if len(q): r=q[q.end==q.end.max()].iloc[0]; C.append(("bs",r.end,r.val*px.adj(t,r.filed)))
    q=F.fl[F.fl.tag.isin(["WeightedAverageNumberOfSharesOutstandingBasic","WeightedAverageNumberOfShareOutstandingBasicAndDiluted"])&(F.fl.end<=lim)&(F.fl.end>lo)&(F.fl.val>0)]; w=nan
    if len(q):
        q=q[q.end==q.end.max()]; r=q.sort_values(["days","filed"]).iloc[0]; z=wshares(F); z=z[z.index<=lim]; w=(unitfix(r.val,z.iloc[-5:].median()) if len(z) else r.val)*px.adj(t,r.filed); C.append(("wavg",r.end,w))
        C=[(n,e,unitfix(v,w) if n!="wavg" else v) for n,e,v in C]
    if not C: return nan
    V={n:v for n,e,v in C}
    if len(V)==3 and min(abs(V["cover"]/V["wavg"]-1),abs(V["cover"]/V["bs"]-1))>.15 and abs(V["bs"]/V["wavg"]-1)<.15: return V["bs"]
    if ok(w):
        for n,e,v in C:
            if .7<v/w<1.43: return v
        return w
    return C[0][2]
def surprise(x,ql,maxgap=125):
    x=x[x.index<=ql]
    if len(x)<6 or (ql-x.index[-1]).days>maxgap: return nan
    k=[(e-pd.Timedelta(days=20)).year*12+(e-pd.Timedelta(days=20)).month for e in x.index]; k=[int(round((v-k[-1])/3)) for v in k]; x=pd.Series(x.values,index=k); x=x[~x.index.duplicated(keep="last")]; x=x.reindex(range(x.index[0],1))
    G=x-x.shift(4); dr=pd.concat([G.shift(i) for i in range(1,9)],axis=1).mean(axis=1); s=G-dr; h=pd.concat([s.shift(i) for i in range(1,9)],axis=1); sd=h.std(axis=1,ddof=1); 
    if not sd.iloc[-1]>1e-8: return nan
    v=s.iloc[-1]/sd.iloc[-1]; return v if np.isfinite(v) else nan
def quarters(F,tags,mode="sum3",how="first"):
    """분기 단독값. 4분기는 연간에서 앞 세 분기 합(없으면 9개월 누적)을 뺀다"""
    L={}
    for t in tags:
        u=F.fl[F.fl.tag==t].drop_duplicates(["start","end"],keep="first"); q=u[(u.days>75)&(u.days<105)].drop_duplicates("end",keep="first"); z=dict(zip(q.end,q.val)); h=u[(u.days>165)&(u.days<200)]; n=u[(u.days>250)&(u.days<290)]; y=u[(u.days>340)&(u.days<390)]
        for x in h.itertuples():      # 누적만 제출한 2분기
            if x.end not in z:
                p=[v for e,v in z.items() if 75<(x.end-e).days<105]; 
                if p: z[x.end]=x.val-p[0]
        for x in n.itertuples():
            if x.end not in z:
                m=h[abs((h.start-x.start).dt.days)<=5]
                if len(m): z[x.end]=x.val-m.val.iloc[0]
        for x in y.itertuples():
            if x.end in z: continue
            p=[v for e,v in z.items() if 75<(x.end-e).days<290]; m=n[abs((n.start-x.start).dt.days)<=5]
            if mode=="sum3" and len(p)==3: z[x.end]=x.val-sum(p)
            elif len(m): z[x.end]=x.val-m.val.iloc[0]
            elif len(p)==3: z[x.end]=x.val-sum(p)
        for e,v in z.items():
            if e not in L: L[e]=v
            elif how=="max": L[e]=max(L[e],v)
    x=pd.Series(L,index=pd.DatetimeIndex(list(L)),dtype=float).sort_index(); n=F.fl.groupby("end").size(); keep=[]
    for e in x.index:
        if keep and (e-keep[-1]).days<=20:
            if n.get(e,0)>n.get(keep[-1],0): keep[-1]=e
        else: keep.append(e)
    return x[keep]
def one(F,px,t,a,asof,me,opt=None,sic=None):
    """me(ym) -> 회사 전체 시가총액(달러). 반환: 원시 신호와 근거"""
    opt=opt or {}; F.at(asof); an=F.an; lim=add(a,-6); fy=an[an.tag.isin(["NetIncomeLoss","ProfitLoss","NetIncomeLossAvailableToCommonStockholdersBasic"]+REV)].end.unique(); fy=sorted(e for e in fy if ym7(e)<=lim); o={k:nan for k in FS}
    if fy and (a//100*12+a%100)-(lim_:=ym7(fy[-1]))//100*12-lim_%100<=18:
        e1=fy[-1]; pv=[e for e in fy if 340<(e1-e).days<390]; e0=pv[-1] if pv else None
        f=lambda e,*T:next((F.A[(x,e)][0] for x in T if (x,e) in F.A),nan); b=lambda e,*T:next((F.B[(x,e)][0] for x in T if (x,e) in F.B),nan)
        def bal(e):
            if e is None: return (nan,)*6
            at=b(e,"Assets","LiabilitiesAndStockholdersEquity"); act=b(e,"AssetsCurrent"); ch=b(e,"CashCashEquivalentsAndShortTermInvestments","CashCashEquivalentsAndMarketableSecurities"); cc=b(e,"CashAndCashEquivalentsAtCarryingValue","Cash"); rc=z0(b(e,"RestrictedCashCurrent","RestrictedCashAndInvestmentsCurrent","RestrictedCashAndCashEquivalentsAtCarryingValue"))
            st=b(e,"ShortTermInvestments","MarketableSecuritiesCurrent","AvailableForSaleSecuritiesDebtSecuritiesCurrent","AvailableForSaleSecuritiesCurrent","DebtSecuritiesAvailableForSaleExcludingAccruedInterestCurrent","HeldToMaturitySecuritiesCurrent","DebtSecuritiesHeldToMaturityAmortizedCostAfterAllowanceForCreditLossCurrent")
            if not ok(cc): cc=b(e,"CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"); rc=0. if ok(cc) else rc
            if not ok(ch): ch=cc+z0(st)
            if ok(ch): ch+=rc
            if not ok(act): ch=z0(b(e,"CashAndDueFromBanks","CashAndCashEquivalentsAtCarryingValue"))+z0(b(e,"InterestBearingDepositsInBanks","InterestBearingDepositsInBanksAndOtherFinancialInstitutions") if ok(b(e,"CashAndDueFromBanks")) else 0.)+z0(b(e,"FederalFundsSoldAndSecuritiesPurchasedUnderAgreementsToResell")) or ch
            d=b(e,"DebtCurrent")
            if not ok(d): d=z0(b(e,"LongTermDebtAndCapitalLeaseObligationsCurrent","LongTermDebtCurrent","SeniorNotesCurrent","ConvertibleNotesPayableCurrent","ConvertibleDebtCurrent","SecuredDebtCurrent"))+z0(b(e,"ShortTermBorrowings","CommercialPaper","NotesPayableCurrent","LinesOfCreditCurrent","OtherShortTermBorrowings"))
            if opt.get("olease",1): d+=z0(b(e,"OperatingLeaseLiabilityCurrent"))
            return at,z0(act),z0(ch),z0(b(e,"LiabilitiesCurrent")),d,z0(b(e,"AccruedIncomeTaxesCurrent","TaxesPayableCurrent"))
        at,act,che,lct,dlc,txp=bal(e1); at0,act0,che0,lct0,dlc0,txp0=bal(e0); avT=.5*(at+at0)
        rv=[f(e1,x) for x in REV]; rev=rv[0] if ok(rv[0]) else (np.nanmax(rv) if any(map(ok,rv)) else nan); gp=f(e1,"GrossProfit"); cg=f(e1,"CostOfRevenue","CostOfGoodsAndServicesSold","CostOfGoodsSold","CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization","CostOfServices")
        if not ok(gp): gp=rev-cg
        dp=f(e1,"DepreciationDepletionAndAmortization","DepreciationAmortizationAndAccretionNet","DepreciationAndAmortization"); am=f(e1,"AmortizationOfIntangibleAssets"); dd=f(e1,"Depreciation"); dp=dp if ok(dp) else (dd+z0(am) if ok(dd) else z0(am))
        sg=f(e1,"SellingGeneralAndAdministrativeExpense"); 
        if not ok(sg): sg=z0(f(e1,"SellingAndMarketingExpense","MarketingExpense","MarketingAndAdvertisingExpense"))+f(e1,"GeneralAndAdministrativeExpense")
        rd=z0(f(e1,"ResearchAndDevelopmentExpense","ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost")); oi=f(e1,"OperatingIncomeLoss")
        imp=f(e1,"RestructuringSettlementAndImpairmentProvisions","RestructuringCostsAndAssetImpairmentCharges"); sp=imp if ok(imp) else z0(f(e1,"RestructuringCharges","RestructuringCosts"))+(f(e1,"AssetImpairmentCharges") if ok(f(e1,"AssetImpairmentCharges")) else z0(f(e1,"GoodwillAndIntangibleAssetImpairment","GoodwillImpairmentLoss"))+z0(f(e1,"ImpairmentOfIntangibleAssetsExcludingGoodwill","ImpairmentOfIntangibleAssetsFinitelived"))+z0(f(e1,"TangibleAssetImpairmentCharges","ImpairmentOfLongLivedAssetsHeldForUse")))
        acq=z0(f(e1,"BusinessCombinationAcquisitionRelatedCosts","BusinessCombinationIntegrationRelatedCosts")); ipr=z0(f(e1,"ResearchAndDevelopmentInProcess")); pti=f(e1,"IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest","IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"); ie=z0(f(e1,"InterestExpense","InterestExpenseNonoperating","InterestExpenseDebt")); nop=f(e1,"NonoperatingIncomeExpense")
        ni=f(e1,"NetIncomeLoss","ProfitLoss"); ib=f(e1,"IncomeLossFromContinuingOperations"); disc=z0(f(e1,"IncomeLossFromDiscontinuedOperationsNetOfTax")); ib=ni-disc if ok(ni) else ib
        pf=z0(b(e1,"PreferredStockValue","PreferredStockValueOutstanding")); ceq=b(e1,"StockholdersEquity","StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest")-pf
        it=b(e1,"IntangibleAssetsNetExcludingGoodwill"); it=it if ok(it) else z0(b(e1,"FiniteLivedIntangibleAssetsNet"))+z0(b(e1,"IndefiniteLivedIntangibleAssetsExcludingGoodwill")); gi=b(e1,"IntangibleAssetsNetIncludingGoodwill"); tan=ceq-(z0(b(e1,"Goodwill"))+it if not ok(gi) else gi)
        ss=f(e1,"ProceedsFromIssuanceOfCommonStock"); so=f(e1,"ProceedsFromIssuanceOfSharesUnderIncentiveAndShareBasedCompensationPlansIncludingStockOptions","ProceedsFromStockPlans","ProceedsFromIssuanceOfSharesUnderIncentiveAndShareBasedCompensationPlans","ProceedsFromStockOptionsExercised"); ss=z0(ss)+z0(so)+z0(f(e1,"ProceedsFromIssuanceInitialPublicOffering"))
        bb=z0(f(e1,"PaymentsForRepurchaseOfCommonStock","PaymentsForRepurchaseOfEquity")); dv=f(e1,"PaymentsOfDividends"); dv=dv if ok(dv) else z0(f(e1,"PaymentsOfDividendsCommonStock","PaymentsOfOrdinaryDividends"))+z0(f(e1,"PaymentsOfDividendsPreferredStockAndPreferenceStock"))
        mv=me(a); mf=me(ym7(e1))
        sp+=acq+ipr; o0=oi if ok(oi) else pti+ie; ebr=o0+z0(dp)+rd+sp; res=gp-z0(sg)-rd-o0-sp; emb=z0(dp)-min(max(z0(res),0),z0(dp)); gpc=gp+emb if ok(gp) else ebr+z0(sg); bb+=z0(f(e1,"PaymentsRelatedToTaxWithholdingForShareBasedCompensation"))
        o.update(GP=gpc/at,RoE=ni/ceq if ceq else nan,OperProfRD=ebr/at,CashProd=(mv-at)/che if che else nan,AssetGrowth=at/at0-1,Accruals=((act-act0)-(che-che0)-((lct-lct0)-(dlc-dlc0)-(txp-txp0))-dp)/avT,NetEquityFinance=(ss-bb-dv)/avT,BM=np.log(tan/mf) if tan>0 and mf>0 else nan,CF=(ib+dp)/mv,DelCOA=((act-che)-(act0-che0))/avT)
        
        if opt.get("comp"):
            o.update({"c_"+k:v for k,v in dict(at=at,at0=at0,act=act,act0=act0,che=che,che0=che0,lct=lct,lct0=lct0,dlc=dlc,dlc0=dlc0,txp=txp,txp0=txp0,dp=dp,dd=dd,am=am,rev=rev,gp=gp,cg=cg,sg=sg,rd=rd,oi=oi,ni=ni,ib=ib,ceq=ceq,tan=tan,ss=ss,bb=bb,dv=dv,mv=mv,mf=mf,ce=f(e1,"CostsAndExpenses","OperatingExpenses"),ol=b(e1,"OperatingLeaseLiabilityCurrent"),ol0=b(e0,"OperatingLeaseLiabilityCurrent") if e0 is not None else nan,sp=sp,acq=acq,ipr=ipr,pti=pti,ie=ie,nop=nop,tw=f(e1,"PaymentsRelatedToTaxWithholdingForShareBasedCompensation"),si=f(e1,"ProceedsFromIssuanceOfCommonStock"),so=so,cce=b(e1,"CashAndCashEquivalentsAtCarryingValue"),csti=b(e1,"CashCashEquivalentsAndShortTermInvestments"),cms=b(e1,"CashCashEquivalentsAndMarketableSecurities"),sti=b(e1,"ShortTermInvestments"),msc=b(e1,"MarketableSecuritiesCurrent"),afs=b(e1,"AvailableForSaleSecuritiesDebtSecuritiesCurrent"),inc=b(e1,"InvestmentsCurrent"),osti=b(e1,"OtherShortTermInvestments"),eqs=b(e1,"EquitySecuritiesFvNi"),rcc=b(e1,"RestrictedCashCurrent","RestrictedCashAndInvestmentsCurrent","RestrictedCashAndCashEquivalentsAtCarryingValue"),cdb=b(e1,"CashAndDueFromBanks"),ibd=b(e1,"InterestBearingDepositsInBanks"),oit=b(e1,"OtherIntangibleAssetsNet"),inn=b(e1,"IntangibleAssetsNetExcludingGoodwill"),gw=b(e1,"Goodwill"),actn=b(e1,"AssetsCurrent"),cashonly=b(e1,"CashAndCashEquivalentsAtCarryingValue")).items()})
        if sic and 6000<=int(sic)<7000: o["GP"]=o["OperProfRD"]=nan      # 원본의 금융업 제외
        if ok(o["NetEquityFinance"]) and abs(o["NetEquityFinance"])>1: o["NetEquityFinance"]=nan
        src=next(((F.B[(x,e1)][1],F.B[(x,e1)][2]) for x in("Assets","LiabilitiesAndStockholdersEquity") if (x,e1) in F.B),(None,None)); o.update(fye=e1,annual_filed=src[0],annual_accn=src[1])
    s6,s18=shares(F,px,t,add(a,-6),o),shares(F,px,t,add(a,-18),o); o["ShareIss1Y"]=s6/s18-1 if s18 else nan; ql=eom(add(a,-3))+pd.Timedelta(days=7)
    ep=quarters(F,["IncomeLossFromContinuingOperationsPerBasicShare","EarningsPerShareBasic","EarningsPerShareBasicAndDiluted","EarningsPerShareDiluted"] if opt.get("epsx") else ["EarningsPerShareBasic","EarningsPerShareBasicAndDiluted","EarningsPerShareDiluted"],opt.get("eps","ytd"))
    rv=quarters(F,REV,"ytd"); W=wshares(F)
    o["EarningsSurprise"]=surprise(ep,ql); rp=(rv/W.reindex(rv.index,method="nearest",tolerance=pd.Timedelta(days=10))).dropna() if len(W) else rv*nan; o["RevenueSurprise"]=surprise(rp,ql)
    if len(ep[ep.index<=ql]): e=ep[ep.index<=ql].index[-1]; x=F.fl[F.fl.end==e]; o.update(qtr_end=e,qtr_filed=x.filed.min())
    return o
