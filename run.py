"""One command for the whole project (Windows, macOS or Linux; needs Python 3 and Docker).

  python run.py all      everything: the live network, the experiments, the tests and the pages
  python run.py quick    the same with small experiments, kept apart in results/work (a few minutes)
  python run.py tests    only the tests, with a short run of the live network
  python run.py report   only rebuild the pages from the saved results
  python run.py measure  measure this computer's own speed and save it in results/costs.json

Everything runs in containers with a memory limit and no way out: either with no network at all, or on two internal
networks that exist only while the live network runs. Only making the image, the first time, uses the internet.
Behind a web filter that re-signs traffic, set EXTRA_CA_CERT to the filter's certificate file.
"""
import json, os, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
IMAGE = "pqclab-p05-space:1"
LINK_A, LINK_B = "pqclab-p05-link-a", "pqclab-p05-link-b"
KEYS = ROOT / "results" / "work" / "keys"          # test keys, made for one run and deleted after it
OWNER = ["--user", f"{os.getuid()}:{os.getgid()}"] if hasattr(os, "getuid") else []
LIMITS = ["--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--pids-limit", "64", *OWNER]


def docker(*args, **kwargs):
    return subprocess.run(["docker", *args], **{"check": True, **kwargs})


def make_image():
    if docker("image", "inspect", IMAGE, check=False, capture_output=True).returncode == 0:
        return
    print("Making the image (first time only)...", flush=True)
    extra = os.environ.get("EXTRA_CA_CERT")
    docker("build", "-q", "-t", IMAGE, *(["--secret", f"id=extra_ca,src={extra}"] if extra else []), str(ROOT / "docker"),
           env={**os.environ, "DOCKER_BUILDKIT": "1"})


def box(*cmd, cpus="4", memory="900m"):
    """Run one Python program in a container with no network."""
    began = time.time()
    code = docker("run", "--rm", "--name", f"pqclab-p05-box-{os.getpid()}", "--network", "none", "--memory", memory,
                  "--cpus", str(min(int(cpus), os.cpu_count() or 1)), *LIMITS, "-v", f"{ROOT}:/work", IMAGE,
                  "nice", "-n", "5", "python", *cmd, check=False).returncode
    print(f"-- {' '.join(cmd)}: {time.time() - began:.0f} s\n", flush=True)
    if code:
        sys.exit(code)


# --- the live network -----------------------------------------------------------------------------------------------

NODES = {  # name: (address on link A, address on link B)
    "ground": ("10.77.5.10", None), "relay1": ("10.77.5.20", "10.77.5.148"), "relay2": (None, "10.77.5.150"),
    "rover": (None, "10.77.5.160"), "controller": ("10.77.5.30", "10.77.5.158"), "generator": ("10.77.5.66", None),
}


def clean_up():
    docker("rm", "-f", *(f"pqclab-p05-{n}" for n in NODES), check=False, capture_output=True)
    docker("network", "rm", LINK_A, LINK_B, check=False, capture_output=True)
    for f in KEYS.glob("*.json"):
        f.unlink()


def live(out):
    """Ground, two relays, a rover, the timetable and the overload generator, each in its own container."""
    began = time.time()
    clean_up()
    try:
        box("-m", "spacenet.live", "provision", "results/work/keys", cpus="1", memory="200m")
        for name, subnet in ((LINK_A, "10.77.5.0/25"), (LINK_B, "10.77.5.128/25")):
            docker("network", "create", "--internal", "--subnet", subnet, name, stdout=subprocess.DEVNULL)
        for name, (a, b) in NODES.items():
            box_name, first = f"pqclab-p05-{name}", (LINK_A, a) if a else (LINK_B, b)
            docker("create", "--name", box_name, "--network", first[0], "--ip", first[1], "--memory", "160m", "--cpus", "1", *LIMITS,
                   "--read-only", "-v", f"{ROOT / 'spacenet'}:/work/spacenet:ro", "-v", f"{KEYS / (name + '.json')}:/keys.json:ro",
                   IMAGE, "python", "-m", "spacenet.live", name, stdout=subprocess.DEVNULL)
            if a and b:  # only relay 1 and the controller are on both links
                docker("network", "connect", "--ip", b, LINK_B, box_name)
        docker("start", *(f"pqclab-p05-{n}" for n in NODES), stdout=subprocess.DEVNULL)
        docker("wait", "pqclab-p05-controller", stdout=subprocess.DEVNULL, timeout=180)
        logs = {n: docker("logs", f"pqclab-p05-{n}", capture_output=True, text=True, encoding="utf-8") for n in NODES}
        lines = logs["controller"].stdout.strip().splitlines()
        if not lines or not lines[-1].startswith("{"):
            for n, log in logs.items():
                print(f"--- {n}\n{log.stdout[-1500:]}{log.stderr[-1500:]}")
            sys.exit("The live network did not finish.")
        result = json.loads(lines[-1])
        (ROOT / out).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / out).write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
        print("\n".join(result["story"]))
        print(f"-- live network: {time.time() - began:.0f} s\n", flush=True)
        return result["ok"]
    finally:
        clean_up()


def main(what):
    make_image()
    (ROOT / "results" / "work" / "keys").mkdir(parents=True, exist_ok=True)
    if what in ("all", "quick"):
        quick = ["--quick"] if what == "quick" else []
        out = "results/work" if quick else "results"
        ok = live(f"{out}/live.json")
        box("experiments/measure.py", "protection", *quick, cpus="1")
        box("experiments/overload.py", *quick)
        box("experiments/keys.py", *quick)
        if not quick:
            box("tools/report.py", cpus="1")  # first the pages, because a test compares them with the results
        box("tests/run_all.py", *quick, "--live", f"{out}/live.json")
        box("tools/report.py", *quick, cpus="1")
        if not ok:
            sys.exit("The live network ran, but something in it was wrong: see the list above.")
    elif what == "tests":
        live("results/work/live-test.json")
        box("tests/run_all.py", "--live", "results/work/live-test.json")
    elif what == "report":
        box("tools/report.py", cpus="1")
    elif what == "measure":
        box("experiments/measure.py", "costs", cpus="1")
    elif what == "live":
        live("results/live.json")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "all")
