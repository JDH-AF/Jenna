$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

Write-Host '=== Jenna 1.0: проверка ресурсов ===' -ForegroundColor Cyan
if (Test-Path (Join-Path $PSScriptRoot 'jenna.lock')) { Remove-Item (Join-Path $PSScriptRoot 'jenna.lock') -Force }
$required = @('Jenna.pyw', 'Jenna.spec', 'Jenna.ico', 'JennaIcon.jpg', 'LICENSE', 'persona.txt', 'aliases.json', 'character/character.json')
foreach ($item in $required) {
    if (-not (Test-Path $item)) { throw "Не найден обязательный файл: $item. Распакуй весь архив Jenna." }
}

Write-Host '=== Установка зависимостей для сборки ===' -ForegroundColor Cyan
py -m pip install --upgrade pip
py -m pip install -r requirements-build.txt

Write-Host '=== Сборка Jenna.exe (onedir) ===' -ForegroundColor Cyan
py -m PyInstaller --noconfirm --clean Jenna.spec

$release = Join-Path $PSScriptRoot 'dist/Jenna'
$exe = Join-Path $release 'Jenna.exe'
if (-not (Test-Path $exe)) { throw 'PyInstaller не создал dist/Jenna/Jenna.exe. Смотри сообщение об ошибке выше.' }

# Ресурсы приложения лежат рядом с EXE; технические DLL PyInstaller собраны в _internal.
$rootFiles = @('LICENSE', 'README.md', 'persona.txt', 'aliases.json', 'JennaIcon.jpg')
foreach ($file in $rootFiles) {
    Copy-Item (Join-Path $PSScriptRoot $file) (Join-Path $release $file) -Force
}
$characterSource = Join-Path $PSScriptRoot 'character'
$characterTarget = Join-Path $release 'character'
if (Test-Path $characterTarget) { Remove-Item $characterTarget -Recurse -Force }
Copy-Item $characterSource $characterTarget -Recurse -Force

# Модели остаются отдельными папками рядом с EXE. Пустые папки — места для файлов пользователя.
$resourceDirs = @('model', 'voice_model', 'whisper_model', 'silero', 'voices')
foreach ($dir in $resourceDirs) {
    $source = Join-Path $PSScriptRoot $dir
    $target = Join-Path $release $dir
    if (Test-Path $source) {
        if (Test-Path $target) { Remove-Item $target -Recurse -Force }
        Copy-Item $source $target -Recurse -Force
    } else {
        New-Item -ItemType Directory -Path $target -Force | Out-Null
    }
}


# Финальная очистка: lock-файлы и временные подсказки не являются ресурсами релиза.
Get-ChildItem -LiteralPath $release -Recurse -File -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -ieq 'jenna.lock' -or ($_.Name -like '*.part') -or ($_.Extension -ieq '.txt' -and $_.DirectoryName -match '[\\/](model|voice_model|whisper_model|silero|voices)([\\/]|$)') } |
    Remove-Item -Force -ErrorAction SilentlyContinue

# Для проверки автоматической загрузки High/Smart их локальные каталоги не попадают в релиз.
foreach ($tier in @('high', 'smart')) {
    $tierPath = Join-Path $release (Join-Path 'model' $tier)
    if (Test-Path $tierPath) { Remove-Item $tierPath -Recurse -Force }
}

if (-not (Test-Path (Join-Path $release 'character/character.json'))) { throw 'В сборку не попал character/character.json.' }
if (-not (Test-Path (Join-Path $release 'LICENSE'))) { throw 'В сборку не попал LICENSE.' }
Write-Host '=== Готово ===' -ForegroundColor Green
Write-Host "Запускай: $exe"
Write-Host 'Jenna.exe, _internal и ресурсные папки должны оставаться вместе.'
Write-Host 'Модели можно добавлять в одноимённые папки уже после сборки.'
