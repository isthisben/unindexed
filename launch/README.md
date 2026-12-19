# The missing minute

[View the full-size graphic](blackout.png) · [Read the investigation](../examples/blackout/README.md) · [Check the seven request pairs](../examples/blackout/results/recovery.md)

## How to read the dial

Read clockwise from 10:33:30 UTC on 28 April 2025. Each track represents one seismic station during the Iberian blackout. Short requests returned no readings in that minute. Longer requests returned 12,000 each at Espinalbet, Llívia, Tavertet, Montsec, Granyena and Sant Celoni. The inner trace at Flix stops after 105 readings, at 0.520 seconds. That makes 72,105 recovered readings. For Espinalbet, the outer red track, changing only the request end from [10:35:58.909999](https://ws.icgc.cat/fdsnws/dataselect/1/query?net=CA&sta=CESP&cha=HNZ&start=2025-04-28T10:33:30&end=2025-04-28T10:35:58.909999) to [10:35:58.910000](https://ws.icgc.cat/fdsnws/dataselect/1/query?net=CA&sta=CESP&cha=HNZ&start=2025-04-28T10:33:30&end=2025-04-28T10:35:58.910000) brought back the whole minute. Each trace uses its own amplitude scale. Data from ICGC, Catalan Seismic Network, CC BY 4.0.

![Seven station traces over one minute. Six span all 60 seconds. Flix stops at 0.520 seconds.](blackout.png)

## Check the evidence

- **Can I try it?** [One-command offline replay and live queries](../examples/blackout/README.md#replay-the-central-result). The original direct minute request returned [HTTP 204](https://ws.icgc.cat/fdsnws/dataselect/1/query?net=CA&sta=CESP&cha=HNZ&start=2025-04-28T10:33:30&end=2025-04-28T10:34:30), despite the [availability listing](https://ws.icgc.cat/fdsnws/availability/1/query?net=CA&sta=CESP&cha=HNZ&start=2025-04-28T10:33:30&end=2025-04-28T10:34:30&format=text).
- **Where are the bytes?** Offsets 5,120 through 19,455 in the longer file. All 28 intersecting records match the [10:37 download](https://ws.icgc.cat/fdsnws/dataselect/1/query?net=CA&sta=CESP&cha=HNZ&start=2025-04-28T10:33:30&end=2025-04-28T10:37:00). [Minute hashes](../examples/blackout/results/minute.json) · [Full-day fingerprint for 17,280,000 in-day samples](../examples/blackout/results/study.json).
- **Did the stations lose power?** These responses cannot establish that. [All 33 cases, including all 26 unresolved blanks](../examples/blackout/results/recovery.md).
- **How close is the frequency match?** The median absolute differences from the blue line on [the published chart](https://eepublicdownloads.blob.core.windows.net/public-cdn-container/clean-documents/Publications/2025/iberian-blackout/entso-e_incident_report_ES-PT_April_2025_06.pdf#page=12) were about 0.06 Hz at EGRO and 0.05 Hz at EXVI3. The 27 estimates overlap. Pickup could be electrical or mechanical. [All 42 eligible channels and controls](../examples/blackout/results/screen.csv).
- **Any other catalog traps?** The [station page](https://www.icgc.cat/ca/Ambits-tematics/Riscos-i-emergencies/Terratremols/Xarxes-sismiques/Estacio-sismica-dEspinalbet-CESP) said 41.1157° N. The [event-epoch inventory](https://ws.icgc.cat/fdsnws/station/1/query?net=CA&sta=CESP&cha=HNZ&level=channel&format=text&start=2025-04-28&end=2025-04-29) said 42.115731° N. The [bulletin, PDF p. 9](https://icgc-web-pro.s3.eu-central-1.amazonaws.com/produccio/s3fs-public/2026-06/butsis2025.pdf#page=9) agrees with the latter.
- **Was this known?** [Search log and precedents](../examples/blackout/PRIOR-ART.md). Out-of-order files and electrical signals in seismic data are established phenomena.

## Rebuild the graphic

The renderer uses Python 3.13 and Pillow 13.0.0. Run the commands below from the repository root. All fonts and [seven source excerpts](../examples/blackout/traces/index.json) are bundled. The renderer replays the critical pair and checks the seven waveforms before drawing. The 270° sweep covers 60 seconds at 200 samples per second. Each trace is median-centered and scaled by its own peak deviation. Every point uses its actual time slot. Nothing fills the rest of the Flix minute. Font rasterization may vary with FreeType builds.

```sh
python3 examples/blackout/waveforms.py
python3 launch/render.py ../blackout.png
```

[Source credits and reuse](../NOTICE.md)
