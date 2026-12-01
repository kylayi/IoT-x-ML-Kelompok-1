@echo off
REM ============================================================
REM  upload_ota.bat - upload firmware ke ESP32 lewat Wi-Fi (OTA)
REM  Cara pakai:
REM   1. Arduino IDE: Sketch > Export Compiled Binary
REM   2. Klik dua kali file ini (letakkan di folder proyek)
REM ============================================================
set ESP_IP=192.168.100.31
set /p OTA_PASS=Password OTA: 
set HOST_IP=192.168.100.32
set PROJ=%~dp0

set ESPOTA=
for /f "delims=" %%E in ('dir /s /b "%LOCALAPPDATA%\Arduino15\packages\esp32\espota.exe" 2^>nul') do set "ESPOTA=%%E"
if not defined ESPOTA (
  echo [GAGAL] espota.exe tidak ditemukan. Pastikan board ESP32 sudah terpasang di Arduino IDE.
  pause & exit /b 1
)

set BIN=
for /f "delims=" %%B in ('dir /s /b /o:d "%PROJ%*.ino.bin" 2^>nul') do set "BIN=%%B"
if not defined BIN (
  echo [GAGAL] File .bin tidak ada. Di Arduino IDE klik Sketch ^> Export Compiled Binary dulu.
  pause & exit /b 1
)

echo espota : %ESPOTA%
echo file   : %BIN%
echo target : %ESP_IP%
echo.
"%ESPOTA%" -i %ESP_IP% -I %HOST_IP% -p 3232 -a %OTA_PASS% -f "%BIN%" -r -d
echo.
if errorlevel 1 (echo [GAGAL] Upload tidak berhasil. Cek ESP32 menyala dan laptop di Wi-Fi yang sama.) else (echo [OK] Upload selesai, ESP32 restart.)
pause
