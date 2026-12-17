param([ValidateRange(1,65535)][int]$Port = 8000)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw 'Docker Desktop не найден. Установите и запустите Docker Desktop, затем откройте новое окно PowerShell.'
}
if (-not (Test-Path -LiteralPath '.env.docker')) {
    $passwordBytes = New-Object byte[] 24
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($passwordBytes)
    $dbPassword = ([BitConverter]::ToString($passwordBytes)).Replace('-','').ToLowerInvariant()
    $content = "POSTGRES_PASSWORD=$dbPassword`nAPP_PORT=$Port`nMAX_UPLOAD_MB=10`n"
    [IO.File]::WriteAllText((Join-Path $PSScriptRoot '.env.docker'), $content, [Text.UTF8Encoding]::new($false))
    Write-Output 'Создан .env.docker с индивидуальным паролем БД.'
}
& docker compose --env-file .env.docker up -d --build --wait
if ($LASTEXITCODE -ne 0) { throw 'Запуск Docker завершился с ошибкой. Проверьте docker compose --env-file .env.docker logs.' }
Write-Output 'Приложение запущено. Порт указан в .env.docker.'
