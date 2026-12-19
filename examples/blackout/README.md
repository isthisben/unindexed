# A minute hidden behind one microsecond

On 28 April 2025, the Iberian grid collapsed. Did the earthquake instruments go quiet too?

At Espinalbet in Catalonia, the archive had a strange answer. Request the minute just after the grid separated and the data service returns **HTTP 204**. The [availability service](https://ws.icgc.cat/fdsnws/availability/1/query?net=CA&sta=CESP&cha=HNZ&start=2025-04-28T10:33:30&end=2025-04-28T10:34:30&format=text) lists that very minute. Its [daily quality report](https://ws.icgc.cat/eidaws/wfcatalog/1/query?net=CA&sta=CESP&cha=HNZ&start=2025-04-28&end=2025-04-29&csegments=true) says 100% coverage and zero gaps.

The minute is there. Here is how to recover it, what else came back, and what the records cannot tell us.

## Replay the central result

From the repository root, offline, using Python 3.10 or later.

```sh
python3 examples/blackout/replay.py
```

This checks all nine [pinned response bodies](snapshot/manifest.jsonl), including the **zero-byte file**, and decodes the waveform without external packages. [Full machine-readable result](results/minute.json) · [HTTP headers and repeated requests](responses.txt) · [Prior-art search](PRIOR-ART.md)

## 1. Change one microsecond, recover 12,000 samples

The [channel inventory](https://ws.icgc.cat/fdsnws/station/1/query?net=CA&sta=CESP&cha=HNZ&level=channel&format=text&start=2025-04-28&end=2025-04-29) describes `CA.CESP..HNZ`, a vertical Titan accelerometer at 200 samples per second. Every query below starts on **28 April 2025 at 10:33:30 UTC**. Count only distinct sample times in **[10:33:30, 10:34:30)**. The last included time is 10:34:29.995. End times link to the original requests. A 204 may appear blank in a browser.

| Query ends, UTC | HTTP | Bytes returned | Records | Samples inside that same minute |
| --- | ---: | ---: | ---: | ---: |
| [10:34:30](https://ws.icgc.cat/fdsnws/dataselect/1/query?net=CA&sta=CESP&cha=HNZ&start=2025-04-28T10:33:30&end=2025-04-28T10:34:30) | 204 | 0 | 0 | 0 |
| [10:35:58](https://ws.icgc.cat/fdsnws/dataselect/1/query?net=CA&sta=CESP&cha=HNZ&start=2025-04-28T10:33:30&end=2025-04-28T10:35:58) | 200 | 4,608 | 9 | 0 |
| [10:35:58.909999](https://ws.icgc.cat/fdsnws/dataselect/1/query?net=CA&sta=CESP&cha=HNZ&start=2025-04-28T10:33:30&end=2025-04-28T10:35:58.909999) | 200 | 4,608 | 9 | **0** |
| [10:35:58.910000](https://ws.icgc.cat/fdsnws/dataselect/1/query?net=CA&sta=CESP&cha=HNZ&start=2025-04-28T10:33:30&end=2025-04-28T10:35:58.910000) | 200 | 22,016 | 43 | **12,000** |
| [10:35:59](https://ws.icgc.cat/fdsnws/dataselect/1/query?net=CA&sta=CESP&cha=HNZ&start=2025-04-28T10:33:30&end=2025-04-28T10:35:59) | 200 | 22,016 | 43 | 12,000 |
| [10:37:00](https://ws.icgc.cat/fdsnws/dataselect/1/query?net=CA&sta=CESP&cha=HNZ&start=2025-04-28T10:33:30&end=2025-04-28T10:37:00) | 200 | 43,008 | 84 | 12,000 |

Both adjacent queries are successful downloads. The extra microsecond is **a change to a URL parameter**, over 88 seconds after the minute ends. The instrument samples every 5 milliseconds. There is no claim of microsecond instrument precision.

Every byte of the smaller body begins the larger one. At offset **4,608**, the first added record starts at exactly 10:35:58.910. Then the next physical record at **5,120** starts at 10:33:28.580. The timestamps just went **backward 150.330 seconds**.

The 28 records that intersect the minute occupy bytes `[5120,19456)`. They match those in the 10:37 download byte for byte. Decode Steim2, clip the boundary records, key on UTC sample time, reject conflicts, and sort. The fingerprint of 12,000 signed 32-bit little-endian values is

```text
5b3c775856e05acb15d9071f25f8a1b3ac510710972cfce39e39cdf8a006e104
```

Inspect those bytes and measurements with the general toolkit. The second command produces an independently addressable receipt for the raw record span, including the source URL and SHA-256.

```sh
s=examples/blackout/snapshot
python3 skills/unindexed/scripts records "$s/micro-910000.mseed" --decode
python3 skills/unindexed/scripts receipt "$s/manifest.jsonl" micro-910000.mseed --bytes 5120 19456
for f in micro-909999.mseed micro-910000.mseed wider.mseed; do
  python3 skills/unindexed/scripts receipt "$s/manifest.jsonl" "$f" \
    --stream CA.CESP..HNZ --rate-hz 200 \
    --window 2025-04-28T10:33:30Z 2025-04-28T10:34:30Z
done
```

I repeated the adjacent pair in both orders with curl, as well as with Python. The same two body hashes came back. [FDSN defines 204 as the default empty response](https://www.fdsn.org/webservices/FDSN-WS-Specification-Commonalities-1.2.pdf#page=4). [SeisComP can return whole untrimmed records](https://www.seiscomp.de/doc/apps/fdsnws.html), and [its archive tools warn about out-of-order data](https://www.seiscomp.de/doc/apps/scart.html). Boundary overhang alone cannot account for the difference deep inside both requests. The observed sequence is consistent with stopping at an end bound before reaching older records later in the file. Server internals, ingestion history and actual transmission times are unknown.

## 2. At the end of the day, a block from the morning

The [full-day file](https://ws.icgc.cat/fdsnws/dataselect/1/query?net=CA&sta=CESP&cha=HNZ&start=2025-04-28T00:00:00&end=2025-04-29T00:00:00) contains all three nonempty response sizes above as exact byte slices starting at **8,634,880**. In physical order, 239 adjacent record starts move backward. The largest reversal is **13 h 25 min 12.635 s**.

| Zero-based offset | Record start UTC | Exclusive end UTC | Samples |
| ---: | --- | --- | ---: |
| 19,478,016 | 23:59:54.640 | 23:59:56.985 | 469 |
| 19,478,528 | 10:34:42.005 | 10:34:43.370 | 273 |

The second block fills a **different** 1.365-second gap that survives even in the 10:37 download. It says nothing about a clock physically running backward or a 13-hour transmission delay.

Sort by time and clip at midnight. Exactly 38,794 in-day records agree with [the daily catalog](https://ws.icgc.cat/eidaws/wfcatalog/1/query?net=CA&sta=CESP&cha=HNZ&start=2025-04-28&end=2025-04-29&csegments=true). A further 481 samples fall outside the day. The portable decoder and ObsPy/libmseed agree on the hash of **all 17,280,000 in-day values**. See [the record hashes and day fingerprint](results/study.json).

## 3. Seven apparent gaps changed when we asked for more

I screened event-epoch [CA](https://ws.icgc.cat/fdsnws/station/1/query?net=CA&format=text&level=channel&start=2025-04-28&end=2025-04-29) and [ES](https://fdsnws.sismologia.ign.es/fdsnws/station/1/query?net=ES&format=text&level=channel&start=2025-04-28&end=2025-04-29) inventories for HNZ or HHZ channels above 100 Hz. Of 106 candidates, 77 had continuous coverage in the 45-second baseline `[10:32:30,10:33:15)` UTC. These are selected channels across two networks, including sites outside mainland Spain. This was an exploratory investigation.

In four-minute downloads from 10:31 to 10:35, **33 of 77** returned zero samples for the target minute and 44 returned every expected sample. A padded request from 10:27 to 10:50 reduced the empty count to 32. I followed all 32 through midnight and checked the complete day for CESP.

- All 12,000 samples returned at **ARES, CELO, CESP, CGRY, CLLI and CTAV**. At **CFLI**, [the longer response](https://ws.icgc.cat/fdsnws/dataselect/1/query?net=CA&sta=CFLI&cha=HNZ&start=2025-04-28T10:27:00&end=2025-04-29T00:00:00) supplied 105 samples, from 10:33:30.000 through 10:33:30.520 inclusive.
- That is **72,105 additional samples**, counted from the waveforms. The [CA availability spans](https://ws.icgc.cat/fdsnws/availability/1/query?net=CA&cha=HNZ&start=2025-04-28T10:27:00&end=2025-04-28T10:50:00&format=text) agree with all seven counts **if `Latest` is read as exclusive**. For CFLI, the index says 10:33:30.525, one 5 ms sample period beyond the last observation. Including it would predict 106. At all ten CA HNZ breaks in the 10:33 minute, the index boundary coincides with the first absent instant in the extended return. [Boundary checks](results/study.json). This convention is inferred from this custodian’s responses.
- **26** stayed empty in the follow-ups. An empty response cannot establish power loss, equipment failure or permanent data loss.

Batch station selectors and time bounds changed during discovery. I therefore repeated all seven recoveries with **one station per request**, holding every URL parameter except the end fixed. Each shorter body is an exact prefix of its longer match. [All seven pairs and every initial blank, with direct links](results/recovery.md) · [All 106 channels and exclusions](results/coverage.csv)

For a like-for-like control, 71 channels passed the baseline on all three Mondays. With identical 23-minute query windows, the empty counts were **0 on 21 April, 29 on 28 April, 0 on 5 May**. The longer follow-up was event-only. These checks do not assign an outage cause to any station.

**Read the [minute dial](../../launch/blackout.png) clockwise from 10:33:30 UTC.** Each tick is one second. Time has the same scale on every track. Amplitudes are scaled separately. The short mark at Flix ends at 0.520 seconds. The red Espinalbet trace also matches the one-microsecond experiment in §1. For the other stations I tested wider changes to the end time.

Run `python3 examples/blackout/waveforms.py` offline to check the [seven excerpts](traces/index.json). Each file joins whole unmodified records in their original order. The index lists zero-based, end-exclusive byte ranges in the source download. The verifier decodes, sorts and clips them to the minute, then checks every sample time and the hash of the values against the census. The wider study compares the excerpt bytes with the full downloads and checks the names against [ICGC Table 1, PDF pp. 9–10](https://icgc-web-pro.s3.eu-central-1.amazonaws.com/produccio/s3fs-public/2026-06/butsis2025.pdf#page=9).

## 4. Two stations 901 km apart followed the falling grid frequency

The [ENTSO-E factual report, p. 12, Figure 1-4](https://eepublicdownloads.blob.core.windows.net/public-cdn-container/clean-documents/Publications/2025/iberian-blackout/entso-e_incident_report_ES-PT_April_2025_06.pdf#page=12) shows the Iberian grid frequency at Carmona. It dates the AC disconnection with France to 12:33:21.535 CEST and final HVDC separation to 12:33:23.960, or **10:33:21.535 and 10:33:23.960 UTC**. These are specific switching events. They do not define a universal local outage timestamp.

In two continuous accelerometer records, a narrow signal near 50 Hz falls with the blue line on that plot. [IGN names and coordinates](https://fdsnws.sismologia.ign.es/fdsnws/station/1/query?net=ES&sta=EGRO,EXVI3&level=station&format=text&start=2025-04-28&end=2025-04-29) place the instruments about 901 km apart by great-circle distance. Each station link downloads the exact four-minute extract checked against the longer analysis input.

| Vertical channel, 28 April | Peak at 10:33:16.500 → 10:33:23 UTC | Median absolute difference from chart | Largest difference |
| --- | --- | ---: | ---: |
| [EGRO · El Granado, Huelva](https://fdsnws.sismologia.ign.es/fdsnws/dataselect/1/query?net=ES&sta=EGRO&cha=HNZ&start=2025-04-28T10:31:00&end=2025-04-28T10:35:00) | 49.89 → 47.50 Hz | ≈0.06 Hz | 0.36 Hz |
| [EXVI3 · Vielha e Mijaran, Lleida](https://fdsnws.sismologia.ign.es/fdsnws/dataselect/1/query?net=ES&sta=EXVI3&cha=HNZ&start=2025-04-28T10:31:00&end=2025-04-28T10:35:00) | 49.94 → 47.50 Hz | ≈0.05 Hz | 0.27 Hz |

**Selection check.** I looked at the signals before settling on this comparison. I then applied the same measurement to every channel with a baseline, a 200 Hz grid and a complete 10:33:16.000 through 10:33:23.500 span on all three Mondays. Among 42 channels, these two had the smallest **mean** absolute differences on the event day, 0.102 and 0.074 Hz. The next closest was 0.682 Hz. The closest of 84 control comparisons was 0.685 Hz. The reference was always the event-day curve. [Full ranking and controls](results/screen.csv)

**Measurement.** At 27 quarter-second centers, subtract the mean of 201 samples, apply a Hann taper, zero-pad to 20,000 points and find the strongest 46–51 Hz bin. Digitize the original 1190 × 498 pixel JPEG, using x = 71…1120 for 12:32:50…12:33:35 CEST and the right axis y = 15…383 for 50.1…47.4 Hz. Use blue excess over red and green to locate the curve. No clock shift or curve fitting. Varying the window from 0.75 to 1.25 seconds and the color threshold from 45 to 85 gives median errors of 0.06–0.08 Hz at EGRO and 0.04–0.06 Hz at EXVI3. [Every comparison](results/frequency.csv) · [Code](signals.py)

**Second check.** Compare 49.8–50.2 Hz power during `[10:31:20,10:32:40)` and `[10:33:40,10:35:00)` using median Welch estimates from eight non-overlapping 10-second Hann windows. It fell 31.48 dB and 41.64 dB respectively. Same-clock changes on the two control Mondays were +0.01 and +0.29 dB at EGRO, −2.01 and −0.09 dB at EXVI3. [Power measurements](results/study.json)

The stations and chart come from different places. The windows overlap, the plot is rasterized, and zero-padding gives a finer numerical grid without increasing physical resolution. The correspondence is consistent with mains-related interference or vibration. These records alone cannot identify the coupling mechanism, measure local voltage or explain the blackout.

## 5. The public station card disagrees by one degree

The [Espinalbet station page](https://www.icgc.cat/ca/Ambits-tematics/Riscos-i-emergencies/Terratremols/Xarxes-sismiques/Estacio-sismica-dEspinalbet-CESP) printed **41.1157° N** when captured on 19 December 2026. The [event-epoch channel inventory](https://ws.icgc.cat/fdsnws/station/1/query?net=CA&sta=CESP&cha=HNZ&level=channel&format=text&start=2025-04-28&end=2025-04-29) gives **42.115731° N**. [ICGC’s 2025 bulletin, Table 1, printed p. 5, PDF p. 9](https://icgc-web-pro.s3.eu-central-1.amazonaws.com/produccio/s3fs-public/2026-06/butsis2025.pdf#page=9) gives **42.1157° N**. Longitude and elevation agree to the displayed precision. This is a documentary discrepancy of about 111 km in latitude. It does not show that the instrument moved.

The [dated excerpt](station-card.json) includes the station code, exact byte range and hashes. The web page can change. The optional live check below verifies the full original response hash and that excerpt.

## Reproduce the wider study

Keep captures outside this repository. Commands assume a POSIX shell and a fresh destination. The full study was tested with CPython 3.13, the [pinned direct dependencies](requirements.txt) and Poppler 26.07.0 (`pdftotext` and `pdfimages` on PATH). It processes two PDFs, so use maintained, isolated readers.

```sh
# Optional live test of the nine small Espinalbet requests.
python3 examples/blackout/replay.py --live ../cesp-live

# Optional wider audit. Install Poppler separately through your system package manager.
python3.13 -m venv .venv
.venv/bin/python -m pip install -r examples/blackout/requirements.txt
.venv/bin/python examples/blackout/study.py ../blackout-inputs --fetch --links ../blackout-links

# Recheck those captured inputs offline, without more load on the archives.
.venv/bin/python examples/blackout/study.py ../blackout-inputs --links ../blackout-links
```

The [80-input lock](study.lock.jsonl) covers 274,759,590 bytes. The [four extra links](links.lock.jsonl) check the shorter IGN downloads, names and mutable HTML. Omit `--links` to skip that separate check. An additional `--out NEW_DIRECTORY` writes fresh reports for diffing instead of checking the five tracked study reports. The small [minute report](results/minute.json) is generated separately with `replay.py --json`.

The study checks every input against its lock before analysis. It compares stream coverage with ObsPy and checks decoded values from 10:33:16 to 10:34:30 on each dated grid, including controls. Both signal excerpts are cross-checked against the short links when supplied. Python's SQLite FTS5 indexes the extracted PDF pages, preserving their source hashes and physical page numbers.

I fetched all 93 case inputs twice on 19 December 2026. The [repeat capture ledger](repeat-captures.csv) records the second acquisition time, status, byte count and hash for each ID. All matched the original nine snapshot, 80 study and four short-link entries. Repeated downloads test reproducibility at capture time. They are still observations of the same upstream sources.

If Python reports a TLS certificate error, check the CA bundle used by that interpreter. With [certifi](https://pypi.org/project/certifi/) installed, this command worked in a separate test environment where the system bundle failed. It keeps certificate checking enabled.

```sh
SSL_CERT_FILE="$(python3 -m certifi)" python3 examples/blackout/replay.py --live ../cesp-recheck
```

If a connection drops, repeat the study command with `--fetch --resume` and the same paths. Completed files are verified before reuse. If an upstream result changes, keep the old capture and investigate in a new directory. A failed hash is evidence of changed bytes, which can include a different packet order or a harmless page revision. Preserve it as a new version. The bundled snapshot records what was returned on 19 December 2026.

[Rights and attribution](../../NOTICE.md) · [Search history and limitations](PRIOR-ART.md) · [Return to unindexed](../../README.md)
