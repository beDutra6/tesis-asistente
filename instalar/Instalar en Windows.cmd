@echo off
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://raw.githubusercontent.com/beDutra6/tesis-asistente/main/instalar/windows.ps1 | iex"
echo.
pause
