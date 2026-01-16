@echo off
REM Update TP/SL config and restart strategy to apply changes
REM Usage: update_and_restart.bat <strategy_id> <symbol> <take_profit> <stop_loss>

cd /d %~dp0..\python

if "%1"=="" (
    echo [ERROR] Arguments required
    echo Usage: update_and_restart.bat ^<strategy_id^> ^<symbol^> ^<take_profit^> ^<stop_loss^>
    echo.
    echo Example: update_and_restart.bat strategy-abc123 BTC/USDT 22.0 -15.0
    echo.
    echo This will:
    echo   1. Update TP/SL configuration
    echo   2. Stop the strategy
    echo   3. Restart the strategy (requires confirmation)
    exit /b 1
)

if "%4"=="" (
    echo [ERROR] All arguments required
    echo Usage: update_and_restart.bat ^<strategy_id^> ^<symbol^> ^<take_profit^> ^<stop_loss^>
    exit /b 1
)

echo ========================================
echo Update TP/SL and Restart Strategy
echo ========================================
echo Strategy ID: %1
echo Symbol: %2
echo Take Profit: %3%%
echo Stop Loss: %4%%
echo ========================================
echo.

call .venv\Scripts\activate.bat

echo [Step 1/2] Updating TP/SL configuration...
python scripts\update_tp_sl_config.py %1 %3 %4
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Failed to update configuration
    exit /b 1
)

echo.
echo [Step 2/2] Restarting strategy...
echo.
python scripts\restart_strategy.py --strategy-id %1 --symbol %2

if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] Failed to restart strategy
    exit /b 1
)

echo.
echo [SUCCESS] Strategy restarted with new TP/SL configuration!
echo.

exit /b 0
