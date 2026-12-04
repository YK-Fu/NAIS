@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist ".nais-installer\Scripts\python.exe" goto findpython
".nais-installer\Scripts\python.exe" -c "import sys; assert sys.version_info >= (3,11); assert sys.prefix != sys.base_prefix" >nul 2>&1
if not errorlevel 1 goto installed
:findpython
python.exe -c "import sys; sys.exit(sys.version_info < (3,11))" >nul 2>&1
if not errorlevel 1 goto python
py.exe -3 -c "import sys; sys.exit(sys.version_info < (3,11))" >nul 2>&1
if not errorlevel 1 goto py
choice /C YN /N /M "Python 3.11+ is required. Install Python with winget? (Y/N) "
if errorlevel 2 goto cancelled
if not errorlevel 1 goto cancelled
winget install --id Python.Python.3.11 --exact --scope user
if errorlevel 1 goto finish
echo Reopen the terminal to refresh PATH, then rerun nais.cmd.
goto finish
:installed
".nais-installer\Scripts\python.exe" bootstrap.py %*
goto finish
:python
python.exe bootstrap.py %*
goto finish
:py
py.exe -3 bootstrap.py %*
goto finish
:cancelled
popd
exit /b 1
:finish
set "nais_exit=%errorlevel%"
popd
exit /b %nais_exit%
