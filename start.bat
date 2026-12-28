@echo off
chcp 65001 >nul
echo ========================================
echo  Система поддержки педагогов-психологов
echo ========================================
echo.

if not exist .env (
    copy .env.example .env >nul
    echo Создан файл .env. Откройте его и поменяйте SECRET_KEY.
)

if not exist instance\app.db (
    echo Первый запуск: создаём базу данных...
    python init_db.py
)

echo Запуск сервера... Откройте http://localhost:5000
python app.py
pause
