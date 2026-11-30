$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$required = 'app.py','censor_engine.py','keyword_audio_detector.py','models_setup.py','vision_detector.py','screen_detector.py','risk_manager.py','bad_words.txt','bad_words_el.txt','bad_words_en.txt','bad_words_greeklish.txt','requirements-build.txt','README.md','installer.iss','app.ico'
foreach ($name in $required) { if (-not (Test-Path -LiteralPath $name)) { throw "Missing $name beside build_windows.ps1" } }
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    if (Get-Command py -ErrorAction SilentlyContinue) { & py -3 -m venv .venv }
    elseif (Get-Command python -ErrorAction SilentlyContinue) { & python -m venv .venv }
    else { throw 'Python not found. Install Python for Windows first.' }
    if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed.' }
}
& $python -m pip install --no-cache-dir -r requirements-build.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
$voskDir = & $python -c "import importlib.util, pathlib; spec=importlib.util.find_spec('vosk'); print(pathlib.Path(spec.origin).parent if spec and spec.origin else '')"
if ($LASTEXITCODE -ne 0 -or -not $voskDir -or -not (Test-Path -LiteralPath $voskDir)) { throw 'Cannot find Vosk in the build virtual environment.' }
$voskDll = Join-Path $voskDir 'libvosk.dll'
if (-not (Test-Path -LiteralPath $voskDll)) { throw "Missing Vosk DLL: $voskDll" }
Write-Host "Bundling Vosk DLL: $voskDll"

if ((Test-Path -LiteralPath 'yoloe-11l-seg.pt') -and (-not (Test-Path -LiteralPath 'yoloe_text_pe.pt'))) {
    Write-Host 'Precomputing YOLOE webcam text embeddings (yoloe_text_pe.pt)...'
    & $python -c "import torch; from vision_detector import VisionDetector; from ultralytics import YOLO; m = YOLO('yoloe-11l-seg.pt'); pe = m.get_text_pe(VisionDetector.ALL_PROMPTS); torch.save({'prompts': VisionDetector.ALL_PROMPTS, 'pe': pe}, 'yoloe_text_pe.pt')"
}

if ((Test-Path -LiteralPath 'yoloe-11l-seg.pt') -and (-not (Test-Path -LiteralPath 'yoloe_screen_pe.pt'))) {
    Write-Host 'Precomputing YOLOE screen text embeddings (yoloe_screen_pe.pt)...'
    & $python -c "import torch; from screen_detector import ScreenDetector; from ultralytics import YOLO; m = YOLO('yoloe-11l-seg.pt'); pe = m.get_text_pe(ScreenDetector.ALL_SCREEN_PROMPTS); torch.save({'prompts': ScreenDetector.ALL_SCREEN_PROMPTS, 'pe': pe}, 'yoloe_screen_pe.pt')"
}

$addDataArgs = @()
foreach ($dataFile in 'bad_words.txt','bad_words_el.txt','bad_words_en.txt','bad_words_greeklish.txt','music_whitelist.txt','app.ico','yoloe_text_pe.pt','yoloe_screen_pe.pt') {
    if (Test-Path -LiteralPath $dataFile) {
        $addDataArgs += @('--add-data', "${dataFile};.")
    }
}

& $python -m PyInstaller --clean --noconfirm --onedir --windowed --name SCM --icon "$PSScriptRoot\app.ico" --add-binary "${voskDll}:vosk" @addDataArgs --hidden-import keyword_audio_detector --hidden-import screen_detector --hidden-import risk_manager --hidden-import vision_detector --hidden-import censor_engine --hidden-import obsws_python --hidden-import mss --hidden-import cv2 --collect-all torch --collect-all torchvision --collect-all transformers --collect-all ultralytics --collect-all nudenet --collect-all clip app.py
if ($LASTEXITCODE -ne 0) { throw 'GUI build failed.' }
$bundledDll = Join-Path $PSScriptRoot 'dist\SCM\_internal\vosk\libvosk.dll'
if (-not (Test-Path -LiteralPath $bundledDll)) { throw "Bundled DLL not found: $bundledDll" }

Remove-Item -LiteralPath 'dist\SCM-Models.exe' -Force -ErrorAction SilentlyContinue
& $python -m PyInstaller --clean --noconfirm --onedir --console --name SCM-Models --icon "$PSScriptRoot\app.ico" models_setup.py
if ($LASTEXITCODE -ne 0) { throw 'Model downloader build failed.' }
Copy-Item -LiteralPath 'dist\SCM-Models\SCM-Models.exe' -Destination 'dist\SCM\SCM-Models.exe' -Force
Copy-Item -LiteralPath 'dist\SCM-Models\_internal\*' -Destination 'dist\SCM\_internal' -Recurse -Force

foreach ($dataFile in 'bad_words.txt','bad_words_el.txt','bad_words_en.txt','bad_words_greeklish.txt','music_whitelist.txt','app.ico','yoloe_text_pe.pt','yoloe_screen_pe.pt') {
    if (Test-Path -LiteralPath $dataFile) {
        Copy-Item -LiteralPath $dataFile -Destination (Join-Path 'dist\SCM' $dataFile) -Force
    }
}
if (Test-Path -LiteralPath 'yoloe-11l-seg.pt') {
    Copy-Item -LiteralPath 'yoloe-11l-seg.pt' -Destination 'dist\SCM\yoloe-11l-seg.pt' -Force
}

$v4Candidates = @(
    (Join-Path $PSScriptRoot 'keyword_lab\runs\wordfocused_xlsr_v4_context\model.pt'),
    (Join-Path $PSScriptRoot 'models\keyword_v4\model.pt')
)
$v4Checkpoint = $v4Candidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if ($v4Checkpoint) {
    $aiModelDir = Join-Path $PSScriptRoot 'dist\SCM\models\keyword_v4'
    New-Item -ItemType Directory -Force -Path $aiModelDir | Out-Null
    Copy-Item -LiteralPath $v4Checkpoint -Destination (Join-Path $aiModelDir 'model.pt') -Force
} else {
    Write-Warning 'Optional v4 AI audio checkpoint (model.pt) not found; skipping bundle.'
}

$compilerPath = $null; $compiler = Get-Command ISCC.exe -ErrorAction SilentlyContinue
if ($compiler) { $compilerPath = $compiler.Source }
if (-not $compilerPath) {
    $roots = @(${env:ProgramFiles(x86)}, $env:ProgramFiles, $env:LOCALAPPDATA)
    foreach ($root in $roots) { if (-not $root) { continue }; foreach ($suffix in @('Inno Setup 6\ISCC.exe','Inno Setup 7\ISCC.exe','Programs\Inno Setup 6\ISCC.exe','Programs\Inno Setup 7\ISCC.exe')) { $candidate = Join-Path $root $suffix; if (Test-Path -LiteralPath $candidate) { $compilerPath = $candidate; break } }; if ($compilerPath) { break } }
}
if (-not $compilerPath) { throw 'Inno Setup ISCC.exe not found. Install Inno Setup 6 or 7.' }
& $compilerPath 'installer.iss'
if ($LASTEXITCODE -ne 0) { throw 'Installer compile failed.' }
Write-Host 'Complete: release\SCM-Setup.exe and dist\SCM\SCM.exe'