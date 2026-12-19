# Sources and reuse

## Original work

The [MIT license](LICENSE) covers the original toolkit, skill, analysis code and documentation. Upstream data, source text and fonts retain their own terms. No provider has reviewed or endorsed this project.

## Catalan Seismic Network

Data from the Institut Cartogràfic i Geològic de Catalunya (ICGC), [Catalan Seismic Network, CA](https://doi.org/10.7914/SN/CA), retrieved 19 December 2026. The [ICGC EIDA node](https://www.icgc.cat/en/Thematic-areas/Risks-and-emergencies/Earthquakes/EIDA-Node) specifies [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/). See also [ICGC’s re-use guidance](https://www.icgc.cat/en/ICGC/Public-Information/Transparency/Re-use-information).

- [Snapshot](examples/blackout/snapshot/manifest.jsonl) — unchanged response bodies, locally named. Each row gives the source URL, capture time, response status, byte length and SHA-256. The empty body is intentional. [Response log](examples/blackout/responses.txt) — captured HTTP headers with normalized line endings, request labels and computed hashes for the repeats.
- [Station excerpt](examples/blackout/station-card.json) — short identifying and coordinate fields from the [Espinalbet page](https://www.icgc.cat/ca/Ambits-tematics/Riscos-i-emergencies/Terratremols/Xarxes-sismiques/Estacio-sismica-dEspinalbet-CESP). The [2025 seismological bulletin, Table 1](https://icgc-web-pro.s3.eu-central-1.amazonaws.com/produccio/s3fs-public/2026-06/butsis2025.pdf#page=9) provides a second printed reference.
- [Waveform excerpts](examples/blackout/traces/index.json) — whole, unchanged miniSEED records from seven CA downloads covering 28 April 2025 UTC. Each entry gives the source URL, original byte ranges, excerpt hash and decoded sample hash. The [full-response manifest](examples/blackout/study.lock.jsonl) gives the original lengths and hashes.
- [Launch graphic](launch/blackout.png) — derived from these seven excerpts. The red trace also matches [CA.CESP..HNZ from the adjacent request pair](https://ws.icgc.cat/fdsnws/dataselect/1/query?net=CA&sta=CESP&cha=HNZ&start=2025-04-28T10:33:30&end=2025-04-28T10:35:58.910000). Samples are clipped to the minute, ordered, centered on each trace’s median and scaled by its largest absolute deviation. The graphic is available under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Credit “unindexed, derived from ICGC, Catalan Seismic Network (CA), CC BY 4.0” and link to the source and license.

## Other primary sources

The wider study publishes links, provenance, derived measurements and verification code. The external waveforms and reports below must be fetched from their custodians.

- Instituto Geográfico Nacional (IGN), [Spanish Digital Seismic Network, ES](https://doi.org/10.7914/SN/ES), [network registry](https://www.fdsn.org/networks/detail/ES/), [dated channel inventory](https://fdsnws.sismologia.ign.es/fdsnws/station/1/query?net=ES&format=text&level=channel&start=2025-04-28&end=2025-04-29).
- ENTSO-E, ICS Investigation Expert Panel, [Grid Incident in Spain and Portugal on 28 April 2025, Factual Report](https://eepublicdownloads.blob.core.windows.net/public-cdn-container/clean-documents/Publications/2025/iberian-blackout/entso-e_incident_report_ES-PT_April_2025_06.pdf#page=12), 3 October 2025, p. 12, Figure 1-4. Chart values are approximate measurements of a published graphic. The original PDF and image are not bundled.
- The [study lock](examples/blackout/study.lock.jsonl) and [short-link lock](examples/blackout/links.lock.jsonl) identify individual responses and dates. Verify current terms before redistributing any other input.
- [Bibliographic metadata](examples/blackout/search/openalex.csv) from [OpenAlex](https://openalex.org/), retrieved 19 December 2026, [CC0](https://help.openalex.org/data/licenses/). Search membership columns were added locally.

The miniSEED reader implements a limited subset described in the [SEED Reference Manual 2.4](https://www.fdsn.org/pdf/SEEDManual_V2.4.pdf), notably chapter 8 and appendix B. The optional second decoder is [ObsPy](https://github.com/obspy/obspy).

## Fonts

Three typefaces from Google Fonts are bundled under the SIL Open Font License 1.1. Instrument Sans and IBM Plex Mono are unmodified and locally named. Hashes are checked in [render.py](launch/render.py).

- [Instrument Sans](https://github.com/google/fonts/tree/main/ofl/instrumentsans), © 2022 The Instrument Sans Project Authors. [License](launch/fonts/InstrumentSans-OFL.txt).
- [IBM Plex Mono Medium](https://github.com/google/fonts/tree/main/ofl/ibmplexmono), © 2017 IBM Corp. with reserved font name Plex. [License](launch/fonts/IBMPlexMono-OFL.txt).
- [Source Serif 4](https://github.com/google/fonts/tree/main/ofl/sourceserif4), © 2014 The Source Serif 4 Project Authors. [License](launch/fonts/SourceSerif4-OFL.txt). The bundled display face is a static Latin subset created with fontTools from the variable TTF at weight 590 and optical size 60, retaining U+0020 through U+00FF where present. Original SHA-256 `97b2d4da6e3cb494b5a1e66ae176914d852ccabef49e0c02c0df25f3e39aca0b`.
