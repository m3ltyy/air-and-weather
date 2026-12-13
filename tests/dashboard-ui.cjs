// Run with node tests/dashboard-ui.cjs; no browser dependencies required.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

class Element {
  constructor() { this.children = []; this.attrs = {}; this.textContent = ''; this.clientWidth = 320; this.classList = {remove(){},add(){}}; }
  replaceChildren(...children) { this.children = children; this.textContent = ''; }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  append(...children) { this.children.push(...children); }
}
const elements = new Map();
const document = {
  getElementById(id) { if (!elements.has(id)) elements.set(id, new Element()); return elements.get(id); },
  createElementNS(ns) { const el = new Element(); el.namespaceURI = ns; return el; },
  createElement() { return new Element(); },
};
const context = vm.createContext({document, Intl, Date, URLSearchParams, AbortSignal, setTimeout, clearTimeout});
const source = fs.readFileSync('src/web/app.js', 'utf8');
// Load functions without page startup or event wiring.
vm.runInContext(source.slice(0, source.indexOf('let savedTheme;')), context);
vm.runInContext('drawChart([])', context);
assert.match(elements.get('chart').textContent, /No unflagged observations/);
vm.runInContext(`drawChart([{value:-1,dq_flag:'negative',measured_at:'2026-12-10T09:00:00Z'}])`, context);
assert.equal(elements.get('chart').children.length, 0);
vm.runInContext(`drawChart([{value:0,dq_flag:null,measured_at:'2026-12-10T09:00:00Z'}])`, context);
const svg = elements.get('chart').children[0];
assert.ok(svg);
assert.ok(!JSON.stringify(svg).match(/NaN|Infinity/));
assert.equal(svg.children.filter(c => c.attrs.class === 'point').length, 1);
assert.equal(vm.runInContext("freshness('2026-12-10T09:00:00Z','2026-12-10T12:00:00Z').stale", context), true);
assert.equal(vm.runInContext('condition(71)[0]', context), 'Snow');
assert.equal(vm.runInContext('condition(null)[0]', context), 'Not available');
console.log('UI logic: empty period, DQ exclusion, single zero point, age threshold passed');
vm.runInContext(`drawChart([
 {value:10,dq_flag:null,measured_at:'2026-12-10T01:00:00Z'},
 {value:20,dq_flag:null,measured_at:'2026-12-10T02:00:00Z'},
 {value:30,dq_flag:'partial coverage',measured_at:'2026-12-10T03:00:00Z'},
 {value:40,dq_flag:null,measured_at:'2026-12-10T04:00:00Z'}
],['2026-12-10T00:00:00Z','2026-12-11T00:00:00Z'])`,context);
const hourly = elements.get('chart').children[0];
assert.equal(hourly.children.filter(c=>c.attrs.class==='series').length,1);
assert.equal(hourly.children.filter(c=>c.attrs.class==='point').length,3);
assert.ok(!JSON.stringify(hourly).match(/NaN|Infinity/));
assert.equal(vm.runInContext("sunTime({sunrise:'2026-12-10T07:13:00',daylight_duration:32000},'sunrise')",context),'07:13');
assert.equal(vm.runInContext("sunTime({sunrise:null,daylight_duration:0},'sunrise')",context),'Polar night');
assert.equal(vm.runInContext("sunTime({sunset:null,daylight_duration:86400},'sunset')",context),'Midnight sun');
assert.equal(vm.runInContext('daylight(3599)',context),'1h 0m');
assert.equal(vm.runInContext('number(null)',context),'Not available');
console.log('Hourly chart gaps, local solar times, polar states and missing metrics passed');
assert.equal(vm.runInContext('weatherTheme(0,1)',context),'sun');
assert.equal(vm.runInContext('weatherTheme(0,0)',context),'night');
assert.equal(vm.runInContext('weatherTheme(63)',context),'rain');
assert.equal(vm.runInContext('weatherTheme(75)',context),'snow');
assert.equal(vm.runInContext('weatherTheme(null)',context),'unknown');
document.hidden=false; document.activeElement={tagName:'BODY'};
document.getElementById('search-panel').hidden=true;
vm.runInContext('cityLoading=false',context);
vm.runInContext('lastRefresh=1000',context);
assert.equal(vm.runInContext('autoRefreshDue(300999)',context),false);
assert.equal(vm.runInContext('autoRefreshDue(301000)',context),true);
document.hidden=true;
assert.equal(vm.runInContext('autoRefreshDue(301000)',context),false);
document.hidden=false; vm.runInContext('cityLoading=true',context);
assert.equal(vm.runInContext('autoRefreshDue(301000)',context),false);
vm.runInContext('cityLoading=false',context); document.activeElement={tagName:'INPUT'};
assert.equal(vm.runInContext('autoRefreshDue(301000)',context),false);
document.activeElement={tagName:'BODY'};
console.log('Weather themes and auto-refresh interval, visibility, overlap and input guards passed');
vm.runInContext(`let refreshCalls=0; selectCity=async()=>{refreshCalls++;lastRefresh=Date.now();};
 current={city:{id:123,name:'Test'}}; lastRefresh=Date.now()-REFRESH_MS; autoRefresh(); autoRefresh();`,context);
assert.equal(vm.runInContext('refreshCalls',context),1);
console.log('Automatic refresh calls the city loader once when due');
assert.equal(vm.runInContext('temperatureScale([{temperature_2m:null}])',context),null);
assert.equal(vm.runInContext('temperatureScale([{temperature_2m:-4},{temperature_2m:0},{temperature_2m:null}]).low',context),-4);
assert.equal(vm.runInContext('temperatureScale([{temperature_2m:-4},{temperature_2m:0}]).high',context),0);
assert.ok(!source.includes("$('refresh')"));
assert.ok(!source.includes("$('motion')"));
console.log('Hourly temperature range, missing data and removed controls passed');
(async()=>{
  vm.runInContext("get = async()=>{throw new Error('Source unavailable');}; cityRequest=3;",context);
  await vm.runInContext('loadAir24({air:{sensor_id:123}},3)',context);
  assert.match(elements.get('air24-status').textContent,/Hourly air data is unavailable/);
  assert.equal(elements.get('pm').textContent,'Not available');
  await vm.runInContext('loadForecast({city:{id:123}},3)',context);
  assert.match(elements.get('forecast-status').textContent,/Forecast unavailable/);
  await vm.runInContext('loadOutlook({city:{id:123}},3)',context);
  assert.match(elements.get('outlook-status').textContent,/Hourly forecast unavailable/);
  assert.equal(elements.get('outlook-track').textContent,'No hourly forecast loaded.');
  assert.equal(elements.get('uv').textContent,'Not available');
  elements.get('forecast-status').textContent='Current city';
  await vm.runInContext('loadForecast({city:{id:999}},2)',context);
  assert.equal(elements.get('forecast-status').textContent,'Current city');
  vm.runInContext('extrasUnavailable()',context);
  assert.equal(elements.get('sunrise').textContent,'Not available');
  console.log('Independent failures, stale response guard and initial error states passed');
  document.getElementById('period').value='24';
  vm.runInContext(`get=async()=>({stale:true,points:[{value:0,dq_flag:null,coverage_pct:100,warnings:['constant for 6+ hours'],measured_at:'2026-12-12T09:00:00Z'}],window_from:'2026-12-11T10:00:00Z',window_to:'2026-12-12T10:00:00Z',fetched_at:'2026-12-12T09:10:00Z',summary:{available_hours:1,mean:0,min:0,max:0},quality:{valid_hours:1,missing_hours:23,excluded_hours:0,warning_hours:1,stale:false}});`,context);
  await vm.runInContext('loadAir24({air:{sensor_id:123,location_id:456,distance_km:1}},3)',context);
  assert.match(elements.get('air-age').textContent,/Cached · refresh failed/);
  assert.match(elements.get('air24-status').textContent,/1\/24 valid · 23 missing/);
  assert.equal(elements.get('pm').textContent,'0');
  assert.match(elements.get('rows').children[0].children[2].textContent,/constant for 6\+ hours/);
  console.log('Stale cache label, zero readings and point-level quality warnings passed');
  vm.runInContext(`const sample={hourly_units:{...weatherUnits.hourly},hourly:{
    time:Array.from({length:24},(_,i)=>(Math.floor(Date.now()/3600000)+i)*3600),
    temperature_2m:Array(24).fill(0),weather_code:Array(24).fill(0),
    precipitation_probability:Array(24).fill(null),is_day:Array(24).fill(1)}}`,context);
  const parseHourly=()=>vm.runInContext("weatherRows(sample,'hourly')",context);
  assert.equal(parseHourly()[0].temperature_2m,0);
  vm.runInContext('sample.hourly.time[1]=sample.hourly.time[0]',context);
  assert.throws(parseHourly,/Invalid time/);
  vm.runInContext("sample.hourly_units.temperature_2m='°F'",context);
  assert.throws(parseHourly,/Weather contract/);
})().catch(error=>{console.error(error);process.exitCode=1;});
