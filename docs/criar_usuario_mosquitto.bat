@echo off
REM Cria/atualiza usuarios do Mosquitto no arquivo passwd (senha guardada so como hash).
REM Clique com o botao direito > Executar como administrador.
setlocal
set "PASTA=C:\Program Files\Mosquitto"

net session >nul 2>&1
if errorlevel 1 (
  echo Execute este arquivo como ADMINISTRADOR ^(botao direito ^> Executar como administrador^).
  pause
  exit /b 1
)
if not exist "%PASTA%\mosquitto_passwd.exe" (
  echo Nao encontrei "%PASTA%\mosquitto_passwd.exe". Ajuste a linha PASTA deste arquivo.
  pause
  exit /b 1
)

:novo
echo.
set "USUARIO="
set /p "USUARIO=Nome do usuario (ex.: integrador, digirail): "
if "%USUARIO%"=="" goto fim

if exist "%PASTA%\passwd" (
  "%PASTA%\mosquitto_passwd.exe" "%PASTA%\passwd" "%USUARIO%"
) else (
  "%PASTA%\mosquitto_passwd.exe" -c "%PASTA%\passwd" "%USUARIO%"
)
if errorlevel 1 (echo Falhou ao gravar o usuario %USUARIO%.) else (echo Usuario %USUARIO% gravado em "%PASTA%\passwd".)

set "MAIS="
set /p "MAIS=Criar outro usuario? (S/N): "
if /i "%MAIS%"=="S" goto novo

:fim
REM O integrador roda como usuario comum: precisa LER o passwd e GRAVAR na pasta data (persistencia).
REM *S-1-5-32-545 = grupo Usuarios (nome muda com o idioma do Windows).
if exist "%PASTA%\passwd" icacls "%PASTA%\passwd" /grant *S-1-5-32-545:R >nul && echo Permissao de leitura do passwd liberada para Usuarios.
if not exist "%PASTA%\data" mkdir "%PASTA%\data"
icacls "%PASTA%\data" /grant *S-1-5-32-545:(OI)(CI)M >nul && echo Permissao de gravacao da pasta data liberada para Usuarios.
echo.
echo Usuarios no arquivo:
for /f "tokens=1 delims=:" %%u in ('type "%PASTA%\passwd" 2^>nul') do echo   - %%u
echo.
echo Lembrete: no mosquitto.conf use
echo   allow_anonymous false
echo   password_file %PASTA%\passwd
pause
