"""Draw a numbered architecture picture as one SVG that reads well on a light or a dark page.

    svg = diagram(
        "What the picture shows, in one sentence",
        nodes={"gs": (0, 0, "Ground station", "Encrypts and signs"), "r1": (1, 0, "Relay 1", "Runs the checks", 2)},   # column, row, name, what it does[, columns wide]
        edges=[("gs", "r1", "1"), ("r1", "gs", "2")],                        # from, to, step number (or "")
        zones=[("Network 10.77.5.0/25", 0, 0, 1, 0)])                       # label, first column, first row, last column, last row
    Path("docs/architecture.svg").write_text(svg, encoding="utf-8")

Arrows join boxes in the same row or column, or turn one corner. Two arrows between the same boxes run side by side.
"""
import html

INK, SOFT, LINE, BLUE, CARD = "#1b2333", "#566076", "#d5dbe6", "#1b64be", "#ffffff"
esc = lambda s: html.escape(str(s), quote=True)


def _wrap(text, size, width):
    out, cur = [], ""
    for w in str(text).split():
        if cur and len(cur + " " + w) * size * .53 > width:
            out.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    return out + [cur]


def diagram(title, nodes, edges, zones=(), cw=300, rh=170, bw=212, bh=92):
    cols = max(n[0] + (n[4] if len(n) > 4 else 1) for n in nodes.values())
    rows = max(n[1] for n in nodes.values()) + 1
    pad = 34
    W, H = cols * cw + 2 * pad - (cw - bw) + 40, rows * rh + 2 * pad - (rh - bh) + 34
    box = {k: (pad + 20 + n[0] * cw, pad + 24 + n[1] * rh, bw + ((n[4] if len(n) > 4 else 1) - 1) * cw, bh) for k, n in nodes.items()}
    s = [f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="16" fill="#f7f9fc" stroke="{LINE}" stroke-width="2"/>']
    for label, c0, r0, c1, r1 in zones:
        x, y = pad + 20 + c0 * cw - 20, pad + 24 + r0 * rh - 30
        s.append(f'<rect x="{x}" y="{y}" width="{(c1 - c0) * cw + bw + 40}" height="{(r1 - r0) * rh + bh + 48}" rx="14" fill="#eaf1fb" stroke="#c4d6ee" stroke-width="1.5"/>'
                 f'<text x="{x + 14}" y="{y + 19}" font-size="13" font-weight="600" fill="{BLUE}">{esc(label)}</text>')
    pairs = {}
    for a, b, _ in edges:
        pairs[frozenset((a, b))] = pairs.get(frozenset((a, b)), 0) + 1
    used = {}
    for a, b, n in edges:
        A, B, key = box[a], box[b], frozenset((a, b))
        i, many = used.get(key, 0), pairs[key]
        used[key] = i + 1
        off = (i - (many - 1) / 2) * 34
        ca, cb, ra, rb = nodes[a][0], nodes[b][0], nodes[a][1], nodes[b][1]
        if ra == rb:                                                      # side by side
            y = A[1] + bh / 2 + off
            x1, x2 = (A[0] + A[2], B[0]) if A[0] < B[0] else (A[0], B[0] + B[2])
            d, (bx, by), end = f"M{x1} {y} H{x2 - (9 if x2 > x1 else -9)}", ((x1 + x2) / 2, y), (x2, y, 0 if x2 > x1 else 180)
        elif max(A[0], B[0]) < min(A[0] + A[2], B[0] + B[2]):             # one above the other
            x = (max(A[0], B[0]) + min(A[0] + A[2], B[0] + B[2])) / 2 + off
            y1, y2 = (A[1] + bh, B[1]) if A[1] < B[1] else (A[1], B[1] + bh)
            d, (bx, by), end = f"M{x} {y1} V{y2 - (9 if y2 > y1 else -9)}", (x, (y1 + y2) / 2), (x, y2, 90 if y2 > y1 else 270)
        else:                                                             # one corner: sideways, then up or down
            x1, y1 = (A[0] + A[2] if B[0] > A[0] else A[0]), A[1] + bh / 2 + off
            x2, y2 = B[0] + B[2] / 2 + off, (B[1] if B[1] > A[1] else B[1] + bh)
            d, (bx, by), end = f"M{x1} {y1} H{x2} V{y2 - (9 if y2 > y1 else -9)}", (x2, (y1 + y2) / 2 if abs(y2 - y1) > 60 else y1), (x2, y2, 90 if y2 > y1 else 270)
        s.append(f'<path d="{d}" fill="none" stroke="{BLUE}" stroke-width="2.4" stroke-linejoin="round"/><path d="M0 0 L-13 -6.5 L-13 6.5 Z" fill="{BLUE}" transform="translate({end[0]} {end[1]}) rotate({end[2]})"/>')
        if n != "":
            s.append(f'<circle cx="{bx}" cy="{by}" r="14" fill="{BLUE}" stroke="#f7f9fc" stroke-width="3"/><text x="{bx}" y="{by + 5}" font-size="14" font-weight="700" fill="#fff" text-anchor="middle">{esc(n)}</text>')
    for k, n in nodes.items():
        x, y, w, h = box[k]
        name, what = _wrap(n[2], 16, w - 24), _wrap(n[3], 12.5, w - 22)
        assert len(name) + len(what) <= 4, f"too much text in the box {n[2]!r}: at most four lines"
        top = y + h / 2 - (len(name) * 19 + len(what) * 16) / 2 + 14
        s.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="11" fill="{CARD}" stroke="{INK}" stroke-width="1.8"/>'
                 + "".join(f'<text x="{x + w / 2}" y="{top + i * 19:.1f}" font-size="16" font-weight="650" fill="{INK}" text-anchor="middle">{esc(t)}</text>' for i, t in enumerate(name))
                 + "".join(f'<text x="{x + w / 2}" y="{top + len(name) * 19 - 2 + i * 16:.1f}" font-size="12.5" fill="{SOFT}" text-anchor="middle">{esc(t)}</text>' for i, t in enumerate(what)))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="{esc(title)}" font-family="system-ui, -apple-system, \'Segoe UI\', sans-serif">'
            f"<title>{esc(title)}</title>{''.join(s)}</svg>\n")
