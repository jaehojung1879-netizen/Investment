// Minimal join of existing research outputs. No new model or backtest.
const fs = require("node:fs");
const path = require("node:path");
const parse = x => JSON.parse(x.replace(/:\s*(NaN|-?Infinity)(?=\s*[,}])/g,": null"));
const k = parse(fs.readFileSync("research/kr_vmp_model_portfolio_v1/model-portfolio-20261201.json","utf8"));
const u = parse(fs.readFileSync("research/active_alpha_portfolio_v1/us-book-20261207.json","utf8"));
const dir = __dirname;
const {notes,evidence,sources} = JSON.parse(fs.readFileSync(path.join(dir,"integration-inputs-20261209.json"),"utf8"));
function integrate(k,u,notes,evidence){
const km=new Map(k.holdings.map(x=>[x.ticker,x])),um=new Map(u.holdings.map(x=>[x.ticker,x]));
const sp=u.books.SPMO_REPLICA_SP500.weights,nd=u.books.SPMO_REPLICA_NDX.weights;
const krIds=[...new Set([...km.keys(),...Object.keys(notes).filter(x=>x.endsWith(".KS"))])].sort();
const usIds=[...new Set([...um.keys(),...Object.keys(sp),...Object.keys(nd),...Object.keys(notes).filter(x=>!x.endsWith(".KS"))])].sort();
const getNote=t=>notes[t]?{name:notes[t][0],status:notes[t][1],implication:notes[t][2]}:null;
const kr=krIds.map(t=>{const h=km.get(t),n=getNote(t),legs=h?.legs||[],fin=h?.industry&&/FINANC|BANK|INSUR|HOLDING/.test(h.industry)||["105560.KS","055550.KS","086790.KS","402340.KS","034730.KS"].includes(t);return{ticker:t,name:h?.name||n?.name||t,sourceMember:!!h,sourceLegs:h?legs:null,sourceLegWeights:h?.legWeights??null,sourceWeight:h?.weight??null,industry:h?.industry??null,price:h?.close??null,sourceSignalDate:k.signalDate,metrics:h?{ocfMe:h.ocf_me,opBe:h.ope_be,mom121:h.ret_12_1}:null,filing:h?.filing??null,evidenceRoutes:legs.map(l=>({ocf_me:"K_VALUE",ope_be:"K_PROFIT",ret_12_1:"K_MOM"})[l]),accountingReview:!!fin,economicReview:n,decisionScope:"RESEARCH_CANDIDATE_NOT_TARGET_WEIGHT"}});
const us=usIds.map(t=>{const h=um.get(t),n=getNote(t),mw=sp[t]??null,nw=nd[t]??null,pr=u.books["SP500_CAPWEIGHT_PROXY(SPY)"].weights[t]??null,qr=u.books["NDX_CAPWEIGHT_PROXY(QQQ)"].weights[t]??null;return{ticker:t,name:h?.name||n?.name||t,primaryMember:!!h,sourceFamilies:h?.families??null,sourcePrimaryWeight:h?.weight??null,sp500MomentumProxyWeight:mw,ndxMomentumProxyWeight:nw,sp500MarketProxyWeight:pr,ndxMarketProxyWeight:qr,price:h?.close??null,sourceSignalDate:u.asOf,metrics:h?{ocfMe:h.ocfMe,opBe:h.opBe,mom121:h.mom121,fcfMe:h.fcfMe,vol252:h.vol252}:null,filing:h?.filing??null,evidenceRoutes:[...(h?["U_VALUE_PROFIT"]:[]),...(mw!==null||nw!==null?["U_MOM"]:[])],equityReview:!!h&&h.filing?.equityFrom!=="2026-Q3",economicReview:n,decisionScope:"RESEARCH_CANDIDATE_NOT_TARGET_WEIGHT"}});
return {snapshot:{kr:k.signalDate,us:u.asOf,economic:"2026-12-09 handoffs; prices vary; no new market data"},evidence,sourceCoverage:{kr:k.coverage,krBreakpoints:k.legBreakpoints,us:u.universe,usFamilyCounts:u.familyCounts},counts:{krRows:kr.length,krSource:km.size,krEconomicOnly:kr.filter(x=>!x.sourceMember).length,usRows:us.length,usSource:us.filter(x=>x.primaryMember||x.sp500MomentumProxyWeight!==null||x.ndxMomentumProxyWeight!==null).length,usEconomicOnly:us.filter(x=>!x.primaryMember&&x.sp500MomentumProxyWeight===null&&x.ndxMomentumProxyWeight===null).length,krReviewed:kr.filter(x=>x.economicReview).length,usReviewed:us.filter(x=>x.economicReview).length},kr,us};
}
const out = integrate(k,u,notes,evidence);
out.sources = sources;
if(out.kr.filter(x=>x.sourceMember).length!==k.holdings.length || out.us.filter(x=>x.primaryMember).length!==u.holdings.length) throw Error("source membership mismatch");
fs.writeFileSync(path.join(dir,"evidence-linked-candidates-20261209.json"),JSON.stringify(out,null,2)+"\n");
