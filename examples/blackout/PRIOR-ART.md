# What was already known?

**Searched through 19 December 2026.** The blackout and these seismic networks have both been studied. I found no matching public account of the adjacent-microsecond CESP retrieval, the seven specific A/B recoveries, or these two dated accelerometer traces compared with the Carmona plot. That is a bounded search result. It cannot prove that nobody downloaded the data, diagnosed this behavior internally or noticed the same thing.

## Why this archive

I wanted a public record that could answer a consequential question by comparison with an independent, precisely timed source. These were real alternatives.

| Candidate | What the first check established | Decision |
| --- | --- | --- |
| [ESA OPS-SAT UHF telemetry](https://github.com/esa/gr-opssat) | ESA published a receiver and decoder, and [documented the last contact and reentry](https://blogs.esa.int/rocketscience/2024/05/23/ops-sat-reentry-complete/). | A new decode alone would be a weak hook. |
| [Ocean Observatories Initiative, Kamchatka earthquake and tsunami](https://interactiveoceans.washington.edu/08/2025/kamchatka-m8-8-earthquake-and-tsunamis-captured-by-the-rca/) | The observatory had already compared ocean-bottom measurements and marked arrivals. | The obvious multi-instrument story was published. |
| [Rocket reentry infrasound](https://academic.oup.com/gji/article/247/3/ggag447/8943804) | A research team had already reconstructed moving-source signatures of Starship reentries. | Would need a distinct unresolved event and an open path to the observations. |
| [USGS earthquake responses in wells](https://www.usgs.gov/mission-areas/water-resources/science/groundwater-level-response-earthquakes) | The documented examples use five-minute samples. | Good for slower questions, too coarse for the ordering test here. |
| [ICGC waveforms](https://www.icgc.cat/en/Thematic-areas/Risks-and-emergencies/Earthquakes/EIDA-Node) and [IGN stations](https://fdsnws.sismologia.ign.es/fdsnws/station/1/query?net=ES&format=text&level=channel&start=2025-04-28&end=2025-04-29) | Instrument clocks and the [grid operator’s independent report](https://eepublicdownloads.blob.core.windows.net/public-cdn-container/clean-documents/Publications/2025/iberian-blackout/entso-e_incident_report_ES-PT_April_2025_06.pdf#page=12) cover the same event. A pilot exposed inconsistent visibility of the same minute. | Public, byte-addressable, falsifiable and small enough for a decisive offline example. |

## Work that limits the claim

- **Ordering is a known hazard.** [SeisComP’s archive utility](https://www.seiscomp.de/doc/apps/scart.html) explicitly checks for records out of order. Its [data service notes](https://www.seiscomp.de/doc/apps/fdsnws.html) also explain whole-record overhang. The new evidence here is a publicly repeatable pair of queries and the measured consequences of treating these particular responses as complete.
- **Grid signals in geophysical instruments are established.** [Koymans et al.](https://seismica.library.mcgill.ca/article/view/1082) extracted electrical network frequency for timing and orientation checks. A [Tenerife study](https://meetingorganizer.copernicus.org/EGU2020/EGU2020-256.html) studied a 2019 blackout in magnetotelluric measurements, including a disappearing 50 Hz component in [Figure 5 of the poster](https://presentations.copernicus.org/EGU2020/EGU2020-256_presentation.pdf#page=1).
- **The CA archive is actively used.** Earlier work examined [the 2023 network](https://seismica.library.mcgill.ca/article/view/1408), [electromagnetic signals in seismometers](https://doi.org/10.1186/s40623-020-01236-9) and [changes in Barcelona during lockdown](https://se.copernicus.org/articles/12/725/2021/).
- **The grid collapse itself is well documented.** See the [ENTSO-E incident reports](https://www.entsoe.eu/publications/blackout/28-april-2025-iberian-blackout/), [Gridradar measurements](https://gridradar.net/en/blog/post/blackout-iberian-peninsula) and [Fraunhofer ISE’s timeline](https://www.energy-charts.info/downloads/data/frequency/Apagon_Timeline.pdf). The seismic observations add a second kind of record. They do not establish a new cause.

## Reproducible literature screen

I used [OpenAlex](https://openalex.org/) with publication dates from 28 April 2025 through 19 December 2026. [Exact public requests, capture times, counts and original response hashes](search/queries.jsonl) · [305 distinct bibliographic records with direct links](search/openalex.csv)

| Query | Records | CSV column |
| --- | ---: | --- |
| `"Iberian blackout"` | 302, all four pages | `broad` |
| `"Iberian blackout" AND (seismic OR seismometer OR accelerometer)` | 11 | `terms_a` |
| `"Iberian Peninsula blackout" AND (seismic OR seismometer OR accelerometer)` | 5 | `terms_b` |
| `"apagón ibérico" AND (sismología OR sísmicos OR acelerogramas)` | 0 | — |
| `"CA.CESP" AND (FDSN OR miniSEED)` | 0 | — |
| `"EGRO" AND "EXVI3" AND blackout` | 0 | — |
| `"seismic noise" AND "power outage" AND Spain` | 0 | — |

The broad query was a positive control for event coverage. I screened titles for seismic terms, instruments, station codes and the archive, and reviewed the 14 distinct candidate titles in the two narrower English queries. These queries can match full text, including references. For example, the [power-grid frequency classification paper](https://doi.org/10.5281/zenodo.21448536) describes validation against a January 2019 incident. [Beyond N-1](https://www.sciencedirect.com/science/article/pii/S3050744826000381) treats interconnected power-system risks. Neither abstract describes this reconstruction.

This is a metadata and targeted abstract screen. It is not a full-text review of 305 papers. The CSV keeps provider IDs, dates, titles and membership, deduplicated by OpenAlex ID. API responses can change on each call, including timing metadata. Compare identifiers and query membership when refreshing. The original response hashes are provenance only.

## Independent search paths

I also checked indexed institutional pages, papers, the [IASPEI 2025 abstract book](https://iaga-iaspei-2025.org/wp-content/uploads/2025/08/IASPEI2025-ab-r33.pdf), EGU, EarthArXiv, arXiv, software documentation, GitHub, Zenodo, reporting and publicly indexed posts. A separate search looked for the event in continuous CA/ES station data before the final choice of hook. Representative searches follow.

```text
"Iberian blackout" "seismic noise" OR "seismic stations"
"apagón ibérico" "estaciones sísmicas"
"apagada elèctrica" "xarxa sísmica" abril 2025
"apagão ibérico" "ruído sísmico"
"2025-04-28" "EXMA2" OR "ES.EGRO" OR "CA.VIER" OR "CA.ICJA"
"CA.CESP" "HNZ" 28 abril apagón 2025 missing data seiscomp gap Espinalbet
"10:35:58.910" OR "10:35:58.909999" "CESP" ICGC OR miniSEED OR Catalan seismic 2025
"out of order" records "fdsnws" gaps availability SDS seiscomp dataselect order archive unsorted blocks missing waveforms
site:github.com "EXVI3" "EGRO" 2025 Spain blackout seismogram
site:zenodo.org "Iberian blackout" seismic geophysical earthquake accelerometer waveform April 2025
```

Searches can miss local-language work, private operator logs, unindexed repositories and closed social platforms. The AGU abstract host was inaccessible during the search. No contact with custodians was made. A prior public report of this exact result would change the novelty assessment without changing the saved bytes.
