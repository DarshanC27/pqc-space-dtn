"""The picture story: "The Space Post Office". Its results come from the saved runs."""
import drawing as d
import storykit
from drawing import BLUE, CORAL, CREAM, DARK, GREEN, GREY, PINK, PURPLE, RED, SUN, TEAL, WHITE, C, E, P, R, T, face, g


def satellite(mood="happy", col=TEAL):
    panel = "".join(R(x, -146, 66, 62, 6, BLUE) + P(f"M{x + 22} -146 V-84 M{x + 44} -146 V-84 M{x} -115 H{x + 66}", sw=4, o="#BFD8FF") for x in (-146, 80))
    return (P("M-82 -115 H-52 M52 -115 H82", sw=9) + panel + P("M0 -172 V-196", sw=7) + P("M-34 -200 Q0 -232 34 -200 Z", GREY) + R(-56, -174, 112, 118, 22, col)
            + R(-44, -160, 88, 66, 16, WHITE, 5) + face(0, -132, .85, mood, False) + R(-22, -80, 44, 14, 5, SUN, 4) + P("M-24 -56 L-34 -34 M24 -56 L34 -34", sw=8))


def rover(mood="happy", arms=False):
    wheels = "".join(C(x, -22, 22, DARK) + C(x, -22, 8, GREY, 4) for x in (-64, 0, 64))
    return ((P("M66 -84 Q104 -92 104 -138", sw=10) + C(104, -142, 9, SUN) if arms else P("M66 -78 H98 V-54", sw=9)) + P("M10 -100 V-134", sw=12) + R(-84, -100, 168, 54, 16, CORAL)
            + R(-70, -92, 60, 14, 5, SUN, 4) + wheels + R(-48, -212, 116, 82, 20, WHITE) + face(10, -170, .85, mood) + P("M-30 -212 V-232", sw=6) + C(-30, -236, 7, RED, 5))


def lock(is_open=False, col=SUN):
    return P("M-28 -74 V-108 Q-28 -140 0 -140 Q28 -140 28 -108 V-98" if is_open else "M-28 -74 V-100 Q-28 -132 0 -132 Q28 -132 28 -100 V-74", sw=13) + R(-46, -78, 92, 78, 14, col) + C(0, -46, 10, DARK, 0) + P("M0 -42 V-24", sw=8)


def star(r, col, sw=5):
    import math
    points = [(math.sin(i * math.pi / 5) * (r if i % 2 == 0 else r * .45), -math.cos(i * math.pi / 5) * (r if i % 2 == 0 else r * .45)) for i in range(10)]
    return P("M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in points) + " Z", col, sw)


def seal(r=46):
    return P(f"M{-r * .5} {r * .6} L{-r * .75} {r * 1.7} L{-r * .15} {r * 1.35} M{r * .5} {r * .6} L{r * .75} {r * 1.7} L{r * .15} {r * 1.35}", CORAL, 5) + C(0, 0, r, SUN) + g(0, 2, 1, star(r * .62, WHITE))


def letter(sealed=True, locked=True, mood=None):
    return (R(-98, -128, 196, 128, 12, CREAM) + P("M-94 -122 L0 -50 L94 -122", sw=6) + (g(0, -34, .42, lock()) if locked else "")
            + (g(66, -40, .56, seal()) if sealed else "") + (face(-40, -40, .5, mood, False) if mood else ""))


def sticker():
    petals = "".join(C(0, -52, 24, PINK).replace("/>", f' transform="rotate({a})"/>') for a in range(0, 360, 45))
    return g(0, -96, 1, petals + C(0, 0, 56, PINK, 0) + C(0, 0, 44, WHITE, 5) + face(0, -6, .85, "happy"))


def turn():
    return (P("M0 0 V-60", sw=12) + R(-46, -214, 92, 156, 24, DARK) + C(0, -176, 27, "#F7B9B4", 5) + C(0, -100, 30, GREEN, 5) + P("M-13 -100 L-3 -89 L15 -112", sw=8, o=WHITE)
            + E(0, -2, 44, 9, DARK))


def ruler():
    return (R(-104, -44, 208, 40, 8, SUN) + "".join(P(f"M{x} -44 V{-26 if i % 2 else -18}", sw=5) for i, x in enumerate(range(-84, 100, 24)))
            + C(0, -122, 60, WHITE) + P("M0 -122 V-160 M0 -122 L26 -106", sw=9) + C(0, -122, 6, DARK, 0) + R(-12, -198, 24, 16, 5, GREY))


def shelf():
    small = g(0, 0, .5, letter())
    return (R(-112, -206, 224, 206, 12, "#E3BE92") + R(-98, -192, 196, 86, 6, "#FFF3DF", 5) + R(-98, -96, 196, 82, 6, "#FFF3DF", 5)
            + g(-46, -108, 1, small) + g(46, -108, 1, small) + g(0, -16, 1, small))


def opened():
    return (P("M-98 -96 L0 -168 L98 -96 Z", CREAM) + R(-66, -176, 132, 120, 8, WHITE) + face(0, -132, .8, "happy") + P("M-98 -96 L0 -30 L98 -96 V0 H-98 Z", CREAM)
            + g(-100, -168, .3, star(60, SUN, 12)) + g(100, -176, .36, star(60, SUN, 12)))


def junk():
    pieces = ((-96, -6, -14), (-34, 0, 6), (36, -2, -8), (88, 0, 12), (-60, -50, 10), (6, -56, -12), (62, -52, 6), (-22, -100, 8), (34, -104, -10))
    return "".join(g(x * .8, y, .42, R(-98, -128, 196, 128, 12, "#D9D2C5") + P("M-94 -122 L0 -50 L94 -122", sw=8) + P("M-20 -40 L20 -10 M20 -40 L-20 -10", sw=12, o=RED), rot) for x, y, rot in pieces)


def rocky(mood="sneaky"):
    return g(-52, 0, .95, d.animal("raccoon", mood, pose="up")) + g(82, 0, .72, junk())


def build(n):
    """n: the numbers from tools/report.py."""
    nodes = {
        "dot": (0, 0, 2, d.robot(BLUE, "happy", "wave"), .5, "Dot", "Ground station: encrypts and signs"),
        "rosie": (2, 0, 1, rover(), .5, "Rosie", "The rover on the Moon"),
        "friend": (3, 0, 1, satellite("happy", PURPLE), .52, "Sunny's friend", "Relay 2, near the Moon"),
        "rocky": (0, 1, 1, rocky(), .56, "Rocky", "Overload generator"),
        "sunny": (1, 1, 1, satellite(), .52, "Sunny", "Relay 1, a satellite"),
        "opened": (2, 1, 1, opened(), .62, "Hooray!", "Checked, decrypted"),
        "shelf": (3, 1, 1, shelf(), .54, "The shelf", "Stored until a link opens"),
        "bin": (0, 2, 1, g(0, 0, 1.15, d.bin_()), .68, "The bin", "Dropped, with a reason"),
        "sticker": (1, 2, 1, sticker(), .68, "A friend sticker?", "HMAC tag of the neighbour"),
        "turn": (2, 2, 1, turn(), .52, "Your turn?", "Allowance of each sender"),
        "seal": (3, 2, 1, g(0, -104, 1.5, seal()), .6, "A gold seal?", "ML-DSA-65 signature"),
    }
    steps = [
        ("Rosie sends open locks to Dot, long before.", "The rover sends one-time ML-KEM-768 public keys ahead, back through both relays. Each key is used for one bundle only.", "rosie dot", ("rosie", "dot")),
        ("Dot locks the letter and adds a gold seal.", "The ground station encrypts the bundle for the rover and signs it with ML-DSA-65.", "dot sunny", ("dot", "sunny")),
        ("Is it too old, or too big?", "The relay checks the size, the lifetime and whether it has seen the bundle before. This costs almost nothing.", "sunny sticker", ("sunny", "sticker")),
        ("Does it have a friend sticker?", f"It checks a quick HMAC tag that only its neighbour can make. This is about {n['tag_times']} times quicker than a signature check.", "sticker turn", ("sticker", "turn")),
        ("Is it their turn?", "Each sender behind each neighbour has an allowance, so that nobody can take over the relay.", "turn seal", ("turn", "seal")),
        ("Is the gold seal real? Then it waits on the shelf.", "The slow ML-DSA-65 check comes last. Bundles that pass it are stored.", "seal shelf", ("seal", "shelf")),
        ("Junk goes in the bin.", "A bundle that fails any check is dropped, and the reason is saved. Every bundle is accounted for.", "sticker bin", ("sticker", "bin")),
        ("The bridge opens. Off it goes!", "The timetable opens a link, and the stored bundles are sent, the urgent ones first.", "shelf friend", ("shelf", "friend")),
        ("Sunny's friend brings it to Rosie.", "The second relay repeats all the checks and delivers.", "friend rosie", ("friend", "rosie")),
        ("Rosie opens it. Hooray!", "The rover checks the signature, decrypts the bundle, deletes the one-time key and records the result.", "rosie opened", ("rosie", "opened")),
        ("Rocky sends piles of junk.", "A test generator overloads relay 1. It refuses every address outside the lab network.", "rocky sunny", ("rocky", "sunny")),
    ]
    cast = [
        (d.robot(BLUE, "happy", "wave"), "Dot", "She writes to a rover far away.", "The ground station"),
        (g(0, -14, .78, satellite()), "Sunny", "He passes letters on.", "Relay satellite 1"),
        (rover("happy", True), "Rosie", "She waits for her letters.", "The rover"),
        (g(0, -52, 1, letter()), "The letter", "It has a lock and a gold seal.", "A bundle with ML-KEM-768 and ML-DSA-65"),
        (sticker(), "The friend sticker", "It says: this came from my friend.", "An HMAC tag for one hop"),
        (g(-6, -10, .8, rocky()), "Rocky", "He sends far too many letters!", "The overload generator"),
    ]
    found = ("Which check should come first, so real letters get through?",
             f"A saved simulation: {n['times']} junk bundles for every real one, and a processor {n['factor']} times slower than one laptop core. The exact numbers are {n['exact']}.",
             [storykit.card(satellite("sad", GREY), "No checks", f"{n['off']} of 100 letters", "Checks turned off"),
              storykit.card(g(0, -120, 1.6, seal()), "Slow gold seal first", f"{n['first']} of 100 letters", "Signature check first"),
              storykit.card(sticker(), "Quick sticker first", f"{n['best']} of 100 letters", "Signature check last, with allowances")])
    end = ("Now you! Which check would you do first?", "One limit: nobody flew to the Moon. The network is simulated, and the slow space processor is a model.",
           g(-232, 24, .9, d.robot(BLUE, "happy", "up")) + g(-6, -26, .74, satellite()) + g(-6, 26, .36, letter()) + g(226, 24, .9, rover("happy", True)),
           "Dot, Sunny and Rosie wave goodbye.")
    return storykit.story("The Space Post Office", cast, nodes, [s[3] for s in steps], [s[:3] for s in steps], found, end)
