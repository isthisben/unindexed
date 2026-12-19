# Portable toolkit

Use Python 3.10+ and a build of SQLite with FTS5 for search. The CLI has no third-party Python dependencies. Use `python3 /absolute/path/to/unindexed/scripts` wherever this guide says `unindexed`. Paths are relative to the case directory. Every command has `--help`. Reports are JSON. Streaming commands emit one JSON object per line. A nonzero exit means stop. Discard partial stdout on an error.

## Acquire and verify

Create a UTF-8 JSON Lines list, one object per line. The following illustrates the schema with a real, small public source.

```json
{"id":"station.txt","url":"https://ws.icgc.cat/fdsnws/station/1/query?net=CA&sta=CESP&cha=HNZ&level=channel&format=text&start=2025-04-28&end=2025-04-29"}
```

```sh
unindexed capture sources.jsonl raw --host ws.icgc.cat --max-bytes 1048576 --pause 2
unindexed verify raw/manifest.jsonl
unindexed inventory raw
unindexed receipt raw/manifest.jsonl station.txt --bytes 0 16
```

- IDs are distinct leaf filenames up to 120 characters. Begin with an ASCII letter or digit and use letters, digits, dot, underscore or hyphen. Never use `manifest.jsonl`. An ID maps to the exact original public URL. Use direct HTTPS without credentials, fragments or secret query strings. Audit the destination yourself, including where hostnames resolve. Host selection guards against mistakes. Use separate network isolation where needed.
- Review each URL before adding `--host`. Repeat it once per allowed hostname. GET only, no redirect following, 64 MiB limit per file, 45-second per-operation timeout, one second between requests by default. Check your total expected bytes and service guidance separately. Only 200 and 204 are accepted. Supply expected `status`, `bytes` or lowercase `sha256` fields to pin a repeat run. A completed network manifest doubles as a lock file.
- For existing local copies use `unindexed capture sources.jsonl raw --from-dir originals`. Input files must have the listed IDs. Use a list without expected HTTP status. Imported receipts record `import`, which certifies no network transaction. Record original acquisition history separately.
- Start with a new output directory. A failed batch leaves completed files and `.capture.partial`. After diagnosing the error, repeat the command with `--resume` to rehash the finished prefix, check its URLs and pins and fetch the remainder. A matching complete capture is only reverified. A torn receipt, stray file or changed input stops reuse. Preserve that evidence and retry in a new directory.
- `verify` checks the listed files and identifies duplicates and empties. `inventory` also sees unlisted files and the manifest itself. It flags exact duplicates, empty bodies, some HTML impostors and suspicious PDF signatures. Hashes detect changes relative to a trusted manifest. They do not authenticate the publisher.

## Search pages and transcripts

```sh
pdftotext -layout -enc UTF-8 raw/report.pdf layout.txt
unindexed pages report.pdf layout.txt > pages.jsonl
unindexed index raw/manifest.jsonl pages.jsonl case.sqlite
unindexed search case.sqlite "El Granado" --limit 5 --compact
unindexed receipt raw/manifest.jsonl report.pdf --page 12
```

`pages` takes form-feed-separated text and a source ID. It decodes strictly, defaults to UTF-8 with optional BOM and accepts `--encoding cp1252` or another Python codec. It skips blank pages while preserving one-based physical numbering. Supply your own JSONL for OCR or recordings. Concatenate files before indexing. Examples of the two allowed forms follow.

```json
{"source":"report.pdf","page":12,"text":"Text copied from this physical page"}
{"source":"side-a.wav","start_s":15.125,"end_s":17.4,"text":"Text heard at these elapsed seconds"}
```

Use a new database path. FTS5 phrase search normalizes Unicode compatibility characters, soft hyphens, line-break hyphenation, accents and spacing. Punctuation acts as token boundaries. Search variants where normalization could join distinct words. Each match includes source and segment-file hashes, segment line, a normalized excerpt and a locator. Omit `--compact` for original segment text. Page and elapsed pointers are **declared** by the caller. Check against the original. Some viewers ignore URL fragments. `receipt ... --seconds 15.125 17.4` binds a declared elapsed range to a file. `--bytes 0 16` actually hashes bytes 0 through 15.

## Compare clocks

Convert both clocks to elapsed seconds from documented origins. For a synthetic example, save these landmarks as `anchors.csv`.

```csv
local_s,reference_s,role
0,7,fit
1000,1007.2,fit
400,407.09,check
```

```sh
unindexed clock anchors.csv --tolerance 0.02 --at 500 --at 1200
```

The example fits `reference_s = 7 + 1.0002 × local_s`. The held-out check misses by 0.01 s. The second prediction is flagged as extrapolation. Use at least two distinct fit landmarks and at least one separate check. All local times must be distinct. Select tolerance before the fit from the clock and landmark resolution. Any residual beyond tolerance gives exit 1 and no predictions. A positive linear rate does not rule out unobserved splices.

## Audit time series

Use `.mseed` or `.msd` for supported binary input to `compare`. Other filenames are interval JSONL. For other formats emit this schema in physical order. Include optional SHA-256 per raw record for conflicting-span diagnostics.

```json
{"stream":"deck-A","start":"2025-04-28T10:33:30Z","end":"2025-04-28T10:33:40Z"}
```

```sh
unindexed compare short.jsonl wide.jsonl --stream deck-A \
  --start 2025-04-28T10:33:30Z --end 2025-04-28T10:34:30Z
unindexed records raw/recording.mseed --decode > headers.jsonl
unindexed receipt raw/manifest.jsonl recording.mseed --stream CA.CESP..HNZ \
  --window 2025-04-28T10:33:30Z 2025-04-28T10:34:30Z --rate-hz 200
```

Absolute times require a zone and up to six fractional digits. All analysis bounds are half-open. `compare` reports a disjoint partition in integer microseconds for the requested interval, plus order and duplicate diagnostics over each selected stream's whole response. It uses headers alone on binary files. The statistics on repeated spans and differing hashes are within each file. Differing wrappers need not imply different samples. A stream absent from both inputs is an error.

`records` emits offsets, lengths, record hashes, corrected timestamps, periods and counts in original wire order. Its `end` field is the exclusive boundary, one sample period after the last sample. `--decode` additionally checks packed values, count and reverse integration. `receipt --window` measures a selected sample grid, rejects conflicting values and reports gaps. It hashes the observed signed 32-bit values in chronological little-endian order. Compare window, rate and gaps together with this hash. The `declared` section holds the requested stream, time bounds, rate and expected count. Only `measured` describes decoded content in the returned body. Empty responses, including HTTP 204, have `measured: null` because no record establishes the stream or time grid. Use modest windows since decoded samples are held in memory.

The reader deliberately handles a strict miniSEED 2 subset. It expects big-endian Steim 1 or 2, a 64-byte header, blockette 1000 followed by optional 1001, data-only records of 256 to 65536 bytes and integral microseconds per sample. It rejects leap seconds and unsupported layouts. Use a maintained format library, for example ObsPy, for general decoding. Preserve native timestamps and offsets when adapting other archives. Do not repair a record silently to make it pass.
