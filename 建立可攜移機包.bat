@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
if exist "runtime\python.exe" (
  set "TCL_LIBRARY="
  set "TK_LIBRARY="
  set "TCLLIBPATH="
  if exist "runtime\tcl\tcl8.6\init.tcl" set "TCL_LIBRARY=%CD%\runtime\tcl\tcl8.6"
  if exist "runtime\tcl\tk8.6\tk.tcl" set "TK_LIBRARY=%CD%\runtime\tcl\tk8.6"
  "runtime\python.exe" -I -S -B -X utf8 "portable_pack.py"
  goto done
)
python -I -S -B -c "import sys;sys.exit(sys.version_info[:2] < (3,10))" >nul 2>&1
if not errorlevel 1 (
  python -I -S -B -X utf8 "portable_pack.py"
  goto done
)
py -3 -I -S -B -X utf8 "portable_pack.py"
:done
set "rc=%errorlevel%"
if not "%rc%"=="0" echo Packaging failed. See the error above.
popd
if /i not "%~1"=="--quiet" pause
exit /b %rc%
