@echo off
chcp 65001 >nul
cd /d "%~dp0"
title دار العود — اختبار الأداء

where python >nul 2>nul
if errorlevel 1 (
    echo [خطأ] لم يتم العثور على Python. ثبّت Python 3.10+ من https://www.python.org/downloads/
    pause
    exit /b 1
)

python load_test_app.py
if errorlevel 1 pause
