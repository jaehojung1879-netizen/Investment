"""저장된 Finnhub 재무(회계연도 누적 신고값)를 facts_sec와 같은 형식으로 바꾼다.
사용: facts_finnhub.py <저장소 폴더[,추가 폴더]> <출력 폴더> <계정 목록> [보완 재무상태표 jsonl.gz]
결손 재무상태표는 같은 접수번호의 보완 파일로만 채우고 저장소 파일은 고치지 않는다."""
import sys,gzip,json,os,pandas as pd; from multiprocessing import Pool
S,OUT,FR=sys.argv[1:4]; SUP=sys.argv[4] if len(sys.argv)>4 else None; keep=set(open(FR).read().split("\n"))
def rd(y):
    R=[]
    ROWS=[l for d in S.split(",") if os.path.exists(f"{d}/finnhub-{y}.jsonl.gz") for l in gzip.open(f"{d}/finnhub-{y}.jsonl.gz")]
    for l in ROWS:
        r=json.loads(l); 
        if not r.get("periodEnd") or not r.get("availableFrom"): continue
        for sec,L in (r["statements"] or {}).items():
            seen=set()
            for e in L or []:
                c=str(e["concept"]); 
                if not c.startswith("us-gaap"): continue
                t=c[8:]; v=e.get("value")
                if t not in keep or t in seen or not isinstance(v,(int,float)): continue
                seen.add(t); R.append((t,None if sec=="bs" else r["periodStart"],r["periodEnd"],float(v),r["availableFrom"],r["form"],r["accession"],int(r["cik"]),r["ticker"]))
    return pd.DataFrame(R,columns="tag start end val filed form accn cik ticker".split())
if __name__=="__main__":
    with Pool(3) as p: X=pd.concat(p.map(rd,range(2016,2036)))
    if SUP:      # 결손 재무상태표를 같은 접수번호의 보완 파일로 채운다(원장 파일은 그대로 둔다)
        R=[]
        for l in gzip.open(SUP):
            r=json.loads(l)
            for e in r["statements"]["bs"]:
                ns,t=e["concept"].split("_",1)
                if t in keep and e["unit"] in("USD","shares"): R.append((t,None,r["periodEnd"],float(e["value"]),r["filedDate"],r["form"],r["accession"],int(r["cik"]),r["ticker"]))
        X=pd.concat([X,pd.DataFrame(R,columns=X.columns)]); print("보완 사실",len(R))
    for k in("start","end","filed"): X[k]=pd.to_datetime(X[k])
    X=X.sort_values("filed",kind="stable"); X["days"]=(X.end-X.start).dt.days
    # 누적 가중평균 주식 수 → 분기 가중평균: n×누적(n) − (n−1)×누적(n−1)
    W=X[X.tag.isin(["WeightedAverageNumberOfSharesOutstandingBasic","WeightedAverageNumberOfShareOutstandingBasicAndDiluted"])&X.days.between(80,300)].drop_duplicates(["cik","tag","start","end"]).copy(); W["n"]=(W.days/91.3).round(); D=[]
    for (c,t,s),g in W.groupby(["cik","tag","start"]):
        v=dict(zip(g.n,g.val))
        for r in g[g.n>1].itertuples():
            if r.n-1 in v:
                q=r.n*r.val-(r.n-1)*v[r.n-1]
                if .5*r.val<q<1.5*r.val: D.append((t,r.end-pd.Timedelta(days=90),r.end,q,r.filed,r.form,r.accn,c,r.ticker))
    X=pd.concat([X.drop(columns="days"),pd.DataFrame(D,columns="tag start end val filed form accn cik ticker".split())])
    os.makedirs(OUT,exist_ok=True); n=0
    for c,g in X.groupby("cik"): g.drop(columns="ticker").to_parquet(f"{OUT}/{c}.pq",index=False); n+=1
    X[["cik","ticker"]].drop_duplicates().to_csv(OUT+"/_map.csv",index=False); print("기업",n,"사실",len(X),"분기 주식 수 환산",len(D))
