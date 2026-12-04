@echo off
rem Build doc2kb.exe with PyInstaller. Output: dist\doc2kb.exe
cd /d "%~dp0"
python -m pip install -r requirements.txt pyinstaller || goto :error
python -m PyInstaller --onefile --name doc2kb --add-data "app\static;app\static" run_app.py || goto :error
echo.
echo Build OK: dist\doc2kb.exe
goto :eof
:error
echo Build FAILED - see output above.
exit /b 1
