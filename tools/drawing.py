"""The drawings for story.html: simple shapes only. Every figure stands on (0,0) and is about 200 units tall."""
import html, random

O = '#23304D'

SKY, GRASS, SUN, CORAL, BLUE, TEAL, PURPLE, PINK, ORANGE, CREAM, GREY, DARK, WHITE, GREEN, RED, BROWN = (
    '#CDEBFB', '#A4DC8F', '#FFD24A', '#FF7B5F', '#4C8DF0', '#35B7A6', '#9B7BE8', '#FFA6C4', '#FFA23E', '#FFF6E3', '#C9D3E0', '#3E4C6B', '#FFFFFF', '#5DBB63', '#E5484D', '#B98556')

esc = lambda s: html.escape(str(s), quote=True)

def g(x, y, s, inner, rot=0, flip=False):
    return f'<g transform="translate({x:g} {y:g})' + (f' rotate({rot:g})' if rot else '') + f' scale({-s if flip else s:g} {s:g})">{inner}</g>'

def C(x, y, r, f, sw=6, o=O): return f'<circle cx="{x:g}" cy="{y:g}" r="{r:g}" fill="{f}" stroke="{o}" stroke-width="{sw}"/>'

def E(x, y, a, b, f, sw=6, o=O, rot=0): return f'<ellipse cx="{x:g}" cy="{y:g}" rx="{a:g}" ry="{b:g}" fill="{f}" stroke="{o}" stroke-width="{sw}"' + (f' transform="rotate({rot} {x} {y})"' if rot else '') + '/>'

def R(x, y, w, h, r, f, sw=6, o=O, rot=0): return f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{r:g}" fill="{f}" stroke="{o}" stroke-width="{sw}"' + (f' transform="rotate({rot} {x+w/2:g} {y+h/2:g})"' if rot else '') + '/>'

def P(d, f='none', sw=6, o=O): return f'<path d="{d}" fill="{f}" stroke="{o}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round"/>'

def T(x, y, t, size=30, w=600, f=O, a='middle', mw=0):
    return f'<text x="{x:g}" y="{y:g}" font-size="{size}" font-weight="{w}" fill="{f}" text-anchor="{a}"' + (f' data-mw="{mw:g}"' if mw else '') + f'>{esc(t)}</text>'

def wrap(t, size, mw):
    out, cur = [], ''
    for w in t.split():
        if len(cur + ' ' + w) * size * .515 > mw and cur:
            out.append(cur); cur = w
        else:
            cur = (cur + ' ' + w).strip()
    return out + [cur]

def TW(x, y, t, size, mw, w=500, f=O, a='middle', lh=1.22):
    L = wrap(t, size, mw)
    return ''.join(T(x, y + i * size * lh, l, size, w, f, a, mw + 14) for i, l in enumerate(L)), len(L) * size * lh

def limb(d, col, w=16): return P(d, 'none', w + 11) + P(d, 'none', w, col)

def face(x, y, s=1, m='happy', cheeks=True):
    b = ''
    if m == 'sleep':
        b += P('M-30 0 Q-21 9 -12 0 M12 0 Q21 9 30 0', sw=5) + P('M-7 18 Q0 23 7 18', sw=5)
    else:
        look = {'think': (3, -4), 'sneaky': (4, 1)}.get(m, (0, 0))
        for e in (-21, 21):
            b += E(e, 0, 8.5, 11, O, 0) + C(e + 2.5 + look[0] * .5, -4 + look[1], 3.4, WHITE, 0)
        if m == 'sneaky':
            b += P('M-35 -15 L-9 -5 M35 -15 L9 -5', sw=6)
        if m == 'sad':
            b += P('M-33 -14 L-15 -20 M33 -14 L15 -20', sw=5)
        b += {'happy': P('M-15 17 Q0 34 15 17', '#C6402F', 5), 'sad': P('M-13 27 Q0 13 13 27', sw=5), 'wow': E(0, 23, 8, 10, '#C6402F', 5),
              'sneaky': P('M-14 20 Q4 32 18 15', sw=5), 'think': P('M-9 22 L10 19', sw=5)}[m]
    if cheeks:
        b += C(-37, 15, 7.5, '#FF8F8F', 0) + C(37, 15, 7.5, '#FF8F8F', 0)
    return g(x, y, s, b)

HAT = {
    'guard': lambda: P('M-44 -172 Q-40 -212 0 -212 Q40 -212 44 -172 Z', BLUE) + P('M-52 -172 Q0 -152 52 -172', DARK, 12) + C(0, -190, 8, SUN, 4),
    'post': lambda: P('M-42 -172 Q-38 -206 0 -206 Q38 -206 42 -172 Z', CORAL) + P('M-46 -172 Q0 -156 46 -172', DARK, 10),
    'chef': lambda: P('M-34 -172 L-36 -200 Q-60 -216 -38 -234 Q-22 -256 0 -242 Q22 -256 38 -234 Q60 -216 36 -200 L34 -172 Z', WHITE),
    'det': lambda: P('M-40 -176 Q-34 -212 0 -210 Q34 -212 40 -176 Z', BROWN) + P('M-60 -172 Q0 -188 60 -172', BROWN, 12, O) + P('M-38 -186 Q0 -196 38 -186', sw=5),
    'grad': lambda: P('M-62 -188 L0 -214 L62 -188 L0 -164 Z', DARK) + P('M50 -186 L52 -156', sw=5, o=SUN),
    'crown': lambda: P('M-38 -174 L-44 -214 L-20 -194 L0 -220 L20 -194 L44 -214 L38 -174 Z', SUN),
    'space': lambda: E(0, -128, 78, 74, 'rgba(205,235,251,.35)', 6),
    'hard': lambda: P('M-46 -170 Q-44 -214 0 -214 Q44 -214 46 -170 Z', SUN) + P('M-60 -170 L60 -170', sw=10) + P('M0 -212 L0 -180', sw=5),
}

FUR = {'bear': '#C98F5E', 'cat': '#F7B55E', 'bunny': '#F4E9F3', 'fox': '#FF8A4C', 'mouse': '#C5CCDA', 'raccoon': '#9AA5B8', 'owl': '#A98255', 'dog': '#E9C79B', 'frog': '#7CC86B', 'panda': '#FFFFFF', 'pig': '#FFB3C6'}

def animal(kind='bear', m='happy', hat=None, pose='down', col=None, shirt=None):
    f = col or FUR[kind]; b = ''
    ear = {'bear': C(-42, -174, 19, f) + C(42, -174, 19, f), 'panda': C(-42, -174, 19, DARK) + C(42, -174, 19, DARK),
           'cat': P('M-54 -150 L-52 -204 L-14 -182 Z', f) + P('M54 -150 L52 -204 L14 -182 Z', f), 'fox': P('M-56 -146 L-60 -210 L-12 -182 Z', f) + P('M56 -146 L60 -210 L12 -182 Z', f),
           'raccoon': P('M-52 -156 L-50 -200 L-16 -182 Z', f) + P('M52 -156 L50 -200 L16 -182 Z', f), 'bunny': E(-24, -214, 14, 42, f, rot=-8) + E(24, -214, 14, 42, f, rot=8) + E(-24, -212, 6, 28, PINK, 0, rot=-8) + E(24, -212, 6, 28, PINK, 0, rot=8),
           'mouse': C(-50, -172, 28, f) + C(50, -172, 28, f) + C(-50, -172, 14, PINK, 0) + C(50, -172, 14, PINK, 0), 'owl': P('M-50 -160 L-56 -204 L-14 -182 Z', f) + P('M50 -160 L56 -204 L14 -182 Z', f),
           'dog': '', 'frog': C(-30, -178, 20, f) + C(30, -178, 20, f), 'pig': P('M-50 -156 L-54 -194 L-18 -182 Z', f) + P('M50 -156 L54 -194 L18 -182 Z', f)}[kind]
    if kind in ('raccoon', 'fox') and pose != 'none':
        b += g(0, 0, 1, limb('M36 -20 Q92 -20 84 -78', f, 22) + (P('M62 -20 L74 -34 M80 -40 L92 -52', sw=9) if kind == 'raccoon' else ''), flip=pose == 'point')
    b += E(-24, -3, 20, 11, f) + E(24, -3, 20, 11, f) + ear
    al, ar = {'down': ('M-42 -62 Q-66 -46 -62 -22', 'M42 -62 Q66 -46 62 -22'), 'up': ('M-42 -62 Q-76 -76 -78 -110', 'M42 -62 Q76 -76 78 -110'),
              'wave': ('M-42 -62 Q-66 -46 -62 -22', 'M42 -62 Q76 -76 80 -112'), 'hold': ('M-40 -58 Q-60 -36 -28 -34', 'M40 -58 Q60 -36 28 -34'), 'point': ('M-42 -62 Q-66 -46 -62 -22', 'M42 -60 Q70 -62 92 -66'), 'none': ('M0 -40 L0 -40',) * 2}[pose]
    body = P('M-48 -4 C-60 -62 -40 -92 0 -92 C40 -92 60 -62 48 -4 Q0 8 -48 -4 Z', shirt or f)
    b += (limb(al, f) + limb(ar, f) if pose != 'hold' else '') + body + ('' if shirt else E(0, -34, 28, 26, '#FFF3DF', 0)) + E(0, -128, 60, 54, f)
    if kind == 'dog':
        b += P('M-44 -168 Q-84 -166 -72 -112 Q-54 -104 -50 -146 Z', '#A9794C') + P('M44 -168 Q84 -166 72 -112 Q54 -104 50 -146 Z', '#A9794C')
    if kind == 'panda':
        b += E(-22, -128, 17, 20, DARK, 0) + E(22, -128, 17, 20, DARK, 0) + C(-21, -127, 13, WHITE, 0) + C(21, -127, 13, WHITE, 0)
    if kind == 'raccoon':
        b += P('M-54 -134 Q-28 -156 0 -134 Q28 -156 54 -134 Q40 -106 14 -116 L0 -120 L-14 -116 Q-40 -106 -54 -134 Z', '#56617A', 0) + C(-21, -128, 14, WHITE, 0) + C(21, -128, 14, WHITE, 0)
    if kind == 'fox':
        b += P('M-54 -118 Q-24 -122 0 -100 Q24 -122 54 -118 Q40 -76 0 -75 Q-40 -76 -54 -118 Z', WHITE, 0)
    if kind == 'owl':
        b += C(-23, -130, 24, WHITE, 5) + C(23, -130, 24, WHITE, 5)
        e = 'M-30 -130 Q-22 -121 -14 -130 M14 -130 Q22 -121 30 -130'
        b += (P(e, sw=5) if m == 'sleep' else C(-20, -129, 11, O, 0) + C(20, -129, 11, O, 0) + C(-17, -133, 4, WHITE, 0) + C(23, -133, 4, WHITE, 0)) + P('M-9 -112 L9 -112 L0 -96 Z', ORANGE, 5)
    else:
        b += face(0, -130 if kind != 'frog' else -128, 1, m)
        if kind == 'pig':
            b += E(0, -114, 15, 10, '#FF8FAB', 4) + C(-5, -114, 2.5, O, 0) + C(5, -114, 2.5, O, 0)
        elif kind != 'frog':
            b += E(0, -117, 6, 4.5, O, 0)
    if pose == 'hold':
        b += limb(al, f) + limb(ar, f)
    return b + (HAT[hat]() if hat else '')

def robot(col=BLUE, m='happy', pose='down', badge=SUN):
    arms = {'down': ('M-54 -78 Q-82 -62 -78 -34', 'M54 -78 Q82 -62 78 -34'), 'up': ('M-54 -80 Q-86 -92 -86 -128', 'M54 -80 Q86 -92 86 -128'), 'hold': ('M-54 -78 Q-80 -50 -34 -46', 'M54 -78 Q80 -50 34 -46'), 'wave': ('M-54 -78 Q-82 -62 -78 -34', 'M54 -80 Q86 -92 86 -128')}[pose]
    return (P('M0 -204 L0 -226', sw=7) + C(0, -232, 10, RED) + R(-34, -26, 26, 26, 6, DARK) + R(8, -26, 26, 26, 6, DARK) + limb(arms[0], GREY, 14) + limb(arms[1], GREY, 14)
            + R(-54, -102, 108, 82, 18, col) + C(0, -60, 15, badge, 5) + R(-66, -204, 132, 98, 26, GREY) + R(-52, -190, 104, 70, 18, WHITE, 5) + face(0, -160, 1, m, False))

def book(col=CORAL, stamp='good', m=None):
    s = {'good': C(0, -48, 25, SUN, 5) + P('M-11 -48 L-3 -39 L13 -58', sw=7), 'bad': C(0, -48, 25, '#D8D8D8', 5) + P('M-9 -57 L9 -39 M9 -57 L-9 -39', sw=7, o=RED), 'none': ''}[stamp]
    return R(-62, -150, 124, 150, 12, col) + R(-62, -150, 24, 150, 10, DARK) + R(-22, -132, 70, 34, 6, CREAM, 4) + (face(14, -112, .5, m, False) if m else P('M-12 -120 H38 M-12 -110 H26', sw=4)) + g(14, 0, 1, s)

def laptop(m='happy', col=WHITE): return R(-84, -140, 168, 112, 12, DARK) + R(-72, -128, 144, 88, 6, col, 4) + P('M-104 -28 H104 L92 0 H-92 Z', GREY) + (face(0, -90, 1, m, False) if m else '')

def gear(col=GREY, r=50):
    b = ''.join(R(-10, -r - 14, 20, 26, 5, col, 6).replace('/>', f' transform="rotate({a})"/>') for a in range(0, 360, 45))
    return g(0, -r - 14, 1, b + C(0, 0, r, col) + C(0, 0, r * .36, WHITE))

def machine(m='happy', col=PURPLE): return R(-96, -28, 192, 28, 12, DARK) + C(-66, -14, 7, WHITE, 0) + C(0, -14, 7, WHITE, 0) + C(66, -14, 7, WHITE, 0) + R(-78, -156, 156, 128, 18, col) + P('M-40 -156 L-58 -196 H58 L40 -156 Z', GREY) + R(-52, -138, 104, 64, 12, WHITE, 5) + face(0, -110, .85, m, False) + g(-46, -32, .28, gear(SUN)) + g(-4, -32, .28, gear(CORAL)) + g(38, -32, .28, gear(TEAL))

def shield(m='happy', col=TEAL): return P('M0 -170 L72 -146 V-82 Q72 -26 0 0 Q-72 -26 -72 -82 V-146 Z', col) + P('M0 -148 L54 -130 V-82 Q54 -40 0 -20 Q-54 -40 -54 -82 V-130 Z', WHITE, 0) + face(0, -96, .95, m)

def chart(up=True, m=None): return R(-84, -140, 168, 140, 12, WHITE) + ''.join(R(-64 + i * 34, -18 - h, 24, h, 5, c, 4) for i, (h, c) in enumerate(zip((34, 56, 80, 104) if up else (104, 76, 48, 24), (CORAL, ORANGE, SUN, GREEN) if up else (GREEN, SUN, ORANGE, CORAL))))

def bin_(m=None): return P('M-52 -110 L-42 0 H42 L52 -110 Z', '#A9B6C8') + R(-62, -128, 124, 20, 8, GREY) + P('M-18 -128 V-142 H18 V-128', sw=6) + (face(0, -58, .85, m) if m else P('M-20 -90 L-16 -20 M20 -90 L16 -20 M0 -90 V-20', sw=5))

def cam(m=None): return R(-74, -104, 148, 104, 16, DARK) + R(-30, -124, 60, 24, 8, DARK) + C(0, -52, 38, GREY) + C(0, -52, 23, '#8FD0F5') + C(-7, -60, 7, WHITE, 0) + R(40, -92, 22, 12, 4, SUN, 4)

def cloud(m=None, col=WHITE): return P('M-70 0 Q-104 -2 -98 -34 Q-92 -62 -60 -58 Q-50 -100 -6 -96 Q34 -96 42 -62 Q84 -70 90 -36 Q94 -2 62 0 Z', col) + (face(-4, -40, .85, m) if m else '')

def tick(col=GREEN): return C(0, -50, 50, col) + P('M-24 -50 L-7 -30 L26 -70', sw=13, o=WHITE)

def cross(col=RED): return C(0, -50, 50, col) + P('M-20 -70 L20 -30 M20 -70 L-20 -30', sw=13, o=WHITE)

def stamp(col=RED, big=False): return P('M-20 -46 Q-26 -80 -20 -96 Q-20 -124 0 -124 Q20 -124 20 -96 Q26 -80 20 -46 Z', BROWN) + R(-52, -50, 104, 28, 8, BROWN) + R(-58, -24, 116, 18, 5, col)

def bg(kind, w, h, seed=1):
    rnd = random.Random(seed); gy = h * .74; b = ''
    if kind == 'day':
        b = R(0, 0, w, h, 0, SKY, 0) + C(w - 80, 74, 42, SUN, 0) + g(w * .22, 110, .8, cloud().replace(f'stroke="{O}"', 'stroke="none"')) + (g(w * .62, 84, .6, cloud().replace(f'stroke="{O}"', 'stroke="none"')) if w > 700 else '')
        b += E(w * .2, h * 1.0, w * .5, h * .36, '#BFE8AE', 0) + E(w * .85, h * 1.02, w * .5, h * .36, '#B1E19E', 0) + R(0, gy, w, h - gy, 0, GRASS, 0)
    elif kind in ('room', 'lab'):
        wall, floor = ('#FFEBD3', '#E9C79B') if kind == 'room' else ('#E7E4FB', '#C9C4EE')
        b = R(0, 0, w, h, 0, wall, 0) + ''.join(R(x, 0, 26, gy, 0, 'rgba(255,255,255,.35)', 0) for x in range(20, int(w), 90)) + R(0, gy, w, h - gy, 0, floor, 0) + R(0, gy - 5, w, 10, 0, 'rgba(35,48,77,.14)', 0)
    elif kind in ('space', 'moon'):
        b = R(0, 0, w, h, 0, '#2B3566', 0) + ''.join(C(rnd.random() * w, rnd.random() * h * .8, rnd.choice((2, 3, 4)), '#FFF3C4', 0) for _ in range(int(w * h / 9000)))
        if kind == 'moon':
            b += E(w * .5, h * 1.25, w * .75, h * .55, '#D9A47E', 0) + E(w * .2, h * .9, 40, 11, '#C48D68', 0) + E(w * .78, h * .94, 54, 13, '#C48D68', 0)
    elif kind == 'soft':
        b = R(0, 0, w, h, 0, '#EAF4FF', 0) + ''.join(C(x, y, 5, '#D3E6FB', 0) for x in range(30, int(w), 60) for y in range(30, int(h), 60))
    return b

def badge(x, y, t, col=CORAL, r=33): return C(x, y, r, col, 5) + T(x, y + 13, t, 38, 700, WHITE)

