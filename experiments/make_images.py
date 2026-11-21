"""Draw the post's two images from experiments/results/greg_audit.txt (aggregates only).
python experiments/make_images.py  ->  docs/post/img/card.svg, docs/post/img/time-left.svg"""
import re
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).parent
SRC = (HERE / "results" / "greg_audit.txt").read_text()
OUT = HERE.parent / "docs" / "post" / "img"
CARD = SRC.split("\n# greg audit --share")[0].split("\n", 1)[1].strip("\n").splitlines()  # drop the header comment


def minutes(s):
    v, unit = s.split()
    return float(v) / {"s": 60, "min": 1, "h": 1 / 60}[unit]


def card_svg():
    lh, cw, pad = 21, 8.43, 28  # 14 px monospace: ~8.43 px per character
    w = int(max(map(len, CARD)) * cw + 2 * pad)
    h = len(CARD) * lh + 2 * pad
    rows = [f'<text x="{pad}" y="{pad + 15 + i * lh}" class="{"h" if l and not l.startswith(" ") else "b"}" '
            f'xml:space="preserve">{escape(l)}</text>' for i, l in enumerate(CARD) if l]
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img"
 aria-label="greg audit card: {escape(CARD[1])}">
<style>text{{font:14px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}} .h{{fill:#f0efec;font-weight:700}} .b{{fill:#c3c2b7}}</style>
<rect width="{w}" height="{h}" rx="12" fill="#1a1a19"/>
{chr(10).join(rows)}
</svg>
'''


def chart_svg():
    n = re.search(r"^([\d,]+) tasks in", SRC, re.M).group(1)
    p50 = minutes(re.search(r"^  typical +(\S+ \S+)", SRC, re.M).group(1))
    p90 = minutes(re.search(r"1 in 10 takes over +(\S+ \S+)", SRC).group(1))
    eta = minutes(re.search(r"says (\S+ \S+), whatever", SRC).group(1))
    rows = re.findall(r"^  (\d+) (s|min) +\d+% +(\S+ \S+) +(\S+ \S+)$", SRC, re.M)
    E = [0.0] + [float(v) / (60 if u == "s" else 1) for v, u, _, _ in rows]
    typ = [p50] + [minutes(r[2]) for r in rows]
    tail = [p90] + [minutes(r[3]) for r in rows]

    W, H, x0, x1, y0, y1 = 760, 430, 64, 560, 372, 96  # plot box: x0..x1, y1 (top)..y0 (bottom)
    xmax, ymax = 10, 30
    X = lambda e: x0 + (x1 - x0) * e / xmax
    Y = lambda m: y0 - (y0 - y1) * m / ymax
    path = lambda xs, ys: "M" + " L".join(f"{X(a):.1f},{Y(b):.1f}" for a, b in zip(xs, ys))
    grid = "".join(f'<line x1="{x0}" x2="{x1}" y1="{Y(m):.1f}" y2="{Y(m):.1f}" class="g"/>'
                   f'<text x="{x0 - 10}" y="{Y(m) + 4:.1f}" class="t" text-anchor="end">{m}</text>' for m in (0, 10, 20, 30))
    xt = "".join(f'<text x="{X(e):.1f}" y="{y0 + 20}" class="t" text-anchor="middle">{e}</text>' for e in (0, 2, 4, 6, 8, 10))
    dots = lambda ys, c: "".join(f'<circle cx="{X(a):.1f}" cy="{Y(b):.1f}" r="4.5" class="{c} ring"/>' for a, b in zip(E, ys))
    fmt = lambda m: f"{m * 60:.0f} s" if m < 1.5 else f"{m:.1f} min"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img"
 aria-label="Time still needed by time already running, {n} Claude Code tasks. 1 in 10 needs over: {", ".join(fmt(t) for t in tail)}. Typical: {", ".join(fmt(t) for t in typ)}. At 0, 0.5, 1, 2, 5 and 10 minutes.">
<style>
 text{{font:13px system-ui,-apple-system,"Segoe UI",sans-serif;fill:#52514e}} .ti{{font-size:17px;font-weight:650;fill:#0b0b0b}}
 .t{{font-size:12px}} .v{{fill:#0b0b0b;font-weight:600}} .g{{stroke:#e4e3df;stroke-width:1}} .bg{{fill:#fcfcfb}}
 .la{{fill:none;stroke:#2a78d6;stroke-width:2.5}} .lb{{fill:none;stroke:#eb6834;stroke-width:2.5}}
 .lc{{fill:none;stroke:#52514e;stroke-width:2;stroke-dasharray:6 5}}
 .da{{fill:#2a78d6}} .db{{fill:#eb6834}} .ring{{stroke:#fcfcfb;stroke-width:2}}
 @media (prefers-color-scheme:dark){{text{{fill:#c3c2b7}} .ti,.v{{fill:#f0efec}} .g{{stroke:#383835}} .bg{{fill:#1a1a19}}
  .la{{stroke:#3987e5}} .lb{{stroke:#d95926}} .lc{{stroke:#c3c2b7}} .da{{fill:#3987e5}} .db{{fill:#d95926}} .ring{{stroke:#1a1a19}}}}
</style>
<rect width="{W}" height="{H}" rx="12" class="bg"/>
<text x="24" y="36" class="ti">The longer a task has run, the more time it still needs</text>
<text x="24" y="58">{n} Claude Code tasks, one developer, six weeks</text>
<g transform="translate(24,76)"><rect width="14" height="3" y="-4" rx="1.5" class="da"/><text x="20">1 in 10 needs over</text>
<rect x="160" width="14" height="3" y="-4" rx="1.5" class="db"/><text x="180">typical time left</text>
<line x1="306" x2="322" y1="-3" y2="-3" class="lc"/><text x="328">countdown from the 90% ETA</text></g>
{grid}{xt}
<text x="{(x0 + x1) / 2}" y="{y0 + 44}" class="t" text-anchor="middle">minutes the task has already run</text>
<text transform="translate(18,{(y0 + y1) / 2}) rotate(-90)" class="t" text-anchor="middle">minutes it still needs</text>
<path d="{path([0, eta], [eta, 0])}" class="lc"/>
<path d="{path(E, tail)}" class="la"/><path d="{path(E, typ)}" class="lb"/>
{dots(tail, "da")}{dots(typ, "db")}
<text x="{x1 + 12}" y="{Y(tail[-1]) + 4:.1f}" class="v">{fmt(tail[-1])}</text>
<text x="{x1 + 12}" y="{Y(tail[-1]) + 21:.1f}">1 in 10 needs over</text>
<text x="{x1 + 12}" y="{Y(typ[-1]) + 4:.1f}" class="v">{fmt(typ[-1])}</text>
<text x="{x1 + 12}" y="{Y(typ[-1]) + 21:.1f}">typical time left</text>
<text x="{X(eta) + 8:.1f}" y="{Y(0) - 10:.1f}">countdown says done</text>
</svg>
'''


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "card.svg").write_text(card_svg())
    (OUT / "time-left.svg").write_text(chart_svg())
    print("wrote", *sorted(p.name for p in OUT.iterdir()))
