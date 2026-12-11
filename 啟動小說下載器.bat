@echo off
setlocal
rem Launch the newest packaged build (novelDownloader-v*), newest folder first.
set "APP_DIR="
for /f "delims=" %%D in ('dir /b /ad /o-d "%~dp0novelDownloader-v*" 2^>nul') do (
  if not defined APP_DIR if exist "%~dp0%%D\novelDownloader.exe" set "APP_DIR=%~dp0%%D\"
)
if not defined APP_DIR (
  echo No packaged build found: novelDownloader-v*\novelDownloader.exe
  pause
  exit /b 1
)
set "PATH=%APP_DIR%;%PATH%"
start "novelDownloader" /d "%APP_DIR%" "%APP_DIR%novelDownloader.exe"
endlocal
