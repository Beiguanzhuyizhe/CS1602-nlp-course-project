param(
    [string]$Teacher = 'lin_zhouhan',
    [string]$Out = '',
    [switch]$Offline,
    [string]$Cache = 'cache/http'
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$pythonExe = Join-Path (Get-Location) '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonExe)) { throw '先按 README 使用 Python 3.11+ 建立 .venv 并安装依赖。' }
if (-not $Out) { $Out = 'runs/' + $Teacher + '_' + (Get-Date -Format 'yyyyMMdd_HHmmss') }
$runArgs = @('-m','discovery.cli','run','--spec',('configs/'+$Teacher+'.json'),'--out',$Out,'--cache',$Cache)
if ($Offline) { $runArgs += '--offline' }
& $pythonExe @runArgs
exit $LASTEXITCODE
