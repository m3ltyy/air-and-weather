$ErrorActionPreference = 'Stop'
$directory = "$PSScriptRoot/../docs/discovery"
$keyLine = Get-Content "$PSScriptRoot/../.env" | Where-Object { $_ -match '^\s*OPENAQ_API_KEY\s*=' } | Select-Object -First 1
if (-not $keyLine) { throw 'Missing OPENAQ_API_KEY' }
$apiKey = ($keyLine -split '=',2)[1].Trim().Trim('"').Trim("'")
$probes = @()
foreach ($country in @('KZ','UZ','KG','TJ','TM')) {
    $locations = Get-Content "$directory/$country.locations.json" -Raw | ConvertFrom-Json
    $location = $locations | Where-Object { $_.datetimeLast.utc -and $_.sensors.parameter.name -contains 'pm25' } | Sort-Object { [DateTimeOffset]$_.datetimeLast.utc } -Descending | Select-Object -First 1
    $sensor = $location.sensors | Where-Object { $_.parameter.name -eq 'pm25' } | Select-Object -First 1
    if (-not $sensor) { throw "No PM2.5 sensor in $country" }
    $end = ([DateTimeOffset]$location.datetimeLast.utc).ToUniversalTime()
    $start = $end.AddHours(-48)
    $uri = 'https://api.openaq.org/v3/sensors/{0}/hours?datetime_from={1}&datetime_to={2}&limit=100&page=1' -f $sensor.id, $start.ToString('yyyy-MM-ddTHH:mm:ssZ'), $end.ToString('yyyy-MM-ddTHH:mm:ssZ')
    try { $response = Invoke-RestMethod $uri -Headers @{'X-API-Key'=$apiKey} -TimeoutSec 30 }
    catch { throw "OpenAQ sample failed for $country; no complete probe report written" }
    if ($null -eq $response.results -or @($response.results).Count -ge 100) { throw 'Unexpected or truncated sample' }
    $timestamps = @($response.results | ForEach-Object { $_.period.datetimeFrom.utc })
    if (@($timestamps | Select-Object -Unique).Count -ne $timestamps.Count) { throw 'Duplicate hours' }
    $response | ConvertTo-Json -Depth 20 | Set-Content -Encoding utf8 "$directory/$country.hours.json"
    $probes += [pscustomobject]@{country=$country; location_id=$location.id; name=$location.name; sensor_id=$sensor.id; request=$uri; rows=@($response.results).Count; nonnull_values=@($response.results | Where-Object {$null -ne $_.value}).Count; fetched_at=[DateTimeOffset]::UtcNow.ToString('o')}
    Start-Sleep -Seconds 2
}
$weatherUri = 'https://archive-api.open-meteo.com/v1/archive?latitude=43.25&longitude=76.93&start_date=2026-11-01&end_date=2026-11-02&hourly=temperature_2m,relative_humidity_2m,precipitation,wind_speed_10m,wind_direction_10m,surface_pressure,cloud_cover&timezone=UTC&wind_speed_unit=ms&models=era5'
$weather = Invoke-RestMethod $weatherUri -TimeoutSec 30
if ($weather.hourly.time.Count -ne 48 -or $weather.utc_offset_seconds -ne 0) { throw 'Weather sample contract failed' }
foreach ($field in $weather.hourly.PSObject.Properties) { if ($field.Value.Count -ne 48) { throw 'Weather array length mismatch' } }
$weather | ConvertTo-Json -Depth 10 | Set-Content -Encoding utf8 "$directory/weather.sample.json"
[pscustomobject]@{air=$probes; weather_request=$weatherUri; weather_hours=$weather.hourly.time.Count} | ConvertTo-Json -Depth 10 | Set-Content -Encoding utf8 "$directory/probes.json"
$probes | Format-Table country, location_id, sensor_id, rows, nonnull_values
Write-Output "Weather hourly rows: $($weather.hourly.time.Count)"
