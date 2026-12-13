$ErrorActionPreference = 'Stop'
$out = "$PSScriptRoot/../docs/discovery-global"
New-Item -ItemType Directory -Force $out | Out-Null
$line = Get-Content "$PSScriptRoot/../.env" | Where-Object { $_ -match '^\s*OPENAQ_API_KEY\s*=' } | Select-Object -First 1
if (-not $line) { throw 'Missing OPENAQ_API_KEY' }
$key = ($line -split '=',2)[1].Trim().Trim('"').Trim("'")
if (-not $key) { throw 'Empty key' }
$started = [DateTimeOffset]::UtcNow
$metrics = [System.Collections.Generic.List[object]]::new()
function Get-Pages($path, $name) {
    $rows = [System.Collections.Generic.List[object]]::new()
    for ($page=1; $page -le 1000; $page++) {
        $uri = "https://api.openaq.org/v3/${path}limit=1000&page=$page"
        $watch = [Diagnostics.Stopwatch]::StartNew()
        try { $response = Invoke-WebRequest $uri -Headers @{'X-API-Key'=$key} -TimeoutSec 60 }
        catch { throw "Request failed for $name page $page; stop and inspect status before resuming" }
        $watch.Stop()
        $body = $response.Content | ConvertFrom-Json
        if ($null -eq $body.results) { throw 'Missing results' }
        [IO.File]::WriteAllText("$out/$name-$page.json", $response.Content)
        $metrics.Add([pscustomobject]@{name=$name;page=$page;seconds=$watch.Elapsed.TotalSeconds;bytes=[Text.Encoding]::UTF8.GetByteCount($response.Content)})
        foreach ($row in $body.results) { $rows.Add($row) }
        Write-Host "$name page=$page rows=$($rows.Count)"
        if (@($body.results).Count -lt 1000) { return ,$rows.ToArray() }
        if ($page -eq 1000) { throw 'Page limit reached' }
        Start-Sleep -Seconds 2
    }
}
$locations = Get-Pages 'locations?order_by=id&sort_order=asc&' 'locations'
$latest = Get-Pages 'parameters/2/latest?' 'pm25-latest'
$ids = @($locations | Select-Object -ExpandProperty id -Unique)
if ($ids.Count -ne $locations.Count) { throw 'Duplicate location IDs; snapshot unstable' }
$sensorIds = @($latest | Select-Object -ExpandProperty sensorsId -Unique)
if ($sensorIds.Count -ne $latest.Count) { throw 'Duplicate latest sensor IDs; snapshot unstable' }
$locationsById = @{}
foreach ($location in $locations) { $locationsById[$location.id] = $location }
$fresh = @($latest | Where-Object { $_.datetime.utc -and ([DateTimeOffset]$_.datetime.utc) -ge $started.AddHours(-48) -and ([DateTimeOffset]$_.datetime.utc) -le $started })
$countries = @($locations | Group-Object { $_.country.code } | ForEach-Object {
    $code=$_.Name
    $countryFresh=@($fresh | Where-Object { $locationsById[$_.locationsId].country.code -eq $code })
    [pscustomobject]@{country=$code;locations=$_.Count;pm25_sensors=@($_.Group.sensors | Where-Object {$_.parameter.id -eq 2}).Count;fresh_pm25_sensors=$countryFresh.Count}
})
$unmatched=@($fresh | Where-Object {-not $locationsById.ContainsKey($_.locationsId)})
$result=[pscustomobject]@{started_at=$started.ToString('o');finished_at=[DateTimeOffset]::UtcNow.ToString('o');countries=$countries;locations=$locations.Count;latest_pm25_sensors=$latest.Count;fresh_pm25_sensors=$fresh.Count;unmatched_fresh_sensors=$unmatched.Count;requests=$metrics}
$result | ConvertTo-Json -Depth 10 | Set-Content -Encoding utf8 "$out/summary.json"
$result | Select-Object started_at,finished_at,locations,latest_pm25_sensors,fresh_pm25_sensors,unmatched_fresh_sensors | Format-List
