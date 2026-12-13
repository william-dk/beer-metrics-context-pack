<#
Run a DAX query against the BeerMetrics model open in Power BI Desktop and save the result as CSV.

Windows PowerShell 5.1 (powershell.exe). Power BI Desktop runs a local Analysis Services
engine for the file it has open; this script finds the engine that holds the BeerMetrics
model, runs the query with the ADOMD.NET client that ships with Power BI Desktop, and writes
UTF-8 CSV (invariant number format, empty cell = BLANK). Its last output line is JSON with
the row count and the Power BI Desktop version. Called by checks/export_powerbi.py.
#>
param(
    [string]$QueryFile,
    [string]$Query,
    [Parameter(Mandatory = $true)][string]$OutFile,
    [string]$PowerBIBin = 'C:\Program Files\Microsoft Power BI Desktop\bin'
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$null = [Reflection.Assembly]::LoadFrom((Join-Path $PowerBIBin 'Microsoft.PowerBI.AdomdClient.dll'))
$inv = [Globalization.CultureInfo]::InvariantCulture
if ($QueryFile) { $Query = [IO.File]::ReadAllText($QueryFile, [Text.Encoding]::UTF8) }
if (-not $Query) { throw 'Give -QueryFile or -Query.' }

# Each running Power BI Desktop keeps the port of its engine in a workspace folder.
$roots = @(
    (Join-Path $env:LOCALAPPDATA 'Microsoft\Power BI Desktop\AnalysisServicesWorkspaces'),
    (Join-Path $env:USERPROFILE 'Microsoft\Power BI Desktop Store App\AnalysisServicesWorkspaces')
) | Where-Object { Test-Path -LiteralPath $_ }
$found = @()
foreach ($portFile in @(Get-ChildItem -Path $roots -Recurse -Filter 'msmdsrv.port.txt' -ErrorAction SilentlyContinue)) {
    $port = (Get-Content -LiteralPath $portFile.FullName -Encoding Unicode -Raw).Trim()
    $probe = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection("Data Source=localhost:$port")
    try { $probe.Open() } catch { continue }    # folder left behind by a Desktop that has closed
    try {
        foreach ($catalog in @($probe.GetSchemaDataSet('DBSCHEMA_CATALOGS', $null).Tables[0].Rows)) {
            $probe.ChangeDatabase($catalog['CATALOG_NAME'])
            $tables = @($probe.GetSchemaDataSet('TMSCHEMA_TABLES', $null).Tables[0].Rows | ForEach-Object { $_['Name'] })
            if (($tables -contains 'Metrics') -and ($tables -contains 'fact_depletions')) {
                $found += , @($port, [string]$catalog['CATALOG_NAME'])
            }
        }
    } finally { $probe.Close() }
}
if ($found.Count -eq 0) { throw 'No BeerMetrics model is open: open semantic_model\BeerMetrics.pbip in Power BI Desktop first.' }
if ($found.Count -gt 1) { throw 'The BeerMetrics model is open in more than one Power BI Desktop window: close all but one.' }
$port = $found[0][0]
$conn = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection("Data Source=localhost:$port;Initial Catalog=$($found[0][1])")
$conn.Open()

function Format-Cell($value) {
    if ($null -eq $value -or $value -is [DBNull]) { return '' }
    if ($value -is [double] -or $value -is [single]) { return ([double]$value).ToString('R', $inv) }
    if ($value -is [decimal] -or $value -is [long] -or $value -is [int] -or $value -is [int16] -or $value -is [byte]) {
        return $value.ToString($inv)
    }
    if ($value -is [datetime]) { return $value.ToString('yyyy-MM-dd HH:mm:ss', $inv) }
    if ($value -is [bool]) { if ($value) { return 'true' } else { return 'false' } }
    return '"' + ([string]$value).Replace('"', '""') + '"'
}

try {
    $cmd = $conn.CreateCommand()
    $cmd.CommandText = 'EVALUATE ROW("rows", COUNTROWS(fact_depletions) + 0)'
    $reader = $cmd.ExecuteReader()
    $null = $reader.Read()
    $loaded = [long]$reader.GetValue(0)
    $reader.Close()
    if ($loaded -eq 0) { throw 'The BeerMetrics model has no data yet: click Refresh in Power BI Desktop, then run this again.' }

    $cmd = $conn.CreateCommand()
    $cmd.CommandText = $Query
    $reader = $cmd.ExecuteReader()
    $lines = New-Object System.Collections.Generic.List[string]
    # SUMMARIZECOLUMNS names columns "table[column]" or "[alias]": keep what is inside the brackets.
    $names = for ($i = 0; $i -lt $reader.FieldCount; $i++) { $reader.GetName($i) -replace '^.*\[(.+)\]$', '$1' }
    $lines.Add(($names | ForEach-Object { Format-Cell $_ }) -join ',')
    while ($reader.Read()) {
        $cells = for ($i = 0; $i -lt $reader.FieldCount; $i++) { Format-Cell $reader.GetValue($i) }
        $lines.Add($cells -join ',')
    }
    $reader.Close()
} finally { $conn.Close() }

[IO.File]::WriteAllText($OutFile, (($lines -join "`n") + "`n"), (New-Object System.Text.UTF8Encoding($false)))
$version = (Get-Item -LiteralPath (Join-Path $PowerBIBin 'PBIDesktop.exe')).VersionInfo.ProductVersion
[pscustomobject]@{ rows = $lines.Count - 1; port = [int]$port; power_bi_version = $version } | ConvertTo-Json -Compress
