param([ValidateRange(1,65535)][int]$Port = 8000, [string]$PgBin = 'C:\Program Files\PostgreSQL\18\bin')
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonPath = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Сначала создайте .venv и установите requirements.txt по README.md.' }
if (-not (Test-Path -LiteralPath '.env')) { throw 'Сначала создайте .env с DATABASE_URL по .env.example.' }
if ($env:DATABASE_URL -or $env:DATABASE_SCHEMA) { throw 'Обнаружены внешние переменные подключения. Для локального запуска используйте чистый терминал и .env проекта.' }
$address = "http://127.0.0.1:$Port"
$portCheck = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
$portCheck.Server.ExclusiveAddressUse = $true
try {
    $portCheck.Start()
} catch [System.Net.Sockets.SocketException] {
    if ($_.Exception.SocketErrorCode -ne [System.Net.Sockets.SocketError]::AddressAlreadyInUse) { throw }
    $health = $null
    try { $health = Invoke-RestMethod -Uri "$address/api/health" -TimeoutSec 3 } catch { }
    if ($health.status -eq 'ok' -and $health.edition -eq 'olap-django-simple' -and $health.database -eq 'available') {
        Write-Output "Программа уже запущена. Откройте $address."
    } else {
        Write-Output "Порт $Port занят другой программой или ещё запускающимся сервером."
        Write-Output 'Остановите прежний сервер через Ctrl+C в его терминале или задайте другой порт:'
        Write-Output 'powershell -ExecutionPolicy Bypass -File .\start-local.ps1 -Port 8001'
    }
    return
} finally {
    $portCheck.Stop()
}
$env:PYTHONUTF8 = '1'
$dataPath = Join-Path $PSScriptRoot '.runtime\pgdata'
$pgCtl = Join-Path $PgBin 'pg_ctl.exe'
$databaseLine = Get-Content -LiteralPath '.env' | Where-Object { $_ -match '^DATABASE_URL=' } | Select-Object -First 1
$databaseUrl = [Uri]($databaseLine -replace '^DATABASE_URL=', '').Trim().Trim('"', "'")
# Запускаем только существующую базу этого проекта.
if ($databaseUrl.Host -in @('localhost', '127.0.0.1') -and $databaseUrl.Port -gt 0 -and $databaseUrl.AbsolutePath -eq '/olap_project' -and (Test-Path -LiteralPath "$dataPath\PG_VERSION")) {
    if (-not (Test-Path -LiteralPath $pgCtl)) { throw 'Не найден PostgreSQL 18.' }
    & $pgCtl -D $dataPath status | Out-Null
    if ($LASTEXITCODE -ne 0) {
        & $pgCtl -D $dataPath -l "$PSScriptRoot\.runtime\postgres.log" -o "-h 127.0.0.1 -p $($databaseUrl.Port)" -w start
        if ($LASTEXITCODE -ne 0) { throw 'Не удалось запустить локальную базу.' }
    }
}
& $pythonPath manage.py prepare
if ($LASTEXITCODE -ne 0) { throw 'Не удалось подготовить базу данных. Проверьте PostgreSQL и DATABASE_URL.' }
Write-Output "Откройте $address. Для остановки нажмите Ctrl+C."
& $pythonPath -m uvicorn app.asgi:application --host 127.0.0.1 --port $Port
