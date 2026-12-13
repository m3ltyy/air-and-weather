# Air Quality & Weather Dashboard

[![Live Demo](https://img.shields.io/badge/Live_Demo-2454C5?style=for-the-badge)](https://air-and-weather.onrender.com/)

The free Render instance may take about a minute to wake up after inactivity. Try searching for Almaty, Kazakhstan, to explore the forecast and nearby PM2.5 measurements.

If the server cannot retrieve weather data, the browser requests it directly from Open-Meteo using the selected city's coordinates. This fallback checks units, ranges and time alignment and reports missing fields. The additional Python quality warnings apply only to server responses. OpenAQ requests always go through the server.

A city search dashboard that pairs **measured PM2.5** from OpenAQ with **modelled weather and forecasts** from Open-Meteo. It shows where the air measurement came from, how old it is, and how many hours contributed to each daily summary.

The project began with a question about Central Asia. **If a city has a monitoring station, can we assume it has recent air quality data?** A global coverage study showed why the dashboard needs to check both station metadata and measurement availability.

![Almaty dashboard with current weather, hourly temperature outlook and nearby PM2.5 sensors](docs/screenshots/almaty.png)

*Almaty, Kazakhstan, 13 December 2026. Weather is modelled at the city centre. The nearest listed PM2.5 sensor is 0.4 km away.*

## What the data showed

In a [9 December 2026 snapshot](docs/discovery-global/summary.json), the OpenAQ catalogue contained **26,665 stations across 158 countries and territories**. The latest-measurements feed returned 9,969 PM2.5 sensors with a reading in the preceding 48 hours.

| Reconciliation result | Sensors | Treatment |
| --- | ---: | --- |
| Matched to a station in the catalogue | 9,583 | Counted towards coverage in 128 countries and territories |
| No matching station in that snapshot | 386 | Kept in the workload estimate and excluded from country totals |

The figures describe a single study. They change as stations join, stop reporting or update their metadata. The [discovery script](scripts/discover-global.ps1) and [country breakdown](docs/discovery-global/countries.csv) document the analysis. Raw paginated responses stay outside Git.

## Try the dashboard

Search for **Almaty, Kazakhstan**. The page shows current conditions, a 24-hour weather outlook and a 10-day forecast. Select any day to inspect sunrise, sunset, daylight duration, precipitation, wind and maximum UV index.

In **Air quality**, compare the sensor's distance from the city centre with the age of its latest reading. Open **View measurement table** to inspect the quality flags behind the chart. A city can have a complete weather forecast and no usable air measurements.

![Almaty PM2.5 chart in dark mode showing 23 valid hours, one missing hour and a mean of 57.2 µg/m³](docs/screenshots/air-quality.png)

*The sensor reported 23 of the 24 completed hours in this window. The chart stops at the last available reading, and the mean uses those 23 values.*

<details>
<summary>View the 10-day forecast and selected-day details</summary>

![Ten daily forecasts for Almaty with highs, lows, precipitation probabilities and UV maxima, followed by daylight and wind details for 13 December](docs/screenshots/forecast.png)

</details>

| Display | Source and interpretation |
| --- | --- |
| Current conditions | Open-Meteo model output at the city coordinates. Precipitation refers to the model interval. |
| Hourly and daily forecasts | The next 24 forecast hours and 10 local calendar days, including today. Forecast values can change on each model run. |
| Air quality | One nearby sensor's hourly mean PM2.5 concentration in µg/m³. City-wide averages and AQI scores are outside the scope of this display. |

## Architecture

```mermaid
flowchart LR
    UI["Browser dashboard"] -->|City and sensor requests| API["Python HTTP API"]
    API -->|Read-only lookup| DB[("PostgreSQL station catalogue")]
    API -->|City search and weather| OM["Open-Meteo / GeoNames"]
    API -->|PM2.5 hourly means| AQ["OpenAQ v3"]
    OM --> QA["Validation and quality checks"]
    AQ --> QA
    QA --> RAM["In-memory cache"]
    RAM -->|JSON with timestamps and warnings| UI
    CLI["Manual catalogue import"] -->|Metadata upserts| DB
```

The catalogue persists in PostgreSQL. The running dashboard keeps measurements and forecasts in process memory. A visible page requests updates every five minutes. Closing the page stops those requests. Restarting the web service clears its cache.

### From a city name to a measurement

1. **Resolve the city.** The [city service](src/cities.py) filters geocoding results to populated places. Country, region and city ID distinguish places with the same name.
2. **Match a sensor.** A parameterised SQL query calculates great-circle distance from the city centre. It selects the nearest catalogued PM2.5 sensor in the same country within 25 km, breaking ties by sensor ID. If this sensor is silent, the page reports the gap. It does not search every nearby station.
3. **Validate hourly data.** The [air loader](src/air_history.py) checks the parameter, units, timestamp alignment and uniqueness of each hourly interval. A point labelled 09:00 UTC represents the mean from 08:00 to 09:00.
4. **Report coverage.** The [quality checks](src/quality.py) separate excluded values from warnings. The browser plots consecutive valid hours and leaves gaps visible.

### Incremental refresh and failure recovery

The first air request loads the last 24 completed UTC hours. Each subsequent refresh starts two hours before the previous successful window ended, or earlier if a gap needs another check. For example, moving a complete window from 10:00 to 11:00 requests 08:00–11:00. Replacing this interval picks up corrections and withdrawals without duplicating rows.

The next request after six hours rechecks the entire window. The cache holds up to 128 sensors, reuses responses within ten-minute intervals and serialises concurrent updates for the same sensor. Forecasts refresh in full because providers can revise any future hour.

The [HTTP client](src/sources.py) makes up to three attempts for transient network errors and selected HTTP failures, including 429 and 503. It uses exponential backoff with jitter and honours `Retry-After`. A failed air refresh preserves the previous successful boundary. The page labels cached readings with the original retrieval time. With an empty cache, the affected section reports that data is unavailable.

### What counts towards a daily mean?

| Input | Decision |
| --- | --- |
| Duplicate interval, unexpected units or malformed response | Reject the update and retain the previous validated window if available |
| Missing or negative value, provider flag or coverage below 100% | Show the reason in the table and exclude the hour from the chart and statistics |
| Unknown coverage, abrupt change or six identical consecutive readings | Keep the value and attach a warning for review |
| Missing hour | Leave a gap and reduce the completeness count |

With 23 valid hours and one missing hour, the mean uses **23 values**. A measured zero still counts. A sharp rise can reflect a real pollution event, so the dashboard keeps it visible. These checks cannot establish sensor calibration or long-term drift.

## Technology stack

| Technology | Role in this project | Implementation |
| --- | --- | --- |
| Python 3.12 | Serves the local JSON API and static files with `ThreadingHTTPServer`. Uses `datetime` and `zoneinfo` for UTC windows and local forecast dates. | [API](src/dashboard.py), [forecasts](src/forecast.py) |
| PostgreSQL 16 and SQL | Stores countries, locations, parameters and sensors. Foreign keys preserve relationships. Versioned migrations record checksums. | [Migrations](sql/migrations), [catalogue import](src/ingest.py) |
| Psycopg 3 | Binds SQL parameters, reads consistent snapshots and wraps each catalogue page in a transaction. An advisory lock prevents overlapping imports. | [Database access](src/ingest.py) |
| HTTPX | Calls external APIs from the server, keeping the OpenAQ key out of browser requests. | [Source client](src/sources.py) |
| Pydantic 2 | Validates nested payloads, finite numbers, ranges and timestamps before aggregation. | [Air contracts](src/air_history.py), [weather contracts](src/weather.py) |
| Python standard library | `OrderedDict` bounds sensor cache size, `Lock` coordinates concurrent requests and `lru_cache` reuses weather and geocoding responses. | [Air cache](src/air_history.py), [city service](src/cities.py) |
| HTML, CSS, JavaScript and SVG | Renders interactive charts, keyboard-selectable forecasts, weather effects with reduced-motion support and light/dark themes. | [Frontend](src/web) |
| Docker and Docker Compose | Run Python and PostgreSQL in separate containers. A named volume retains the catalogue. Only the web port is published on localhost. | [Dockerfile](Dockerfile), [Compose](compose.yaml), [locked dependencies](requirements.lock) |
| pytest and Node.js | Exercise database transactions, API contracts, incremental updates, simulated outages and frontend behaviour. | [Test suite](tests) |
| PowerShell | Profiles source coverage and compares catalogue entries with recent sensor readings. | [Discovery scripts](scripts) |

## Deploy your own instance on Render

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/m3ltyy/air-and-weather)

The [Blueprint](render.yaml) creates a Docker web service and a private PostgreSQL 16 database in Frankfurt. Supply your own `OPENAQ_API_KEY` in Render. Render provides the internal database URL. The [hosted entry point](src/hosted.py) applies migrations and imports station metadata on first startup. Allow several minutes for the catalogue to load before checking `/healthz`.

Waitress serves the dashboard on Render's assigned port. The public API exposes city search, current weather, forecasts and hourly air measurements. Legacy warehouse endpoints are available only in the local version.

Both services request free instances. Under [Render's free plan](https://render.com/docs/free), idle web services sleep after 15 minutes and the database expires after 30 days. Plan for a persistent database before sharing a long-lived demo.

## Run locally

You need Docker Desktop with Linux containers (or Docker Engine with Compose), an internet connection and an [OpenAQ API key](https://explore.openaq.org/). Node.js is optional for the frontend checks.

From the repository root, create your local configuration once. Skip this step if you already have a working `.env`.

```powershell
Copy-Item .env.example .env
```

Set `OPENAQ_API_KEY` and a unique `POSTGRES_PASSWORD` in `.env`. Git ignores this file. The Docker build also excludes it.

For a new database, start PostgreSQL, build the application, apply the migrations and import the station catalogue.

```sh
docker compose up -d --wait db
docker compose build web
docker compose run --rm web python -m src.ingest migrate
docker compose run --rm web python -m src.ingest catalog
docker compose up -d web
```

Open [localhost:8080](http://localhost:8080). The catalogue import calls OpenAQ and can take several minutes. If a rate limit interrupts it, wait for the limit to reset and rerun the catalogue command. Completed pages are committed independently and existing catalogue rows are updated by ID.

For later starts, run `docker compose up -d --build web`. Stop the services with `docker compose down` to keep the database volume.

### Inspect the API

These local examples work after setup. Use the sensor ID returned by the city endpoint when testing a different city or catalogue snapshot.

| Request | What to inspect |
| --- | --- |
| [City search](http://localhost:8080/api/cities?q=Almaty) | City IDs, country codes and time zones |
| [Almaty](http://localhost:8080/api/city?id=1526384) | Model time, city coordinates, nearby sensors and distances |
| [Hourly air example](http://localhost:8080/api/air24?sensor=14969429) | `summary`, `quality`, `stale` and the requested interval in `update` |
| [Hourly outlook](http://localhost:8080/api/outlook?id=1526384) | 24 consecutive hourly timestamps |
| [Daily forecast](http://localhost:8080/api/forecast?id=1526384) | 10 local dates, solar times, precipitation and UV |

## Verification

```sh
docker compose run --rm web python -m pytest -q
node tests/dashboard-ui.cjs
```

The verified build passed **82 Python tests** and the JavaScript checks. PostgreSQL tests use synthetic observations with transaction rollback. [Resilience tests](tests/test_resilience.py) simulate timeouts, rate limiting, concurrent reads, late arrivals, corrections and cache eviction. [Frontend checks](tests/dashboard-ui.cjs) cover chart gaps, legitimate zero values, refresh timing and stale-response labels.

## Scope and trade-offs

The catalogue import persists metadata, source catalogue payloads and operational records. The web application reads the catalogue and keeps its rolling observations in memory. This limits storage use and makes the application dependent on upstream availability after a restart. It cannot reconstruct a long-term time series.

An earlier warehouse prototype remains in the repository for review. Its [SQL schema](sql/migrations/001_initial.sql), [manual measurement loader](src/ingest.py) and [reconciliation code](src/reconcile.py) demonstrate content hashing, staging, duplicate handling and rejected-record recovery. The commands `src.ingest latest` and `src.weather load` persist observations and are excluded from the dashboard setup. No scheduled collector or trained prediction model runs in this project.

## Data sources and further reading

- [OpenAQ](https://openaq.org/) and its contributing providers supply station metadata and air measurements. Provider-specific licences and [OpenAQ terms](https://docs.openaq.org/about/terms) apply.
- [Open-Meteo](https://open-meteo.com/en/docs) supplies modelled weather and forecasts. City search uses [Open-Meteo geocoding](https://open-meteo.com/en/docs/geocoding-api) and [GeoNames](https://www.geonames.org/). See [Open-Meteo terms](https://open-meteo.com/en/terms) and [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- Further engineering notes in Russian cover the [coverage study](docs/global-sizing.md), [quality rules and thresholds](docs/live-data-quality.md) and [technology walkthrough](docs/learning-stack.md).
