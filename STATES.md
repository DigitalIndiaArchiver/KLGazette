# State gazette sources — research matrix

Compiled Dec 2026 from: the Internet Archive `gazetteofindia` collection
(Public Resource's daily archival, incl. OCR text), the
`servantsofknowledge.in` conversions index, the sushant354/egazette
`datasrcs_info.py` series registry, and live portal probes.
Counts differ by source/date (items split differently) — verify with the IA
advancedsearch API (`identifier:<prefix>*`, `rows=0`) at instantiation time.

**Portal reality:** most state portals are unreachable from foreign/cloud IPs
(geo-blocks verified Dec 2026: TN's neighbours egazette.kerala.gov.in,
gazette.kar.nic.in, egazzete.mahaonline.gov.in, reams.rajasthan.gov.in all
timed out from this host; only compose.kerala.gov.in and the TN portal
responded). Hence the IA-first strategy in this template: the Archive already
holds the PDFs + OCR, globally accessible.

| State | IA identifier prefix(es) | Coverage | Approx. items | Portal |
|---|---|---|---|---|
| Tamil Nadu | (own portal scrape — benchmark) | 2008–2026 | 20,348 entries locally | stationeryprinting.tn.gov.in — live, redesigned 2026 |
| Kerala | in.gazette.kerala_new. + in.gazette.keralacompose. | 2007–2026 | 33,070 + 25,523 | compose.kerala.gov.in reachable |
| Karnataka | in.gazette.karnataka_new. / _d. / _eo. / _w. + in.gov.karn.gaz. | 2003–2026 | ~21,000 combined | gazette.kar.nic.in unreachable here; erajyapatra search exists |
| Maharashtra | in.gazette.maharashtra. | 2014–2026 | 22,453 (IA) | egazzete.mahaonline.gov.in unreachable here |
| Rajasthan | in.gazette.rajasthan_ordinary. / _extraordinary. | 2025–2026 (servant index) | 70,128 + 2,236 | reams.rajasthan.gov.in unreachable here |
| Andhra Pradesh | in.gazette.andhra.* (+ EO/weekly series) | 2008–2026 | ~19,000 | verify at instantiation |
| Telangana | in.gazette.telangana. | 2014–2026 | 7,357 | verify |
| Gujarat | in.gazette.gujarat. | 2025–2026 in index (older in IA?) | 23,648 (servant) | verify |
| Haryana | in.gazette.haryana. + in.gazette.haryanaarch. (1958–2017) | 1958–2026 | 14,106 + 47,693 | verify |
| Bihar | in.gov.bih.gazette. | 2008–2026 | ~20,440 (servant) | verify |
| Madhya Pradesh | in.gazette.madhya. | 2010–2026 | 8,584 | verify |
| Chhattisgarh | in.gazette.chhattisgarh.weekly. / .eo. | 2001–2026 | 6,094 + 9,193 | verify |
| Odisha | in.gazette.odisha. + govpress/egaz series | 2004–2026 | 22,693 (old series) | verify |
| Punjab | in.gazette.punjabdsa. (+ old in.gazette.punjab.) | 2007–2026 | 2,612 + 12,261 (servant series) | verify |
| Uttar Pradesh | in.gazette.uttarpradesh_* (EO/ordinary) | 2018–2026 | 3,547 + 324 | verify |
| West Bengal | in.gazette.westbengal. + wbsl. archive | 1832– (sparse in index) | 189 + archive vols | verify |
| Assam | Assam EO/Weekly series | 2016–2026 | 6,307 + 511 | verify |
| Jharkhand | in.gazette.jharkhand. | 2014–2026 | ~7,800 | verify |
| Himachal Pradesh | (in.gazette.himachal.*?) | 2010–2026 | 4,499 | verify |
| Uttarakhand | in.gazette.uttarakhand.* (daily/weekly) | 2013–2026 | 611 + 575 + 132 | verify |
| Goa | in.goa.egaz. | 1962–2026 | 9,841 (IA) / 3,790 (index) | verify |
| Meghalaya | in.gazette.meghalaya.* | 2006–2026 | 5,793 | verify |
| Mizoram | in.gazette.mizoram. | 1972–2024 | 9,704 (registry) | verify |
| Sikkim | in.gazette.sikkim.* | 1975–2026 | 11,143 | verify |
| Tripura | Tripura EO/Ordinary series | 2025–2026 | 2,667 + 14 | verify |
| Manipur | in.gazette.manipur. | 2010–2026 | 2,592 | verify |
| Puducherry | (in.gazette.puducherry.*?) | 2011–2026 | 6,141 | verify |
| Jammu & Kashmir | (in.gazette.jammuandkashmir.*?) | 2014–2026 | 634 | verify |
| Ladakh / Lakshadweep / Chandigarh / DNHDD / Arunachal | per registry | varies | 379–1,177 each | verify |
| Nagaland, Andaman & Nicobar | registry entries disabled | — | — | portals only |
| **Centre (GoI)** | in.gazette.central.w. / .e. | 1922–2026 | 39k weekly + 121k EO | egazette.gov.in (centre portal works) |

Historical bonus series: Fort St. George Gazette (1908–1943), Kerala library
archive (1903–1985), Haryana archive (1958–2017), West Bengal Secretariat
Library (1742–), CSL weekly/extraordinary (1922–2001).

## Tiers

1. **Deployed**: Tamil Nadu (portal-native), Kerala, Karnataka (IA-sourced)
2. **Next** (large IA series, verify prefix counts first): Maharashtra, Rajasthan, Telangana, Andhra Pradesh, Haryana, Gujarat
3. **Then**: the rest, roughly by IA item count; tiny/SCRIPT-heavy series last
