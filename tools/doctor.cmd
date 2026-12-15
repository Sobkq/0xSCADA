@echo off
py -3 "%~dp0doctor.py" %*
exit /b %ERRORLEVEL%
