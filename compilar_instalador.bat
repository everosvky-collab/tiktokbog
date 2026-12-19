@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [1/5] Generando icono...
".venv\Scripts\python.exe" generate_icon.py || goto :error

echo [2/5] Compilando ejecutable con PyInstaller...
".venv\Scripts\pyinstaller.exe" --noconfirm --clean bot_directo.spec || goto :error

echo [3/5] Firmando ejecutable como Everosvky...
powershell -NoProfile -ExecutionPolicy Bypass -File "firmar_exe.ps1" -Files "dist\BotDirectoTikTok\BotDirectoTikTok.exe" -SignerName "Everosvky" || goto :error

echo [4/5] Generando instalador con Inno Setup...
set "ISCC="
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC (
    echo No se encontro ISCC.exe de Inno Setup 6.
    goto :error
)
"%ISCC%" installer.iss || goto :error

echo [5/5] Firmando instalador como Everosvky...
powershell -NoProfile -ExecutionPolicy Bypass -File "firmar_exe.ps1" -Files "installer_output\Instalador_BotDirectoTikTok_v1.0.exe" -SignerName "Everosvky" || goto :error

echo.
echo Instalador firmado listo en: installer_output\Instalador_BotDirectoTikTok_v1.0.exe
pause
exit /b 0

:error
echo Hubo un error durante la compilacion o firma.
pause
exit /b 1
