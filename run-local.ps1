param(
    [switch]$UseSqlite
)

$ErrorActionPreference = "Stop"

$Root = $PSScriptRoot
$BackendDir = Join-Path $Root "backend"
$FrontendDir = Join-Path $Root "frontend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating Python virtual environment and installing backend dependencies..." -ForegroundColor Cyan
    Push-Location $BackendDir
    python -m venv .venv
    & $VenvPython -m pip install --upgrade pip
    & $VenvPython -m pip install -r requirements.txt
    Pop-Location
}

if (-not (Test-Path (Join-Path $FrontendDir "node_modules"))) {
    Write-Host "Installing frontend dependencies..." -ForegroundColor Cyan
    Push-Location $FrontendDir
    npm install
    Pop-Location
}

$env:CELERY_TASK_ALWAYS_EAGER = "True"

if ($UseSqlite) {
    $env:USE_SQLITE = "True"
    Write-Host "Using local SQLite database (-UseSqlite)." -ForegroundColor Yellow
} else {
    $env:USE_SQLITE = "False"

    # Load .env values for connection check
    $PgHost = "localhost"
    $PgPort = "5432"
    $PgDb = "inventory_db"
    $PgUser = "inventory_user"
    $PgPass = "inventory_pass"

    $DotEnvPath = Join-Path $Root ".env"
    if (Test-Path $DotEnvPath) {
        Get-Content $DotEnvPath | ForEach-Object {
            if ($_ -match '^\s*([^#][^=]+?)\s*=\s*(.*)\s*$') {
                $k = $matches[1].Trim()
                $v = $matches[2].Trim()
                if ($k -eq "POSTGRES_HOST" -and $v) { $PgHost = $v }
                if ($k -eq "POSTGRES_PORT" -and $v) { $PgPort = $v }
                if ($k -eq "POSTGRES_DB" -and $v) { $PgDb = $v }
                if ($k -eq "POSTGRES_USER" -and $v) { $PgUser = $v }
                if ($k -eq "POSTGRES_PASSWORD" -and $v) { $PgPass = $v }
            }
        }
    }

    $CheckScript = "import os, psycopg2; psycopg2.connect(dbname='$PgDb', user='$PgUser', password='$PgPass', host='$PgHost', port='$PgPort').close()"
    $PrevErrPref = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    & $VenvPython -c $CheckScript 2>$null
    $DbConnected = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $PrevErrPref

    if (-not $DbConnected) {
        Write-Host ""
        Write-Host "Local PostgreSQL database '$PgDb' (user '$PgUser') is not provisioned yet." -ForegroundColor Yellow
        $Choice = Read-Host "Press [P] to create it in local PostgreSQL now (prompts for postgres password), [S] to use SQLite instead, or [Q] to quit"
        if ($Choice -match '^[Qq]') {
            exit 1
        } elseif ($Choice -match '^[Ss]') {
            $env:USE_SQLITE = "True"
        } else {
            $PsqlCandidates = @(
                (Get-Command psql -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue),
                "C:\Program Files\PostgreSQL\18\bin\psql.exe",
                "C:\Program Files\PostgreSQL\17\bin\psql.exe",
                "C:\Program Files\PostgreSQL\16\bin\psql.exe"
            ) | Where-Object { $_ -and (Test-Path $_) }

            $PsqlExe = $PsqlCandidates | Select-Object -First 1
            if (-not $PsqlExe) {
                throw "psql.exe not found. Please install PostgreSQL CLI or create user '$PgUser' and database '$PgDb' manually."
            }

            $SqlFile = Join-Path $env:TEMP "provision_inventory_db.sql"
            $SqlContent = @"
SELECT 'CREATE USER $PgUser WITH PASSWORD ''$PgPass'' CREATEDB'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$PgUser')\gexec

SELECT 'CREATE DATABASE $PgDb OWNER $PgUser'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '$PgDb')\gexec
"@
            Set-Content -Path $SqlFile -Value $SqlContent -Encoding ASCII
            try {
                Write-Host "Connecting to PostgreSQL on ${PgHost}:${PgPort} as superuser 'postgres'..." -ForegroundColor Cyan
                & $PsqlExe -h $PgHost -p $PgPort -U postgres -v ON_ERROR_STOP=1 -f $SqlFile
                if ($LASTEXITCODE -ne 0) {
                    throw "PostgreSQL provisioning failed."
                }
            }
            finally {
                Remove-Item $SqlFile -ErrorAction SilentlyContinue
            }
        }
    } else {
        Write-Host "Connected to PostgreSQL ($PgDb @ ${PgHost}:${PgPort})." -ForegroundColor Green
    }
}

Write-Host "Running Django migrations and seeding demo data..." -ForegroundColor Cyan
Push-Location $BackendDir
& $VenvPython manage.py migrate --noinput
if ($LASTEXITCODE -ne 0) { Pop-Location; exit $LASTEXITCODE }
& $VenvPython manage.py seed_demo_data
if ($LASTEXITCODE -ne 0) { Pop-Location; exit $LASTEXITCODE }
Pop-Location

Write-Host "Starting Backend (http://127.0.0.1:8000) and Frontend (http://localhost:5173)..." -ForegroundColor Green
Write-Host "Press Ctrl+C to stop both servers." -ForegroundColor Yellow

$BackendProc = Start-Process -FilePath $VenvPython -ArgumentList "manage.py", "runserver", "127.0.0.1:8000", "--noreload" -WorkingDirectory $BackendDir -PassThru -NoNewWindow
$FrontendProc = Start-Process -FilePath "node" -ArgumentList ".\node_modules\vite\bin\vite.js", "--port", "5173" -WorkingDirectory $FrontendDir -PassThru -NoNewWindow

try {
    while (-not $BackendProc.HasExited -and -not $FrontendProc.HasExited) {
        Start-Sleep -Seconds 1
    }
}
finally {
    if ($BackendProc -and -not $BackendProc.HasExited) {
        Stop-Process -Id $BackendProc.Id -Force
    }
    if ($FrontendProc -and -not $FrontendProc.HasExited) {
        Stop-Process -Id $FrontendProc.Id -Force
    }
}
