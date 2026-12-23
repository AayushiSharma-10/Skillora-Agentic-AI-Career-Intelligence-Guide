<#
.SYNOPSIS
Sequential Windows commands for setting up, testing, and running Skillora.

.EXAMPLE
.\RUN_PROJECT.ps1 -Action setup
.\RUN_PROJECT.ps1 -Action test
.\RUN_PROJECT.ps1 -Action start
#>

param(
    [ValidateSet(
        "setup",
        "migrate",
        "test",
        "lint",
        "build",
        "start",
        "health",
        "clean"
    )]
    [string]$Action = "start",

    [switch]$SkipFrontendInstall,
    [switch]$SkipBackendInstall
)

$ErrorActionPreference = "Stop"
$ProjectRoot = $PSScriptRoot
$BackendPath = Join-Path $ProjectRoot "backend"
$FrontendPath = Join-Path $ProjectRoot "frontend"
$BackendPython = Join-Path $BackendPath ".venv\Scripts\python.exe"
$FrontendEnv = Join-Path $FrontendPath ".env.local"

function Write-Step {
    param([string]$Message)
    Write-Host ""
    Write-Host "== $Message ==" -ForegroundColor Cyan
}

function Ensure-BackendEnvironment {
    if (-not (Test-Path $BackendPython)) {
        Write-Step "Create backend virtual environment"
        Push-Location $BackendPath
        try {
            py -3.13 -m venv .venv
        }
        catch {
            python -m venv .venv
        }
        Pop-Location
    }

    if (-not $SkipBackendInstall) {
        Write-Step "Install backend dependencies"
        Push-Location $BackendPath
        & $BackendPython -m pip install --upgrade pip
        & $BackendPython -m pip install -r requirements.txt
        Pop-Location
    }

    $BackendEnv = Join-Path $BackendPath ".env"
    $BackendEnvExample = Join-Path $BackendPath ".env.example"
    if (-not (Test-Path $BackendEnv)) {
        if (-not (Test-Path $BackendEnvExample)) {
            throw "Missing backend/.env.example"
        }
        Write-Step "Create backend/.env from example"
        Copy-Item $BackendEnvExample $BackendEnv
        Write-Warning "Update backend/.env with real local secrets before starting the backend."
    }
}

function Ensure-FrontendEnvironment {
    if (-not $SkipFrontendInstall) {
        Write-Step "Install frontend dependencies"
        Push-Location $FrontendPath
        npm ci
        Pop-Location
    }

    $FrontendEnvExample = Join-Path $FrontendPath ".env.example"
    if (-not (Test-Path $FrontendEnv) -and (Test-Path $FrontendEnvExample)) {
        Write-Step "Create frontend/.env.local from example"
        Copy-Item $FrontendEnvExample $FrontendEnv
    }
}

switch ($Action) {
    "setup" {
        Ensure-BackendEnvironment
        Ensure-FrontendEnvironment
        Write-Step "Setup complete"
        Write-Host "Next: edit backend/.env, configure PostgreSQL, then run .\RUN_PROJECT.ps1 -Action migrate"
    }

    "migrate" {
        Ensure-BackendEnvironment
        Write-Step "Apply additive database migrations"
        Push-Location $BackendPath
        & $BackendPython -m alembic upgrade head
        & $BackendPython -m alembic current
        Pop-Location
    }

    "test" {
        Ensure-BackendEnvironment
        Ensure-FrontendEnvironment
        Write-Step "Run backend test suite"
        Push-Location $BackendPath
        & $BackendPython -m pytest -q
        Pop-Location

        Write-Step "Run frontend production build"
        Push-Location $FrontendPath
        npm run build
        Pop-Location

        Write-Step "Lint changed frontend Phase 1-9 modules"
        Push-Location $FrontendPath
        npx eslint `
            src/pages/Dashboard.jsx `
            src/pages/JobSearch.jsx `
            src/pages/Upload.jsx `
            src/pages/CareerAssistant.jsx `
            src/pages/ResumeIntelligence.jsx `
            src/pages/JobIntelligence.jsx `
            src/pages/SkillGapLearning.jsx `
            src/pages/StudentMemory.jsx `
            src/pages/CareerIntelligence.jsx `
            src/App.jsx `
            src/components/AppShell.jsx
        Pop-Location
    }

    "lint" {
        Ensure-FrontendEnvironment
        Write-Step "Run full frontend lint"
        Push-Location $FrontendPath
        npm run lint
        Pop-Location
    }

    "build" {
        Ensure-FrontendEnvironment
        Write-Step "Run frontend production build"
        Push-Location $FrontendPath
        npm run build
        Pop-Location
    }

    "start" {
        Ensure-BackendEnvironment
        Ensure-FrontendEnvironment

        Write-Step "Start FastAPI backend"
        Start-Process -FilePath $BackendPython `
            -ArgumentList "-m uvicorn main:app --reload --host 127.0.0.1 --port 8000" `
            -WorkingDirectory $BackendPath

        Write-Step "Start Vite frontend"
        Start-Process -FilePath "npm.cmd" `
            -ArgumentList "run dev -- --host 127.0.0.1 --port 5173" `
            -WorkingDirectory $FrontendPath

        Write-Host ""
        Write-Host "Frontend: http://localhost:5173"
        Write-Host "Backend:  http://127.0.0.1:8000"
        Write-Host "Swagger:  http://127.0.0.1:8000/docs"
    }

    "health" {
        Write-Step "Check backend and frontend health"
        curl.exe --fail --silent --show-error "http://127.0.0.1:8000/health"
        Write-Host ""
        curl.exe --fail --silent --show-error --output NUL --write-out "Frontend HTTP %{http_code}`n" "http://127.0.0.1:5173"
    }

    "clean" {
        Write-Step "Remove generated test and build artifacts"
        $ExactDirectories = @(
            (Join-Path $BackendPath ".pytest_cache"),
            (Join-Path $BackendPath "__pycache__"),
            (Join-Path $BackendPath "tests\__pycache__"),
            (Join-Path $FrontendPath "dist"),
            (Join-Path $FrontendPath ".vite")
        )
        foreach ($Directory in $ExactDirectories) {
            if (Test-Path -LiteralPath $Directory) {
                Remove-Item -LiteralPath $Directory -Recurse -Force
            }
        }
        Get-ChildItem -LiteralPath $BackendPath -Directory -Recurse -Filter "__pycache__" |
            ForEach-Object {
                Remove-Item -LiteralPath $_.FullName -Recurse -Force
            }
        Write-Host "Generated artifacts removed."
    }
}
