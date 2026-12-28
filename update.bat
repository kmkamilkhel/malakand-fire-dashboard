@echo off
rem Download new FIRMS data and rebuild the dashboard.
cd /d "%~dp0"
set "ENV=%ProgramData%\miniconda3\envs\malakandfire"
if not exist "%ENV%\python.exe" set "ENV=%CONDA_PREFIX%"
set "PATH=%ENV%;%ENV%\Library\bin;%PATH%"
"%ENV%\python.exe" scripts\02_fetch_firms.py || goto end
"%ENV%\python.exe" scripts\02b_burned_area.py || goto end
"%ENV%\python.exe" scripts\03_build_data.py || goto end
start "" dashboard\index.html
:end
pause
