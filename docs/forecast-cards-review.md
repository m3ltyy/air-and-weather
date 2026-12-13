# Forecast cards — scoped review, 12 December 2026

Direction: user requested refinement of the existing ten-day cards and weather-dependent background motion. ENERGY 3 / RHYTHM 2 / MOTION 2 retained. Weather header communicates conditions; opaque lower area keeps temperatures and metrics readable.

- PASS R-23/33/37: direct source edits; existing weather scenes reused with user-requested motion. No new assets, dependencies or navigation.
- PASS R-02/15/16/17/36/38: real forecast values, labelled High/Low, precipitation probability and maximum UV. Existing accessible labels retain Celsius units and complete dates. Null temperature shows N/A.
- PASS R-01/04/06/14/19/31: colours and icons encode weather; larger numerals prioritize temperature; repeated card layout supports comparing days. Scene opacity reduced and confined to header. Numeric area remains opaque.
- PASS R-24/26/32/35/39: all ten day buttons clicked and selected successfully; Enter selected the first day and its detail heading returned to Sat 12 Dec. Existing focus outlines retained. Decorative scenes are aria-hidden and ignore pointer events. Browser reported no JavaScript errors.
- PASS R-25/34, C-4: existing contrast-tested palette retained; lower text uses existing ink/muted/surface tokens. Desktop light screenshot and mobile dark screenshot inspected. At 320px, document width and scrollWidth were both 305px; all ten card widths and scrollWidths were both 123px. Light theme restored and viewport reset.
- PASS R-27/40: existing loading/error states retained, UI logic tests and syntax check passed, Docker build and local launch succeeded. No remote fonts/media or new blocking scripts.
- PASS motion checklist: CSS duration at most 4.8 seconds; rain 3 × 1.5 seconds, other scenes one cycle. Reduced-motion rule disables animations. IntersectionObserver activates each card when at least 15% visible; browser DOM confirmed activation of all ten cards after scrolling to forecast. No permanent motion or pause control added.

Untouched blocks: page shell, hourly outlook, current-weather hero, backend data quality and database. No new full-site audit claimed. Rain/storm scenes share existing CSS and were not observed in the live Almaty forecast during this review. Reduced-motion override inspected in source; OS preference was not changed.
