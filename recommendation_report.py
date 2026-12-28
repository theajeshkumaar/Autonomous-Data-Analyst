"""A printable local report. Escape all dynamic text, including CSV labels."""
from html import escape
from revenue_diagnostics import amount, month_label

STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#ecf1ef;color:#173b43;font:16px/1.48 'Segoe UI',Arial,sans-serif}
main{max-width:1000px;margin:34px auto;background:white;box-shadow:0 6px 25px #112c3510}
header{padding:32px 42px;background:#103941;color:white;border-top:6px solid #36c2a3}
header p{color:#d0e8e4;margin:0}h1{font-size:clamp(28px,4vw,42px);letter-spacing:-1.2px;line-height:1.12;margin:20px 0 8px}
.brand{font-size:12px;color:#99ecd4;text-transform:uppercase;letter-spacing:2px;font-weight:700}
.period{font-size:15px;float:right}section{padding:26px 42px 32px}
dl{display:flex;gap:20px;margin:0 0 20px;border-bottom:1px solid #dbe6e2;padding-bottom:22px}
dl div{flex:1}dt{color:#516870;font-size:14px}dd{margin:3px 0 0;font-weight:650;font-size:clamp(19px,2.6vw,28px)}
.up{color:#06755f}.down{color:#b74230}.grid{display:grid;grid-template-columns:1fr 1.16fr;gap:33px}
h2{margin:0 0 13px;font-size:20px;letter-spacing:-.4px}
ol,ul{margin:0;padding:0;list-style:none}
li{margin-bottom:12px;break-inside:avoid;overflow-wrap:anywhere}
ul li{border-left:3px solid #82cbbc;padding-left:12px}
ol{counter-reset:plan}ol li{position:relative;padding-left:37px}
ol li:before{counter-increment:plan;content:counter(plan);position:absolute;left:0;top:0;width:26px;height:26px;
text-align:center;font-weight:700;font-size:14px;line-height:26px;color:#056854;background:#d9f5ec;border-radius:50%}
aside{background:#fdf5df;padding:15px 18px;margin-top:15px;color:#70490c;border-radius:6px}
footer{border-top:1px solid #e1e8e4;padding:16px 42px;font-size:13px;color:#506b70}
@media screen and (max-width:740px){main{margin:0}header,section,footer{padding:22px}.grid{grid-template-columns:1fr;gap:14px}
dl{flex-wrap:wrap;gap:12px}dl div{flex-basis:140px}.period{display:block;float:none;margin-bottom:10px}}
@page{size:A4;margin:14mm}
@media print{body{background:white;font-size:10.5pt;print-color-adjust:exact;-webkit-print-color-adjust:exact}
main{box-shadow:none;margin:0}header,section,footer{padding:18px 20px}h1{font-size:26pt}dd{font-size:17pt}.grid{gap:18px}}
"""


def render(brief):
    first, last = map(month_label, brief.months)
    before, after = brief.totals
    color = "down" if after < before else "up" if after > before else ""
    facts = "".join(f"<li>{escape(line)}</li>" for line in brief.evidence[1:])
    if not facts:
        facts = f"<li>{escape(brief.evidence[0])}</li>"
    steps = "".join(f"<li>{escape(line)}</li>" for line in brief.checks)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sales recommendations | {last}</title><style>{STYLE}</style></head>
<body><main><header><p class="period">{first} to {last}</p>
<div class="brand">Sales explorer / Monthly review</div>
<h1>{escape(brief.title)}</h1><p>{escape(brief.scope)} &middot; Completed orders only</p></header>
<section><dl><div><dt>{first}</dt><dd>{amount(before)}</dd></div>
<div><dt>{last}</dt><dd>{amount(after)}</dd></div>
<div><dt>Net change</dt><dd class="{color}">{amount(after-before, True)}</dd></div></dl>
<div class="grid"><div><h2>What changed</h2><ul>{facts}</ul></div>
<div><h2>What to check next</h2><ol>{steps}</ol></div></div>
<aside><strong>Evidence limit</strong> &nbsp;{escape(brief.limit)}</aside>
</section><footer>Source &middot; data/sales.csv &nbsp; / &nbsp; Figures checked with SQLite and Pandas.
Recommendations use Python rules.</footer></main></body></html>"""
