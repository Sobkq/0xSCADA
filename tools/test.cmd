@echo off
py -3 "%~dp0tests\run.py" %*
exit /b %ERRORLEVEL%
