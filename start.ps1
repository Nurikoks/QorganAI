# QorganAI — запуск одной командой.  Двойной клик по start.bat (или в PowerShell:  .\start.ps1)
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$backend = Join-Path $root "backend"
$venv = Join-Path $backend ".venv"
$py = Join-Path $venv "Scripts\python.exe"
$envFile = Join-Path $root ".env"
$env:PYTHONIOENCODING = "utf-8"

function Stop-WithError($msg) {
    Write-Host ""
    Write-Host "ОШИБКА: $msg" -ForegroundColor Red
    Write-Host "Подробная инструкция: файл УСТАНОВКА.md в папке проекта." -ForegroundColor Yellow
    exit 1
}

Write-Host "=== QorganAI ===" -ForegroundColor Green

# 1. Файл настроек .env
if (-not (Test-Path $envFile)) {
    Copy-Item (Join-Path $root ".env.example") $envFile
    Write-Host "Создан файл .env. Впишите в него GEMINI_API_KEY (см. УСТАНОВКА.md, шаг 4)." -ForegroundColor Yellow
}
$cfg = @{}
foreach ($line in Get-Content $envFile -Encoding UTF8) {
    if ($line -match '^\s*([A-Z_]+)\s*=\s*(.*)$') { $cfg[$Matches[1]] = $Matches[2].Trim() }
}
if (-not $cfg["GEMINI_API_KEY"]) {
    Write-Host "Внимание: GEMINI_API_KEY пуст — ответы будет давать только локальная модель (медленнее и слабее)." -ForegroundColor Yellow
}

# 2. Python и библиотеки (один раз)
$marker = Join-Path $venv ".installed"
if (-not (Test-Path $marker)) {
    $sysPy = $null
    foreach ($cand in @("python", "py")) {
        try {
            $ver = & $cand -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
            if ($ver -and [version]$ver -ge [version]"3.10") { $sysPy = $cand; break }
        } catch { }
    }
    if (-not $sysPy) { Stop-WithError "Не найден Python 3.10 или новее. Установите Python с python.org и поставьте галочку «Add python.exe to PATH»." }
    Write-Host "Устанавливаю библиотеки Python (один раз, 1-3 минуты)..."
    if (-not (Test-Path $py)) { & $sysPy -m venv $venv }
    & $py -m pip install --disable-pip-version-check -q -r (Join-Path $backend "requirements.txt")
    if ($LASTEXITCODE -ne 0) { Stop-WithError "Не удалось установить библиотеки. Проверьте интернет и запустите start.bat ещё раз." }
    New-Item -ItemType File -Path $marker -Force | Out-Null
}

# 3. Ollama и модели
if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    Stop-WithError "Не найдена программа Ollama. Установите её с https://ollama.com/download и запустите start.bat снова."
}
try { $models = (ollama list) -join "`n" } catch { Stop-WithError "Ollama установлена, но не запущена. Откройте Ollama из меню «Пуск» и повторите." }
$need = @("bge-m3")  # поиск по статьям — нужен всегда
$chatModel = if ($cfg["OLLAMA_MODEL"]) { $cfg["OLLAMA_MODEL"] } else { "gemma4:e4b-it-qat" }
if ($cfg["LLM_PROVIDER"] -ne "gemini") { $need += $chatModel }  # LLM_PROVIDER=gemini — большую локальную модель не качаем
foreach ($m in $need) {
    if ($models -notmatch [regex]::Escape($m)) {
        Write-Host "Скачиваю модель $m (один раз)..."
        ollama pull $m
        if ($LASTEXITCODE -ne 0) { Stop-WithError "Не удалось скачать модель $m." }
    }
}

# 4. База законов (уже лежит в репозитории; строится заново, только если её нет)
Push-Location $backend
try {
    if (-not (Test-Path (Join-Path $root "data\index\embeddings.npy"))) {
        Write-Host "Индекс не найден — скачиваю кодексы РК с adilet.zan.kz и строю его (10-60 минут, один раз)..."
        & $py -m scripts.fetch_laws
        & $py -m scripts.build_index
    }

    # 5. Запуск
    $port = if ($cfg["PORT"]) { $cfg["PORT"] } else { "8000" }
    # адрес именно Wi-Fi/кабельного адаптера с выходом в интернет (а не виртуальных WSL/Hyper-V)
    $ip = (Get-NetIPConfiguration -ErrorAction SilentlyContinue |
        Where-Object { $_.NetAdapter.Status -eq "Up" -and $_.NetAdapter.HardwareInterface -and
            $_.IPv4Address.IPAddress -match '^(192\.168\.|10\.|172\.(1[6-9]|2\d|3[01])\.)' } |
        Sort-Object { -not $_.IPv4DefaultGateway } |
        Select-Object -First 1).IPv4Address.IPAddress
    Write-Host ""
    Write-Host "Откройте на этом компьютере:  http://localhost:$port" -ForegroundColor Cyan
    if ($ip) { Write-Host "С телефона в той же Wi-Fi сети:  http://${ip}:$port" -ForegroundColor Cyan }
    Write-Host "Остановить: закройте это окно или нажмите Ctrl+C"
    Start-Process "http://localhost:$port"
    & $py -m app.main
}
finally { Pop-Location }
