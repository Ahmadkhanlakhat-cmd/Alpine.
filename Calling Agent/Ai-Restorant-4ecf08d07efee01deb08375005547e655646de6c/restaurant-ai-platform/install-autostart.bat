@echo off
setlocal
cd /d "%~dp0"
set STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup
if not exist "%STARTUP%" mkdir "%STARTUP%"
powershell -NoProfile -Command ^
  "$s = (New-Object -ComObject WScript.Shell).CreateShortcut('%STARTUP%\Restaurant AI.lnk');" ^
  "$s.TargetPath = '%~dp0start.bat';" ^
  "$s.WorkingDirectory = '%~dp0';" ^
  "$s.Save()"
echo This PC will start the restaurant system when Windows signs in.
echo Dashboard: http://127.0.0.1:5173
echo Sign in with the shop code already saved for this restaurant.
endlocal
