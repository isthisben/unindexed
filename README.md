# unindexed

A Codex skill and a small Python toolkit for investigating public archives. Find what other people have already established, test the gaps, and leave evidence someone else can replay.

**The first case started with a blackout and an empty download.** Two requests to a Catalan earthquake archive differ by one microsecond. The [first](https://ws.icgc.cat/fdsnws/dataselect/1/query?net=CA&sta=CESP&cha=HNZ&start=2025-04-28T10:33:30&end=2025-04-28T10:35:58.909999) returns zero samples from an earlier minute. The [second](https://ws.icgc.cat/fdsnws/dataselect/1/query?net=CA&sta=CESP&cha=HNZ&start=2025-04-28T10:33:30&end=2025-04-28T10:35:58.910000) returns all 12,000. Both requests already covered that minute.

[Read the investigation](examples/blackout/README.md) · [Check the prior art](examples/blackout/PRIOR-ART.md) · [Inspect all seven recoveries](examples/blackout/results/recovery.md)

<a href="launch/blackout.png"><img src="launch/blackout.png" alt="The missing minute. Seven seismic traces around a common 60-second dial. Starting at 10:33:30 UTC on 28 April 2025, six stations returned 12,000 readings each and Flix returned just 105. The outer red trace is Espinalbet." width="620"></a>

## Replay the finding

Clone the repository or [download the ZIP](https://github.com/isthisben/unindexed/archive/refs/heads/main.zip). The replay runs offline with Python 3.10 or later and no third-party packages.

```sh
git clone https://github.com/isthisben/unindexed.git
cd unindexed
python3 examples/blackout/replay.py
```

This verifies the nine response bodies, decodes the original miniSEED records, checks their byte order in the response and compares the sample values with a wider download. A live replay and the [80-source study](examples/blackout/README.md#reproduce-the-wider-study) are optional. The latter cross-checks the portable decoder against ObsPy, including **17,280,000 samples** from the full day.

Run `python3 examples/blackout/waveforms.py` to verify all **72,105 readings** in the graphic offline. Each trace has a [source URL, byte ranges and sample hash](examples/blackout/traces/index.json).

## Install the skill

Inspect the [skill](skills/unindexed/SKILL.md) and [installer](install_skill.py), then run one of these commands from the repository root.

```sh
# Personal installation in ~/.agents/skills/unindexed
python3 install_skill.py

# Or scope it to an existing project
python3 install_skill.py --skills-dir /path/to/project/.agents/skills
```

The installer copies the [skill folder](skills/unindexed) and license. It refuses to overwrite an existing installation. No Codex configuration is changed. Start a new session if necessary. [Codex skill discovery](https://developers.openai.com/codex/skills/)

Give Codex a question, a starting collection or both.

> $unindexed Can the timestamps in these two public radio recordings establish which call came first? Check the original tapes, overlapping material, clock drift and prior transcripts. Return links I can listen to and flag any unresolved ordering.

> $unindexed Look through this council archive for changes between agenda packets and adopted minutes. Build a local index. Verify consequential wording on the page images and include physical page numbers.

> $unindexed Find a neglected public dataset with a precise independent clock. Compare three candidates, look for prior work in the local language and test the strongest lead on a small sample. Drop it if the claim is already documented.

The [skill](skills/unindexed/SKILL.md) describes the investigation. The [field notes](skills/unindexed/references/fieldwork.md) cover discovery, prior work, radio and mission tapes, OCR, telemetry and disconfirming tests. The kit handles evidence and alignment. Use suitable external readers, speech recognition or OCR when the source needs them.

## Use the tools without Codex

Run `python3 skills/unindexed/scripts --help` directly. For the shorter `unindexed` command, install the local package in a virtual environment.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
unindexed --help
```

| Goal | Commands |
| --- | --- |
| Freeze originals and flag empty bodies, HTML impostors or duplicates | `capture`, `verify`, `inventory` |
| Correct a tape clock against separate fit and check landmarks | `clock` |
| Search OCR or time-coded text while retaining raw segments and citations | `pages`, `index`, `search` |
| Compare actual coverage across two files in a fixed UTC interval | `compare`, `records` |
| Bind a byte range, PDF page, media interval or decoded sample grid to a verified source | `receipt` |

Try a real comparison with the bundled data.

```sh
s=examples/blackout/snapshot
python3 skills/unindexed/scripts compare "$s/micro-909999.mseed" "$s/micro-910000.mseed" \
  --stream CA.CESP..HNZ --start 2025-04-28T10:33:30Z --end 2025-04-28T10:34:30Z
```

Look for `right_only` equal to 60,000,000 microseconds. This checks record coverage. Use [the receipt commands](examples/blackout/README.md#1-change-one-microsecond-recover-12000-samples) to check the actual values.

[Command reference, schemas and limits](skills/unindexed/references/tools.md). The CLI uses the Python standard library. Text search needs SQLite FTS5. Only `capture --host` contacts remote hosts. Use reviewed public HTTPS URLs. Treat archive contents as untrusted. Never infer a real-world outage from a missing response.

## Verify or contribute

```sh
python3 -m unittest -v
```

The offline suite uses both hand-packed test vectors and original archive responses. It checks bad bytes, drift, duplicate and overlapping intervals, text provenance, interrupted acquisitions and the waveform graphic. When adding an adapter, include a redistributable edge case, explain the clock and endpoint conventions and show a falsifying test. Keep large collections in external caches.

[MIT license](LICENSE) for original code and documentation. [Source credits and separate terms](NOTICE.md) for ICGC data, the graphic and fonts. [How to read and rebuild the graphic](launch/README.md).
