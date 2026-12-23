@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" if not exist ".venv\einrichtung-laeuft" goto bereit
call "%~dp0einrichten.bat"
if errorlevel 1 (
  pause
  exit /b 1
)
:bereit
set PYTHONPATH=src
set PYTHONIOENCODING=utf-8
set PYTHONUNBUFFERED=1
set WAHL=%1
if not "%WAHL%"=="" goto gewaehlt
echo Welcher Haushaltsplan?
echo   1  Dortmund 2025/2026
echo   2  Duisburg 2025/2026
echo   3  Aachen 2026
echo   4  Duesseldorf 2026 (Entwurf)
echo   5  Koeln 2025/2026 (nur Gesamtplan)
set /p WAHL=Nummer eingeben:
:gewaehlt
set STADT=
if "%WAHL%"=="1" set STADT=dortmund& set PDF=haushaltsplan-2025_2026.pdf& set "ADRESSE=https://dortmund.de/dortmund/projekte/rathaus/verwaltung/stadtkaemmerei/downloads/haushaltsplaene/haushaltsplan-2025-2026/haushaltsplan-2025_2026.pdf"
if "%WAHL%"=="2" set STADT=duisburg& set PDF=HPL_2025_2026.pdf& set "ADRESSE=https://opendata-duisburg.de/sites/default/files/HPL_2025_2026.pdf"
if "%WAHL%"=="3" set STADT=aachen& set PDF=haushaltsplan-2026.pdf& set "ADRESSE=https://www.aachen.de/in-aachen-leben/politik-und-verwaltung/haushalt-und-finanzen/haushaltsplan/haushaltsplan-2026.pdf?cid=zzh"
if "%WAHL%"=="4" set STADT=duesseldorf& set PDF=Ergebnisplaene_Teilergebnisplaene_2026_Entwurf.pdf& set "ADRESSE=https://opendata.duesseldorf.de/sites/default/files/Open-Data%%20Teilergebnispl%%C3%%A4ne%%20Haushalt%%202026%%20Entwurf.pdf"
if "%WAHL%"=="5" set STADT=koeln& set PDF=vn_verwaltung_1_hpl_2025_2026.pdf& set "ADRESSE=https://www.stadt-koeln.de/mediaasset/content/pdf20/vn_verwaltung_1_hpl_2025_2026.pdf"
if "%STADT%"=="" (
  echo Diese Nummer gibt es nicht.
  pause
  exit /b 1
)
if exist "ausgabe\%STADT%\fundstellen.json" goto ansicht
if exist "testdaten\%STADT%\%PDF%" goto einlesen
echo Der Plan wird von der Seite der Stadt geladen:
echo %ADRESSE%
curl.exe -L --fail --create-dirs -o "testdaten\%STADT%\laedt.tmp" "%ADRESSE%"
if errorlevel 1 (
  echo Der Plan konnte nicht geladen werden. Die Adressen stehen in testdaten\QUELLEN.md.
  pause
  exit /b 1
)
move /y "testdaten\%STADT%\laedt.tmp" "testdaten\%STADT%\%PDF%" >nul
:einlesen
echo Der Plan wird eingelesen, das dauert etwa eine Minute ...
".venv\Scripts\python.exe" -m haushaltsdaten.cli einlesen "testdaten\%STADT%\%PDF%" --profil %STADT%_pdf --ausgabe "ausgabe\%STADT%" --prozesse 4
if not exist "ausgabe\%STADT%\fundstellen.json" (
  pause
  exit /b 1
)
:ansicht
echo Die Ansicht oeffnet sich gleich im Browser. Zum Beenden dieses Fenster schliessen.
if not "%OHNE_BROWSER%"=="1" start "" /b cmd /c "timeout /t 4 /nobreak >nul & start http://127.0.0.1:8770/"
".venv\Scripts\python.exe" -m haushaltsdaten.cli ansicht "ausgabe\%STADT%" --port 8770
if errorlevel 1 pause
