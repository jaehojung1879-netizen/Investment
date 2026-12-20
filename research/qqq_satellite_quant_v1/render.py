from pathlib import Path
import markdown, pandas as pd, html
from bs4 import BeautifulSoup

D = Path(__file__).resolve().parent
h = markdown.markdown((D / "REPORT-ko.md").read_text(), extensions=["tables"])
s = BeautifulSoup(h, "html.parser")
nav = ""
for i, x in enumerate(s.select("h2")):
    x["id"] = "part" + str(i)
    nav += (
        '<a href="#part'
        + str(i)
        + '">'
        + [
            "01 원장 대사",
            "02 선정",
            "03 교체와 국면",
            "04 세후 장부",
            "05 한계와 근거",
        ][i]
        + "</a>"
    )
for x in s.select("table"):
    x.wrap(s.new_tag("div", attrs={"class": "scroll"}))
w = pd.read_csv(D / "wealth.csv").set_index("book")


def fig(f):
    v = '<svg viewBox="0 0 760 279" role="img" aria-label="QQQ 대비 세후 최종 차이, 백만원">'
    for j in range(-100, 101, 50):
        x = 420 + 2.5 * j
        v += f'<path d="M{x},32V259" stroke="#bcc9cd"/><text x="{x}" y="22" text-anchor="middle">{j}</text>'
    for i, (r, label) in enumerate(
        [
            ("I", "상위 5개"),
            ("C", "순위 상승"),
            ("P", "모멘텀"),
            ("M", "대응 종목"),
            ("I3", "상위 5개¹"),
        ]
    ):
        y = 56 + 45 * i
        k = r[0] + "/reset/" + f + ("/no3" if r == "I3" else "/base")
        z = (w.at[k, "final"] - w.at["QQQ/reset/" + f + "/base", "final"]) / 1e6
        end = 420 + z * 2.5
        pos = z >= 0
        v += f'<text x="7" y="{y + 6}">{label}</text><rect rx="3" y="{y - 12}" height="24" x="{min(420, end)}" width="{abs(z) * 2.5}" fill="{"#05766e" if pos else "#bc5438"}"/><text x="{end + (7 if pos else -7)}" y="{y + 6}" text-anchor="{"start" if pos else "end"}">{z:+.2f}</text>'
    return v + "</svg>"


chart = (
    '<figure><b>QQQ 대비 세후 최종 차이</b> · 백만원<br><input id="a" type="radio" name="fund" checked><label for="a">1억원 일시금</label><input id="b" type="radio" name="fund"><label for="b">월 100만원</label><div id="lump">'
    + fig("lump")
    + '</div><div id="monthly">'
    + fig("monthly")
    + "</div><small>¹ NVDA·AAPL·MSFT를 제외하고 다음 순위로 충원했다. 두 경우 모두 2015년 4월부터 2026년 11월까지다.</small></figure>"
)
s.select("h2")[0].insert_before(BeautifulSoup(chart, "html.parser"))
css = """body{margin:0;color:#1d3240;background:#f5f6f3;font:16px/1.82 'Apple SD Gothic Neo','Malgun Gothic',system-ui,sans-serif;word-break:keep-all;overflow-wrap:anywhere}main{max-width:915px;margin:auto;background:white;padding:4% 6%;border-top:8px solid #107366}header{font-size:13px;letter-spacing:.16em;color:#007264;font-weight:700}h1{font-size:clamp(26px,4vw,40px);letter-spacing:-.048em;line-height:1.27;margin:18px 0}h2{font-size:1.55em;margin:52px 0 15px;border-top:2px solid #214851;padding-top:20px;line-height:1.4}h3{font-size:1.2em;color:#036b60;margin-top:30px}b,strong{color:#103f48}nav{display:flex;gap:1em;flex-wrap:wrap;font-size:.86em;border-bottom:1px solid #ccd9d6;padding:18px 0}a{color:#007367;text-underline-offset:4px}table{border-collapse:collapse;width:100%;font-size:.9em;font-variant-numeric:tabular-nums}td,th{padding:8px;border-bottom:1px solid #dde3e3;white-space:nowrap}thead{background:#183d49;color:white}tbody tr:nth-child(even){background:#f4f8f8}.scroll{overflow:auto;margin:16px 0}figure{margin:24px 0;background:#f2f7f6;border-radius:10px;padding:20px}small{font-size:13px;color:#536674}svg{display:block;width:100%;font:16px system-ui;fill:#213743}input{accent-color:#077267;margin:16px 6px 14px 12px}label{cursor:pointer;font-size:14px}#a:checked~#monthly,#b:checked~#lump{display:none}li{margin:.65em 0}ul{padding-left:20px}@media print{main{padding:0}body{font-size:11px;background:white}nav{display:none}table,figure{break-inside:avoid}h2,h3{break-after:avoid}th{color:#163744}td,th{padding:4px}svg{max-height:220px}.scroll{overflow:visible}}"""
(D / "REPORT-ko.html").write_text(
    '<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>QQQ와 개별기업 위성 연구 · SAT-01</title><style>'
    + css
    + "</style></head><body><main><header>INVESTMENT LAB　 /　 SAT-01　 ·　 QUANT</header><nav>"
    + nav
    + "</nav>"
    + str(s)
    + "</main></body></html>"
)
