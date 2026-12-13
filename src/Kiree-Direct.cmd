@echo off
setlocal
set "HTTP_PROXY="
set "HTTPS_PROXY="
set "ALL_PROXY="
set "NO_PROXY=localhost,127.0.0.1,::1"
start "" "%~dp0KireeTray.exe" %*
endlocal
