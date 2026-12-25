"""추세추종 공모펀드 명단. 성과를 보기 전에 이름과 시리즈 ID만으로 만든다(수익률 표를 열지 않는다)."""
import csv
import glob
import os
import sys
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parents[1]
CORE, BROAD = "CORE", "BROAD"
# series_id -> (tier, yahoo ticker or "", note)
INCLUDE = {
    "S000043915": (BROAD, "AGFZX", "361 Global; 지수선물 역추세 성격"), "S000035128": (BROAD, "AMFZX", "361; 지수선물 역추세 성격"),
    "S000084098": (CORE, "SMFIX", ""), "S000027214": (CORE, "AQMIX", ""),
    "S000029564": (CORE, "", "ASG, S000079778의 전신"), "S000079778": (CORE, "ASFYX", ""),
    "S000047271": (CORE, "", "AXS Aspect의 전신"), "S000066563": (CORE, "EQAIX", ""),
    "S000033104": (CORE, "", "AXS Chesapeake의 전신"), "S000066565": (CORE, "EQCHX", ""),
    "S000026892": (CORE, "", "MutualHedge, AXS Managed Futures의 전신"), "S000066568": (CORE, "MHFIX", ""),
    "S000059664": (CORE, "", "AllianzGI PerformanceFee"), "S000055979": (CORE, "", "Altegris GSA Trend"),
    "S000034148": (CORE, "EVOIX", "Altegris Futures Evolution -> Winton Managed Futures Trend"),
    "S000046078": (CORE, "AHLIX", ""), "S000081302": (CORE, "AHLT", ""), "S000035950": (CORE, "MFTNX", ""),
    "S000047873": (CORE, "CDRTX", ""), "S000058213": (BROAD, "EBSIX", "추세+매크로"),
    "S000039100": (BROAD, "", "Equinox Campbell, Campbell Systematic Macro로 이전"),
    "S000038355": (CORE, "", "Credit Suisse, 2024 종료 후 S000088666"), "S000088666": (CORE, "CSAIX", "Mast/Manteio"),
    "S000063704": (CORE, "", "FS (구)"), "S000075544": (CORE, "", "FS (신)"), "S000092140": (CORE, "FFUT", ""),
    "S000091042": (CORE, "FMFLX", ""), "S000037848": (CORE, "FMF", ""), "S000034856": (CORE, "GMSSX", ""),
    "S000014094": (CORE, "RYMFX", ""), "S000052240": (CORE, "GIFMX", ""), "S000090972": (CORE, "IMF", ""),
    "S000059124": (CORE, "JPMF", ""), "S000070143": (CORE, "KMLM", ""),
    "S000031540": (CORE, "LFMIX", "구 LoCorr Managed Futures Strategy"), "S000045488": (CORE, "LOTIX", ""),
    "S000037428": (CORE, "WAVIX", ""), "S000062069": (CORE, "", "Nuveen Gresham"),
    "S000042791": (CORE, "PQTIX", ""), "S000051124": (CORE, "FUT", ""), "S000058311": (CORE, "", "Putnam PanAgora"),
    "S000087591": (CORE, "", "Quantified Eckhardt"), "S000065059": (CORE, "RYZZ", ""), "S000100872": (CORE, "SDMF", ""),
    "S000075092": (CORE, "CTA", ""), "S000040923": (CORE, "SUPIX", ""), "S000029712": (CORE, "", "Transamerica"),
    "S000075105": (BROAD, "", "Typhon, 재량 전술"), "S000082857": (BROAD, "HFMF", "헤지펀드 지수 복제"),
    "S000083995": (CORE, "ASMF", ""), "S000026387": (CORE, "WTMF", ""), "S000064047": (CORE, "", "DBMF의 전신"),
    "S000072813": (CORE, "DBMF", ""), "S000090448": (CORE, "", "iShares Managed Futures Active"),
    "S000045894": (CORE, "ABYIX", ""), "S000080730": (CORE, "TFPN", ""), "S000085073": (CORE, "MFUT", ""),
    "S000071135": (CORE, "", "DoubleLine Multi-Asset Trend"),
}
# 규칙에 걸렸으나 뺀 것과 이유
EXCLUDE = {
    "S000041117": "AQR HV: 같은 전략의 고변동 복제", "S000033504": "보험 전용", "S000036674": "보험 전용", "S000023531": "보험 전용",
    "S000074759": "주식 위에 얹은 상품", "S000090511": "주식 위에 얹은 상품", "S000081720": "주식 위에 얹은 상품",
    "S000079702": "채권 위에 얹은 상품", "S000096492": "주식 위에 얹은 상품", "S000103919": "주식 위에 얹은 상품",
    "S000101300": "주식 등과 결합·1분기만 존재", "S000052043": "주식 절반을 상시 보유", "S000050003": "추세가 아닌 체계적 매크로",
    "S000043473": "다중 대안 전략", "S000059551": "이동평균 자산배분", "S000029390": "2019년에는 주식 추세",
}
# 2019-10(N-PORT 공개 시작) 전에 사라진 것으로 아는 펀드. 월수익률의 공개 사본을 찾지 못하면 DATA_BLOCKED.
DEAD_BEFORE_NPORT = [
    ("Altegris Managed Futures Strategy Fund", "MFTIX"), ("Grant Park Managed Futures Strategy Fund", "GPFIX"),
    ("Princeton Futures Strategy Fund", "PFFNX"), ("State Street/Ramius Managed Futures Strategy Fund", "RTSIX"),
    ("Hatteras Managed Futures Strategies Fund", "HMFIX"), ("Direxion Indexed Managed Futures Strategy Fund", "DXMIX"),
    ("Salient Trend Fund", "SPTIX"), ("Quantitative Managed Futures Strategy Fund", "QMFIX"),
    ("Forward Managed Futures Strategy Fund", ""), ("Equinox Crabel Strategy Fund", ""), ("Equinox John Locke Strategy Fund", ""),
    ("Equinox BH-DG Strategy Fund", ""), ("UBS Managed Futures (Aspect)", ""), ("Managed Futures Portfolio (Hatteras)", ""),
]


def main(nport_dir: str) -> None:
    files = sorted(glob.glob(os.path.join(nport_dir, "FUND_REPORTED_INFO_*.parquet")))
    names = pd.concat([pd.read_parquet(f, columns=["SERIES_ID", "SERIES_NAME"]).assign(q=os.path.basename(f)[-14:-8]) for f in files])
    g = names.groupby("SERIES_ID").agg(name=("SERIES_NAME", "last"), first=("q", "min"), last=("q", "max"))
    last_quarter = names.q.max()
    with open(HERE / "data" / "fund_list.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["series_id", "name", "nport_first", "nport_last", "status", "tier", "yahoo_ticker", "note"])
        for sid, (tier, tick, note) in sorted(INCLUDE.items()):
            r = g.loc[sid]
            w.writerow([sid, r["name"], r["first"], r["last"], "ALIVE" if r["last"] == last_quarter else "GONE", tier, tick, note])
        for sid, why in sorted(EXCLUDE.items()):
            r = g.loc[sid]
            w.writerow([sid, r["name"], r["first"], r["last"], "", "EXCLUDED", "", why])
        for name, tick in DEAD_BEFORE_NPORT:
            w.writerow(["", name, "", "", "GONE_BEFORE_NPORT", CORE, tick, "N-PORT 공개 이전 소멸로 알려짐, 저자 지식과 공개 공지"])


if __name__ == "__main__":
    main(sys.argv[1])
