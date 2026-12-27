@echo off
chcp 65001 >nul
setlocal

echo ====================================================================
echo  Ankara Rail Transit Station Analysis - Local PostGIS Setup
echo ====================================================================

if not defined PG_BIN (
    if exist "C:\Program Files\PostgreSQL\16\bin\psql.exe" set "PG_BIN=C:\Program Files\PostgreSQL\16\bin"
    if exist "C:\Program Files\PostgreSQL\15\bin\psql.exe" set "PG_BIN=C:\Program Files\PostgreSQL\15\bin"
)
if not exist "%PG_BIN%\psql.exe" (
    echo [ERROR] psql.exe not found.
    pause
    exit /b 1
)

if not defined PGHOST set "PGHOST=localhost"
if not defined PGPORT set "PGPORT=5432"
if not defined PGUSER set "PGUSER=postgres"
if not defined PGDATABASE set "PGDATABASE=ankara_rail_transit"

cd /d "%~dp0"

echo [1/4] Creating database %PGDATABASE% (if not exists)...
"%PG_BIN%\psql.exe" -h %PGHOST% -p %PGPORT% -U %PGUSER% -tc "SELECT 1 FROM pg_database WHERE datname='%PGDATABASE%'" | findstr /r "1" >nul
if errorlevel 1 (
    "%PG_BIN%\psql.exe" -h %PGHOST% -p %PGPORT% -U %PGUSER% -c "CREATE DATABASE %PGDATABASE%;" || goto :err
)

echo [2/4] Applying schema (sql\schema.sql)...
"%PG_BIN%\psql.exe" -h %PGHOST% -p %PGPORT% -U %PGUSER% -d %PGDATABASE% -v ON_ERROR_STOP=1 -f "sql\schema.sql" || goto :err

echo [3/4] Loading real OSM data + generating 200+ artificial records...
python "scripts\02_load_and_generate.py" || goto :err

echo [4/4] Running 6 spatial queries & exporting QGIS GeoPackage...
"%PG_BIN%\psql.exe" -h %PGHOST% -p %PGPORT% -U %PGUSER% -d %PGDATABASE% -v ON_ERROR_STOP=1 -f "sql\queries.sql" > "sql\queries_output.txt" || goto :err
python "scripts\03_export_gpkg.py" || goto :err

echo.
echo SUCCESS! DB: %PGDATABASE% | Queries: sql\queries_output.txt | QGIS: data\ankara_rail_transit.gpkg
pause
exit /b 0

:err
echo [FAILED] Check error output above.
pause
exit /b 1
