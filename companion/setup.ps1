# One-click setup: bundled Python x64, virtual environment and all three models.
# Invoked by setup.bat. No permanent changes to execution policy or PATH.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:PYTHONUTF8 = '1'
$bundle = Split-Path -Parent $PSScriptRoot
$project = $bundle
$cursor = Get-Item -LiteralPath $bundle
while ($cursor.Parent) {
    $cursor = $cursor.Parent
    if ((Test-Path -LiteralPath (Join-Path $cursor.FullName 'AGENTS.md')) -and (Test-Path -LiteralPath (Join-Path $cursor.FullName 'Upload'))) {
        $project = $cursor.FullName
        break
    }
}
$runtime = Join-Path $project 'Testing Tool\auto_korean_runtime'
New-Item -ItemType Directory -Force -Path (Join-Path $runtime 'temp'), (Join-Path $runtime 'pip-cache') | Out-Null
$env:TEMP = Join-Path $runtime 'temp'
$env:TMP = $env:TEMP
$env:PIP_CACHE_DIR = Join-Path $runtime 'pip-cache'
$env:ARGOS_CHUNK_TYPE = 'MINISBD'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:ARGOS_DEVICE_TYPE = 'cpu' 
$env:OMP_NUM_THREADS = '2'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

function Test-Python311X64 {
    param([string] $Path)
    if ([string]::IsNullOrWhiteSpace($Path) -or -not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $false }
    try {
        & $Path -c "import sys, struct; sys.exit(0 if sys.version_info[:2] == (3, 11) and struct.calcsize('P') == 8 else 1)" 2>$null
        return ($LASTEXITCODE -eq 0)
    } catch { return $false }
}

function Find-Python311 {
    # Prefer an existing compatible 64-bit interpreter. Never replace another Python version.
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) {
        try {
            $candidate = & $launcher.Source -3.11 -c "import sys; print(sys.executable)" 2>$null | Select-Object -Last 1
            if ($LASTEXITCODE -eq 0 -and (Test-Python311X64 $candidate)) { return $candidate }
        } catch {}
    }
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python311\python.exe'),
        (Join-Path $env:ProgramFiles 'Python311\python.exe'),
        'C:\Python311\python.exe'
    )
    foreach ($candidate in $candidates) {
        if (Test-Python311X64 $candidate) { return $candidate }
    }
    return $null
}

function Invoke-Checked {
    param([string] $Executable, [string[]] $Arguments, [string] $Stage)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Stage failed (exit code $LASTEXITCODE)." }
}

try {
    Start-Transcript -Path (Join-Path $runtime 'setup-latest.log') -Force | Out-Null
    if (-not [Environment]::Is64BitOperatingSystem) {
        throw "This package requires 64-bit Windows."
    }
    $venv = Join-Path $runtime 'venv'
    $venvPython = Join-Path $venv 'Scripts\python.exe'
    if (Test-Python311X64 $venvPython) {
        Write-Host '[1/5] Existing Python 3.11 x64 virtual environment found.'
    } else {
        if (Test-Path -LiteralPath $venv) {
            throw "The existing .venv is incomplete or incompatible. Check the runtime venv folder and run setup.bat again."
        }
        Write-Host '[1/5] Looking for Python 3.11 x64...'
        $python = Find-Python311
        if (-not $python) {
            $installer = Join-Path (Split-Path -Parent $PSScriptRoot) 'installers\python-3.11.9-amd64.exe'
            if (-not (Test-Path -LiteralPath $installer -PathType Leaf)) {
                throw 'Install Python 3.11 x64 before running setup from a source checkout.'
            }
            # SHA-256 of the official binary whose MD5 was cross-checked with python.org.
            $expected = '5EE42C4EEE1E6B4464BB23722F90B45303F79442DF63083F05322F1785F5FDDE'
            if ((Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash -ne $expected) {
                throw 'Bundled Python installer hash mismatch. Do not run this file.'
            }
            $signature = Get-AuthenticodeSignature -LiteralPath $installer
            if (($signature.Status -ne 'Valid') -or ($signature.SignerCertificate.Subject -notmatch 'Python Software Foundation')) {
                throw "Python installer signature could not be verified: $($signature.Status). Use a verified official Python 3.11 x64 installer."
            }
            $target = Join-Path $runtime 'Python311'
            if (Test-Path -LiteralPath (Join-Path $target 'python.exe')) {
                throw "An incompatible Python already exists at $target. Please install Python 3.11 x64 separately."
            }
            Write-Host 'Installing bundled official Python for the current user...'
            $arguments = @(
                '/passive',
                'InstallAllUsers=0',
                ('TargetDir="{0}"' -f $target),
                'Include_launcher=0',
                'Include_test=0',
                'Include_pip=1',
                'PrependPath=0',
                'Shortcuts=0',
                'AssociateFiles=0'
            )
            $proc = Start-Process -FilePath $installer -ArgumentList $arguments -WindowStyle Hidden -Wait -PassThru
            if ($proc.ExitCode -eq 3010) { throw 'Python installation requires a Windows restart. Restart and rerun setup.bat.' }
            if ($proc.ExitCode -ne 0) { throw "Python installer failed (exit code $($proc.ExitCode))." }
            $python = Join-Path $target 'python.exe'
            if (-not (Test-Python311X64 $python)) {
                $python = Find-Python311
                if (-not $python) { throw 'Python installation finished but no compatible interpreter was found.' }
            }
        } else {
            Write-Host "Using existing Python: $python"
        }
        Write-Host '[2/5] Creating isolated virtual environment...'
        Invoke-Checked $python @('-m', 'venv', $venv) 'Virtual environment creation'
    }
    if (-not (Test-Python311X64 $venvPython)) { throw 'Virtual environment verification failed.' }
    Write-Host '[3/5] Installing translation dependencies (internet required)...'
    Invoke-Checked $venvPython @('-m', 'pip', 'install', '-r', 'requirements.txt') 'Translation dependency installation'
    Write-Host '[4/5] Installing English, Chinese and Japanese translation models...'
    Invoke-Checked $venvPython @('install_models.py', '--cjk') 'Model installation and warm-up'
    $seed = Join-Path $PSScriptRoot 'reviewed_memory.jsonl'
    if (Test-Path -LiteralPath $seed -PathType Leaf) {
        Invoke-Checked $venvPython @('workflow.py', 'seed', $seed) 'Reviewed memory import'
    } else {
        Write-Host 'Optional local seed absent. Existing reviewed memory is preserved.'
    }
    Write-Host '[5/5] Verifying all three translation routes...'
    Invoke-Checked $venvPython @('bridge.py', '--check-all') 'Translation verification'
    Write-Host 'SUCCESS: EN, ZH and JA -> Korean setup completed.' -ForegroundColor Green
    exit 0
} catch {
    Write-Host "SETUP ERROR: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
} finally {
    try { Stop-Transcript | Out-Null } catch {}
}
