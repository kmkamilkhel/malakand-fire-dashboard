@echo off
cd /d "%~dp0"
set "ENV=%ProgramData%\miniconda3\envs\malakandfire"
if not exist "%ENV%\python.exe" set "ENV=%CONDA_PREFIX%"
set "PATH=%ENV%;%ENV%\Library\bin;%PATH%"
"%ENV%\python.exe" scripts\view_plots.py || pause
