# Report: post-quantum security for store-and-forward space networks

## The question

What does post-quantum protection cost in a network whose links are open only now and then, and which order of checks keeps real traffic flowing when a relay is flooded with junk?

## The short answer

Check the signature last. An ML-DSA-65 check takes about 10 times as long as the check of a neighbour's tag, so a relay that starts with the signature spends its whole processor on junk. With 100 junk bundles for every real one, and a processor 50 times slower than one laptop core:

| Order of checks | Real messages delivered (%) |
|---|---|
| Checks off | 0.8 (0.7 to 1.0) |
| Signature first | 36.5 (35.7 to 38.3) |
| Signature last | 100 |
| Signature last, with allowances | 100 |

The brackets give the lowest and highest of 5 seeds. A quick tag alone is not enough: one neighbour that has a valid tag key and goes wrong brought delivery down to 32.1%. An allowance for each sender behind each neighbour brought it back to 100%. Protection adds about 4,696 bytes to each bundle.

## The method

### The network

A ground station, relay 1 (in Earth orbit), relay 2 (near the Moon) and a rover. A timetable opens one link at a time. In each pass the ground station sees relay 1 for 5 minutes (2.5 MB/s), then relay 1 sees relay 2 for 10 minutes (125 kB/s, 1.3 seconds of signal time), then relay 2 sees the rover for 10 minutes. A pass takes 30 minutes, and a run has two.

Normal traffic is 5 messages a second while the ground station sees relay 1: 20% urgent ones of 100 bytes, 70% of 1,000 bytes and 10% of 10,000 bytes, each with a lifetime of 3 hours. A run has about 2,941 real messages. A relay holds at most 200 bundles in its input queue and 32 MB in its store.

### The protection

Each message gets four things:

1. **Encryption for the rover.** ML-KEM-768 with a one-time public key of the rover gives a secret, HKDF-SHA-512 makes a key from it, and AES-256-GCM encrypts the payload.
2. **A signature by the ground station**, ML-DSA-65.
3. **A tag for the next hop**, HMAC-SHA-384 with a key that only the two neighbours have. Each relay checks it, removes it and adds its own.
4. **A key name** for the one-time key. The ground station uses each key once. The rover deletes its private half after opening the message.

### What the signature covers

| Part of the bundle | Signature | Neighbour tag |
|---|---|---|
| Primary block: addresses, creation time, number, lifetime | yes | yes |
| Payload block, encrypted | yes | yes |
| Encryption block: ML-KEM ciphertext, key name, nonce | yes | yes |
| Priority block | yes | yes |
| Type, number and flags of the signature block, and its algorithm | yes | yes |
| Name of the signing key | no: another name leads to an unknown key, and the bundle is refused | yes |
| Hop count and previous node, which change at every hop | no | yes |
| Neighbour tag, which is replaced at every hop | no | itself |
| Four reserved flag bits in the signature block, which RFC 9172 tells a receiver to ignore | no | yes |
| The same four bits in the tag block | no | no |

A test changes every byte of a bundle and confirms this table.

### Standard, draft, or my own experiment

| Part | Status |
|---|---|
| Bundle format, primary block, CRC, hop count, previous node | Standard: RFC 9171 |
| Security blocks and their processing rules | Standard: RFC 9172 |
| COSE messages inside security blocks (context 3), the fields that a signature or tag covers, HMAC 384, ML-DSA-65 | Draft: draft-ietf-dtn-bpsec-cose-23 of 22 December 2026. It was in IESG evaluation on 26 December 2026 |
| Code number of ML-DSA-65 in COSE | Standard: RFC 9964 |
| ML-KEM-768 encryption of a bundle, one-time key batches, the mark "less protected" | My own experiment, close to draft-ietf-cose-pqc-kem-01. The BPSec COSE draft says that its profile does not cover ML-KEM yet |
| Priority block, neighbour tag over the previous node block, order of checks, allowances | My own experiment |
| Length-prefixed bundles over TCP in the live network | My own shortcut. It is not the TCP convergence layer of RFC 9174 |

One choice deserves a warning. RFC 9172 does not allow a signature block whose target is an encrypted block, and it says that integrity blocks are never used to protect ciphertext. Relays have to check a signature without being able to decrypt, so here the signature has the primary block as its target, and covers the encrypted payload as additional data. That is my own reading: it keeps every "MUST" that I found, but goes against the idea of that sentence.

### The simulation

Every step of a relay was measured once on one core of an AMD Ryzen 7 5700U with Radeon Graphics, and saved in [results/costs.json](results/costs.json). For a message of 1,000 bytes, in microseconds:

| Step | Cryptography and decoding only | The whole Python step |
|---|---|---|
| Read the bundle | 4.4 | 52.7 |
| Size, lifetime, copies | 0.3 | 0.3 |
| Neighbour tag | 10.8 | 87 |
| Allowance | 0.6 | 0.6 |
| Signature | 109 | 195 |

The simulation charges these times, multiplied by 10, 50 or 200, to a simulated processor that does one thing at a time. The main results use the first column, because flight software would be compiled. The second column is a second opinion.

The large runs do not check every signature for real. The verdict on each kind of bundle is a recorded one, and the relay pays the measured time. Two things guard this shortcut. A small overloaded network gives the same result, to the last count, when every bundle is real. And in each of the 440 runs a few bundles were made and checked for real: 4,560 in total, with 0 wrong verdicts.

### The accounts

After every run, for every node: received = passed on + delivered + dropped + still stored, and every drop has a reason from a fixed list. For the whole network, the bundles are also counted where they are made. The first version of that second check could never fail: a test that made a bundle vanish between two nodes showed it, and it was corrected.

## The results

### (a) Size and time

| Payload | Without protection | With all of it | Extra | Protect | Check the signature | Open |
|---|---|---|---|---|---|---|
| 100 bytes | 194 bytes | 4,890 bytes | 2,421% | 0.51 ms | 0.23 ms | 0.13 ms |
| 10,000 bytes | 10,095 bytes | 14,791 bytes | 46.5% | 0.72 ms | 0.27 ms | 0.13 ms |
| 1,000,000 bytes | 1,000,097 bytes | 1,004,793 bytes | 0.5% | 10.7 ms | 4.56 ms | 0.52 ms |

The signature block takes 3,373 bytes, the encryption block 1,182 and the neighbour tag 112. On a link of 1 Mbit/s the protection of one bundle takes about 37.6 ms to send. The times are whole Python steps on one laptop core, not multiplied. All rows, with "signature only", are in [results/protection.json](results/protection.json).

### (b) Overload from outside

The junk is well formed but has no valid tag (95%), or is cut in half (5%). Real messages delivered, in percent:

| Processor | Junk for each real bundle | Checks off | Signature first | Signature last | Last, with allowances |
|---|---|---|---|---|---|
| 10 times slower | 0 | 100 | 100 | 100 | 100 |
| | 1 | 100 | 100 | 100 | 100 |
| | 10 | 7.2 (6.6 to 8.0) | 100 | 100 | 100 |
| | 100 | 0.8 (0.7 to 1.0) | 100 | 100 | 100 |
| 50 times slower | 0 | 100 | 100 | 100 | 100 |
| | 1 | 100 | 100 | 100 | 100 |
| | 10 | 7.2 (6.6 to 8.0) | 100 | 100 | 100 |
| | 100 | 0.8 (0.7 to 1.0) | 36.5 (35.7 to 38.3) | 100 | 100 |
| 200 times slower | 0 | 100 | 100 | 100 | 100 |
| | 1 | 100 | 100 | 100 | 100 |
| | 10 | 7.2 (6.6 to 8.0) | 82.7 (81.4 to 84.5) | 100 | 100 |
| | 100 | 0.8 (0.7 to 0.9) | 9.0 (8.1 to 9.4) | 60.9 (59.9 to 61.9) | 60.6 (58.8 to 62.1) |

Without junk, and with one junk bundle for each real one, every order delivered everything. The order starts to matter when the junk needs more processor time than there is:

- **At 10 times slower** the order made no difference. Even with the signature first, the relay could keep up with 100 junk bundles to 1.
- **At 50 times slower** the signature check uses up the processor. To refuse a junk bundle, a relay that checks the signature first can handle 177 a second, and one that checks it last can handle 1,292. The flood has about 500 a second.
- **At 200 times slower** those limits are 44 and 323 a second, so the best order lost messages too. A quick check moves the breaking point, but does not remove it.

Allowances did not help against this junk, and did no harm: it never gets past the tag.

With the checks off, the relay stores junk like real traffic. The junk claims to be urgent, so it pushes real messages out of the store. At 10 and 50 times slower, every lost message was lost for that reason.

When the relay runs the whole Python program instead of compiled code (50 times slower, 100 to 1), the four shares are 0.8 (0.7 to 0.9), 16.7 (16.2 to 17.4), 28.7 (27.2 to 29.7) and 28.3 (27.5 to 29.1). Only reading a bundle already takes 52.7 microseconds then, so the quick checks save less.

### (d) One bad neighbour

Now the junk comes from a second neighbour with a valid tag key, and claims to be from the ground station. Real messages delivered, in percent, with 100 junk bundles for each real one:

| Processor | Signature last | Allowance for each claimed sender | Allowance for each sender behind each neighbour |
|---|---|---|---|
| 10 times slower | 100 | 3.0 (2.9 to 3.2) | 100 |
| 50 times slower | 32.1 (31.5 to 32.8) | 2.9 (2.7 to 3.1) | 100 |
| 200 times slower | 7.8 (7.2 to 8.5) | 2.7 (2.6 to 2.9) | 38.2 (36.9 to 39.7) |

The tag now passes, so without an allowance every junk bundle reaches the signature check, and the relay is back at the breaking point of "signature first".

The second column was a surprise. An allowance that looks only at the claimed sender is worse than none: the junk claims to come from the ground station, uses up the ground station's allowance, and then the relay refuses the real ground station. This needs much less junk. With 10 junk bundles for each real one, and a processor only 10 times slower, 27.9% arrived, against 100% without any allowance. The claimed sender is not proven until the signature is checked. The neighbour is, as soon as the tag is.

### (c) One-time keys

10 messages an hour for 10 days, 3 batches of keys loaded before launch, and one new batch at each contact between the rover and relay 2. A new batch needs about two contacts to reach the ground station. Messages that found no one-time key, in percent:

| Hours between contacts | 10 keys in a batch | 25 | 50 | 100 | 200 |
|---|---|---|---|---|---|
| 1 | 7.1 | 0 | 0 | 0 | 0 |
| 3 | 98.8 | 90.6 | 0 | 0 | 0 |
| 6 | 98.8 | 96.9 | 80.7 | 0 | 0 |
| 12 | 98.8 | 96.9 | 93.8 | 59.9 | 0 |

A batch has to be larger than the traffic between two contacts, which is 10 messages for each hour of the gap.

The table above is for the rule that I chose before the runs: when no one-time key is left, an urgent message uses the rover's backup key at once and is marked "less protected", and every other message waits. With a contact every 12 hours and 100 keys in a batch, there are 120 messages between two contacts. The rule decides what the shortage looks like:

| Rule when no key is left | Found no one-time key (%) | Marked "less protected" (%) | Mean wait for a key (hours) |
|---|---|---|---|
| Every message waits | 63.7 | 0 | 15.7 |
| Every message uses the backup key | 12.9 | 12.9 | 0 |
| Urgent messages use the backup key, the others wait | 59.9 | 5.5 | 8.6 |

Waiting makes a small shortage look large: the messages that wait take the keys of the next batch, and then the next messages have to wait too. No one-time key was used twice in any of the 300 runs (0 cases).

### The live network

The same relay code also ran in six containers on two internal networks, with real sockets and real cryptography. 6 messages crossed both relays while the generator sent 510 junk bundles to relay 1. All messages arrived once. Relay 1 dropped all the junk: 240 for a bad tag, 188 for a bad signature, 52 over the allowance, 30 malformed, and 0 because its queue was full. The ground station had fewer one-time keys than messages, on purpose: 1 urgent message went at once with the backup key, marked "less protected", and 1 other message waited for the next batch of keys. The run is saved in [results/live.json](results/live.json).

## Limits

- The processor is a model: a laptop core made slower by a fixed factor. Real space processors differ in memory, caches and instructions. The laptop was busy during the measurements, so the lowest of many rounds was used.
- The junk has one size, 5,795 bytes, and always claims to be urgent.
- Links lose nothing and their capacity is fixed. The routes are fixed. There is no routing protocol and no fragmentation.
- Keys are made fresh for each run and handed out before the start. How a real mission would do that safely is not covered.
- Python can delete a private key object, but cannot promise that no copy stays in memory.
- All traffic stays inside the lab. The generator refuses every address outside 10.77.5.0/24, and refuses to run on a machine that has a route to anywhere else.

## What was left out

- Links that lose or damage bundles, more than one route, and fragments.
- A separate program that collects the accounts. The contact controller does that.
- The TCP convergence layer of RFC 9174.
- A real check of every signature in the 440 large runs: a sample was checked instead.
- Junk of other sizes, and junk from several neighbours at once.

## Next steps

- Follow the draft until it is an RFC, and change the encryption when a COSE profile for ML-KEM exists.
- Measure the steps on a processor that flies.
- Links that lose bundles, and more than one route.
- An allowance that adapts to what the store and the next link can carry.

## Versions

Python 3.13 in the official slim image (fixed by its digest), cryptography 51.0.1, cbor2 6.3.0. All packages are fixed by hash in [docker/requirements.txt](docker/requirements.txt). Measured on 2026-12-26.
