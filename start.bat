@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Creating Python virtual environment...
    python -m venv .venv
    .venv\Scripts\pip.exe install -r requirements.txt
)
for /f %%P in ('.venv\Scripts\python.exe -c "import socket; p=next((port for port in range(8765,8800) if not (lambda s: (lambda ok: (s.close(), ok)[1])(s.connect_ex(('127.0.0.1',port))==0))(socket.socket())), 8765); print(p)"') do set PORT=%%P
echo Starting Censor Studio App Window on http://127.0.0.1:%PORT% ...
start "" /b powershell -NoProfile -WindowStyle Hidden -Command "for($i=0;$i -lt 30;$i++){try{$null=Invoke-WebRequest -Uri 'http://127.0.0.1:%PORT%/api/sounds' -UseBasicParsing -TimeoutSec 1;break}catch{Start-Sleep -Milliseconds 300}}; $url='http://127.0.0.1:%PORT%'; $edge=@(\"${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe\",\"$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe\")|Where-Object{Test-Path $_}|Select-Object -First 1; $chrome=@(\"$env:ProgramFiles\Google\Chrome\Application\chrome.exe\",\"${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe\")|Where-Object{Test-Path $_}|Select-Object -First 1; if($edge){Start-Process $edge \"--app=$url --window-size=1440,860\"}elseif($chrome){Start-Process $chrome \"--app=$url --window-size=1440,860\"}else{Start-Process $url}"
.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port %PORT%
pause

