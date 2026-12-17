param([string]$PgBin = 'C:\Program Files\PostgreSQL\18\bin', [ValidateRange(1,65535)][int]$Port = 55434)
$ErrorActionPreference = 'Stop'
$projectRoot = $PSScriptRoot
$runtimeDir = Join-Path $projectRoot '.runtime'
$dataDir = Join-Path $runtimeDir 'pgdata'
$envPath = Join-Path $projectRoot '.env'
if (-not (Test-Path -LiteralPath (Join-Path $PgBin 'pg_ctl.exe'))) { throw 'Проверьте путь к PostgreSQL в параметре -PgBin.' }
if (Test-Path -LiteralPath "$dataDir\PG_VERSION") {
    if (-not (Test-Path -LiteralPath $envPath)) { throw 'Нет файла .env для существующей базы. Восстановите его из копии.' }
    $saved = [Uri]((Get-Content -LiteralPath $envPath | Where-Object { $_ -match '^DATABASE_URL=' } | Select-Object -First 1) -replace '^DATABASE_URL=', '')
    if ($saved.Host -ne '127.0.0.1' -or $saved.AbsolutePath -ne '/olap_project') { throw 'Файл .env не относится к этой локальной базе.' }
    if ($PSBoundParameters.ContainsKey('Port') -and $Port -ne $saved.Port) { throw 'Порт отличается от сохранённого в .env.' }
    $Port = $saved.Port
}
New-Item -ItemType Directory -Force -Path $runtimeDir | Out-Null
if (-not (Test-Path -LiteralPath (Join-Path $dataDir 'PG_VERSION'))) {
    if (Test-Path -LiteralPath $envPath) { throw 'Найден .env. Проверьте его содержимое. Существующая конфигурация сохранена.' }
    $check = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $Port)
    try { $check.Start() } catch { throw "Порт $Port занят. Выберите другой через -Port." } finally { $check.Stop() }
    $passwordBytes = New-Object byte[] 24
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($passwordBytes)
    $localPassword = ([BitConverter]::ToString($passwordBytes)).Replace('-','').ToLowerInvariant()
    $passwordPath = Join-Path $runtimeDir 'pg-password.txt'
    [IO.File]::WriteAllText($passwordPath, $localPassword, [Text.UTF8Encoding]::new($false))
    try {
        & (Join-Path $PgBin 'initdb.exe') -D $dataDir -U olap_local -A scram-sha-256 --encoding=UTF8 --locale=C --pwfile=$passwordPath -c shared_buffers=32MB -c max_connections=30
    } finally { Remove-Item -LiteralPath $passwordPath -ErrorAction SilentlyContinue }
    if ($LASTEXITCODE -ne 0) { throw 'initdb завершился с ошибкой.' }
    [IO.File]::WriteAllText($envPath, "DATABASE_URL=postgresql://olap_local:${localPassword}@127.0.0.1:${Port}/olap_project`nMAX_UPLOAD_MB=10`n", [Text.UTF8Encoding]::new($false))
}
& (Join-Path $PgBin 'pg_ctl.exe') -D $dataDir status | Out-Null
if ($LASTEXITCODE -ne 0) {
    & (Join-Path $PgBin 'pg_ctl.exe') -D $dataDir -l (Join-Path $runtimeDir 'postgres.log') -o "-h 127.0.0.1 -p $Port" -w start
    if ($LASTEXITCODE -ne 0) { throw 'Не удалось запустить локальный сервер.' }
}
$urlLine = Get-Content -LiteralPath $envPath | Where-Object { $_.StartsWith('DATABASE_URL=') } | Select-Object -First 1
$localUri = [Uri]$urlLine.Substring(13)
$previousPassword = $env:PGPASSWORD
$env:PGPASSWORD = [Uri]::UnescapeDataString(($localUri.UserInfo -split ':',2)[1])
try {
    $exists = & (Join-Path $PgBin 'psql.exe') -X -w -h 127.0.0.1 -p $Port -U olap_local -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='olap_project'"
    if ($LASTEXITCODE -ne 0) { throw 'Проверьте порт и параметры подключения.' }
    if ($exists -ne '1') {
        & (Join-Path $PgBin 'createdb.exe') -h 127.0.0.1 -p $Port -U olap_local olap_project
        if ($LASTEXITCODE -ne 0) { throw 'Не удалось создать БД olap_project.' }
    }
} finally { $env:PGPASSWORD = $previousPassword }
Write-Output "Изолированный PostgreSQL доступен на 127.0.0.1:$Port. Системный кластер не изменялся."
