# 달러가 아닌 통화 또는 IFRS로 신고한 외국기업의 연간 사실을 같은 표 형식(달러·us-gaap 이름)으로 변환.
# OSAP 원전이 쓰는 재무 원천은 달러 표시 회사만 담으므로 캐나다달러 신고사는 변환하지 않는다
import sys,os,json,gzip,urllib.request,pandas as pd,numpy as np
CF,PQ,LIST=sys.argv[1:4]
MAP={"Assets":"Assets","AssetsCurrent":"CurrentAssets","LiabilitiesCurrent":"CurrentLiabilities","LiabilitiesAndStockholdersEquity":"EquityAndLiabilities","StockholdersEquity":"EquityAttributableToOwnersOfParent","StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest":"Equity","NetIncomeLoss":"ProfitLossAttributableToOwnersOfParent","ProfitLoss":"ProfitLoss","Revenues":"Revenue RevenueFromContractsWithCustomers","CostOfRevenue":"CostOfSales","GrossProfit":"GrossProfit","DepreciationDepletionAndAmortization":"DepreciationAndAmortisationExpense AdjustmentsForDepreciationAndAmortisationExpense DepreciationAmortisationAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss AdjustmentsForDepreciationAmortisationAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss","SellingGeneralAndAdministrativeExpense":"SellingGeneralAndAdministrativeExpense","SellingAndMarketingExpense":"SalesAndMarketingExpense","GeneralAndAdministrativeExpense":"GeneralAndAdministrativeExpense AdministrativeExpense","ResearchAndDevelopmentExpense":"ResearchAndDevelopmentExpense","OperatingIncomeLoss":"ProfitLossFromOperatingActivities","CashAndCashEquivalentsAtCarryingValue":"CashAndCashEquivalents","ShortTermInvestments":"ShorttermInvestmentsNotClassifiedAsCashEquivalents CurrentInvestments CurrentFinancialAssetsAtFairValueThroughOtherComprehensiveIncome","DebtCurrent":"CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings","ShortTermBorrowings":"ShorttermBorrowings","LongTermDebtCurrent":"CurrentPortionOfLongtermBorrowings","OperatingLeaseLiabilityCurrent":"CurrentLeaseLiabilities","TaxesPayableCurrent":"CurrentTaxLiabilitiesCurrent","Goodwill":"Goodwill","IntangibleAssetsNetExcludingGoodwill":"IntangibleAssetsOtherThanGoodwill","IntangibleAssetsNetIncludingGoodwill":"IntangibleAssetsAndGoodwill","ProceedsFromIssuanceOfCommonStock":"ProceedsFromIssuingShares","ProceedsFromStockOptionsExercised":"ProceedsFromExerciseOfOptions","PaymentsForRepurchaseOfCommonStock":"PaymentsToAcquireOrRedeemEntitysShares","PaymentsOfDividends":"DividendsPaidClassifiedAsFinancingActivities DividendsPaidToEquityHoldersOfParentClassifiedAsFinancingActivities","WeightedAverageNumberOfSharesOutstandingBasic":"WeightedAverageShares","CommonStockSharesOutstanding":"NumberOfSharesOutstanding","EarningsPerShareBasic":"BasicEarningsLossPerShare"}
FXC={}
def fx(cur):
    if cur=="USD": return None
    if cur not in FXC:
        j=json.loads(urllib.request.urlopen(urllib.request.Request(f"https://query1.finance.yahoo.com/v8/finance/chart/{cur}USD=X?period1=1420000000&period2=1798500000&interval=1d",headers={"User-Agent":"Mozilla/5.0"}),timeout=40).read())["chart"]["result"][0]; FXC[cur]=pd.Series(j["indicators"]["quote"][0]["close"],index=pd.to_datetime(j["timestamp"],unit="s").normalize()).dropna()
    return FXC[cur]
TG=set(open(os.path.dirname(os.path.abspath(__file__))+"/data/tags.txt").read().split("\n")); n=[]
EXTRA=PQ+"/ifrs_only.txt"
for k in sorted({int(x) for f in (LIST,EXTRA) if os.path.exists(f) for x in open(f).read().split()}):
    p=f"{CF}/{k:010d}.json.gz"
    if not os.path.exists(p): continue
    d=json.loads(gzip.open(p).read())["facts"]; g=d.get("us-gaap",{}); i=d.get("ifrs-full",{}); src=i if i.get("Assets") else g
    un=src.get("Assets",{}).get("units",{}); 
    if not un: continue
    cur=max(un,key=lambda c:max(x["end"] for x in un[c]))
    if cur=="CAD": n.append((k,cur,"제외")); continue
    R=[]; f_=fx(cur)
    if cur!="USD" and src is g: M={t:[t] for t in TG if t in g}      # us-gaap, 비달러
    else: M={a:b.split() for a,b in MAP.items()}
    for a,B in M.items():
        for pr,b in enumerate(B):
            for u,L in src.get(b,{}).get("units",{}).items():
                money=u.split("/")[0]==cur
                if not(money or u=="shares"): continue
                for x in L: R.append((a,x.get("start"),x["end"],float(x["val"]),x["filed"],x["form"],x["accn"],money,pr))
    for u,L in d.get("dei",{}).get("EntityCommonStockSharesOutstanding",{}).get("units",{}).items(): R+=[("EntityCommonStockSharesOutstanding",None,x["end"],float(x["val"]),x["filed"],x["form"],x["accn"],False,0) for x in L]
    D=pd.DataFrame(R,columns="tag start end val filed form accn money pr".split())
    for c in("start","end","filed"): D[c]=pd.to_datetime(D[c])
    if f_ is not None:      # 잔액은 기말 환율, 손익·현금흐름은 기간 평균 환율
        def r(s,e): q=f_[(f_.index<=e)&(f_.index>(e-pd.Timedelta(days=10) if pd.isna(s) else s))]; return q.mean() if not pd.isna(s) else (q.iloc[-1] if len(q) else np.nan)
        K={(s,e):r(s,e) for s,e in set(zip(D.start,D.end))}; D["val"]=[v*(K[(s,e)] if m else 1) for v,m,s,e in zip(D.val,D.money,D.start,D.end)]
    D=D.dropna(subset=["val"]).sort_values(["filed","accn","pr"],kind="stable").drop(columns=["money","pr"]); D["cik"]=k
    o=f"{PQ}/{k}.pq"; old=pd.read_parquet(o) if os.path.exists(o) else None
    if cur=="USD" and g and old is not None and len(old): old=old[old.end<D[D.tag=="Assets"].end.min()]; D=pd.concat([old,D])
    D.to_parquet(o,index=False); n.append((k,cur,len(D)))
print(len(n),pd.DataFrame(n).groupby(1).size().to_dict()); print(n)
