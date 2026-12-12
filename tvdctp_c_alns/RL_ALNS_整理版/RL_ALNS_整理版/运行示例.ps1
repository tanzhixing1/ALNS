$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    python main.py solve --iterations 100
    if ($LASTEXITCODE -ne 0) { throw 'Python execution failed.' }
} finally {
    Pop-Location
}
