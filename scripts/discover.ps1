param([string]$OutputDirectory = "$PSScriptRoot/../docs/discovery")
$ErrorActionPreference = 'Stop'
$keyLine = Get-Content -LiteralPath "$PSScriptRoot/../.env" | Where-Object { $_ -match '^\s*OPENAQ_API_KEY\s*=' } | Select-Object -First 1
if (-not $keyLine) { throw 'OPENAQ_API_KEY is missing in .env' }
$apiKey = ($keyLine -split '=', 2)[1].Trim().Trim('"').Trim("'")
if (-not $apiKey) { throw 'OPENAQ_API_KEY is empty' }
New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
$fetchedAt = [DateTimeOffset]::UtcNow
$requestCount = 0
$summary = @()
foreach ($country in @('KZ', 'UZ', 'KG', 'TJ', 'TM')) {
    $locations = @()
    for ($page = 1; $page -le 50; $page++) {
        $uri = "https://api.openaq.org/v3/locations?iso=$country&limit=100&page=$page&order_by=id&sort_order=asc"
        try {
            $response = Invoke-RestMethod -Uri $uri -Headers @{'X-API-Key' = $apiKey} -TimeoutSec 30
        } catch {
            $status = if ($_.Exception.Response) { [int]$_.Exception.Response.StatusCode } else { 'network error' }
            throw "OpenAQ request failed ($status), country=$country page=$page. No complete summary written."
        }
        $requestCount++
        if ($null -eq $response.results) { throw "Missing results for $country page $page" }
        $rows = @($response.results)
        foreach ($row in $rows) {
            if ($row.country.code -ne $country -or $null -eq $row.id) { throw 'Unexpected location contract' }
        }
        $locations += $rows
        if ($rows.Count -lt 100) { break }
        if ($page -eq 50) { throw 'Discovery page safety limit reached' }
        Start-Sleep -Seconds 2
    }
    $uniqueIds = @($locations | Select-Object -ExpandProperty id -Unique)
    if ($uniqueIds.Count -ne $locations.Count) { throw "Duplicate locations in $country" }
    $locations | ConvertTo-Json -Depth 20 -AsArray | Set-Content -Encoding utf8 "$OutputDirectory/$country.locations.json"
    $fresh = @($locations | Where-Object { $_.datetimeLast.utc -and ([DateTimeOffset]$_.datetimeLast.utc) -ge $fetchedAt.AddHours(-48) -and ([DateTimeOffset]$_.datetimeLast.utc) -le $fetchedAt })
    $sensors = @($locations | ForEach-Object { $_.sensors })
    $summary += [pscustomobject]@{
        country = $country
        locations = $locations.Count
        reference_locations = @($locations | Where-Object isMonitor).Count
        non_reference_locations = @($locations | Where-Object { -not $_.isMonitor }).Count
        fresh_locations_48h = $fresh.Count
        sensors_by_parameter = @($sensors | Group-Object { $_.parameter.name } | ForEach-Object { [pscustomobject]@{parameter=$_.Name; sensors=$_.Count} })
        first_measurement = ($locations.datetimeFirst.utc | Where-Object { $_ } | Sort-Object | Select-Object -First 1)
        last_measurement = ($locations.datetimeLast.utc | Where-Object { $_ } | Sort-Object | Select-Object -Last 1)
    }
    Start-Sleep -Seconds 2
}
if ($summary.Count -ne 5) { throw 'Incomplete country coverage' }
$result = [pscustomobject]@{fetched_at=$fetchedAt.ToString('o'); requests=$requestCount; countries=$summary}
$result | ConvertTo-Json -Depth 10 | Set-Content -Encoding utf8 "$OutputDirectory/summary.json"
$result | ConvertTo-Json -Depth 10
