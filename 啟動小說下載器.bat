@echo off
setlocal
set "APP_DIR=%~dp0novelDownloader-v1.6.8-fanqie-win64\"
set "PATH=%APP_DIR%;%PATH%"
start "novelDownloader" /d "%APP_DIR%" "%APP_DIR%novelDownloader.exe"
endlocal
