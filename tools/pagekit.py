"""A small page kit: one file of HTML with charts, tables and grids. No dependencies and nothing loaded from outside.

Every chart has a legend (for two or more series), values you can reach without a mouse, and a table with the same
numbers. Colours are assigned in a fixed order and stay with their series. None means "not measured" and is never drawn
as zero.
"""
import html
import json
import math

esc = lambda s: html.escape(str(s), quote=True)
_ids = iter(range(1, 10_000))


def num(v, digits=None):
    """12,345 or 0.034 as people write it. None is an en dash."""
    if v is None:
        return "–"
    if isinstance(v, str):
        return v
    if digits is not None:
        return f"{v:,.{digits}f}"
    if isinstance(v, int) or float(v).is_integer():
        return f"{int(v):,}"
    return f"{v:,.0f}" if abs(v) >= 1000 else f"{v:,.1f}" if abs(v) >= 100 else f"{v:.3g}"


def p(text, cls=""):
    return f'<p{f" class={esc(cls)}" if cls else ""}>{esc(text)}</p>'


def table(head, rows, caption=""):
    """The first column is text; the others are aligned as numbers. A cell may be a str, a number, None or raw(...)."""
    cell = lambda c: c if isinstance(c, raw) else esc(num(c))
    return ('<div class="scroll" tabindex="0" role="region" aria-label="Table"><table>'
            + (f"<caption>{esc(caption)}</caption>" if caption else "")
            + "<thead><tr>" + "".join(f'<th scope="col">{esc(h)}</th>' for h in head) + "</tr></thead><tbody>"
            + "".join('<tr><th scope="row">' + cell(r[0]) + "</th>" + "".join(f"<td>{cell(c)}</td>" for c in r[1:]) + "</tr>" for r in rows)
            + "</tbody></table></div>")


class raw(str):
    """Text that is already HTML."""


def tiles(items):
    """[(value, label)] or [(value, label, note)]: the few numbers that matter most."""
    return raw('<dl class="tiles">' + "".join(
        f'<div><dt>{esc(i[1])}</dt><dd>{esc(num(i[0]))}</dd>{f"<p>{esc(i[2])}</p>" if len(i) > 2 else ""}</div>' for i in items) + "</dl>")


def _legend(names, line=False):
    if len(names) < 2:
        return ""
    return '<div class="legend">' + "".join(f'<span><i class="s{i + 1}{" key" if line else ""}"></i>{esc(n)}</span>' for i, n in enumerate(names)) + "</div>"


def _as_table(head, rows):
    return f'<details class="data"><summary>Show as a table</summary>{table(head, rows)}</details>'


def bars(rows, series=("Value",), unit="", stacked=False, top=None, digits=None, target=None):
    """Horizontal bars. rows: [(label, [one value for each series])] or [(label, value)]. At most 6 series.

    stacked: parts of a whole in one bar, with the total at its end. target: (name, value), a dashed line.
    """
    assert 1 <= len(series) <= 6, "more than six series: fold the rest into Other"
    rows = [(label, list(v) if isinstance(v, (list, tuple)) else [v]) for label, v in rows]
    known = [sum(x or 0 for x in v) if stacked else max((x for x in v if x is not None), default=0) for _, v in rows]
    top = top or max([*known, target[1] if target else 0]) or 1
    u = f" {unit}" if unit and unit != "%" else unit
    out = []
    for label, values in rows:
        if stacked:
            segs = "".join(f'<span class="bar s{i + 1}" tabindex="0" style="width:{(v or 0) / top * 100:.3f}%" data-tip="{esc(num(v, digits) + u)}|{esc(series[i])}, {esc(label)}"></span>'
                           for i, v in enumerate(values) if v)
            tracks = f'<div class="track one">{segs}<b>{esc(num(sum(v or 0 for v in values), digits) + u)}</b></div>'
        else:
            tracks = "".join(
                f'<div class="track">' + (f'<span class="bar s{i + 1}" tabindex="0" style="width:{v / top * 100:.3f}%" data-tip="{esc(num(v, digits) + u)}|{esc(series[i]) + ", " if len(series) > 1 else ""}{esc(label)}"></span><b>{esc(num(v, digits) + u)}</b>'
                                          if v is not None else '<em>not measured</em>') + "</div>" for i, v in enumerate(values))
        out.append(f'<div class="row"><span class="name">{esc(label)}</span><div class="tracks">{tracks}</div></div>')
    mark = (f'<div class="target" style="--at:{target[1] / top * 100:.3f}"><span>{esc(target[0])}: {esc(num(target[1], digits) + u)}</span></div>' if target else "")
    return raw(f'<div class="chart">{_legend(series)}<div class="bars">{mark}{"".join(out)}</div>'
               + _as_table(["", *(f"{s}{f' ({unit})' if unit else ''}" for s in series)], [(a, *v) for a, v in rows]) + "</div>")


def _ticks(lo, hi, n=5):
    if hi <= lo:
        hi = lo + 1
    step = 10 ** math.floor(math.log10((hi - lo) / n))
    step *= next(m for m in (1, 2, 2.5, 5, 10) if (hi - lo) / (step * m) <= n)
    first = math.floor(lo / step)
    out = [round(first * step, 10)]
    while out[-1] < hi - 1e-9:
        out.append(round(out[-1] + step, 10))
    return out


def lines(x, series, xlabel="", ylabel="", unit="", logx=False, logy=False, ymin=0, ymax=None, digits=None, target=None):
    """A line chart. x: numbers or names. series: {name: [y, None for a gap, or (middle, low, high)]}, at most 6.

    (middle, low, high) draws the spread as a pale band. The pointer, or the arrow keys, read all values at one x.
    """
    assert 1 <= len(series) <= 6, "more than six series: use several charts"
    W, H, L, R, T, B = 760, 330, 64, 128 if len(series) <= 4 else 20, 16, 50
    numbers = all(isinstance(v, (int, float)) for v in x)
    pos = (lambda i: math.log10(x[i])) if numbers and logx else (lambda i: x[i]) if numbers else (lambda i: i)
    x0, x1 = pos(0), pos(len(x) - 1)
    X = lambda i: L + (pos(i) - x0) / ((x1 - x0) or 1) * (W - L - R)
    mid = {k: [v[0] if isinstance(v, (tuple, list)) else v for v in ys] for k, ys in series.items()}
    allv = [v for ys in series.values() for y in ys if y is not None for v in (y if isinstance(y, (tuple, list)) else (y,)) if v is not None]
    if target:
        allv.append(target[1])
    if logy:
        lo, hi = math.floor(math.log10(min(v for v in allv if v > 0))), math.ceil(math.log10(max(allv)))
        ticks = [10 ** e for e in range(lo, max(hi, lo + 1) + 1)]
        Y = lambda v: T + (1 - (math.log10(max(v, 10 ** lo)) - lo) / (max(hi, lo + 1) - lo)) * (H - T - B)
    else:
        ticks = _ticks(min([ymin, *allv]) if ymin is not None else min(allv), ymax if ymax is not None else max(allv))
        Y = lambda v: T + (1 - (v - ticks[0]) / (ticks[-1] - ticks[0])) * (H - T - B)
    u = f" {unit}" if unit and unit != "%" else unit
    s = "".join(f'<line class="grid" x1="{L}" x2="{W - R}" y1="{Y(t):.1f}" y2="{Y(t):.1f}"/><text x="{L - 8}" y="{Y(t) + 4:.1f}" text-anchor="end">{esc(num(t))}</text>' for t in ticks)
    shown, last = [], -99
    for i in range(len(x)):
        label = num(x[i])
        if X(i) - last > max(34, len(label) * 7.5):
            shown.append(i)
            last = X(i)
    s += "".join(f'<text x="{X(i):.1f}" y="{H - B + 20}" text-anchor="middle">{esc(num(x[i]))}</text>' for i in shown)
    s += f'<text class="ax" x="{(L + W - R) / 2}" y="{H - 8}" text-anchor="middle">{esc(xlabel)}</text>' if xlabel else ""
    if target:
        s += f'<line class="ref" x1="{L}" x2="{W - R}" y1="{Y(target[1]):.1f}" y2="{Y(target[1]):.1f}"/><text class="ax" x="{L + 6}" y="{Y(target[1]) - 6:.1f}">{esc(target[0])}: {esc(num(target[1], digits) + u)}</text>'
    ends = []
    for n, (name, ys) in enumerate(series.items(), 1):
        if any(isinstance(y, (tuple, list)) for y in ys):
            band = [(X(i), Y(y[1]), Y(y[2])) for i, y in enumerate(ys) if isinstance(y, (tuple, list))]
            s += f'<path class="band s{n}" d="M' + " L".join(f"{a:.1f} {c:.1f}" for a, _, c in band) + " L" + " L".join(f"{a:.1f} {b:.1f}" for a, b, _ in reversed(band)) + ' Z"/>'
        d, pen = "", "M"
        for i, y in enumerate(mid[name]):
            if y is None:
                pen = "M"
            else:
                d += f"{pen}{X(i):.1f} {Y(y):.1f} "
                pen = "L"
        s += f'<path class="line s{n}" d="{d}"/>' + "".join(f'<circle class="dot s{n}" cx="{X(i):.1f}" cy="{Y(y):.1f}" r="4"/>' for i, y in enumerate(mid[name]) if y is not None and len(x) <= 24)
        tail = [(i, y) for i, y in enumerate(mid[name]) if y is not None]
        if tail:
            ends.append((Y(tail[-1][1]), X(tail[-1][0]), name))
    if len(series) <= 4 and all(b[0] - a[0] >= 16 for a, b in zip(sorted(ends), sorted(ends)[1:])):   # names only where they don't collide
        s += "".join(f'<text class="end" x="{a + 10:.1f}" y="{y + 4:.1f}">{esc(n if len(n) <= 17 else n[:16] + "…")}</text>' for y, a, n in ends)
    data = {"x": [round(X(i), 1) for i in range(len(x))], "label": [f"{xlabel + ' ' if xlabel else ''}{num(v)}" for v in x],
            "rows": [[k, [num(v, digits) + u if v is not None else "not measured" for v in ys]] for k, ys in mid.items()], "w": W, "top": T, "bottom": H - B}
    cell = lambda y: None if y is None else f"{num(y[0], digits)} ({num(y[1], digits)} to {num(y[2], digits)})" if isinstance(y, (tuple, list)) else num(y, digits)
    return raw(f'<div class="chart">{_legend(list(series), True)}<p class="ylab">{esc(ylabel)}</p><div class="plot"><svg class="lines" tabindex="0" viewBox="0 0 {W} {H}" role="img" '
               f'aria-label="{esc(ylabel or "Line chart")}. Use the arrow keys to read values, or the table below." data-chart="{esc(json.dumps(data))}">{s}<line class="cross" y1="{T}" y2="{H - B}" x1="-9" x2="-9"/></svg></div>'
               + _as_table([xlabel or "", *series], [(x[i], *(cell(ys[i]) for ys in series.values())) for i in range(len(x))]) + "</div>")


MARKS = {"good": "✓", "bad": "✕", "warn": "!", "unknown": "?", "none": "–", "info": "i"}


def grid(cols, rows, corner="", legend=()):
    """A table of outcomes. rows: [(label, [(state, short text, longer text for the tooltip) or None])].

    States: good, bad, warn, unknown, none, info. Each has its own sign, so colour is never the only difference.
    legend: [(state, what it means)].
    """
    cell = lambda c: ("<td><span class=\"none\">–</span></td>" if c is None else
                      f'<td><span class="chip {c[0]}" tabindex="0"' + (f' data-tip="{esc(c[1])}|{esc(c[2])}"' if len(c) > 2 and c[2] else "") + f'><i aria-hidden="true">{MARKS[c[0]]}</i>{esc(c[1])}</span></td>')
    key = '<div class="legend">' + "".join(f'<span><span class="chip {s}"><i aria-hidden="true">{MARKS[s]}</i></span> {esc(t)}</span>' for s, t in legend) + "</div>" if legend else ""
    return raw(f'<div class="chart">{key}<div class="scroll" tabindex="0" role="region" aria-label="Grid"><table class="grid"><thead><tr><th scope="col">{esc(corner)}</th>'
               + "".join(f'<th scope="col">{esc(c)}</th>' for c in cols) + "</tr></thead><tbody>"
               + "".join(f'<tr><th scope="row">{esc(r)}</th>{"".join(map(cell, cs))}</tr>' for r, cs in rows) + "</tbody></table></div></div>")


def section(title, *parts, note=""):
    """The title says what the reader should see in it. parts: text, or anything made by this kit."""
    return raw(f"<section><h2>{esc(title)}</h2>" + (f'<p class="sub">{esc(note)}</p>' if note else "")
               + "".join(f'<div class="box">{x}</div>' if isinstance(x, raw) and 'class="chart"' in x else x if isinstance(x, raw) else
                         f'<div class="box">{x}</div>' if x.startswith("<div") else p(x) for x in parts) + "</section>")


def page(title, lead, *sections, project="", tagline="", links=()):
    """The whole page. lead: the answer, in one to three sentences. links: [(text, address)]."""
    nav = ('<nav class="top">' + (f"<b>{esc(project)}</b>" if project else "") + "".join(f'<a href="{esc(a)}">{esc(t)}</a>' for t, a in links) + "</nav>") if project or links else ""
    return ("<!DOCTYPE html>\n<html lang=\"en\">\n<head>\n<meta charset=\"utf-8\">\n<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            f"<title>{esc(title)}</title>\n" + (f'<meta name="description" content="{esc(tagline)}">\n' if tagline else "") + f"<style>{CSS}</style>\n</head>\n<body>\n<main>\n{nav}"
            f'<h1>{esc(title)}</h1>\n<p class="lead">{esc(lead)}</p>\n' + "\n".join(sections) + f'\n</main>\n<div id="tip" role="status" hidden></div>\n<script>{JS}</script>\n</body>\n</html>\n')


CSS = """
:root { color-scheme: light; --page: #f9f9f9; --surface: #fff; --ink: #191919; --ink2: #5c5c5c; --line: #e7e7e7; --axis: #c2c2c2; --link: #1b64be;
  --s1: #257de0; --s2: #f47230; --s3: #00b894; --s4: #f2a600; --s5: #ee7fac; --s6: #008a17;
  --good: #e3f6e5; --good2: #006c10; --bad: #fde8e8; --bad2: #a61d1e; --warn: #fef0cf; --warn2: #7a5200; --unk: #ececf4; --unk2: #45456b; }
@media (prefers-color-scheme: dark) { :root { color-scheme: dark; --page: #0b0b0b; --surface: #191919; --ink: #efefef; --ink2: #a6a6a6; --line: #303030; --axis: #474747; --link: #84b9f3;
  --s1: #338ced; --s2: #e76624; --s3: #00a888; --s4: #d28e05; --s5: #e24d8b; --s6: #0aac23;
  --good: #12331a; --good2: #8be49a; --bad: #451b1c; --bad2: #ffb1b1; --warn: #40300a; --warn2: #ffd479; --unk: #2b2b3c; --unk2: #c9c9ee; } }
* { box-sizing: border-box; }
body { margin: 0; background: var(--page); color: var(--ink); font: 16px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }
main { max-width: 1120px; margin: 0 auto; padding: 32px 24px 72px; }
.top { display: flex; flex-wrap: wrap; gap: 6px 20px; align-items: baseline; font-size: 14px; margin-bottom: 26px; color: var(--ink2); }
.top b { color: var(--ink); font-weight: 600; margin-right: auto; }
h1 { font-size: 34px; line-height: 1.2; margin: 0 0 14px; text-wrap: balance; max-width: 26em; }
h2 { font-size: 22px; line-height: 1.3; margin: 44px 0 6px; text-wrap: balance; }
h3 { font-size: 16px; margin: 18px 0 8px; }
p { margin: 0 0 12px; max-width: 74ch; }
.lead { font-size: 19px; line-height: 1.5; }
.sub, .note { color: var(--ink2); }
.note { font-size: 14px; }
a { color: var(--link); }
.box { background: var(--surface); border: 1px solid var(--line); border-radius: 10px; padding: 18px 20px; margin: 14px 0; }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 14px; margin: 26px 0 8px; }
.tiles div { background: var(--surface); border: 1px solid var(--line); border-radius: 10px; padding: 16px 18px; display: flex; flex-direction: column; }
.tiles dd { order: -1; margin: 0; font-size: 32px; font-weight: 650; line-height: 1.2; }
.tiles dt { color: var(--ink2); font-size: 14px; line-height: 1.4; } .tiles p { margin: 6px 0 0; font-size: 13px; color: var(--ink2); }
.legend { display: flex; flex-wrap: wrap; gap: 6px 20px; font-size: 14px; color: var(--ink2); margin-bottom: 14px; align-items: center; }
.legend > span > i { display: inline-block; width: 12px; height: 12px; border-radius: 3px; margin-right: 7px; vertical-align: -1px; }
.legend > span > i.key { width: 18px; height: 3px; border-radius: 2px; vertical-align: 4px; }
i.s1, .bar.s1 { background: var(--s1); } i.s2, .bar.s2 { background: var(--s2); } i.s3, .bar.s3 { background: var(--s3); }
i.s4, .bar.s4 { background: var(--s4); } i.s5, .bar.s5 { background: var(--s5); } i.s6, .bar.s6 { background: var(--s6); }
.bars { position: relative; --name: 190px; }
.row { display: grid; grid-template-columns: var(--name) 1fr; gap: 10px; align-items: center; padding: 5px 0; font-size: 14px; }
.name { line-height: 1.3; overflow-wrap: anywhere; }
.tracks { border-left: 1px solid var(--axis); padding-right: 92px; }
.track { display: flex; align-items: center; min-height: 18px; margin: 2px 0; }
.bar { height: 16px; min-width: 2px; flex: none; border-radius: 0 4px 4px 0; }
.track.one .bar { height: 22px; border-radius: 0; margin-right: 2px; } .track.one .bar:last-of-type { border-radius: 0 4px 4px 0; }
.bar:hover, .bar:focus-visible { filter: brightness(1.14); }
.track b { position: relative; z-index: 1; margin-left: 4px; padding: 0 3px; background: var(--surface); font-weight: 600; font-variant-numeric: tabular-nums; white-space: nowrap; } .track em { color: var(--ink2); margin-left: 7px; }
.target { position: absolute; top: 0; bottom: 0; left: calc(var(--name) + 11px + (100% - var(--name) - 103px) * var(--at) / 100); border-left: 1.5px dashed var(--ink2); pointer-events: none; }
.target span { position: absolute; bottom: 100%; left: 0; transform: translateX(-50%); font-size: 12px; color: var(--ink2); white-space: nowrap; }
.bars:has(.target) { margin-top: 26px; }
.plot { overflow-x: auto; } .ylab { font-size: 13px; color: var(--ink2); margin: 0 0 4px; }
svg.lines { display: block; width: 100%; min-width: 560px; height: auto; font: 12.5px system-ui, "Segoe UI", sans-serif; }
svg.lines text { fill: var(--ink2); } svg.lines .end { fill: var(--ink); font-weight: 600; } svg.lines .grid { stroke: var(--line); } svg.lines .ref { stroke: var(--ink2); stroke-width: 1.5; stroke-dasharray: 6 4; }
svg.lines .cross { stroke: var(--axis); } .line { fill: none; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; } .band { opacity: .12; } .dot { stroke: var(--surface); stroke-width: 2; }
.line.s1 { stroke: var(--s1); } .line.s2 { stroke: var(--s2); } .line.s3 { stroke: var(--s3); } .line.s4 { stroke: var(--s4); } .line.s5 { stroke: var(--s5); } .line.s6 { stroke: var(--s6); }
.band.s1, .dot.s1 { fill: var(--s1); } .band.s2, .dot.s2 { fill: var(--s2); } .band.s3, .dot.s3 { fill: var(--s3); } .band.s4, .dot.s4 { fill: var(--s4); } .band.s5, .dot.s5 { fill: var(--s5); } .band.s6, .dot.s6 { fill: var(--s6); }
.scroll { overflow-x: auto; }
table { border-collapse: collapse; font-size: 14px; width: 100%; font-variant-numeric: tabular-nums; }
caption { text-align: left; color: var(--ink2); padding-bottom: 6px; }
th, td { padding: 7px 10px; text-align: right; border-bottom: 1px solid var(--line); vertical-align: top; }
th:first-child, td:first-child { text-align: left; }
thead th { color: var(--ink2); font-weight: 600; vertical-align: bottom; }
tbody th { font-weight: 500; }
table.grid th, table.grid td { text-align: left; }
.chip { display: inline-flex; gap: 6px; align-items: baseline; padding: 2px 9px 2px 7px; border-radius: 6px; font-size: 13px; line-height: 1.5; }
.legend .chip { padding: 1px 7px; }
.chip i { font-style: normal; font-weight: 700; width: 1em; text-align: center; }
.chip.good { background: var(--good); color: var(--good2); } .chip.bad { background: var(--bad); color: var(--bad2); } .chip.warn { background: var(--warn); color: var(--warn2); }
.chip.unknown, .chip.none, .chip.info { background: var(--unk); color: var(--unk2); } .none { color: var(--ink2); }
details { margin-top: 12px; } summary { cursor: pointer; color: var(--link); font-size: 14px; } details[open] summary { margin-bottom: 8px; }
pre, code { font: 13px/1.5 ui-monospace, Consolas, monospace; } pre { overflow-x: auto; background: var(--page); border: 1px solid var(--line); border-radius: 8px; padding: 12px 14px; }
ul, ol { padding-left: 22px; max-width: 74ch; } li { margin: 4px 0; }
img, svg.pic { max-width: 100%; height: auto; }
:focus-visible { outline: 3px solid var(--link); outline-offset: 2px; }
#tip { position: fixed; z-index: 5; pointer-events: none; background: var(--ink); color: var(--page); font-size: 13px; line-height: 1.45; padding: 7px 11px; border-radius: 6px; max-width: 320px; }
#tip b { display: block; } #tip div { display: flex; gap: 8px; align-items: center; } #tip i { width: 14px; height: 3px; border-radius: 2px; flex: none; }
@media (max-width: 760px) { main { padding: 20px 16px 48px; } h1 { font-size: 27px; } .lead { font-size: 17px; } .box { padding: 14px; } .bars { --name: 108px; } .tracks { padding-right: 78px; }
  .target { left: calc(var(--name) + 11px + (100% - var(--name) - 89px) * var(--at) / 100); } }
@media print { .box, .tiles div { break-inside: avoid; } details.data { display: none; } }
"""

JS = """
const tip = document.getElementById('tip');
function place(x, y) { tip.hidden = false; const w = tip.offsetWidth, h = tip.offsetHeight;
  tip.style.left = Math.max(8, Math.min(innerWidth - w - 8, x + 14)) + 'px'; tip.style.top = (y + h + 22 > innerHeight ? y - h - 12 : y + 16) + 'px'; }
function say(e) { const [a, b] = e.dataset.tip.split('|'); tip.textContent = ''; tip.append(Object.assign(document.createElement('b'), {textContent: a}), b || ''); }
document.querySelectorAll('[data-tip]').forEach(e => {
  e.addEventListener('pointermove', v => { say(e); place(v.clientX, v.clientY); });
  e.addEventListener('focus', () => { say(e); const r = e.getBoundingClientRect(); place(r.right - 10, r.bottom - 6); });
  for (const n of ['pointerleave', 'blur']) e.addEventListener(n, () => tip.hidden = true);
});
document.querySelectorAll('svg.lines').forEach(svg => {
  const d = JSON.parse(svg.dataset.chart), cross = svg.querySelector('.cross'); let at = -1;
  function read(i, x, y) { at = i; cross.setAttribute('x1', d.x[i]); cross.setAttribute('x2', d.x[i]); tip.textContent = '';
    tip.append(Object.assign(document.createElement('b'), {textContent: d.label[i]}));
    d.rows.forEach(([name, v], n) => { const r = document.createElement('div'), k = document.createElement('i'); k.className = 's' + (n + 1);
      r.append(k, Object.assign(document.createElement('strong'), {textContent: v[i]}), name); tip.append(r); }); place(x, y); }
  const hide = () => { tip.hidden = true; cross.setAttribute('x1', -9); cross.setAttribute('x2', -9); };
  svg.addEventListener('pointermove', v => { const r = svg.getBoundingClientRect(), x = (v.clientX - r.left) / r.width * d.w;
    read(d.x.reduce((b, c, i) => Math.abs(c - x) < Math.abs(d.x[b] - x) ? i : b, 0), v.clientX, v.clientY); });
  svg.addEventListener('pointerleave', hide); svg.addEventListener('blur', hide);
  svg.addEventListener('keydown', v => { const s = {ArrowRight: 1, ArrowLeft: -1}[v.key]; if (!s) return; v.preventDefault();
    const i = Math.max(0, Math.min(d.x.length - 1, at + s)), r = svg.getBoundingClientRect(); read(i, r.left + d.x[i] / d.w * r.width, r.top + r.height / 3); });
});
"""
