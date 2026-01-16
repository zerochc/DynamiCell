@echo off
REM Update TP/SL configuration for strategies
REM Usage: update_tp_sl.bat <strategy_id> <take_profit> <stop_loss>

cd /d %~dp0..\python

echo Activating virtual environment...
call .venv\Scripts\activate.bat

if "%1"=="" (
    echo [ERROR] Strategy ID required
    echo Usage: update_tp_sl.bat ^<strategy_id^> [take_profit] [stop_loss]
    echo Example: update_tp_sl.bat strategy-abc123 22.0 -15.0
    exit /b 1
)

if "%2"=="" (
    REM Show current config
    python scripts\update_tp_sl_config.py %1
) else if "%3"=="" (
    echo [ERROR] Both take_profit and stop_loss required
    echo Usage: update_tp_sl.bat ^<strategy_id^> ^<take_profit^> ^<stop_loss^>
    exit /b 1
) else (
    REM Update config
    python scripts\update_tp_sl_config.py %1 %2 %3
)

exit /b %ERRORLEVEL%
