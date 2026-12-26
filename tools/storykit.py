"""Make story.html: the project as a picture story for a five-year-old and a grown-up. No outside files.

    import drawing as d, storykit
    html = storykit.story(
        title="The Space Post Office",
        cast=[(d.robot(), "Dot", "She sends letters to the rover.", "The ground station"), ...],                 # 3 to 6 characters
        nodes={"gs": (0, 0, 1, d.robot(), .5, "Dot", "Ground station"), ...},   # column 0-3, row, columns wide, drawing, size, child's name, real name
        edges=[("gs", "r1"), ...],                                              # one for each step, between boxes side by side or one above the other
        steps=[("Dot writes a letter.", "The ground encrypts the bundle.", "gs r1"), ...],     # child's words, real words, boxes that light up
        found=("How many letters arrived?", "What the saved run shows.", [storykit.card(d.robot(), "Checks last", "97 of 100", "Signature check last")]),
        end=("Now you! What would you check first?", "One honest limit.", d.g(0, 0, 1, d.robot(d.TEAL, "happy", "up")), "Dot waves."))

A child's sentence has at most 12 words. Numbers must come from a saved run: pass them in, don't type them.
"""
import json

import drawing as d


def card(art, name, big, real, dots=0):
    """One result: a picture, a name, one large number or word, and what it really is. dots draws that many circles."""
    pic = "".join(f'<circle cx="{26 + (i % 10) * 34}" cy="{24 + (i // 10) * 34}" r="12" fill="#C93F36" stroke="{d.O}" stroke-width="4"/>' for i in range(min(dots, 100)))
    rows = max(1, (min(dots, 100) + 9) // 10)
    return (f'<li><svg viewBox="-150 -246 300 256" aria-hidden="true">{art}</svg><h3>{d.esc(name)}</h3><p class="big">{d.esc(big)}</p>'
            + (f'<svg viewBox="0 0 360 {rows * 34 + 14}" class="dots" aria-hidden="true">{pic}</svg>' if dots else "") + f'<p class="real">{d.esc(real)}</p></li>')


def _fit(text, size, width):
    """The largest size up to `size` at which the text fits."""
    return min(size, int(width / max(1, len(text)) / .53))


def flow(nodes, edges):
    cw, rh, w0, h0, box = 400, 336, 292, 252, {}
    rows, cols = max(n[1] for n in nodes.values()) + 1, max(n[0] + n[2] for n in nodes.values())
    out = d.R(3, 3, cols * cw - 6, rows * rh - 4, 40, "#F6FAFF", 6)
    for k, (c, r, span, *_) in nodes.items():
        box[k] = (c * cw + (cw - w0) / 2, 36 + r * rh, w0 + (span - 1) * cw, h0)
    seen = {}
    for n, (a, b) in enumerate(edges, 1):
        A, B = box[a], box[b]
        many = sum({a, b} == {x, y} for x, y in edges)                     # there and back again: side by side
        i = seen[frozenset((a, b))] = seen.get(frozenset((a, b)), -1) + 1
        off = (i - (many - 1) / 2) * 84
        col = "#3D5A94"
        if abs(A[1] - B[1]) < 2:  # side by side
            y = A[1] + h0 / 2 + off
            x1, x2 = (A[0] + A[2] + 8, B[0] - 10) if A[0] < B[0] else (A[0] - 8, B[0] + B[2] + 10)
            s = 1 if x2 > x1 else -1
            line = d.P(f"M{x1} {y} H{x2 - 14 * s}", sw=10, o=col) + d.P(f"M{x2 - 22 * s} {y - 16} L{x2} {y} L{x2 - 22 * s} {y + 16} Z", col, 4, col)
            bx, by, start, end = (x1 + x2) / 2, y - 48 if many == 1 else y - 40, (x1, y), (x2, y)
        else:
            lo, hi = max(A[0], B[0]), min(A[0] + A[2], B[0] + B[2])
            assert lo < hi, f"step {n}: {a} and {b} must be side by side or one above the other"
            x = (lo + hi) / 2 + off
            y1, y2 = (A[1] + h0 + 8, B[1] - 10) if A[1] < B[1] else (A[1] - 8, B[1] + h0 + 10)
            s = 1 if y2 > y1 else -1
            line = d.P(f"M{x} {y1} V{y2 - 14 * s}", sw=10, o=col) + d.P(f"M{x - 16} {y2 - 22 * s} L{x} {y2} L{x + 16} {y2 - 22 * s} Z", col, 4, col)
            bx, by, start, end = x + (52 if off >= 0 else -52), (y1 + y2) / 2, (x, y1), (x, y2)
        dot = f'<circle class="dot" r="15" fill="#FFD24A" stroke="{d.O}" stroke-width="5" style="--x1:{start[0]}px;--y1:{start[1]}px;--x2:{end[0]}px;--y2:{end[1]}px"/>'
        num = d.C(bx, by, 28, col, 5) + d.T(bx, by + 12, n, 34, 700, d.WHITE)
        out += f'<g class="edge" data-n="{n}">{line}{num}{dot}</g>'
    for k, (_, _, _, art, size, name, real) in nodes.items():
        x, y, w, h = box[k]
        out += (f'<g class="node" data-k="{k}">' + f'<rect class="card" x="{x}" y="{y}" width="{w}" height="{h}" rx="26" fill="#fff" stroke="{d.O}" stroke-width="6"/>' +
                d.g(x + w / 2, y + 140, size * 1.12, art) + d.T(x + w / 2, y + 187, name, _fit(name, 35, w - 24), 700) +
                d.T(x + w / 2, y + 226, real, _fit(real, 27, w - 20), 500, "#3F4C69") + "</g>")
    return f'<svg viewBox="0 0 {cols * cw} {rows * rh + 2}" style="--cols:{cols}" role="img" aria-label="The whole journey in {len(edges)} numbered steps">{out}</svg>'


def story(title, cast, nodes, edges, steps, found, end):
    assert len(steps) == len(edges), "one arrow for each step"
    for words in [s[0] for s in steps] + [c[2] for c in cast] + [found[0], end[0]]:
        assert max(len(part.split()) for part in words.replace("!", ".").replace("?", ".").split(".")) <= 12, f"more than 12 words: {words}"
    for _, _, lit in steps:
        assert set(lit.split()) <= nodes.keys(), f"no such box: {lit}"
    people = "".join(f'<li><svg viewBox="-118 -246 236 262" aria-hidden="true">{art}</svg><h3>{d.esc(n)}</h3><p>{d.esc(job)}</p><p class="real">{d.esc(real)}</p></li>'
                     for art, n, job, real in cast)
    slides = [("Meet the friends.", "Every friend stands for a real part of the project.", "cast")] + [(a, b, "flow") for a, b, _ in steps]
    slides += [(found[0], found[1], "found"), (end[0], end[1], "end")]
    html = PAGE
    for key, value in {"TITLE": d.esc(title), "CAST": people, "FLOW": flow(nodes, edges), "FOUND": "".join(found[2]), "ENDART": end[2], "ENDLABEL": d.esc(end[3]),
                       "SLIDES": json.dumps(slides, ensure_ascii=False).replace("</", "<\\/"), "LIGHT": json.dumps([s[2] for s in steps])}.items():
        html = html.replace("{{" + key + "}}", value)
    assert "{{" not in html
    return html


PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{TITLE}}</title>
<style>
:root { color-scheme: light; --ink: #23304D; --soft: #36425E; --paper: #D9ECFF; --sun: #FFD24A; }
* { box-sizing: border-box; }
body { margin: 0; min-height: 100vh; display: flex; flex-direction: column; background: var(--paper); color: var(--ink);
  font-family: "Century Gothic", "Trebuchet MS", "Segoe UI", sans-serif; }
header { padding: 14px 24px 0; text-align: center; }
h1 { margin: 0; font-size: clamp(20px, 2vw, 27px); line-height: 1.15; }
main { flex: 1; width: min(1240px, 100%); margin: 0 auto; padding: 4px 20px 8px; display: flex; flex-direction: column; justify-content: center; }
#words { text-align: center; }
#say { margin: 4px 0; font-size: clamp(28px, 3.3vw, 44px); font-weight: 700; line-height: 1.2; text-wrap: balance; }
#real { margin: 0 auto; max-width: 70ch; font-size: 17px; line-height: 1.45; color: var(--soft); }
#real b { color: var(--ink); }
.view[hidden] { display: none; }
svg { display: block; width: 100%; height: auto; }
svg text { font-family: inherit; }
#flow { margin-top: 10px; }
#flow svg { max-height: max(420px, calc(100vh - 268px)); }
.cards { list-style: none; margin: 8px 0; padding: 0; display: grid; gap: 16px; grid-template-columns: repeat(3, 1fr); }
.cards li { background: #fff; border: 4px solid var(--ink); border-radius: 26px; padding: 12px 14px 16px; text-align: center; }
.cards svg { height: 132px; }
#cast .cards li { display: grid; grid-template-columns: 108px 1fr; column-gap: 12px; align-content: center; text-align: left; padding: 14px; }
#cast .cards svg { grid-row: 1 / 4; height: 128px; align-self: center; }
.cards h3 { margin: 6px 0 2px; font-size: 25px; }
.cards p { margin: 0; font-size: 20px; line-height: 1.3; }
.cards .real { margin-top: 6px; font-size: 15px; color: var(--soft); }
#found .cards { display: flex; flex-wrap: wrap; justify-content: center; } #found .cards li { flex: 0 1 390px; }
.cards .big { font-size: 40px; font-weight: 700; line-height: 1.2; }
.cards .dots { height: 96px; margin: 6px 0; }
#end svg { max-height: 46vh; }
.node, .edge { opacity: .3; }
.done { opacity: .72; }
.on { opacity: 1; }
.on .card { fill: #FFF3C4; stroke-width: 11; }
.dot { opacity: 0; transform: translate(var(--x2), var(--y2)); }
.on .dot { opacity: 1; }
nav { position: sticky; bottom: 0; display: flex; gap: 14px; align-items: center; justify-content: center; flex-wrap: wrap; padding: 8px 20px 14px; background: var(--paper); }
button { font: inherit; color: var(--ink); cursor: pointer; }
nav > button { min-width: 150px; min-height: 64px; padding: 10px 26px; font-size: 26px; font-weight: 700; border: 5px solid var(--ink); border-radius: 34px; background: #fff; }
#next { background: var(--sun); }
nav > button:disabled { opacity: .35; cursor: default; }
button:focus-visible { outline: 6px solid #1F5FBF; outline-offset: 4px; }
#count { min-width: 118px; text-align: center; font-size: 20px; font-variant-numeric: tabular-nums; }
@media (prefers-reduced-motion: no-preference) {
  .node, .edge { transition: opacity .35s; }
  .on .dot { animation: go 1.5s ease-in-out .15s 3 both; }
  @keyframes go { from { transform: translate(var(--x1), var(--y1)); } to { transform: translate(var(--x2), var(--y2)); } }
}
@media (max-width: 760px) {
  .cards { grid-template-columns: repeat(2, 1fr); gap: 10px; }
  #found .cards li { flex-basis: 100%; }
  #cast .cards li { display: block; text-align: center; }
  #flow { overflow-x: auto; } #flow svg { width: calc(var(--cols) * 245px); max-width: none; max-height: none; }
  .cards h3 { font-size: 21px; } .cards p { font-size: 17px; } .cards svg { height: 96px; }
  nav { flex-wrap: nowrap; gap: 8px; padding: 8px 10px 12px; }
  nav > button { min-width: 100px; min-height: 58px; font-size: 21px; padding: 8px 12px; }
  #count { min-width: 0; font-size: 16px; }
}
</style>
</head>
<body>
<header><h1>{{TITLE}}</h1></header>
<main>
  <section id="words" aria-live="polite"><h2 id="say"></h2><p id="real"></p></section>
  <section class="view" id="cast"><ul class="cards">{{CAST}}</ul></section>
  <section class="view" id="flow" hidden>{{FLOW}}</section>
  <section class="view" id="found" hidden><ul class="cards">{{FOUND}}</ul></section>
  <section class="view" id="end" hidden><svg viewBox="-340 -250 680 290" role="img" aria-label="{{ENDLABEL}}">{{ENDART}}</svg></section>
</main>
<nav aria-label="Story pages">
  <button id="back" type="button">Back</button>
  <span id="count"></span>
  <button id="next" type="button">Next</button>
</nav>
<noscript><p style="padding:20px;font-size:20px">This story needs JavaScript to turn its pages.</p></noscript>
<script>
const slides = {{SLIDES}}, light = {{LIGHT}};
const $ = id => document.getElementById(id);
let at = 0;
function show(n) {
  at = Math.max(0, Math.min(slides.length - 1, n));
  const [say, real, view] = slides[at];
  $("say").textContent = say;
  $("real").textContent = "";
  $("real").append(Object.assign(document.createElement("b"), { textContent: "For grown-ups: " }), real);
  document.querySelectorAll(".view").forEach(v => v.hidden = v.id !== view);
  if (view === "flow") {
    const on = light[at - 1].split(" ");
    const seen = new Set(light.slice(0, at - 1).join(" ").split(" "));
    document.querySelectorAll(".node").forEach(e => {
      e.classList.toggle("on", on.includes(e.dataset.k));
      e.classList.toggle("done", seen.has(e.dataset.k));
    });
    document.querySelectorAll(".edge").forEach(e => {
      e.classList.toggle("on", +e.dataset.n === at);
      e.classList.toggle("done", +e.dataset.n < at);
    });
    const box = $("flow"), here = document.querySelector(".edge.on") || document.querySelector(".node.on");   // on a phone, bring the step into view
    if (here && box.scrollWidth > box.clientWidth) { const a = here.getBoundingClientRect(), b = box.getBoundingClientRect(); box.scrollLeft += a.left + a.width / 2 - b.left - b.width / 2; }
  }
  $("count").textContent = "Page " + (at + 1) + " of " + slides.length;
  $("back").disabled = at === 0;
  $("next").textContent = at === slides.length - 1 ? "Again!" : "Next";
}
const next = () => show(at === slides.length - 1 ? 0 : at + 1);
$("next").addEventListener("click", next);
$("back").addEventListener("click", () => { show(at - 1); if (at === 0) $("next").focus(); });
document.addEventListener("keydown", e => {
  if (e.ctrlKey || e.altKey || e.metaKey) return;
  if (e.key === "ArrowRight") next();
  else if (e.key === "ArrowLeft") show(at - 1);
  else if (e.key === "Home") show(0);
  else if (e.key === "End") show(slides.length - 1);
  else return;
  e.preventDefault();
});
show(0);
</script>
</body>
</html>
"""
