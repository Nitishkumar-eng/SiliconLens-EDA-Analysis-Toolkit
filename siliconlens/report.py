"""Generate self-contained HTML. Report values are always escaped."""

import json
from html import escape
from pathlib import Path
from urllib.parse import quote

from .engine import issues


def e(x):
    return escape(str(x))


def pretty(key):
    return {
        "area_um2": "Area (µm²)",
        "setup_ns": "Setup slack (ns)",
        "hold_ns": "Hold slack (ns)",
        "power_mw": "Power (mW)",
        "period_ns": "Period (ns)",
        "cycles": "Cycles",
        "stall_core_cycles": "Stalled core-cycles",
    }.get(key, key.replace("_", " "))


def fmt(value):
    return f"{value:,.7f}".rstrip("0").rstrip(".")


def alerts(results):
    for r in results["runs"]:
        for k in issues(r):
            yield f"{r['id']} · {k}"
    for pair in results["comparisons"]:
        if "blocked" in pair:
            yield pair["after"] + " · " + pair["blocked"]
        for row in pair.get("changes", []):
            if row["regression"]:
                yield f"{pair['after']} · {row['metric']} {row['delta']:+.3f}{row['unit']}"


def chart(group, runs):
    x, y = group["keys"][:2]
    a = [r for r in runs if r.get("context") == group["context"]]

    def scale(r, key):
        vals = [row["metrics"][key] for row in a]
        return (
            (r["metrics"][key] - min(vals)) / (max(vals) - min(vals))
            if max(vals) != min(vals)
            else 0.5
        )

    def label(k, op):
        return fmt(op(r["metrics"][k] for r in a))

    svg = f"""<svg viewBox="0 0 460 200" role="img" aria-label="{e(x)} versus {e(y)}">
    <path d="M88 28V156H422 M88 28H422 M88 92H422" stroke="#d2dee2" fill="none"/>
    <text x="12" y="15">{e(pretty(y))}</text><text x="12" y="34">{label(y, max)}</text>
    <text x="12" y="151">{label(y, min)}</text><text x="88" y="179">{label(x, min)}</text>
    <text x="422" y="179" text-anchor="end">{label(x, max)}</text>
    <text x="255" y="197" text-anchor="middle">{e(pretty(x))}</text>"""
    for i, r in enumerate(a, 1):
        color = "#087f70" if r["id"] in group["optimal"] else "#647a98"
        xx, yy = 99 + 308 * scale(r, x), 145 - 106 * scale(r, y)
        svg += f"""<circle cx="{xx}" cy="{yy}" r="6" fill="{color}"><title>{e(r["id"])} · {fmt(r["metrics"][x])} / {fmt(r["metrics"][y])}</title></circle>"""
    return svg + "</svg>"


def render(results, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "metrics.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False) + "\n"
    )
    runs = results["runs"]
    flags = list(alerts(results))
    paths = [(r, p) for r in runs for p in r["paths"]]
    parts = [
        """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>SiliconLens · Engineering review</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f1f5f7;color:#17334a;font:15px/1.55 system-ui,sans-serif}
header{background:#102b40;color:white;padding:32px 0 58px}main,header>div{width:min(1140px,92%);margin:auto}
h1{font-size:clamp(28px,5vw,46px);letter-spacing:-1.6px;margin:6px 0}h2{margin:28px 0 10px;font-size:21px}
h3,p{margin:6px 0}small,label{font:600 12px monospace;letter-spacing:1px;text-transform:uppercase}
header small{color:#60e4cf}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,390px),1fr));gap:14px}
section,article{background:white;border-radius:13px;border:1px solid #dbe4e9;padding:17px;overflow:auto}
.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-top:-34px}
strong{display:block;font-size:28px}b,a{color:#007669}.warn+.grid{margin-top:12px}.warn{color:#ac3917;background:#fff2e8}.muted{color:#526780}
table{border-collapse:collapse;width:100%;text-align:left;font-size:14px;font-variant-numeric:tabular-nums}
td,th{padding:9px 10px;border-bottom:1px solid #e0e9ed}th{color:#4a6174;font-size:12px}
svg{width:100%;max-height:225px}text{font:12px monospace;fill:#40566d}
input,button{padding:10px 14px;border-radius:8px;border:1px solid #b7c9d5;background:white;color:#12354a}
summary,button{cursor:pointer}details{border-bottom:1px solid #dbe4e9;padding:12px 0;overflow-wrap:anywhere}
summary span{color:#486681;font-size:13px;margin-left:12px}pre{white-space:pre-wrap;word-break:break-word}
@media(max-width:650px){.stats{grid-template-columns:1fr 1fr}section,article{padding:12px}summary span{display:block}}
@media print{header{background:white;color:black}.stats{margin:0}button,input,label{display:none}article,tr,details{break-inside:avoid}section{overflow:visible}}
</style><header><div><small>SiliconLens / Engineering review</small><h1>Implementation &amp; verification</h1>
Source records · Matched comparisons · Experiment history</div></header><main><div class="stats">"""
    ]
    for n, k in [
        (len(set(r["repo"] for r in runs)), "Repositories"),
        (len(runs), "Records"),
        (len(paths), "Paths"),
        (len(flags), "Alerts"),
    ]:
        parts.append(f"<article><small>{k}</small><strong>{n}</strong></article>")
    parts.append("</div><h2>Decision log</h2>")
    for f in flags:
        parts.append(
            '<article class="warn">'
            + e(f.replace("power_mw", "Power (mW)"))
            + "</article>"
        )
    if not flags:
        parts.append("<p>No configured alerts in the supplied data.</p>")
    parts.append('<div class="grid">')
    for pair in results["comparisons"]:
        parts.append(f"""<article><h3>{e(pair["before"])} → {e(pair["after"])}</h3>
        <table><tr><th>Metric</th><th>Before</th><th>After</th><th>Change</th><th>Limit</th></tr>""")
        for row in pair.get("changes", []):
            k = row["metric"]
            cls = "warn" if row["regression"] else ""
            parts.append(f"""<tr class="{cls}"><td>{e(pretty(k))}</td><td>{fmt(row["before"])}</td><td>{fmt(row["after"])}</td>
            <td>{row["delta"]:+.4g} {row["unit"]}</td><td>{pair["limits"][k]} {row["unit"]}</td></tr>""")
        parts.append("</table></article>")
    parts.append("</div>")
    if results["fronts"]:
        parts.append('<h2>Pareto analysis</h2><div class="grid">')
        for group in results["fronts"]:
            parts.append(
                "<article><h3>"
                + e(group["context"])
                + '</h3><p class="muted">Objectives · '
                + e(" / ".join(map(pretty, group["keys"])))
                + "</p>"
            )
            if len(group["keys"]) >= 2:
                parts.append(chart(group, runs))
            parts.append(
                "<b>Frontier · "
                + e(", ".join(group["optimal"]) or "No feasible points")
                + "</b></article>"
            )
        parts.append("</div>")
    if paths:
        parts.append(
            "<h2>Critical paths</h2><section><table><tr><th>Run / group</th><th>Check</th><th>Slack (ns)</th><th>Start → End</th><th>Largest reported step</th></tr>"
        )
        for r, p in sorted(paths, key=lambda v: v[1]["slack"]):
            peak = p["largest_step"]
            step = f"{peak[0]:g} ns · {peak[1]}" if peak else "Unavailable"
            cls = "warn" if p["violated"] else ""
            parts.append(f"""<tr class="{cls}"><td>{e(r["id"])} / {e(p["group"])}</td>
            <td>{"Hold" if p["kind"] == "min" else "Setup"}</td><td>{fmt(p["slack"])}</td>
            <td>{e(p["start"])} → {e(p["end"])}</td><td>{e(step)}</td></tr>""")
        parts.append("</table></section>")
    parts.append("""<h2>Experiment ledger</h2><section><label for="q">Filter </label><input id="q" placeholder="Project, metric or commit">
    <button onclick="window.print()">Print / PDF</button>""")
    for r in runs:
        url = (
            "https://github.com/"
            + quote(r["repo"])
            + "/blob/"
            + r["commit"]
            + "/"
            + quote(r["path"])
        )
        if "workflow" in r:
            url = (
                "https://github.com/"
                + quote(r["repo"])
                + "/actions/runs/"
                + str(int(r["workflow"]))
            )
        metrics = " · ".join(pretty(k) + " " + fmt(v) for k, v in r["metrics"].items())
        parts.append(f"""<details><summary><b>{e(r["design"])}</b> / {e(r["id"])}
        <span>{e(metrics)}</span></summary><a href="{e(url)}">{e(r["repo"])} @ {r["commit"][:9]}</a>
        <pre>{e(json.dumps(r, indent=2, ensure_ascii=False))}</pre></details>""")
    parts.append("""</section><p class="muted">Times in ns · Power in mW · Area in µm² · Generic and FPGA cell counts are distinct.</p></main>
<script>document.querySelector('#q').oninput=function(){for(const d of document.querySelectorAll('details'))d.hidden=!d.textContent.toLowerCase().includes(this.value.trim().toLowerCase())}</script></html>""")
    (out / "index.html").write_text("\n".join(parts))
