$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$Python = if ($env:PYTHON) { $env:PYTHON } else { "python" }
& $Python D/oneclick.py @args
exit $LASTEXITCODE
