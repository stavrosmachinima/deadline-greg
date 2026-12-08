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


# One replay, results/agent_eta_2026-12-09.txt: the same 175 tasks past 60 s (author's machine) for all three.
# countdown = 0.2.4 rule A (first range, only shrinks); greg-eta = band 0.4.4; ask the agent = its own range.
# held = the high end covered the real end; early = showed 'ETA <1 min' with 2+ min left.
VS = [("a countdown", 49, 20), ("ask the agent", 70, 13), ("greg-eta", 76, 0)]


def vs_svg():
    W, H, bx, bw, rh = 760, 284, 150, 200, 34  # bar origin, bar length at 100%, row height
    def panel(x, title, i, unit_max, target=None):
        rows = []
        for r, (name, *v) in enumerate(VS):
            y, val, me = 132 + r * rh, v[i], VS[r][0] == "greg-eta"
            rows.append(f'<rect x="{x}" y="{y - 14}" width="{max(bw * val / unit_max, 2):.1f}" height="20" rx="3" '
                        f'class="{"bm" if me else "bo"}"/><text x="{x + bw * val / unit_max + 8:.1f}" y="{y + 1}" '
                        f'class="k{" v" if me else ""}">{val}%</text>')
        tl = (f'<line x1="{x + bw * target / unit_max:.1f}" x2="{x + bw * target / unit_max:.1f}" y1="106" y2="{132 + 2 * rh + 12}" class="tg"/>'
              f'<text x="{x + bw * target / unit_max:.1f}" y="{132 + 2 * rh + 30}" class="t" text-anchor="middle">aim {target}%</text>'
              if target else "")
        return f'<text x="{x}" y="96" class="h">{title}</text>{tl}{"".join(rows)}'
    labels = "".join(f'<text x="{bx - 14}" y="{133 + r * rh}" text-anchor="end" class="{"v" if n == "greg-eta" else ""}">{n}</text>'
                     for r, (n, *_) in enumerate(VS))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img"
 aria-label="Replayed on the same 175 Claude Code tasks that ran past a minute. The time-left range held: a countdown 49%, asking the agent 70%, greg-eta 76%, against a 75% aim. Said under a minute with 2 or more minutes left: countdown 20% of tasks, the agent 13%, greg-eta 0%.">
<style>
 text{{font:13px system-ui,-apple-system,"Segoe UI",sans-serif;fill:#52514e}} .ti{{font-size:17px;font-weight:650;fill:#0b0b0b}}
 .h{{font-weight:600;fill:#0b0b0b}} .t{{font-size:12px}} .v{{fill:#0b0b0b;font-weight:600}} .bg{{fill:#fcfcfb}}
 .k{{paint-order:stroke;stroke:#fcfcfb;stroke-width:5px}} .bm{{fill:#2a78d6}} .bo{{fill:#c9c8c2}} .tg{{stroke:#52514e;stroke-width:1.5;stroke-dasharray:4 4}}
 @media (prefers-color-scheme:dark){{text{{fill:#c3c2b7}} .ti,.h,.v{{fill:#f0efec}} .bg{{fill:#1a1a19}} .bm{{fill:#3987e5}}
  .bo{{fill:#4a4a46}} .tg{{stroke:#c3c2b7}} .k{{stroke:#1a1a19}}}}
</style>
<rect width="{W}" height="{H}" rx="12" class="bg"/>
<text x="24" y="36" class="ti">Right 3 times in 4. No false "almost done".</text>
<text x="24" y="58">The same 175 of my Claude Code tasks that ran past a minute, replayed three ways</text>
{labels}
{panel(bx, "ETA held (the task ended in range)", 0, 100, 75)}
{panel(bx + 310, "Said &lt;1 min with 2+ min left", 1, 40)}
<text x="24" y="{H - 22}" class="t">countdown: the first range, only shrinking. ask the agent: its own range, asked each task. greg-eta 0.4.4. One developer.</text>
</svg>
'''


def band_svg():
    """The greg-eta band as Claude Code draws it: dim, right-aligned, above the prompt. Illustration, not a capture."""
    W, H, cw = 760, 330, 8.43
    lines = [("p", "> refactor the upload handler and update its tests"), ("", ""),
             ("a", "● Read(src/upload/handler.ts)"), ("a", "● Edit(src/upload/handler.ts)"),
             ("a", "● Bash(npm test -- upload)"), ("d", "  ⎿  14 passed, 2 failed"),
             ("a", "● Edit(src/upload/handler.test.ts)"), ("w", "✻ Working… (1m 40s)")]
    rows = "".join(f'<text x="24" y="{40 + i * 22}" class="{c}" xml:space="preserve">{escape(t)}</text>' for i, (c, t) in enumerate(lines))
    eta, ey = "⏳ ETA 3-4 min", 40 + len(lines) * 22 + 8
    ex = W - 24 - len(eta) * cw
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img"
 aria-label="A coding agent at work in the terminal, 1 minute 40 seconds in. Above the prompt, greg-eta shows: ETA 3-4 min.">
<style>text{{font:14px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;fill:#c3c2b7}} .p{{fill:#f0efec}} .d{{fill:#8a8980}}
 .w{{fill:#e8a26a}} .e{{fill:#f0efec;font-weight:700}} .c{{font:13px system-ui,-apple-system,"Segoe UI",sans-serif;fill:#7fb2f0}}
 .box{{fill:none;stroke:#5a5a55;stroke-width:1.2}} .hl{{fill:none;stroke:#3987e5;stroke-width:1.5}}</style>
<rect width="{W}" height="{H}" rx="12" fill="#1a1a19"/>
{rows}
<text x="{ex - 14:.1f}" y="{ey}" class="c" text-anchor="end">greg-eta: time left →</text>
<rect x="{ex - 8:.1f}" y="{ey - 17}" width="{len(eta) * cw + 16:.1f}" height="25" rx="6" class="hl"/>
<text x="{ex:.1f}" y="{ey}" class="e">{eta}</text>
<rect x="16" y="{ey + 18}" width="{W - 32}" height="40" rx="6" class="box"/>
<text x="30" y="{ey + 43}" class="p">&gt; </text>
</svg>
'''


def social_svg():
    """GitHub social preview, 1280x640, Greg pinned on 'Is it done YET?'. PNG for Settings > Social preview:
    rsvg-convert assets/social-preview.svg -o assets/social-preview.png"""
    g = (HERE.parent / "assets" / "greg.svg").read_text()
    inner = g[g.index(">") + 1:g.rindex("</svg>")]
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="640" viewBox="0 0 1280 640">
<rect width="1280" height="640" fill="#fafaf7"/>
<svg x="20" y="120" width="720" height="520" viewBox="0 0 540 390">{inner}</svg>
<text x="760" y="290" class="k1">Deadline Greg</text>
<text x="760" y="348" class="k2">A live ETA for your coding agent</text>
<rect x="760" y="392" width="330" height="72" rx="14" fill="#1a1a19"/>
<text x="788" y="440" class="k3">⏳ ETA 3-4 min</text>
<text x="760" y="530" class="k4">Claude Code · Codex · opencode</text>
<text x="760" y="564" class="k4">github.com/stavrosmachinima/deadline-greg</text>
<style>.say{{animation:none;opacity:0}} .say3{{opacity:1}}
 .k1,.k2,.k4{{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;text-anchor:start}}
 .k1{{font-size:68px;font-weight:800;fill:#0b0b0b}} .k2{{font-size:32px;font-weight:500;fill:#3a3a37}}
 .k3{{font:700 36px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;fill:#f0efec;text-anchor:start}}
 .k4{{font-size:22px;font-weight:500;fill:#6b6a64}}</style>
</svg>
'''


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "card.svg").write_text(card_svg())
    (OUT / "time-left.svg").write_text(chart_svg())
    (OUT / "vs.svg").write_text(vs_svg())
    (OUT / "band.svg").write_text(band_svg())
    (HERE.parent / "assets" / "social-preview.svg").write_text(social_svg())
    print("wrote", *sorted(p.name for p in OUT.iterdir()))
