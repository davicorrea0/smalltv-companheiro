@echo off
setlocal EnableDelayedExpansion
set "DIR=%~dp0"
set "PY="

for /f "delims=" %%I in ('where pythonw.exe 2^>nul') do (
  echo "%%~I" | findstr /I "WindowsApps" >nul
  if errorlevel 1 if not defined PY set "PY=%%~I"
)

if not defined PY (
  for /f "delims=" %%I in ('where python.exe 2^>nul') do (
    echo "%%~I" | findstr /I "WindowsApps" >nul
    if errorlevel 1 if not defined PY set "PY=%%~I"
  )
)

if not defined PY (
  echo Nao encontrei o Python 3 instalado neste PC.
  echo Instale em https://www.python.org/downloads/ (com Pillow) ou use SmallTV-Companheiro.exe.
  pause
  exit /b 1
)

start "" /B "%PY%" "%DIR%companheiro.py"
exit /b 0
