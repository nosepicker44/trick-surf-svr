@echo off
setlocal
py -3 "%~dp0tools\package.py" %*
exit /b %errorlevel%
