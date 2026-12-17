@echo off
setlocal
rem Launch the newest packaged build (novelDownloader-v*), newest folder first.
set "APP_DIR="
for /f "delims=" %%D in ('dir /b /ad /o-d "%~dp0novelDownloader-v*" 2^>nul') do (
  if not defined APP_DIR call :check_build "%~dp0%%D"
)
for /f "delims=" %%D in ('dir /b /ad /o-d "%~dp0dist\novelDownloader-v*" 2^>nul') do (
  if not defined APP_DIR call :check_build "%~dp0dist\%%D"
)
if not defined APP_DIR if exist "%~dp0dist\novelDownloader\novelDownloader.exe" (
  set "APP_DIR=%~dp0dist\novelDownloader\"
)
if not defined APP_DIR if exist "%~dp0dist\onedir\novelDownloader\novelDownloader.exe" (
  set "APP_DIR=%~dp0dist\onedir\novelDownloader\"
)
if not defined APP_DIR (
  echo No packaged build found in the project root or dist folder.
  pause
  exit /b 1
)
set "PATH=%APP_DIR%;%PATH%"
start "novelDownloader" /d "%APP_DIR%" "%APP_DIR%novelDownloader.exe"
endlocal
exit /b

:check_build
if exist "%~1\novelDownloader.exe" set "APP_DIR=%~1\"
if not defined APP_DIR if exist "%~1\%~nx1\novelDownloader.exe" set "APP_DIR=%~1\%~nx1\"
exit /b
