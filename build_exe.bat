@echo off
rem ---------------------------------------------------------------------------
rem Gera o MQTT-SQLServer.exe (sem console) com PyInstaller.
rem
rem   build_exe.bat              versao normal (Windows 10/11, Qt 6 / PySide6)
rem                              -> dist\MQTT-SQLServer\MQTT-SQLServer.exe
rem   build_exe.bat server2016   variante Windows Server 2016 (Qt 5.15 / PyQt5, sem PySide6)
rem                              -> dist-server2016\MQTT-SQLServer\MQTT-SQLServer.exe
rem
rem O nome do .exe e os identificadores (QSettings, keyring) sao os mesmos nas duas: as senhas e os valores
rem salvos continuam valendo. A variante grava app\variante.py durante o build (titulo "... (Server 2016)" e
rem QT_API=pyqt5) e devolve o arquivo original no fim.
rem
rem Requer: Python 3.12+ e
rem   normal:     pip install -r requirements-dev.txt
rem   server2016: um venv .venv-server2016 com  pip install -r requirements-dev-server2016.txt  (sem PySide6)
rem ---------------------------------------------------------------------------
setlocal
cd /d "%~dp0"

if /i "%~1"=="server2016" goto :server2016
if not "%~1"=="" (
  echo Parametro desconhecido: %~1  ^(use nada ou server2016^)
  exit /b 1
)

rem ----- versao normal -----
if exist ".venv\Scripts\python.exe" (set PY=.venv\Scripts\python.exe) else (set PY=python)
set SAIDA=dist
set TRABALHO=build
set ROTULO=Windows 10/11
set QTOPCOES=--exclude-module PyQt5 --hidden-import PySide6.QtSvg --hidden-import PySide6.QtNetwork
goto :gerar

:server2016
if exist ".venv-server2016\Scripts\python.exe" (set PY=.venv-server2016\Scripts\python.exe) else (set PY=python)
set SAIDA=dist-server2016
set TRABALHO=build-server2016
set ROTULO=Windows Server 2016
set QTOPCOES=--exclude-module PySide6 --exclude-module shiboken6 --hidden-import PyQt5.QtSvg --hidden-import PyQt5.QtNetwork
"%PY%" -c "import PyQt5.QtCore" || (
  echo PyQt5 nao encontrado. Crie o venv: python -m venv .venv-server2016
  echo e instale: .venv-server2016\Scripts\pip install -r requirements-dev-server2016.txt
  exit /b 1
)
call :restaurar_variante
rem (acima: um build interrompido pode ter deixado o arquivo trocado; volta ao original antes de guardar a copia)
copy /y "app\variante.py" "%TEMP%\mqtt-sqlserver-variante.py.bak" >nul || goto :erro
> "app\variante.py" (
  echo # Gravado pelo build_exe.bat server2016 - nao fazer commit.
  echo VARIANTE = "Server 2016"
  echo QT_API = "pyqt5"
)

:gerar
echo Variante: %ROTULO%  (Python: %PY%)

echo [1/3] Gerando o icone a partir do SVG...
if not exist "build" mkdir "build"
"%PY%" -m app.gui.recursos build\icone.ico || goto :erro

echo [2/3] Empacotando com PyInstaller...
"%PY%" -m PyInstaller --noconfirm --clean ^
  --windowed ^
  --name "MQTT-SQLServer" ^
  --icon "build\icone.ico" ^
  --distpath "%SAIDA%" ^
  --workpath "%TRABALHO%" ^
  --paths "." ^
  %QTOPCOES% ^
  --collect-submodules keyring ^
  --collect-data tzdata ^
  --add-data "config.example.toml;." ^
  app\main.py || goto :erro

echo [3/3] Copiando o modelo de configuracao...
copy /y "config.example.toml" "%SAIDA%\MQTT-SQLServer\config.example.toml" >nul
call :restaurar_variante

echo.
echo Pronto (%ROTULO%): %SAIDA%\MQTT-SQLServer\MQTT-SQLServer.exe
echo Para configurar o SQL Server, copie config.example.toml para config.toml ao lado do .exe.
exit /b 0

:erro
call :restaurar_variante
echo.
echo Falha ao gerar o executavel. Veja as mensagens acima.
exit /b 1

:restaurar_variante
if exist "%TEMP%\mqtt-sqlserver-variante.py.bak" (
  copy /y "%TEMP%\mqtt-sqlserver-variante.py.bak" "app\variante.py" >nul
  del "%TEMP%\mqtt-sqlserver-variante.py.bak"
)
exit /b 0
