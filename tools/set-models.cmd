@echo off
py -3 "%~dp0set-models.py" %*
exit /b %ERRORLEVEL%
