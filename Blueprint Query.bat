@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
set "PYTHONDONTWRITEBYTECODE=1"
if exist "runtime\python.exe" (
  set "TCL_LIBRARY="
  set "TK_LIBRARY="
  set "TCLLIBPATH="
  if exist "runtime\tcl\tcl8.6\init.tcl" set "TCL_LIBRARY=%CD%\runtime\tcl\tcl8.6"
  if exist "runtime\tcl\tk8.6\tk.tcl" set "TK_LIBRARY=%CD%\runtime\tcl\tk8.6"
  "runtime\python.exe" -I -S -B -X utf8 "blueprint_query.py" --launcher %*
  goto done
)
py -3 -c "import sys;sys.exit(sys.version_info[:2] < (3,10))" >nul 2>&1
if not errorlevel 1 (
  py -3 -X utf8 "blueprint_query.py" --launcher %*
  goto done
)
python -c "import sys;sys.exit(sys.version_info[:2] < (3,10))" >nul 2>&1
if not errorlevel 1 (
  python -X utf8 "blueprint_query.py" --launcher %*
  goto done
)
echo Blueprint Query needs Python 3.10 or later.
popd
pause
exit /b 1
:done
set "rc=%errorlevel%"
popd
if not "%rc%"=="0" pause
exit /b %rc%
