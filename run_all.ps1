<#
.SYNOPSIS
    Build the whole F1 warehouse on the local default instance: databases, ETL, OLAP cube, checks.
.DESCRIPTION
    Drops and recreates F1_SOURCE, F1_STAGE, F1_DWH and (unless -SkipOlap) the SSAS database F1_OLAP.
    Stops if any of them already exists, unless -Force is given.
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\run_all.ps1
.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\run_all.ps1 -Force -SkipOlap
#>
param(
    [switch]$Force,
    [switch]$SkipOlap
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$server = '.'

function Invoke-SqlFile([string]$Path) {
    Write-Host "==> $(Split-Path $Path -Leaf)"
    & sqlcmd -S $server -E -b -I -f 65001 -i $Path
    if ($LASTEXITCODE -ne 0) { throw "sqlcmd failed: $Path" }
}

function Invoke-Xmla($Ssas, [string]$Path) {
    Write-Host "==> $(Split-Path $Path -Leaf)"
    $results = $Ssas.Execute([IO.File]::ReadAllText($Path))
    $errors = foreach ($r in $results) {
        $r.Messages | Where-Object { $_ -is [Microsoft.AnalysisServices.XmlaError] }
    }
    if ($errors) { throw "XMLA failed: $(($errors | ForEach-Object Description) -join '; ')" }
}

# --- Prerequisites -----------------------------------------------------------
if (-not (Get-Command sqlcmd -ErrorAction SilentlyContinue)) { throw 'sqlcmd not found.' }

$dtexec = "$env:ProgramFiles\Microsoft SQL Server\160\DTS\Binn\DTExec.exe"
if (-not (Test-Path $dtexec)) { throw "DTExec (SQL Server 2022 Integration Services) not found: $dtexec" }

$existing = & sqlcmd -S $server -E -b -h -1 -W -Q "SET NOCOUNT ON; SELECT name FROM sys.databases WHERE name IN ('F1_SOURCE','F1_STAGE','F1_DWH')"
if ($LASTEXITCODE -ne 0) { throw "Cannot connect to SQL Server '$server'." }
if ($existing -and -not $Force) {
    throw "These databases already exist and would be DROPPED: $($existing -join ', '). Re-run with -Force to overwrite."
}

if (-not $SkipOlap) {
    [void][Reflection.Assembly]::LoadWithPartialName('Microsoft.AnalysisServices')
    $ssas = New-Object Microsoft.AnalysisServices.Server
    $ssas.Connect("Data Source=$server")
    if ($ssas.ServerMode -ne 'Multidimensional') { throw 'SSAS must run in Multidimensional mode (or use -SkipOlap).' }
    if ($ssas.Databases.FindByName('F1_OLAP') -and -not $Force) {
        throw 'SSAS database F1_OLAP already exists and would be overwritten. Re-run with -Force.'
    }
}

# --- 1. Databases ------------------------------------------------------------
# BULK INSERT needs an absolute path: write a copy of the script that points at .\data\
$sourceSql = Join-Path $env:TEMP '01_create_source.sql'
$dataPath = ((Join-Path $root 'data') + '\').Replace("'", "''")
$text = [IO.File]::ReadAllText("$root\sql\setup\01_create_source.sql")
$text = $text.Replace('C:\path\to\repo\data\', $dataPath)
[IO.File]::WriteAllText($sourceSql, $text, (New-Object Text.UTF8Encoding $true))

Invoke-SqlFile $sourceSql
Invoke-SqlFile "$root\sql\setup\02_create_stage.sql"
Invoke-SqlFile "$root\sql\setup\03_create_dwh.sql"

# --- 2. ETL (same order as 0_Master.dtsx) ------------------------------------
foreach ($package in '1_Trich_xuat_Stage', '2_Nap_Dim', '3_Nap_Fact') {
    Write-Host "==> SSIS $package"
    & $dtexec /File "$root\etl\F1_ETL\$package.dtsx" /Reporting E
    if ($LASTEXITCODE -ne 0) { throw "SSIS package failed: $package (exit $LASTEXITCODE)" }
}

# --- 3. OLAP -----------------------------------------------------------------
if (-not $SkipOlap) {
    Invoke-SqlFile "$root\sql\setup\04_grant_ssas_access.sql"
    Invoke-Xmla $ssas "$root\olap\scripts\deploy.xmla"
    Invoke-Xmla $ssas "$root\olap\scripts\process.xmla"
    $ssas.Disconnect()
}

# --- 4. Checks ---------------------------------------------------------------
Invoke-SqlFile "$root\sql\tests\validate_etl.sql"
Write-Host 'Done.'
