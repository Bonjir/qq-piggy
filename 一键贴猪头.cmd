@echo off
chcp 65001 >nul
cd /d "%~dp0"
py -3 -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
if %errorlevel% equ 0 (
  set "piggy_python=py -3"
  goto run
)
python -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
if %errorlevel% equ 0 (
  set "piggy_python=python"
  goto run
)
echo 未找到可用的 Python 3.10 或更新版本，请安装 Python 并加入 PATH。
set "piggy_exit=1"
goto finish
:run
%piggy_python% -u "%~dp0pig_reactions.py" %*
set "piggy_exit=%errorlevel%"
:finish
echo.
pause
exit /b %piggy_exit%
