# Field notes

## Find an intersection

Look for an event with a trusted clock and a second archive kept for another reason. Start with a cheap test and a reason to walk away.

| Public starting point | First test | Stop or pivot when |
| --- | --- | --- |
| [Internet Archive item metadata](https://archive.org/developers/md-read.html) | Compare file lists, provenance, durations, source flags and derivatives against a tape log. Search the item's identifier outside the host. | An existing synchronized transcript already covers the disputed passage, or the source master is restricted. |
| [NASA Planetary Data System](https://pds.nasa.gov/datasearch/data-search/) | Follow product identifiers and versions to labels, field definitions, calibration and a contemporaneous operations log. | A quality flag, fill value or clock convention explains the anomaly. |
| [NOAA NCEI](https://www.ncei.noaa.gov/access/search/index) | Join dated station histories, units and flags to the original observations. Match neighboring instruments and quiet periods. | Relocation, reporting cadence or delayed aggregation is large enough to explain the result. |
| [FDSN interfaces](https://www.fdsn.org/webservices/) | Compare event-epoch channel inventory, advertised availability and time-window downloads before and after a precisely timed event. | A wider query fills the supposed outage. Investigate the discrepancy before making physical claims. |
| Local council, court, regulator or FOIA release | Compare agenda revision, packet attachments, audio, minutes, errata, disposition and docket history. Count pages and versions before OCR. | The claim depends on an unsupported identification, a redaction, a stale draft or an unverified allegation. |

Keep a dated search log. For a known incident, run separate searches for the **event**, **source**, **method** and **exact result**. A previously analyzed event can still have an unresolved archival question. Check citation trails and terms in the custodians' languages. Record dead links and inaccessible indexes. For a claim of first publication, seek a skeptical second search with the identifiers and proposed claim. Use “I found no matching public analysis in these searches” when that is all the evidence permits.

## Audio, radio and mission tapes

1. Record reel, side, track, physical speed if known, source vs derivative, native sample rate, channel layout and duration. Inspect with `ffprobe -v error -show_streams -show_format -of json INPUT`. Compare decoded sample counts too. Container offsets, leader, inserted silence and encoder delay can shift markers.
2. Keep isolated channels before any mix. Compare overlapping endings and beginnings by at least two non-repeating sounds. A recurring tone alone can align to the wrong cycle. Preserve an edit map from derivative sample ranges to the original.
3. Use a local speech recognizer for leads when appropriate. Keep model version, settings, language and per-segment offsets. Listen again at original speed, including context on either side, preferably on another track. Mark inaudible intervals and alternative readings. Never identify a person by voice alone or confuse a relay with a second witness.
4. Pair landmarks with a separate clock. Use distinctive calls, logged events or time codes. Local file creation times can reflect copying. Reserve checks across the span before fitting. Plot or inspect signed residuals. A step suggests a splice or reset. Refit separate sections only with fresh checks. Include uncertainty in both references as well as fit residuals. Do not report a finer ordering than their combined uncertainty permits.
5. For a public clip, confirm rights and privacy first. Cite original elapsed time with a range and UTC mapping if justified. Disclose edits and leave enough lead-in to reproduce the listening judgment.

## Scans, logs and text dumps

- Preserve page images and checksum the PDF. Test `pdfinfo` and `pdftotext -layout -enc UTF-8 INPUT OUTPUT`. Match physical page count and page breaks. For image-only pages render selected pages with `pdftoppm -f N -l N -r 300 -png INPUT PREFIX` and OCR locally, for example `tesseract PAGE.png stdout -l eng --psm 6 tsv`. Choose actual language packs and layout. Keep boxes and confidence with each page. Avoid OCR of redacted material to infer what was withheld.
- Preserve headers, footnotes, ditto marks, sign conventions, continuation tables and revision dates. Compare a visually checked sample of known values. Search common digit/letter confusions, alternate accents and aliases. Validate totals, nearby columns and units on the image. Never cite normalized text as a verbatim quotation.
- For broken encodings inspect a byte sample, BOM, producer and locale. Try strict candidate decodes including UTF-16, CP1252 or a documented legacy code page. A successful Latin-1 decode proves very little. Round-trip bytes and check known names with a second source. Preserve raw line endings, fixed widths, decimal commas and leading zeros. Do not silently drop bad bytes.
- Keep one local index row per physical page or elapsed segment. Store printed page, row, box and OCR version in an accompanying ledger keyed to the segment file and line. Keep empty pages in the numbering. HTML text changes over time. Save a dated excerpt and byte range with a full-body hash if redistribution is restricted.

## Telemetry, catalogs and partial downloads

1. Save a channel's identity **at the event epoch** including location codes, calibration and sampling rate. Validate units, byte order, signedness, sentinels, counters and quality flags. For mission clocks inspect the supplied clock model and leap-second handling. UTC, GPS, TAI and spacecraft ticks are different scales.
2. Before deduplication emit physical offsets, corrected timestamps, packet sizes, sample counts and hashes. Distinguish repeated bytes, equal decoded values in different wrappers, partial overlap and conflicting values at one instant. Track aliases and preserve disagreements.
3. Compare a narrow and a wider response over the **identical** interior interval. Compare unions of intervals, never first/last timestamps or sums of packet lengths. Decode the disputed interval. Recheck with wider margins, another endpoint and a complete natural container if affordable. Some services return whole records extending beyond query bounds. Clip before counting. A coverage union alone cannot show whether two values agree.
4. Where a few characters change a result, keep the exact two requests, repeat them in both orders, inspect their common prefix and ask which record first differs. Test the returned sequence against a whole-file byte range. Describe the response order separately from acquisition time, telemetry delay and physical failure.
5. For a signal claim, freeze the processing band, normalization, clock and sample exclusions. Screen all eligible channels and comparable quiet dates. Report the closest null alongside the best match. Overlapping windows are correlated. Never turn Fourier zero-padding or pixels on a chart into physical precision.

## Show the evidence

When a reader has only a few seconds, pick one comparison. Let the source suggest the form. A tape splice might need two aligned waveforms, a disputed route a chart with timed fixes, a changed vote two small crops of the signed record. Label the decisive marks directly. Reserve color for a distinction the reader can also see without it.

Build from checked bytes or measurements. Keep gaps visible, name the units and disclose separate scales, crops or edits. Tie each mark to a source locator. Check a phone-sized copy and give the result in alt text. If removing a decoration improves the evidence, remove it.

## Suggested case structure

Keep `sources.jsonl`, an immutable capture directory, `search-log.md`, `methods/`, `results/` and `claims.md` together. Record who produced each primary source and whether the corroborating source shares a data feed. A useful negative result states which hypothesis failed, the exact counterexample and what remains unknowable.
