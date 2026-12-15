@echo off
py -3 "%~dp0proposal.py" %*
exit /b %ERRORLEVEL%
