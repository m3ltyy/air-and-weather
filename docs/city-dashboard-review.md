# City dashboard: verification

## Extension: reference metrics and Today's Outlook

11 December 2026. This section supersedes earlier pause/refresh controls and the conditions strip. The latest user-supplied references establish the metric cards, large temperature typography and hourly strip. Ponytail full and Antislop during continue; no new dependencies or external graphic assets.

- Removed both requested controls and their JS listeners. Auto-refresh now uses cityLoading rather than a removed DOM button. Errors describe automatic retry.
- Added independent /api/outlook with 24 forecast hours, strict units/array alignment/hour sequence/range validation, five-minute cache and no database writes. UTC timestamps display in city-local time. Now is explicitly an hourly model forecast. Missing temperatures break the line; no invented daily comparison sentence.
- Metrics reuse existing available values. Humidity arc has a real percentage scale, wind compass uses source direction, temperature bars/range use the next 24 forecast hours. UV is daily maximum, pressure is surface pressure, PM2.5 is concentration. No dew point, visibility, moon data or AQI classification was invented.
- Snow now has near/far particle layers and a dark blue panel. Motion runs once for at most 4.8 seconds and then settles; reduced-motion CSS disables it. Browser computed style confirmed 4.8s / 1 iteration. No permanent motion needing a removed pause control.
- Docker build and 64 Python tests passed, including six new hourly-contract/request tests. Node checks passed for auto-refresh guards, removed control references, hourly ranges/nulls and independent forecast failure handling. Existing chart/error checks passed.
- Browser showed 24 real forecast hours. Clicked all 24 hour controls, exercised previous/next scrolling, Enter activation and detail copy. New metric cards inspected on desktop and both themes. Found and fixed mobile arrow-group overflow; final 320 px viewport had clientWidth=scrollWidth=305. Confirmed zero pause/refresh elements, section order, no captured JavaScript errors; restored light theme and default viewport.

Delivery gate: explicit visual direction, real data, meaningful units and provenance, no fake gauges or health categories, reserved chart space, native keyboard controls and visible focus. Existing measured palette/token contrasts retained; dark snow foreground white on #193e5a has approximately 11:1 contrast. The selected-hour shadow marks actual selection. Reduced-motion is implemented in CSS but OS-level switching, complete screen-reader use and field performance were not tested. No claim of full accessibility conformance. Earlier historical walkthroughs below describe their respective versions.

## Extension: automatic updates and weather scenes

11 December 2026. User explicitly requested auto-refresh, weather-dependent colour/motion, upright daily cards and forecast placement above solar/air. This supersedes the row-based layout and manual-page-refresh descriptions below. DESIGN.md records the new direction; Ponytail full and Antislop during applied.

- Client checks every 15 seconds for a five-minute refresh deadline. Hidden tabs, active input/search and pending city loads defer the request. Visibility/online events recheck the deadline. Selected date survives refresh; the hourly mean now updates the primary air panel. This is page polling, not warehouse scheduling.
- Forecast cards use the same condition mapping as the current-weather panel. Static forecast icons and labels accompany colour. Current weather alone moves; pause persists and reduced-motion CSS disables animation. Storm has rain without flashes. No library, external asset or runtime dependency added.
- Node self-check: condition mapping, day/night, deadline, hidden-tab/pending-load/input guards, actual automatic loader invocation and prevention of an immediate duplicate invocation all passed. Existing chart/error tests passed. Syntax check passed. Five-minute wall-clock polling and an OS-level reduced-motion setting were not exercised in the browser; logic and CSS were checked directly.
- Browser: Almaty fog and Dubai sun selected from actual source data; their background and scene changed. Pause showed animation-play-state=paused, Play resumed. All ten day buttons clicked; manual refresh retained the selected date. Primary air changed to Latest hourly mean. At 320 px, two upright columns fit with clientWidth=scrollWidth=305. Light/dark inspected, default viewport and Almaty restored, no captured console errors. Rain/snow/night mappings and styles were checked in source/tests; those current-weather states were not all encountered live.
- Measured foreground/background ratios: sun 10.76, night 13.62, cloud 7.75, rain 9.78, storm 10.94, snow 9.27, fog 8.89, unknown 8.54. Identical semantic palettes apply in both themes.

Antislop delivery gate: user-provided direction, purposeful weather colours, static readable data, native keyboard controls, pause/reduced-motion path, responsive cards and truthful model/measurement labels. Scope-specific build, self-check and click-through evidence is recorded above. No marketing claims, placeholder destinations, invented weather or asset generation. Existing limitations on full screen-reader, browser zoom and field-performance verification remain.

## Extension: hourly air and daily forecast

Completed 11 December 2026. This section supersedes the original current-only scope below. The new request explicitly authorizes the last 24 hours of air and a 10-day forecast. Ponytail full and Antislop during remain active.

- Added on-demand hourly OpenAQ means for one selected sensor; no warehouse writes. Completed UTC hours, valid-hour count, mean/min/max, gaps and table provenance are explicit. Longer periods still use stored snapshots.
- Added ten local calendar days of Open-Meteo predictions and selected-day details: sunrise, sunset, daylight, precipitation, maximum wind and maximum UV. No new runtime dependency or database migration.
- Docker build and 58 Python tests passed. New tests cover hourly boundaries, partial coverage, flags, duplicate intervals, units, non-finite values, cache reuse, summary arithmetic, aligned/consecutive forecast days, ranges, local solar times and endpoint validation.
- Node checks cover chart gaps, polar conditions, missing values, independent source failures, stale response guards and initial error states.
- Live API checks returned ten dates and actual solar/UV values for Almaty; hourly response had 23 valid hours out of 24 at inspection. Counts can change with source updates.
- Browser: clicked all ten forecast rows and verified each detail heading; Enter selected a day. Checked new navigation, all period options, table (23 rows), Almaty/Astana switch, missing nearby sensor with a working forecast, and light/dark modes. At 320 px, clientWidth and scrollWidth were both 305 px. No captured JavaScript errors. Viewport and light theme restored.

Delivery gate for this extension: existing visual direction and shared contrast tokens retained; comparison rows and selected-day edge have an explicit purpose in DESIGN.md. No invented values or new assets. Native controls, visible focus, labels, independent loading/error states and gap handling retained. Tests and the browser walkthrough supply the evidence for functional checks; external-failure branches were tested in Node, not by inducing a live provider outage. No full screen-reader, real browser zoom or field-performance claim is made. Original review and its limits remain below.

10 December 2026. Supersedes the earlier station-dashboard visual review. Ponytail full and Antislop during were applied. The user's Weather Channel screenshot supplies the visual direction; decisions are recorded in DESIGN.md.

## Implemented scope

- English city search and interface, left navigation, prominent current-weather panel, PM2.5 panel, conditions, observation chart and contextual location rail.
- City identities and coordinates from Open-Meteo/GeoNames, requested in English. Search results distinguish region and country.
- Current weather on demand, cached in memory in five-minute buckets; no historical weather request or write.
- Air readings from the warehouse: same country, within 25 km of city centre, nearest unflagged sensor reporting within 48 hours first. An older/flagged fallback is labelled. No city-wide average is implied.
- No new runtime dependencies or database migrations. Existing station API remains available.

## Automated checks

41 pytest tests passed against PostgreSQL. New coverage includes duplicate city names, exclusion of administrative areas, input validation, distance bounds, country filtering, freshness/DQ preference, no nearby readings, partial weather failure, weather units/ranges/future timestamps and absence of historical request parameters. Existing ingestion tests still pass.

The Node self-check passed for an empty chart, flagged points, a single zero-valued point, freshness labels and weather-code labels. Static scan found no Cyrillic text in authored frontend files. Place names can retain source spelling when no English form exists.

Calculated contrast ratios:

| Pair | Light | Dark |
|---|---:|---:|
| Main text / page | 14.97 | 15.72 |
| Muted text / page | 5.70 | 9.62 |
| Muted text / tinted surface | 5.27 | 7.53 |
| Control border / surface | 3.77 | 5.16 |
| Accent / surface | 6.17 | 8.26 |
| Warning / surface | 6.07 | 8.99 |

White weather-panel text: 8.54. White active-navigation text: 6.17.

## Browser walkthrough

| Control/state | Observed outcome |
|---|---|
| Initial page | Almaty weather and measured air loaded from actual sources; no local JavaScript errors |
| Search Paris | Results distinguished France, Texas, Tennessee and other regions |
| Select Paris, France | Correct city heading, coordinates and nearby air data loaded |
| Empty search result | Deliberately unmatched query showed a clear no-results message |
| Escape | Closed results and returned focus to the search input, with visible outline |
| Almaty/Astana/Bishkek shortcuts | Each loaded its city; local time changed to the city's timezone |
| Missing coverage | Astana and Bishkek showed current weather and No coverage for stored air within the search radius |
| Today/Air quality/Observations/About | Links moved to their existing sections and selected navigation changed |
| Time range | Last 24 hours, Last 7 days and Since collection began exercised; sparse data remains individual points |
| Measurement table | Click and Enter opened/closed the native disclosure |
| Refresh data | Reloaded the selected city without changing it |
| Theme | Both modes exercised on desktop and mobile |
| GeoNames attribution | Opened the real GeoNames site |
| Database failure | Database temporarily stopped; refresh reported the failure and explicitly kept the previous Almaty data labelled |

Responsive checks: default desktop, 1600 px desktop, 390 px and 320 px mobile. A narrow-card overflow was found and fixed. Final 320 px viewport: document clientWidth=305 and scrollWidth=305, including scrollbar. Navigation has its own horizontal mobile scroll area. The 1600 px layout shows the right context column beside the main data.

## Antislop Delivery Gate

### Hard gates

- R-02: no authored em-dash copy; source proper names remain source data.
- R-03: mobile overflow fixed and rechecked; controls use 44 px minimum height, navigation remains available.
- R-17/18/36/38: real API/warehouse values, no invented forecasts, statistics, people, reviews or performance claims.
- R-23: user supplied the reference and requested the city interface; no copied logo, photograph, video or ad assets. Weather symbols represent real condition codes.
- R-24/26: only implemented destinations; interaction evidence above. Existing attribution links remain real.
- R-25: contrast calculated as listed above, not estimated by eye.
- R-27: loading, empty coverage, empty search, request error and partial weather failure are handled; browser and unit-test evidence above.
- R-28: no FAQ filler.
- R-32/39: native search/button/select/details elements, labelled field, lang=en, main/header/nav/footer, visible focus, Escape handling, semantic live status; no motion or blocked zoom.
- R-33: features edited directly in source, not via a text-replacement patch script.
- R-34: both themes use shared tokens and were inspected.
- R-35: Docker build, test suite and browser walkthrough performed. No claim of full accessibility conformance.
- R-37: user reference supersedes the earlier green journal direction; Design Read and rationale recorded before implementation.
- R-40: no remote fonts, media or third-party scripts; JS defer; weather and chart areas reserve space. Prior city remains visible during updates with an explicit loading message. Field performance has not been measured.

### Purpose gate

R-01/07/10/12/13/19/22: no decorative gradients, grids, glass, glow, animation or stock illustration. The one overlay shadow separates search results from page content. R-04: weather symbols encode conditions; navigation marks identify destinations. R-06: system sans-serif reflects the reference's practical typography without a font download. R-08/09: no decorative arrow or promotional badges. R-14: large weather panel and smaller air panel express their different roles; supporting weather metrics share a compact comparison row.

### Liveliness and quality

ENERGY 2 / RHYTHM 2 / MOTION 1. Temperature is the focal point; blue selected navigation and observation dots provide the accent. A compact sidebar, large weather panel, thin conditions row, wide chart and narrow context rail give content-driven rhythm. All major decisions have reasons in DESIGN.md.

C-1..C-5 and R-05/11/15/16/20/21/29/30/31: reference-led composition, working controls, factual copy, distinct panel/control radii, purposeful blue/neutral/slate palette, light default with tested dark theme. This is an adaptation to actual data, not a copy of the reference's news, ads or forecasts.

## Limits

No public deployment, automated air collection, city-wide aggregation, weather-history storage for searched cities or geographical boundary validation was added. Station country/coordinates remain upstream metadata. Full screen-reader testing, real 200% browser zoom and field performance were not measured. Existing local-only HTTP server and database-owner credentials still need production hardening before public hosting.
