"""Build both PDFs: the project explainer (filled from evaluation CSVs) and the static code guide.

Usage (after the evaluation in docs/results-report.md section 8 has run):
    uv run python docs/explainer/build.py
"""

import csv
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
EVAL = ROOT / "results/eval"
SCENARIOS = [
    ("community_ferry", "community_ferry"),
    ("hub_bottleneck", "hub_bottleneck"),
    ("relay_corridor", "relay_corridor"),
    ("changing_contacts", "changing_contacts"),
    ("random_communities", "random_communities"),
    ("hs2013_block1", "hs2013 (real)"),
]
COMPETITORS = {
    "priority_epidemic": "Priority-Epidemic",
    "priority_spray_wait": "Comparator A",
    "utility_drop": "Comparator B",
    "prophet": "PRoPHET",
    "spray_wait": "Spray-and-Wait",
    "epidemic": "Epidemic",
}
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def summary(path: Path) -> dict[tuple[str, str], float]:
    with path.open() as f:
        return {
            (r["policy"], r["metric"]): float(r["mean"]) for r in csv.DictReader(f) if r["mean"]
        }


def paired(path: Path) -> dict[tuple[str, str], dict[str, str]]:
    with path.open() as f:
        return {(r["comparator"], r["metric"]): r for r in csv.DictReader(f)}


def main_table() -> str:
    rows = []
    for key, label in SCENARIOS:
        s = summary(EVAL / "main" / key / "summary.csv")
        cells = [f"<td>{label}</td>"]
        for metric in ("urgent_on_time_ratio", "normal_on_time_ratio"):
            ph = s[("phoenix", metric)]
            best, value = max(((c, s[(c, metric)]) for c in COMPETITORS), key=lambda x: x[1])
            mark = "<b>" if ph >= value - 0.005 else ""
            cells.append(f'<td class="n">{mark}{ph:.2f}{"</b>" if mark else ""}</td>')
            cells.append(f'<td class="n">{value:.2f}</td><td>{COMPETITORS[best]}</td>')
        ph_b, ud_b = s[("phoenix", "bytes_per_delivery")], s[("utility_drop", "bytes_per_delivery")]
        cells.append(f'<td class="n">{ph_b / 1000:,.1f}</td><td class="n">{ud_b / 1000:,.1f}</td>')
        rows.append("<tr>" + "".join(cells) + "</tr>")
    head = (
        '<tr><th rowspan="2">Scenario</th><th colspan="3">Urgent on-time</th>'
        '<th colspan="3">Normal on-time</th><th colspan="2">kB per delivery</th></tr>'
        '<tr><th class="n">Phoenix</th><th class="n">Best other</th><th>which</th>'
        '<th class="n">Phoenix</th><th class="n">Best other</th><th>which</th>'
        '<th class="n">Phoenix</th><th class="n">Comp. B</th></tr>'
    )
    return f"<table>{head}{''.join(rows)}</table>"


def verdict_table() -> str:
    """Win/tie/loss of Phoenix vs each competitor per scenario, from paired CIs."""
    out = ["<table><tr><th>Phoenix vs →</th>"]
    out += [f"<th>{COMPETITORS[c]}</th>" for c in COMPETITORS] + ["</tr>"]
    for key, label in SCENARIOS:
        p = paired(EVAL / "main" / key / "paired.csv")
        out.append(f"<tr><td>{label}</td>")
        for comp in COMPETITORS:
            marks = []
            for metric, short in (("urgent_on_time_ratio", "U"), ("normal_on_time_ratio", "N")):
                r = p[(comp, metric)]
                lo, hi = float(r["ci95_low"]), float(r["ci95_high"])
                sign = "+" if lo > 0 else "−" if hi < 0 else "="
                color = {"+": "#15803d", "−": "#c2410c", "=": "#5a6473"}[sign]
                marks.append(f'<span style="color:{color};font-weight:700">{short}{sign}</span>')
            out.append(f"<td>{' '.join(marks)}</td>")
        out.append("</tr>")
    return "".join(out) + "</table>"


def sweep_chart() -> str:
    shares = ["0.1", "0.3", "0.5"]
    series = {
        "phoenix": ("Phoenix", "#1d4ed8"),
        "priority_spray_wait": ("Comparator A", "#7e22ce"),
        "priority_epidemic": ("Priority-Epidemic", "#c2410c"),
        "utility_drop": ("Comparator B", "#a16207"),
    }
    data = {
        s: summary(EVAL / "main-urgent-share/hub_bottleneck" / f"urgent_share-{s}" / "summary.csv")
        for s in shares
    }
    panels = []
    for i, (metric, title) in enumerate(
        (("urgent_on_time_ratio", "Urgent on-time"), ("normal_on_time_ratio", "Normal on-time"))
    ):
        x0, w, h, top = 50 + i * 320, 250, 170, 30
        g = [f'<text x="{x0 + w / 2}" y="18" text-anchor="middle" font-weight="700">{title}</text>']
        for v in (0, 0.25, 0.5, 0.75):
            y = top + h - v / 0.8 * h
            g.append(f'<line x1="{x0}" x2="{x0 + w}" y1="{y}" y2="{y}" stroke="#e5e7eb"/>')
            g.append(
                f'<text x="{x0 - 6}" y="{y + 4}" text-anchor="end" fill="#5a6473">{v:.2f}</text>'
            )
        for j, s in enumerate(shares):
            x = x0 + 20 + j * (w - 40) / 2
            g.append(
                f'<text x="{x}" y="{top + h + 16}" text-anchor="middle" fill="#5a6473">'
                f"{int(float(s) * 100)}% urgent</text>"
            )
        ends = []
        for policy, (name, color) in series.items():
            pts = []
            for j, s in enumerate(shares):
                x = x0 + 20 + j * (w - 40) / 2
                y = top + h - data[s][(policy, metric)] / 0.8 * h
                pts.append((x, y, data[s][(policy, metric)]))
            g.append(
                f'<polyline fill="none" stroke="{color}" stroke-width="2.5" points="'
                + " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in pts)
                + '"/>'
            )
            for x, y, v in pts:
                g.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="{color}"/>')
            ends.append((pts[-1], color))
        last_y = -1e9
        for (x, y, v), color in sorted(ends, key=lambda e: e[0][1]):
            last_y = max(y + 4, last_y + 11)  # keep end labels from overlapping
            g.append(
                f'<text x="{x + 7:.1f}" y="{last_y:.1f}" fill="{color}" font-size="10">{v:.2f}</text>'
            )
        panels.append("".join(g))
    legend = "".join(
        f'<rect x="{60 + k * 150}" y="232" width="12" height="4" fill="{c}"/>'
        f'<text x="{76 + k * 150}" y="237" font-size="10">{n}</text>'
        for k, (n, c) in enumerate(series.values())
    )
    return (
        '<figure><svg viewBox="0 0 660 245" width="100%" font-size="11">'
        + "".join(panels)
        + legend
        + "</svg><figcaption>hub_bottleneck, 8,000 B buffers, mean of 20 "
        "paired seeds. Raising the urgent share from 10% to 50% barely moves Phoenix, while the "
        "priority-first methods give away normal traffic.</figcaption></figure>"
    )


def fill(template: str) -> str:
    hub = summary(EVAL / "main/hub_bottleneck/summary.csv")
    trace = summary(EVAL / "main/hs2013_block1/summary.csv")
    part = summary(EVAL / "main/partitioned/summary.csv")
    hp = paired(EVAL / "main/hub_bottleneck/paired.csv")
    manifest = json.loads((EVAL / "main/hub_bottleneck/manifest.json").read_text())
    revision = manifest["git_revision"][:7]

    def d(comp: str, metric: str) -> str:
        r = hp[(comp, metric)]
        return f"{float(r['mean_difference']):+.2f} [{float(r['ci95_low']):+.2f}, {float(r['ci95_high']):+.2f}]"

    worst_partition = max(part[(p, "on_time_ratio")] for p, m in part if m == "on_time_ratio")
    no_path = max(v for (p, m), v in part.items() if m == "delivered_without_relaxed_path")

    headline = (
        f"Where contact time is the bottleneck (hub), Phoenix serves normal traffic best of all methods "
        f"({hub[('phoenix', 'normal_on_time_ratio')]:.2f} vs {hub[('priority_epidemic', 'normal_on_time_ratio')]:.2f} "
        f"for Priority-Epidemic) at urgent delivery close to the best "
        f"({hub[('phoenix', 'urgent_on_time_ratio')]:.2f} vs {hub[('priority_spray_wait', 'urgent_on_time_ratio')]:.2f}), "
        "and keeps that balance as urgent load grows. It does <b>not</b> win in multi-hop, changing, random or "
        "real-trace settings, where a simplified utility-based method is usually stronger."
    )
    results = f"""
<p>All numbers: mean of 20 paired seeds (101–120), 8,000-byte buffers, frozen tuned settings, revision
<span class="mono">{revision}</span>. Ratios are over <b>all offered</b> messages of that class.</p>
<h3>12.1 Phoenix against the best competitor, per scenario</h3>
{main_table()}
<p class="small">"Best other" is the highest of the six non-Phoenix methods in that column. Bold Phoenix value =
Phoenix is best or within 0.005 of best. Comp. B (utility drop) cost is shown because it is the strongest
competitor overall.</p>
<h3>12.2 Is the difference real? Paired 95% intervals</h3>
<p><b>U</b> = urgent, <b>N</b> = normal. <span style="color:#15803d;font-weight:700">+</span> Phoenix
significantly better, <span style="color:#c2410c;font-weight:700">−</span> significantly worse,
<b>=</b> interval includes zero.</p>
{verdict_table()}
<h3>12.3 The result that best supports the idea: growing urgent load</h3>
{sweep_chart()}
<h3>12.4 Reading the results honestly</h3>
<ul>
  <li><b>Hub bottleneck (Phoenix's best case).</b> Against Priority-Epidemic: urgent
    {d("priority_epidemic", "urgent_on_time_ratio")}, normal {d("priority_epidemic", "normal_on_time_ratio")}.
    Against Comparator A: urgent {d("priority_spray_wait", "urgent_on_time_ratio")} (A is slightly better on
    urgent), normal {d("priority_spray_wait", "normal_on_time_ratio")}. Phoenix uses
    {hub[("phoenix", "bytes_per_delivery")] / 1000:.1f} kB per delivery against
    {hub[("utility_drop", "bytes_per_delivery")] / 1000:.1f} kB for Comparator B.</li>
  <li><b>community_ferry.</b> Phoenix ties the best on urgent and normal traffic at about half of
    Comparator B's bytes.</li>
  <li><b>relay_corridor, changing_contacts, random_communities.</b> Phoenix loses on at least one class to
    Comparator B, Priority-Epidemic or PRoPHET. Its copy budget is too conservative for long multi-hop paths
    and for plentiful storage; the "robust to changing contacts" idea is <b>not</b> supported.</li>
  <li><b>Real school trace.</b> Everyone does badly (the optimistic oracle bound is only
    {trace[("phoenix", "relaxed_reachable_ratio")]:.2f}). Phoenix behaves almost like Direct: about
    {trace[("phoenix", "transfers_completed")]:.0f} transfers per run, and its cost is almost all control traffic
    ({trace[("phoenix", "control_wire_bytes")] / 1e6:.1f} MB control vs
    {trace[("phoenix", "payload_wire_bytes")] / 1000:.1f} kB payload per run). Neither Phoenix fix
    changed this; the cause is not yet identified.</li>
</ul>
<h3>12.5 What the ablations say</h3>
<ul>
  <li><b>Relay estimates matter most.</b> Removing them costs 0.30–0.85 urgent on-time in every synthetic
    scenario.</li>
  <li><b>Adaptive copies help urgent traffic</b> by 0.12–0.21 in three synthetic scenarios; the gain is
    marginal in community_ferry and absent in the hub.</li>
  <li><b>The fairness credit barely matters</b> at the tuned weight; only in the hub does it trade a little
    urgent delivery (−0.03) for normal (+0.02).</li>
  <li><b>Phoenix's own eviction rule does not help</b>; the simple shared rule delivers slightly more normal
    traffic.</li>
</ul>
<h3>12.6 Sanity checks pass</h3>
<p>No delivery ever happened without a time-respecting path (max over all methods in the partitioned
control: {no_path:.0f}). In <span class="mono">partitioned</span>, no method exceeds the 0.50 reachable bound
(highest {worst_partition:.2f}), so nothing crossed the gap.</p>
"""
    supported = (
        "<ul style='margin:0'><li>Under contact-capacity pressure, Phoenix keeps normal traffic served as the "
        "urgent share grows, with urgent delivery close to the best priority-first method.</li>"
        "<li>It does so at lower byte cost than flooding-style and utility-based methods.</li>"
        "<li>Relay estimates and adaptive copies are the parts that help.</li></ul>"
    )
    not_claimed = (
        "<ul style='margin:0'><li>A general urgent-delivery improvement.</li>"
        "<li>Robustness to changing contacts.</li><li>Any benefit on the real human-contact trace.</li>"
        "<li>That the fairness credit or joint eviction is useful.</li>"
        "<li>Optimality, guaranteed delivery, real radio/energy performance, being first.</li></ul>"
    )
    next_steps = (
        "<li>Find why Phoenix almost never relays on the real trace, and bound its control traffic.</li>"
        "<li>Re-test larger, condition-dependent copy budgets on fresh tuning seeds.</li>"
        "<li>Simplify or drop the joint eviction rule and the fairness credit, or show when they help.</li>"
    )
    for marker, value in {
        "RESULTS_HEADLINE": headline,
        "RESULTS_SECTION": results,
        "CLAIMS_SUPPORTED": supported,
        "CLAIMS_NOT": not_claimed,
        "NEXT_STEPS": next_steps,
    }.items():
        assert template.count(marker) == 1, marker
        template = template.replace(marker, value)
    return template


def print_pdf(chrome: str, page: Path, pdf: Path) -> None:
    subprocess.run(
        [
            chrome,
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={pdf}",
            page.as_uri(),
        ],
        check=True,
        capture_output=True,
    )
    print(f"[+] {pdf}")


def main() -> int:
    out_dir = ROOT / "results/explainer"
    out_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy(HERE / "style.css", out_dir / "style.css")
    out_html = out_dir / "phoenix-explained.html"
    out_html.write_text(fill((HERE / "template.html").read_text()), encoding="utf-8")
    chrome = (
        CHROME
        if Path(CHROME).exists()
        else shutil.which("google-chrome") or shutil.which("chromium")
    )
    if not chrome:
        print(f"[+] {out_html} (no Chrome found; print it and code-guide.html from a browser)")
        return 0
    print_pdf(chrome, out_html, HERE / "phoenix-explained.pdf")
    print_pdf(chrome, HERE / "code-guide.html", HERE / "code-guide.pdf")
    return 0


if __name__ == "__main__":
    sys.exit(main())
