@echo off
chcp 65001 >nul
cd /d "%~dp0"
title لوحة اختبار حمل متجر دار العود

where python >nul 2>nul
if errorlevel 1 (
    echo [خطأ] لم يتم العثور على Python. ثبّت Python 3.10+ من https://www.python.org/downloads/
    echo ثم أعد تشغيل هذا الملف.
    pause
    exit /b 1
)

rem الأداة تعتمد على مكتبة بايثون القياسية فقط — لا حاجة لتثبيت أي شيء.
python load_test_gui.py
if errorlevel 1 pause
