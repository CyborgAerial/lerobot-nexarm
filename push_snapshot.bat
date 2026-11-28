@echo off
REM Upload the current state of this repo to the PRIVATE mirror
REM (CyborgAerial/lerobot-nexarm-snapshot). For normal pushes use plain git —
REM this clone is a fork and `git push` goes to CyborgAerial/lerobot-nexarm.
REM Snapshots the working tree (minus upstream's Git LFS test fixtures, which
REM GitHub rejects) and force-updates the mirror's main branch.
REM Pass --dry-run to build the snapshot without pushing anything.
cd /d C:\Users\bon3z\lerobot-nexarm
call C:\Users\bon3z\miniconda3\Scripts\activate.bat nexarm
python push_snapshot.py %*
pause
