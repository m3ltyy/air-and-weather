# City weather dashboard

Direction supplied by the user on 10 December 2026: a screenshot of The Weather Channel city page. This supersedes the earlier field-journal direction. The user requests a similar composition, city search and English throughout the site.

Design Read: a city weather and air dashboard for everyday exploration and a data engineering portfolio, with the supplied weather-portal visual language. ENERGY 2 / RHYTHM 2 / MOTION 1.

- Reference structure: narrow left navigation, city heading, large weather panel, smaller secondary information, wide observation chart and a contextual right column. At smaller widths the right column moves below the chart; navigation becomes a horizontal row.
- White page and blue active navigation come from the reference. The weather panel uses a solid muted slate-purple for readable white temperature and weather symbols, reflecting the reference's cloudy-weather panel. There is no decorative gradient or background image.
- System sans-serif fonts keep the page fast. Temperature is the focal point; supporting metrics are smaller. Coordinates, time and provenance retain their own hierarchy.
- The 16 px panel radius groups weather and chart content. Search controls use 8 px. Compact city buttons are rounded because they are alternative destinations, not data cards.
- Only the search-results overlay has a shadow, to separate a temporary layer from the page beneath it.
- Weather symbols reflect the returned WMO code and day/night. Navigation marks identify the content destination. No illustrations, photography, video, logos or ads are copied from the reference.
- Today, Air quality, 10-day forecast, Observations and About the data point to real sections. The user subsequently requested a daily forecast and the last 24 hours of air quality.
- City search uses real GeoNames identities through Open-Meteo, not guessed names derived from station labels. Search results include region and country.
- Weather is for city coordinates. Air comes from nearby measured sensors, never represented as a city-wide mean. Missing coverage is visible. Sparse observations remain individual points.
- Both light and dark themes use shared variables. Native buttons, search form, details and selects preserve keyboard interaction. No animation is needed for this data-focused page.
- All authored site text is English. Proper place names retain the source's English/local spelling where translation is unavailable. Educational repository documentation remains Russian for the user.

11 December update, explicitly requested by the user: ENERGY 3 / RHYTHM 2 / MOTION 2. The main weather panel spans the column. Forecast precedes solar and air sections; ten upright cards compare days in five columns, three on tablets and two on phones. Shared WMO-based colours encode conditions: warm ochre for sun, deep blue for rain/night, pale ice for snow, slate for cloud and grey for fog. Text and icons also identify conditions so colour is not the only signal. A selected forecast card has a visible outline, while keyboard focus is dashed.

Latest reference update: the user explicitly removed pause and refresh controls and supplied metric-card and hourly-outlook screenshots. Temperature now uses large bold Arial numerals with tight spacing, matching the reference's proportion without downloading a font. Today's Outlook follows the hero: a horizontally scrollable strip with weather icons, hourly precipitation probabilities, an actual temperature line and a raised selected-hour column. Shadows only indicate that selection and search overlays. Daily forecast remains above detailed metrics and air.

Metric cards compare available values: temperature range/bars from the hourly forecast, apparent temperature, wind compass, humidity arc, forecast UV, PM2.5, precipitation, surface pressure, cloud cover and solar times. Humidity has a real 0–100% scale. UV/pressure motifs are decorative, not invented scales or health ratings. No unavailable dew point, visibility, moon or AQI data is added.

Snow uses a deep blue current-weather panel with near/far particle layers of different sizes. Weather scenes animate briefly for at most 4.8 seconds, then become static, allowing removal of the pause control without permanent uncontrollable motion. Reduced-motion preferences disable movement. Auto-refresh has independent loading state and no longer depends on a removed button. Existing dark/light tokens and source-provenance labels remain.

12 December forecast-card refinement: retain ENERGY 3 / RHYTHM 2 / MOTION 2. A weather-coloured upper area carries the date, condition icon and a brief weather scene; an opaque theme-aware lower area protects the numeric readings. Large high/low temperatures establish the focal point, with smaller aligned precipitation and UV rows. The existing weather scenes are reused at reduced opacity and clipped to the header, never behind the numerical readings. Snow drifts in two layers, rain falls, clouds/fog drift and the sun turns gently. All motion ends within 4.8 seconds and respects reduced-motion preferences. No video assets or additional dependencies.
