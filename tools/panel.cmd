@echo off
cd /d "%~dp0.."
start /b py -3 "%~dp0panel.py"
timeout /t 2 /nobreak > nul
start "" "%~dp0debug-panel.html"
echo.
echo Serwer panelu uruchomiony. Przegladarka powinna otworzyc sie automatycznie.
echo Jesli nie, otworz plik: tools\debug-panel.html (auto-connect znajdzie serwer).
echo.