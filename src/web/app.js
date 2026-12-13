const $ = id => document.getElementById(id);
const nf = new Intl.NumberFormat('en-GB', {maximumFractionDigits: 1});
const text = (id, value) => { $(id).textContent = value; };
const number = value => value == null ? 'Not available' : nf.format(value);
const date = value => value ? new Intl.DateTimeFormat('en-GB', {timeZone:'UTC',day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'}).format(new Date(value)) + ' UTC' : 'Not available';
let current = null;
let cityRequest = 0;
let searchRequest = 0;
let chartPoints = [], chartWindow = null;
let selectedForecastDate = null, lastRefresh = 0;
let cityLoading = false;
const REFRESH_MS = 5 * 60 * 1000;

async function get(path, params = {}) {
  const response = await fetch(`${path}?${new URLSearchParams(params)}`, {signal: AbortSignal.timeout(30000)});
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

// The public weather endpoint can also be reached from the visitor's network.
const weatherUnits = {
  current: {time:'unixtime',interval:'seconds',temperature_2m:'°C',relative_humidity_2m:'%',precipitation:'mm',
    wind_speed_10m:'m/s',wind_direction_10m:'°',apparent_temperature:'°C',weather_code:'wmo code',surface_pressure:'hPa',cloud_cover:'%',is_day:''},
  hourly: {time:'unixtime',temperature_2m:'°C',weather_code:'wmo code',precipitation_probability:'%',is_day:''},
  daily: {time:'iso8601',weather_code:'wmo code',temperature_2m_max:'°C',temperature_2m_min:'°C',
    precipitation_probability_max:'%',precipitation_sum:'mm',wind_speed_10m_max:'m/s',sunrise:'iso8601',sunset:'iso8601',uv_index_max:'',daylight_duration:'s'}
};

function weatherRows(body,kind) {
  const count={current:1,hourly:24,daily:10}[kind], rows=Array.from({length:count},()=>({}));
  for(const [key,unit] of Object.entries(weatherUnits[kind])) {
    const values=kind==='current' ? [body.current[key]] : body[kind][key];
    if(body[kind+'_units'][key]!==unit || !Array.isArray(values) || values.length!==count) throw Error('Weather contract');
    values.forEach((v,i)=>{
      if(v===null && !['time','interval'].includes(key)) { rows[i][key]=null; return; }
      if(unit==='iso8601') {
        if(typeof v!=='string'|| !Number.isFinite(Date.parse(v))) throw Error('Invalid date');
      } else if(!Number.isFinite(v) || (unit==='%' && (v<0 || v>100)) ||
        (['mm','m/s','s'].includes(unit) && v<0) || (unit==='°' && (v<0 || v>360)) ||
        (key==='is_day' && ![0,1].includes(v)) || (key==='weather_code' && (!Number.isInteger(v)||v<0||v>99)) ||
        (key==='interval' && (!Number.isInteger(v)||v<=0)) || (key==='surface_pressure' && v<=0) ||
        (key==='uv_index_max' && v<0) || (key==='daylight_duration' && v>86400)) throw Error('Invalid weather value');
      rows[i][key]=v;
    });
  }
  rows.forEach((r,i)=>{
    if(kind==='daily') {
      if(r.time!==new Date(Date.parse(rows[0].time)+i*86400000).toISOString().slice(0,10) ||
        (r.temperature_2m_min!=null && r.temperature_2m_max!=null && r.temperature_2m_min>r.temperature_2m_max)) throw Error('Invalid day');
    } else if(!Number.isInteger(r.time) || (kind==='hourly' && (r.time%3600 || r.time!==rows[0].time+i*3600)) ||
      (i===0 && (r.time>Date.now()/1000+60 || r.time<Date.now()/1000-7200))) throw Error('Invalid time');
  });
  return rows;
}

async function directWeather(city,kind) {
  const {latitude,longitude,timezone}=city;
  const variables=Object.keys(weatherUnits[kind]).filter(k=>!['time','interval'].includes(k));
  const period=kind==='daily' ? {timezone,forecast_days:10} :
    {timezone:'UTC',timeformat:'unixtime',...(kind==='hourly' ? {forecast_hours:24} : {forecast_days:0})};
  const body=await get('https://api.open-meteo.com/v1/forecast',{latitude,longitude,[kind]:variables.join(','),wind_speed_unit:'ms',...period});
  const rows=weatherRows(body,kind);
  const missing=rows.flatMap(Object.values).filter(v=>v===null).length;
  return {timezone,fetched_at:new Date().toISOString(),quality:{warnings:missing ? [missing+' missing fields'] : []},
    ...(kind==='current' ? {current:rows[0]} : kind==='daily' ? {days:rows} : {hours:rows})};
}

function freshness(stamp, now) {
  const minutes = Math.max(0, Math.floor((new Date(now) - new Date(stamp)) / 60000));
  return {stale: minutes > 120, label: minutes < 60 ? `${minutes} min ago` : `${nf.format(minutes / 60)} hours ago`};
}

function condition(code) {
  if (code == null) return ['Not available', ''];
  if (code === 0) return ['Clear sky', 'sun'];
  if (code === 1) return ['Mainly clear', 'sun'];
  if (code === 2) return ['Partly cloudy', 'cloud'];
  if (code === 3) return ['Overcast', 'cloud'];
  if ([45,48].includes(code)) return ['Fog', 'fog'];
  if ([51,53,55].includes(code)) return ['Drizzle', 'rain'];
  if ([56,57,66,67].includes(code)) return ['Freezing rain', 'rain'];
  if ([61,63,65,80,81,82].includes(code)) return ['Rain', 'rain'];
  if ([71,73,75,77,85,86].includes(code)) return ['Snow', 'snow'];
  if ([95,96,99].includes(code)) return ['Thunderstorm', 'storm'];
  return ['Conditions unavailable', ''];
}

function weatherIcon(kind, isDay, svg = $('weather-icon')) {
  svg.replaceChildren();
  const path = d => { const p = document.createElementNS('http://www.w3.org/2000/svg','path'); p.setAttribute('d',d); svg.append(p); };
  if (!kind) return;
  if (kind === 'sun') {
    if (!isDay) path('M65 14 A26 26 0 1 0 80 54 A30 30 0 0 1 65 14');
    else {
      path('M65 40 A15 15 0 1 0 35 40 A15 15 0 1 0 65 40');
      path('M50 12 V18 M50 62 V68 M22 40 H28 M72 40 H78 M30 20 L34 24 M66 56 L70 60 M30 60 L34 56 M66 24 L70 20');
    }
  } else {
    path('M25 55 C7 55 7 32 24 30 C26 8 61 5 67 29 C91 23 99 55 77 55 Z');
    if (kind === 'rain') path('M30 64 L26 72 M50 64 L46 72 M70 64 L66 72');
    if (kind === 'snow') path('M30 63 V73 M25 68 H35 M60 63 V73 M55 68 H65');
    if (kind === 'fog') path('M18 64 H80 M28 73 H70');
    if (kind === 'storm') path('M52 56 L43 68 H54 L48 79');
  }
}

async function searchCities(event) {
  event?.preventDefault();
  const query = $('query').value.trim();
  const request = ++searchRequest;
  $('search-panel').hidden = false;
  $('results').replaceChildren();
  if (query.length < 2) { text('search-status','Enter at least two characters.'); return; }
  text('search-status','Searching cities…');
  try {
    const cities = await get('/api/cities', {q:query});
    if (request !== searchRequest) return;
    text('search-status', cities.length ? 'Choose a city. Region and country help distinguish matching names.' : 'No cities found. Try another spelling or add the country.');
    for (const city of cities) {
      const li = document.createElement('li'), button = document.createElement('button'), sub = document.createElement('small');
      button.type = 'button'; button.textContent = city.name;
      sub.textContent = [city.admin1,city.country || city.country_code].filter(Boolean).join(', ');
      button.append(sub); button.addEventListener('click', () => { $('query').value = city.name; closeSearch(); selectCity(city.id,city.name); });
      li.append(button); $('results').append(li);
    }
  } catch (_) {
    if (request === searchRequest) text('search-status','City search is unavailable. Check your connection and search again.');
  }
}

function closeSearch() { searchRequest++; $('search-panel').hidden = true; }

async function selectCity(id, label = 'city') {
  const request = ++cityRequest;
  const focusedDay = $('forecast-days').contains(document.activeElement) ? document.activeElement.dataset.date : null;
  lastRefresh = Date.now();
  $('workspace').setAttribute('aria-busy','true');
  cityLoading = true; $('period').disabled = true;
  $('status').className = '';
  text('status', `Loading ${label}…${current ? ` Showing ${current.city.name} until the update completes.` : ''}`);
  try {
    const result = await get('/api/city',{id,hours:$('period').value});
    if (!result.weather && request===cityRequest) {
      try {
        result.weather=await directWeather(result.city,'current');
        result.weather_error=null;
      } catch { /* Keep the server's unavailable state and load air independently. */ }
    }
    if (request !== cityRequest) return;
    if (current?.city.id !== result.city.id) selectedForecastDate = null;
    current = result; render(result);
    text('status', `Updated ${date(result.server_time)} · Auto-refresh every 5 minutes`);
    await Promise.all([loadForecast(result, request), loadAir24(result, request), loadOutlook(result, request)]);
    if (request === cityRequest && focusedDay && document.activeElement === document.body) {
      [...$('forecast-days').children].find(button=>button.dataset.date===focusedDay)?.focus({preventScroll:true});
    }
  } catch (_) {
    if (request !== cityRequest) return;
    $('status').className = 'error';
    text('status', `Could not load ${label}. Retrying automatically within five minutes.${current ? ` ${current.city.name} is still displayed.` : ''}`);
    if (!current) {
      text('temperature','Not available'); $('temperature').classList.add('missing'); $('temperature-unit').hidden = true;
      text('pm','Not available'); $('pm').classList.add('missing'); $('pm-unit').hidden = true;
      text('condition','Unavailable'); text('weather-age','No data'); text('air-age','No data loaded');
      text('nearby','Coverage unavailable.'); drawChart([]);
      extrasUnavailable();
    }
  } finally {
    if (request === cityRequest) {
      $('workspace').setAttribute('aria-busy','false'); cityLoading = false; $('period').disabled = !current;
    }
  }
}

async function openFeatured(name, country) {
  cityLoading = true;
  lastRefresh = Date.now();
  closeSearch();
  $('query').value = name;
  const request = ++cityRequest;
  text('status',`Finding ${name}…`);
  try {
    const results = await get('/api/cities',{q:name});
    if (request !== cityRequest) return;
    const city = results.find(c => c.country_code === country && c.name.toLowerCase() === name.toLowerCase()) || results.find(c => c.country_code === country);
    if (!city) throw new Error('City not found');
    await selectCity(city.id,city.name);
  } catch (_) {
    if (request !== cityRequest) return;
    $('status').className = 'error'; text('status',`Could not find ${name}. Try the city search or wait for the automatic retry.${current ? ` ${current.city.name} is still displayed.` : ''}`);
    if (!current) {
      text('temperature','Unavailable'); $('temperature').classList.add('missing'); $('temperature-unit').hidden = true;
      text('pm','Unavailable'); $('pm').classList.add('missing'); $('pm-unit').hidden = true;
      text('condition','Unavailable'); text('weather-age','No data'); text('air-age','No data loaded');
      text('nearby','Coverage unavailable.'); drawChart([]);
      extrasUnavailable();
    }
    $('workspace').setAttribute('aria-busy','false'); cityLoading = false; $('period').disabled = !current;
  }
}

function render(data) {
  const c = data.city;
  document.title = `${c.name} Weather & Air | City observations`;
  text('city-heading',`${c.name} Weather & Air`);
  text('city-meta',[c.name,c.admin1,c.country || c.country_code].filter((v,i,a)=>v && a.indexOf(v)===i).join(', '));
  let zone = c.timezone;
  try { text('local-time',new Intl.DateTimeFormat('en-GB',{timeZone:zone,weekday:'short',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',timeZoneName:'short'}).format(new Date(data.server_time))); }
  catch (_) { zone='UTC'; text('local-time',date(data.server_time)); }
  text('location-name',c.name); text('location-region',[c.admin1,c.country].filter(Boolean).join(', '));
  text('latitude',`${c.latitude.toFixed(4)}°`); text('longitude',`${c.longitude.toFixed(4)}°`); text('timezone',zone);
  const w = data.weather?.current;
  text('temperature',w ? number(w.temperature_2m) : 'Not available');
  $('temperature').classList.toggle('missing',w?.temperature_2m == null); $('temperature-unit').hidden = w?.temperature_2m == null;
  text('feels-like',w?.apparent_temperature == null ? 'Not available' : `${number(w.apparent_temperature)}°C`);
  text('feels-metric',withUnit(w?.apparent_temperature,'°C'));
  text('cloud-cover',withUnit(w?.cloud_cover,'%'));
  text('hero-range','');
  const [label,kind] = condition(w?.weather_code); text('condition',label); weatherIcon(kind,w?.is_day);
  $('weather-hero').dataset.weather = weatherTheme(w?.weather_code,w?.is_day);
  const stamp = w ? new Date(w.time*1000).toISOString() : null;
  text('weather-age',stamp ? freshness(stamp,data.server_time).label : 'No current data');
  text('weather-stamp',stamp ? `Model time: ${date(stamp)}` : 'Current weather model');
  const weatherWarning = data.weather_error || data.weather?.quality?.warnings?.join(' · ') || '';
  $('weather-error').hidden = !weatherWarning; text('weather-error',weatherWarning);
  text('humidity',w?.relative_humidity_2m == null ? 'Not available' : `${number(w.relative_humidity_2m)}%`);
  $('humidity-arc').setAttribute('stroke-dasharray',`${w?.relative_humidity_2m ?? 0} 100`);
  text('wind',w?.wind_speed_10m == null ? 'Not available' : `${number(w.wind_speed_10m)} m/s`);
  $('wind-needle').setAttribute('transform',`rotate(${w?.wind_direction_10m ?? 0} 90 62)`);
  $('wind-needle').setAttribute('visibility',w?.wind_direction_10m == null ? 'hidden' : 'visible');
  text('wind-direction',w?.wind_direction_10m == null ? 'Direction unavailable' : `From ${number(w.wind_direction_10m)}°`);
  text('rain-label',w ? `Precipitation / ${number(w.interval/60)} min` : 'Precipitation');
  text('rain',w?.precipitation == null ? 'Not available' : `${number(w.precipitation)} mm`);
  text('pressure',w?.surface_pressure == null ? 'Not available' : `${number(w.surface_pressure)} hPa`);
  const air = data.air;
  text('pm',air ? 'Loading…' : 'No coverage');
  $('pm').classList.add('missing'); $('pm-unit').hidden = true;
  text('air-age',air ? 'Checking hourly measurements' : 'No catalogued PM2.5 sensor within 25 km');
  $('air-age').className = 'air-status';
  text('air-source',air ? `${number(air.distance_km)} km from the city centre · Station ${air.location_id}` : 'Weather is available even where measured air-quality coverage is missing.');
  text('history-source',air ? `Sensor ${air.sensor_id} · OpenAQ hourly measurements` : 'No nearby measured air data. Try another city.');
  text('history-heading','Air quality · last 24 hours');
  text('air24-status',''); $('air-summary').hidden = true;
  renderPoints(data.points, null, data.truncated);
  $('forecast-days').replaceChildren(); $('forecast-detail').hidden = true;
  text('forecast-status','Loading forecast…');
  text('sun-zone',`Current conditions · Solar times in ${zone} · UV is the forecast daily maximum.`);
  for (const id of ['sunrise','sunset','daylight','uv']) text(id,'Loading…');
  text('outlook-status','Loading hourly forecast…');
  $('outlook-track').replaceChildren();
  $('hours-back').disabled=true; $('hours-next').disabled=true;
  $('temperature-bars').replaceChildren(); text('metric-low','Not available'); text('metric-high','Not available');
  $('nearby').replaceChildren();
  for (const s of data.nearby.slice(0,4)) {
    const li=document.createElement('li'),top=document.createElement('div'),title=document.createElement('span'),value=document.createElement('strong'),sub=document.createElement('small');
    top.className='nearby-top'; title.textContent=`Station ${s.location_id}`; value.textContent='PM2.5';
    sub.textContent=`${number(s.distance_km)} km · Sensor ${s.sensor_id}`;
    top.append(title,value);li.append(top,sub);$('nearby').append(li);
  }
  if (!data.nearby.length) { const li=document.createElement('li');li.textContent='No catalogued PM2.5 sensors in this area.';$('nearby').append(li); }
  text('nearby-note',data.nearby.length ? 'Nearest catalogued sensors. Catalogue presence does not guarantee recent measurements; the nearest sensor is checked above.' : 'Coverage depends on stations reporting to OpenAQ.');
}

function renderPoints(points, window = null, truncated = false) {
  chartPoints = points; chartWindow = window;
  drawChart(points, window);
  const clean = points.filter(p=>!p.dq_flag);
  text('air-caption','Hourly mean PM2.5, UTC. Timestamps mark the end of each hour.');
  text('air-time-label',window ? 'Hour ending' : 'Measured at');
  text('chart-note',`${clean.length} available hourly means · UTC · ${points.length-clean.length} flagged points excluded.${clean.length === 1 ? ' One point cannot show a trend.' : ''} Gaps are not filled. Lines only join consecutive hours.`);
  $('rows').replaceChildren(...points.toReversed().map(p=>{
    const tr=document.createElement('tr');
    for (const value of [date(p.measured_at),number(p.value),[p.dq_flag,...(p.warnings || [])].filter(Boolean).join(' · ') || 'No flag']) { const td=document.createElement('td'); td.textContent=value; tr.append(td); }
    return tr;
  }));
  if (!points.length) { const tr=document.createElement('tr'),td=document.createElement('td');td.colSpan=3;td.textContent='No observations for this city and time range.';tr.append(td);$('rows').append(tr); }
}

async function loadAir24(data, request) {
  if (!data.air) { text('air24-status','No nearby sensor is available for the 24-hour view.'); return; }
  text('air24-status','Loading hourly measurements from OpenAQ…');
  try {
    const result = await get('/api/air24',{sensor:data.air.sensor_id});
    if (request !== cityRequest) return;
    const latest = result.points.filter(p=>!p.dq_flag).at(-1);
    if (latest) {
      const age = freshness(latest.measured_at,new Date().toISOString());
      text('pm',number(latest.value)); $('pm').classList.remove('missing'); $('pm-unit').hidden=false;
      text('air-age',`${result.stale ? 'Cached · refresh failed' : 'Latest hourly mean'} · ${age.label}${latest.warnings?.length ? ' · Quality warning' : ''}`);
      $('air-age').className=`air-status ${age.stale || result.stale || latest.warnings?.length ? 'stale' : ''}`;
      text('air-source',`Hour ending ${date(latest.measured_at)} · ${number(data.air.distance_km)} km from the city centre · Station ${data.air.location_id}`);
    } else {
      text('pm','Not available'); text('air-age','No valid measurements in the last 24 hours');
    }
    if ($('period').value !== '24') { text('air24-status',''); return; }
    renderPoints(result.points, [result.window_from,result.window_to]);
    $('air-summary').hidden = false;
    for (const metric of ['mean','min','max']) text(`air-${metric}`,result.summary[metric] == null ? 'Not available' : `${number(result.summary[metric])} µg/m³`);
    text('air-hours',`${result.summary.available_hours} / 24`);
    text('history-source',`Sensor ${data.air.sensor_id} · Hourly means from OpenAQ`);
    const missing = 24-result.summary.available_hours;
    const q = result.quality;
    text('air24-status',`${result.stale ? 'Refresh failed. Showing the last successful response. ' : ''}${date(result.window_from)} to ${date(result.window_to)} · ${missing} ${missing===1 ? 'hour' : 'hours'} missing or excluded. Retrieved ${date(result.fetched_at)}.${q ? ` Quality: ${q.valid_hours}/24 valid · ${q.missing_hours} missing · ${q.excluded_hours} excluded · ${q.warning_hours} with warnings.${q.stale ? ' Latest valid measurement is more than two hours old or absent.' : ''} Suspected spikes and constant readings remain visible; see the table.` : ''}`);
  } catch (_) {
    if (request === cityRequest) {
      text('pm','Not available'); text('air-age','Hourly source unavailable');
      text('air24-status','Hourly air data is unavailable. Retrying automatically within five minutes.');
    }
  }
}

function extrasUnavailable() {
  text('outlook-status','Hourly forecast unavailable. Retrying automatically within five minutes.');
  text('outlook-track','No hourly forecast loaded.');
  text('forecast-status','Choose a city after the connection is restored to load its forecast.');
  text('air24-status','Hourly data cannot load until a city and nearby sensor are available.');
  for (const id of ['sunrise','sunset','daylight','uv']) text(id,'Not available');
}

const withUnit = (value, unit) => value == null ? 'Not available' : `${number(value)}${unit}`;
const dayLabel = day => new Intl.DateTimeFormat('en-GB',{timeZone:'UTC',weekday:'short',day:'numeric',month:'short'}).format(new Date(`${day}T12:00:00Z`));
const daylight = seconds => seconds == null ? 'Not available' : `${Math.floor(Math.round(seconds/60)/60)}h ${Math.round(seconds/60)%60}m`;
function sunTime(day, field) {
  if (day.daylight_duration === 0) return 'Polar night';
  if (day.daylight_duration >= 86399) return 'Midnight sun';
  return day[field] ? day[field].slice(11,16) : 'Not available';
}

function selectForecastDay(day, zone, buttons, selected) {
  selectedForecastDate = day.time;
  buttons.forEach(button=>button.setAttribute('aria-pressed',String(button===selected)));
  $('forecast-detail').hidden = false;
  text('forecast-day-heading',dayLabel(day.time));
  text('forecast-day-note',`Daily forecast · Times in ${zone} · UV is the predicted maximum`);
  const metrics = [
    ['Sunrise',sunTime(day,'sunrise')],['Sunset',sunTime(day,'sunset')],['Daylight',daylight(day.daylight_duration)],
    ['Precipitation',withUnit(day.precipitation_sum,' mm')],['Maximum wind',withUnit(day.wind_speed_10m_max,' m/s')],['Max UV index',number(day.uv_index_max)],
  ];
  $('forecast-metrics').replaceChildren(...metrics.map(([label,value])=>{
    const wrapper=document.createElement('div'),dt=document.createElement('dt'),dd=document.createElement('dd');
    dt.textContent=label; dd.textContent=value; wrapper.append(dt,dd); return wrapper;
  }));
}

let forecastSceneObserver;
async function loadForecast(data, request) {
  try {
    const result = await get('/api/forecast',{id:data.city.id}).catch(()=>directWeather(data.city,'daily'));
    if (request !== cityRequest) return;
    const today = result.days[0];
    text('hero-range',`High ${withUnit(today.temperature_2m_max,'°C')} · Low ${withUnit(today.temperature_2m_min,'°C')} · Precip. chance ${withUnit(today.precipitation_probability_max,'%')}`);
    text('sunrise',sunTime(today,'sunrise')); text('sunset',sunTime(today,'sunset'));
    text('daylight',daylight(today.daylight_duration)); text('uv',number(today.uv_index_max));
    text('forecast-status',`Open-Meteo · Retrieved ${date(result.fetched_at)} · Select a day for details.${result.quality?.warnings?.length ? ` Quality: ${result.quality.warnings.join(' · ')}.` : ''}`);
    const buttons = result.days.map((day,i)=>{
      const button=document.createElement('button'); button.type='button';button.className='forecast-row';
      button.dataset.weather=weatherTheme(day.weather_code,1);
      button.dataset.date=day.time;
      button.setAttribute('aria-pressed','false'); button.setAttribute('aria-controls','forecast-detail');
      button.setAttribute('aria-label',`${dayLabel(day.time)}: ${condition(day.weather_code)[0]}, high ${withUnit(day.temperature_2m_max,'°C')}, low ${withUnit(day.temperature_2m_min,'°C')}, precipitation chance ${withUnit(day.precipitation_probability_max,'%')}, maximum UV ${number(day.uv_index_max)}. Show details.`);
      const icon=document.createElementNS('http://www.w3.org/2000/svg','svg'); icon.setAttribute('viewBox','0 0 100 80'); icon.setAttribute('aria-hidden','true'); icon.setAttribute('width','64'); icon.setAttribute('height','52'); weatherIcon(condition(day.weather_code)[1],true,icon);
      const scene=document.createElement('span'); scene.className='weather-scene'; scene.setAttribute('aria-hidden','true');
      for (const layer of ['snow-far','snow-near']) {
        const snow=document.createElement('span'); snow.className=`snow-layer ${layer}`; scene.append(snow);
      }
      for(let n=0;n<8;n++) scene.append(document.createElement('i'));
      const heading=document.createElement('span'); heading.className='forecast-date';
      const weekday=document.createElement('strong'); weekday.textContent=i===0 ? 'Today' : dayLabel(day.time).split(' ')[0];
      const calendar=document.createElement('span'); calendar.textContent=dayLabel(day.time).split(' ').slice(1).join(' ');
      heading.append(weekday,calendar);
      const description=document.createElement('span'); description.className='forecast-condition'; description.textContent=condition(day.weather_code)[0];
      const readings=document.createElement('span'); readings.className='forecast-readings';
      const temperatures=document.createElement('span'); temperatures.className='forecast-temperatures';
      for(const [label,value] of [['High',day.temperature_2m_max],['Low',day.temperature_2m_min]]) {
        const item=document.createElement('span'),caption=document.createElement('span'),valueNode=document.createElement('strong');
        caption.className='forecast-label'; caption.textContent=label;
        valueNode.textContent=value==null ? 'N/A' : `${number(value)}°`;
        item.append(caption,valueNode); temperatures.append(item);
      }
      readings.append(temperatures);
      for(const [label,value] of [['Precipitation',withUnit(day.precipitation_probability_max,'%')],['Max UV',number(day.uv_index_max)]]) {
        const row=document.createElement('span'),caption=document.createElement('span'),valueNode=document.createElement('strong');
        row.className='forecast-stat'; caption.textContent=label; valueNode.textContent=value;
        row.append(caption,valueNode); readings.append(row);
      }
      button.append(scene,heading,icon,description,readings);
      button.addEventListener('click',()=>selectForecastDay(day,result.timezone,buttons,button));
      return button;
    });
    $('forecast-days').replaceChildren(...buttons);
    forecastSceneObserver?.disconnect();
    forecastSceneObserver=new IntersectionObserver(entries=>{
      for(const entry of entries) if(entry.isIntersecting) {
        entry.target.classList.add('scene-visible');
        forecastSceneObserver.unobserve(entry.target);
      }
    },{threshold:.15});
    buttons.forEach(button=>forecastSceneObserver.observe(button));
    const index=Math.max(0,result.days.findIndex(day=>day.time===selectedForecastDate));
    selectForecastDay(result.days[index],result.timezone,buttons,buttons[index]);
  } catch (_) {
    if (request !== cityRequest) return;
    text('forecast-status','Forecast unavailable. Current weather and air data remain separate. Retrying automatically within five minutes.');
    for (const id of ['sunrise','sunset','daylight','uv']) text(id,'Not available');
  }
}

function svgElement(tag, attrs, parent, label) {
  const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for (const [key,value] of Object.entries(attrs)) node.setAttribute(key,value);
  if (label !== undefined) node.textContent=label;
  if (parent) parent.append(node);
  return node;
}

function temperatureScale(hours) {
  const values=hours.map(h=>h.temperature_2m).filter(v=>v!=null);
  return values.length ? {low:Math.min(...values),high:Math.max(...values)} : null;
}

function renderOutlook(hours,zone,fetched) {
  const host=$('outlook-track'); host.replaceChildren();
  const range=temperatureScale(hours);
  const width=hours.length*84;
  const line=svgElement('svg',{viewBox:`0 0 ${width} 250`,width,height:250,'aria-hidden':'true',class:'outlook-line'});
  const y=value=>range ? 203-(value-range.low)/Math.max(4,range.high-range.low)*45 : 203;
  const timeLabel=stamp=>new Intl.DateTimeFormat('en-GB',{timeZone:zone,hour:'2-digit',minute:'2-digit'}).format(new Date(stamp*1000));
  const fullLabel=stamp=>new Intl.DateTimeFormat('en-GB',{timeZone:zone,day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}).format(new Date(stamp*1000));
  const baseNote=`Next 24 hours · Hourly model forecast · ${zone} · Retrieved ${date(fetched)}`;
  text('outlook-status',baseNote);
  let previous=null;
  hours.forEach((hour,i)=>{
    const x=i*84+42, value=hour.temperature_2m;
    const column=document.createElement('button'); column.type='button';column.className='outlook-hour';
    column.setAttribute('aria-pressed',String(i===0));
    const label=`${fullLabel(hour.time)}: ${withUnit(value,'°C')}, ${condition(hour.weather_code)[0]}, precipitation chance ${withUnit(hour.precipitation_probability,'%')}`;
    column.setAttribute('aria-label',label);
    const stamp=document.createElement('span'); stamp.className='hour-time';
    stamp.textContent=i===0 && Date.now()/1000>=hour.time && Date.now()/1000<hour.time+3600 ? 'Now' : timeLabel(hour.time);
    const icon=svgElement('svg',{viewBox:'0 0 100 80',width:38,height:32,'aria-hidden':'true'});
    weatherIcon(condition(hour.weather_code)[1],hour.is_day,icon);
    const chance=document.createElement('span'); chance.className='hour-chance';chance.textContent=withUnit(hour.precipitation_probability,'%');
    column.append(stamp,icon,chance);
    column.addEventListener('click',()=>{
      host.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b===column)));
      text('outlook-status',`${label} · ${zone} · Model forecast`);
    });
    host.append(column);
    if(value!=null){
      if(previous && hour.time-previous.time===3600) svgElement('line',{x1:previous.x,y1:previous.y,x2:x,y2:y(value),class:'outlook-segment'},line);
      svgElement('circle',{cx:x,cy:y(value),r:4,class:'outlook-point'},line);
      svgElement('text',{x,y:y(value)-16,'text-anchor':'middle'},line,`${number(value)}°`);
      previous={time:hour.time,x,y:y(value)};
    } else { previous=null; svgElement('text',{x,y:183,'text-anchor':'middle'},line,'N/A'); }
  });
  host.append(line); $('outlook-scroll').scrollLeft=0;
  const bars=$('temperature-bars'); bars.replaceChildren();
  text('metric-low',range ? `${number(range.low)}°` : 'Not available');
  text('metric-high',range ? `${number(range.high)}°` : 'Not available');
  if(range){
    const svg=svgElement('svg',{viewBox:'0 0 240 65',width:240,height:65},bars);
    hours.forEach((hour,i)=>{if(hour.temperature_2m!=null){const h=12+(hour.temperature_2m-range.low)/Math.max(4,range.high-range.low)*48;svgElement('rect',{x:i*10+1,y:65-h,width:7,height:h,rx:3},svg);}});
  }
  updateHourControls();
}

function updateHourControls() {
  const host=$('outlook-scroll');
  $('hours-back').disabled=host.scrollLeft<=1;
  $('hours-next').disabled=host.scrollLeft+host.clientWidth>=host.scrollWidth-1;
}
function scrollOutlook(direction) {
  const host=$('outlook-scroll');
  host.scrollBy({left:direction*host.clientWidth*.75,behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
}
async function loadOutlook(data,request) {
  try {
    const result=await get('/api/outlook',{id:data.city.id}).catch(()=>directWeather(data.city,'hourly'));
    if(request!==cityRequest)return;
    renderOutlook(result.hours,result.timezone,result.fetched_at);
    if(result.quality?.warnings?.length) text('outlook-status',`${$('outlook-status').textContent} · Quality: ${result.quality.warnings.join(' · ')}`);
  } catch (_) {
    if(request!==cityRequest)return;
    text('outlook-status','Hourly forecast unavailable. Retrying automatically within five minutes.');
    text('outlook-track','No hourly forecast loaded.');
  }
}

function drawChart(points, window = null) {
  const host=$('chart'); host.replaceChildren();
  const values=points.filter(p=>!p.dq_flag);
  if (!values.length) { host.textContent='No unflagged observations in this time range.';host.setAttribute('aria-label',host.textContent);return; }
  const width=Math.max(260,host.clientWidth || 700),height=250;
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox',`0 0 ${width} ${height}`);svg.setAttribute('aria-hidden','true');
  function node(tag,attrs,label) { const el=document.createElementNS(svg.namespaceURI,tag);for(const [k,v] of Object.entries(attrs)) el.setAttribute(k,v);if(label!==undefined)el.textContent=label;svg.append(el);return el; }
  const stamps=values.map(p=>new Date(p.measured_at).getTime());let lo=Math.min(...stamps),hi=Math.max(...stamps);
  if (window) [lo,hi] = window.map(t=>new Date(t).getTime());
  if(lo===hi){lo-=1800000;hi+=1800000;}
  const max=Math.max(1,...values.map(p=>p.value))*1.15;
  const x=t=>48+(t-lo)/(hi-lo)*(width-72),y=v=>205-v/max*175;
  for(let i=0;i<=4;i++){const v=max*i/4;node('line',{x1:48,x2:width-24,y1:y(v),y2:y(v),class:'grid'});node('text',{x:40,y:y(v)+4,'text-anchor':'end'},number(v));}
  node('text',{x:48,y:16},'µg/m³');node('line',{x1:48,x2:width-24,y1:205,y2:205,class:'axis'});
  const short=t=>new Intl.DateTimeFormat('en-GB',{timeZone:'UTC',day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'}).format(t);
  node('text',{x:48,y:235},short(lo));node('text',{x:width-24,y:235,'text-anchor':'end'},short(hi));
  if (window) values.forEach((p,i)=>{if(i && stamps[i]-stamps[i-1]===3600000) node('line',{x1:x(stamps[i-1]),y1:y(values[i-1].value),x2:x(stamps[i]),y2:y(p.value),class:'series'});});
  values.forEach((p,i)=>{const dot=node('circle',{cx:x(stamps[i]),cy:y(p.value),r:5,class:'point'});const title=document.createElementNS(svg.namespaceURI,'title');title.textContent=`${date(p.measured_at)}: ${number(p.value)} µg/m³`;dot.append(title);});
  host.append(svg);host.setAttribute('aria-label',`${values.length} PM2.5 observations from ${date(values[0].measured_at)} to ${date(values.at(-1).measured_at)}. Exact values are in the table below.`);
}

function setTheme(dark) {
  document.documentElement.dataset.theme=dark?'dark':'light';$('theme').setAttribute('aria-pressed',String(dark));text('theme',dark?'Light theme':'Dark theme');
  try{localStorage.setItem('air-theme',dark?'dark':'light');}catch(_){/* Storage may be disabled. */}
}
function weatherTheme(code,isDay=1) {
  const kind=condition(code)[1];
  return kind==='sun' && isDay===0 ? 'night' : kind || 'unknown';
}
function autoRefreshDue(now) {
  return !document.hidden && !cityLoading && $('search-panel').hidden &&
    !['INPUT','SELECT'].includes(document.activeElement?.tagName) && now-lastRefresh>=REFRESH_MS;
}
function autoRefresh() {
  if (!autoRefreshDue(Date.now())) return;
  if (current) selectCity(current.city.id,current.city.name);
  else openFeatured('Almaty','KZ');
}
let savedTheme;
try{savedTheme=localStorage.getItem('air-theme');}catch(_){/* Use the reference's light theme. */}
setTheme(savedTheme==='dark');
setInterval(autoRefresh,15000);
document.addEventListener('visibilitychange',autoRefresh);
window.addEventListener('online',autoRefresh);
$('theme').addEventListener('click',()=>setTheme(document.documentElement.dataset.theme!=='dark'));
$('city-search').addEventListener('submit',searchCities);
$('query').addEventListener('input',()=>{ if(!$('search-panel').hidden) closeSearch(); });
document.addEventListener('keydown',event=>{if(event.key==='Escape'){closeSearch();$('query').focus();}});
$('hours-back').addEventListener('click',()=>scrollOutlook(-1));
$('hours-next').addEventListener('click',()=>scrollOutlook(1));
$('outlook-scroll').addEventListener('scroll',updateHourControls,{passive:true});
$('period').addEventListener('change',()=>{if(current)selectCity(current.city.id,current.city.name);});
document.querySelectorAll('[data-city]').forEach(button=>button.addEventListener('click',()=>openFeatured(button.dataset.city,button.dataset.country)));
document.querySelectorAll('.nav-item').forEach(link=>link.addEventListener('click',()=>{
  document.querySelectorAll('.nav-item').forEach(a=>{a.classList.remove('active');a.removeAttribute('aria-current');});link.classList.add('active');link.setAttribute('aria-current','location');
}));
let resizeTimer;
window.addEventListener('resize',()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(()=>{if(current)drawChart(chartPoints,chartWindow);updateHourControls();},120);});
text('coverage','On-demand requests only. Measurements and forecasts are cached in server memory, without database writes. Restarting the server clears the cache.');
openFeatured('Almaty','KZ');
