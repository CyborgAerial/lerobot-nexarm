@echo off
REM Launch the NexArm web dashboard (stdlib HTTP server, one arm job at a time).
REM Works from any clone location and any Windows user; if Miniconda lives
REM somewhere other than %USERPROFILE%\miniconda3, set CONDA_ROOT below.
REM Pass machine settings straight through, e.g.:
REM   run_dashboard.bat --follower-port COM4 --leader-port COM5 --front-cam 1 --wrist-cam 0
REM Then open http://127.0.0.1:8000 . Ctrl+C to stop.
setlocal
cd /d "%~dp0"
set "CONDA_ROOT=%USERPROFILE%\miniconda3"
if not exist "%CONDA_ROOT%\envs\nexarm\python.exe" (
  echo NexArm conda env not found at "%CONDA_ROOT%\envs\nexarm".
  echo Edit CONDA_ROOT in this file, or follow hermes\SETUP-WINDOWS.md (SETUP-UBUNTU.md on Linux).
  pause
  exit /b 1
)
"%CONDA_ROOT%\envs\nexarm\python.exe" web\server.py --host 127.0.0.1 --port 8000 %*
pause
