param([Parameter(Mandatory=$true)][string]$Python,[Parameter(Mandatory=$true)][string]$PublicData,[Parameter(Mandatory=$true)][string]$Output,[ValidateSet('16','17')][string]$Major='16',[string]$PgBin)
$ErrorActionPreference='Stop'
$exe=(Resolve-Path -LiteralPath $Python).Path
$dir=(Resolve-Path -LiteralPath $PublicData).Path
$target=[System.IO.Path]::GetFullPath($Output)
if(Test-Path -LiteralPath $target){throw 'Provide a new empty output path that does not exist.'}
if($Major -eq '17' -and !$PgBin){throw 'Supply a PostgreSQL 17 binary directory for this build.'}
$oldBin=$env:BENCH_PGBIN
$oldCache=$env:PYTHONDONTWRITEBYTECODE
try {
    if($PgBin){$env:BENCH_PGBIN=(Resolve-Path -LiteralPath $PgBin).Path}
    $env:PYTHONDONTWRITEBYTECODE='1'
    foreach($key in @('park','pool')){
        $expected=& $exe -c "import json,sys; print(json.load(open(sys.argv[1],encoding='utf8'))[sys.argv[2]]['source']['sha256'])" (Join-Path $PSScriptRoot 'ext16\metadata.json') $key
        if ($LASTEXITCODE -ne 0) {throw 'Could not load reference checksum.'}
        $hash=(Get-FileHash -LiteralPath (Join-Path $dir "$key.csv") -Algorithm SHA256).Hash
        if($hash -ne $expected){throw "Different $key snapshot. Compare source versions before rerunning."}
    }
    & $exe -X utf8 (Join-Path $PSScriptRoot 'external.py') $PSScriptRoot $dir $target $Major
    if ($LASTEXITCODE -ne 0){throw 'The measurement run did not complete.'}
    $cpu=Get-CimInstance -ClassName Win32_Processor | Select-Object Name,NumberOfCores,NumberOfLogicalProcessors
    $cpu | ConvertTo-Json | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $target 'processor.json')
    Write-Output 'Measurements saved locally. Nothing was uploaded.'
} finally {
    $env:BENCH_PGBIN=$oldBin
    $env:PYTHONDONTWRITEBYTECODE=$oldCache
}
