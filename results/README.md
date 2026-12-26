# Saved runs

| File | What it holds | Made by |
|---|---|---|
| `costs.json` | The measured time of every step of a relay, on one laptop core | `python run.py measure` |
| `protection.json` | Experiment (a): bytes and time for 100 bytes, 10 KB and 1 MB, with and without protection | `experiments/measure.py protection` |
| `overload.json` | Experiments (b) and (d): one row for each run, with the share that arrived and the reasons for every drop. Seed 1 also has every node's accounts | `experiments/overload.py` |
| `keys.json` | Experiment (c): how often no one-time key was left | `experiments/keys.py` |
| `live.json` | The live network in six containers | `python run.py live` |
| `tests.txt` | The last test run | `python run.py tests` |

`python run.py all` makes everything but `costs.json` again. The overload and key experiments read `costs.json`, so they give the same numbers on every computer. The times in `protection.json` and the counts in `live.json` change a little from run to run.
