@echo off
chcp 65001 >nul
set "PYTHONUTF8=1"
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 goto use_python
set "PYTHON=py -3"
goto start
:use_python
where python >nul 2>nul
if errorlevel 1 goto missing_python
set "PYTHON=python"
:start
%PYTHON% --version
if errorlevel 1 goto missing_python
echo Gerekli paketler kontrol ediliyor...
%PYTHON% -m pip install -q -r requirements.txt
if errorlevel 1 goto install_failed
%PYTHON% app.py
if errorlevel 1 goto app_failed
goto end
:missing_python
echo Python 3 bulunamadi. Python 3 kurup yeniden deneyin.
pause
exit /b 1
:install_failed
echo Gerekli paketler kurulamadi. Internet baglantisini ve hata mesajini kontrol edin.
pause
exit /b 1
:app_failed
echo Uygulama baslatilamadi. Yukaridaki hata mesajini kontrol edin.
pause
:end
