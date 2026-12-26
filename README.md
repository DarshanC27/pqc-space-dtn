# Post-quantum security for store-and-forward space networks

A simulated space network that protects every bundle with ML-KEM-768 and ML-DSA-65, and whose relays stay useful while somebody floods them with junk.

![One-time keys travel from the rover to the ground station. Protected bundles travel back through two relays, which check, store and forward them.](docs/architecture.svg)

[Results](https://darshanc27.github.io/post-quantum-lab/pqc-space-dtn/results.html) · [Picture story](https://darshanc27.github.io/post-quantum-lab/pqc-space-dtn/story.html) · [Report](REPORT.md) · [All projects](https://darshanc27.github.io/post-quantum-lab/)

## What it found

- **Check the signature last.** With 100 junk bundles for every real one, 100% of the real messages arrived when quick checks came first and each sender had an allowance. With the signature check first, 36.5% arrived. With the checks off, 0.8%.
- **A wrong allowance is worse than none.** When one neighbour with a valid tag key sent the junk, 32.1% arrived without allowances. An allowance for each sender behind each neighbour brought that to 100%. An allowance that believes the sender's name on the bundle brought it down to 2.9%.
- **It depends on the processor.** These numbers are for one that is 50 times slower than a laptop core. At 10 times slower, every order with checks delivered 100%. At 200 times slower, the best order delivered 60.6%. They also assume compiled code in the relay. With this project's Python program as it is, 28.7% arrive with the signature last and 16.7% with it first.
- **Protection adds about 4,696 bytes to each bundle**, whatever the payload. A bundle with 100 bytes grows to 25 times its size, and one with 1 MB grows by 0.5%.

## Run it

You need Docker and Python 3. Nothing is installed on your computer, and no port is opened.

```
python run.py tests    # the tests, with a live run in six containers (a few minutes)
python run.py quick    # every step at a small scale, saved in results/work
python run.py all      # the full experiments, then the pages
```

Open `results.html` and `story.html` from the folder: they load nothing from outside.

## How it works

The numbers are those in the picture.

1. The rover sends one-time ML-KEM-768 public keys to the ground station, long before they are needed.
2. The ground station encrypts a message with one of these keys and signs the bundle with ML-DSA-65.
3. A relay checks the size, the lifetime and whether it has seen the bundle before.
4. It checks an HMAC tag that only its neighbour can make.
5. It checks the allowance of this sender behind this neighbour.
6. It checks the ML-DSA-65 signature last. A bundle that passes is stored.
7. A bundle that fails a check is dropped, and the reason is saved.
8. The timetable opens a link, and the relay sends what it stored, urgent bundles first.
9. The second relay repeats the checks and delivers.
10. The rover checks the signature, decrypts the message, deletes the one-time key and records the result.
11. A generator overloads relay 1. It refuses every address outside the lab network, 10.77.5.0/24.

The same relay code runs in the seeded simulation and in the containers: it contains no clock and no socket. In the containers a contact controller opens the links, gives the time and adds up every node's accounts.

## Tests

`python run.py tests` ran 51 tests on 2026-12-26: 51 passed, 0 failed, 0 skipped. The details are in [results/tests.txt](results/tests.txt). They include:

- every byte of a bundle changed in turn, and refused
- the example bundles of the BPSec COSE draft, read and checked with this code
- every message with enough lifetime arrives exactly once when there is no overload
- the accounts add up after every run, and a deliberate miscount is noticed
- no one-time key is used twice
- the same seed gives the same result, and the saved results come from this code
- the generator refuses addresses outside the lab

## Limits

- The space processor is a model: one laptop core, made 10, 50 or 200 times slower. No space hardware was tested.
- Bundles follow RFC 9171 and RFC 9172. The signature follows an Internet-Draft that can still change. The ML-KEM encryption inside a bundle is my own experiment: no standard describes it yet.
- In the large simulations the verdict on a signature is a recorded one, plus the measured time. A sample of each run is checked for real.
- Links open and close by a timetable, lose nothing and always follow the same route.
- Python can delete a key object, but it cannot promise that every copy in memory is gone.
- This is a research project. Do not use it to protect real traffic.

## Layout

| Path | What it holds |
|---|---|
| [spacenet/](spacenet) | Bundles, security blocks, relays, the simulator, the live network, the overload generator |
| [experiments/](experiments) | The cost measurements and the three experiments |
| [tests/](tests) | The tests, and the example bundles from the draft |
| [results/](results) | Every saved run |
| [tools/](tools) | Builds the report, the pages and the picture from the saved runs |
| [docker/](docker) | The one image that every role uses |
| [REPORT.md](REPORT.md) | The method, the results and the limits in full |

## Standards and credits

[RFC 9171](https://www.rfc-editor.org/rfc/rfc9171) (Bundle Protocol 7), [RFC 9172](https://www.rfc-editor.org/rfc/rfc9172) and [RFC 9173](https://www.rfc-editor.org/rfc/rfc9173) (Bundle Protocol Security), [draft-ietf-dtn-bpsec-cose-23](https://datatracker.ietf.org/doc/draft-ietf-dtn-bpsec-cose/) (COSE inside those security blocks), [RFC 9964](https://www.rfc-editor.org/rfc/rfc9964) (ML-DSA in COSE), [FIPS 203](https://csrc.nist.gov/pubs/fips/203/final) (ML-KEM), [FIPS 204](https://csrc.nist.gov/pubs/fips/204/final) (ML-DSA).

The cryptography comes from [pyca/cryptography](https://github.com/pyca/cryptography). [cbor2](https://github.com/agronholm/cbor2) checks the encoder. The example bundles in `tests/vectors` belong to the IETF Trust and the authors of the draft, and keep their own licence.

## Licence

MIT, see [LICENSE](LICENSE).
