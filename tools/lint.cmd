@echo off
py -3 "%~dp0lint.py" %*
exit /b %ERRORLEVEL%
