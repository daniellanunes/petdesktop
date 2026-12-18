@echo off
rem Abre o pet_desktop em modo dev sem depender da ExecutionPolicy do PowerShell.
rem Repassa as opcoes:  run_dev.cmd -Testes   |   run_dev.cmd -RecriarVenv   |   run_dev.cmd -Reinstalar
rem Se a politica vier de GPO (MachinePolicy), nem o Bypass resolve: fale com o administrador.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_dev.ps1" %*
set CODIGO=%ERRORLEVEL%
if not "%CODIGO%"=="0" pause
exit /b %CODIGO%
