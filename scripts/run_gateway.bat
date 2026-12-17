@echo off
rem ===========================================================================
rem run_gateway.bat - Tao venv va chay cac phan cua gateway tren Windows.
rem   scripts\run_gateway.bat setup     tao gateway\.venv + cai thu vien (1 lan)
rem   scripts\run_gateway.bat mock      Node M gia (Flask, http://127.0.0.1:5000)
rem   scripts\run_gateway.bat gateway   chuong trinh gateway
rem   scripts\run_gateway.bat ui        giao dien Streamlit
rem   scripts\run_gateway.bat test      chay pytest
rem Moi lenh chay o 1 cua so terminal rieng (mock, gateway, ui chay song song).
rem Can gateway\.env (chep tu .env.example) truoc khi chay "gateway".
rem
rem venv tao voi --system-site-packages: may co Windows Smart App Control
rem (Application Control) se chan file .pyd moi tai (pandas, numpy...) trong venv;
rem tuy chon nay dung lai thu vien da cai san o Python chung neu co, con thieu
rem thi pip cai vao .venv nhu binh thuong.
rem ===========================================================================
setlocal
cd /d "%~dp0..\gateway" || exit /b 1
set PY=.venv\Scripts\python.exe

if "%~1"=="setup" goto setup
if not exist "%PY%" (
  echo Chua co .venv - chay truoc: scripts\run_gateway.bat setup
  exit /b 1
)
if "%~1"=="mock"    "%PY%" mock_node_m.py & goto end
if "%~1"=="gateway" goto gateway
if "%~1"=="ui"      "%PY%" -m streamlit run ui_app.py & goto end
if "%~1"=="test"    "%PY%" -m pytest -q & goto end
echo Cach dung: scripts\run_gateway.bat [setup^|mock^|gateway^|ui^|test]
exit /b 1

:setup
rem --clear: dung lai venv sach, ke ca khi .venv cu duoc copy tu may khac (hong).
python -m venv --clear --system-site-packages .venv || exit /b 1
"%PY%" -m pip install -r requirements-dev.txt || exit /b 1
if not exist .env echo Nho tao .env: copy .env.example .env  roi dien NODE_M_URL, GATEWAY_TOKEN
goto end

:gateway
if not exist .env (
  echo Chua co gateway\.env - chep tu .env.example va dien NODE_M_URL, GATEWAY_TOKEN
  exit /b 1
)
"%PY%" gateway.py
goto end

:end
endlocal
