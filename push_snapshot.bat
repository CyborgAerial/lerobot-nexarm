@echo off
REM Upload the current state of this repo to the PRIVATE mirror
REM (CyborgAerial/lerobot-nexarm-snapshot). For normal pushes use plain git —
REM this clone is a fork and `git push` goes to CyborgAerial/lerobot-nexarm.
REM Snapshots the working tree (minus upstream's Git LFS test fixtures, which
REM GitHub rejects) and force-updates the mirror's main branch.
REM Pass --dry-run to build the snapshot without pushing anything.
setlocal
cd /d "%~dp0"
set "CONDA_ROOT=%USERPROFILE%\miniconda3"
if exist "%CONDA_ROOT%\envs\nexarm\python.exe" (
  set "PY=%CONDA_ROOT%\envs\nexarm\python.exe"
) else (
  set "PY=python"
)
"%PY%" push_snapshot.py %*
pause
