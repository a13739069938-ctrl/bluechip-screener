@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ================================================
echo  蓝筹股策略筛选面板
echo  首次运行请先执行: pip install -r requirements.txt
echo ================================================
python -m screener.app
pause
