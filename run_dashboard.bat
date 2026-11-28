@echo off
REM Launch the NexArm web dashboard (stdlib HTTP server, no extra deps).
REM Open http://127.0.0.1:8000 in a browser afterwards. Ctrl+C to stop.
cd /d C:\Users\bon3z\lerobot-nexarm
C:\Users\bon3z\miniconda3\Scripts\activate.bat nexarm
python web/server.py --host 127.0.0.1 --port 8000
pause
