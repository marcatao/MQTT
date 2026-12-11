"""Caixa "Iniciar junto com o Windows": valor no Run do usuário (sem precisar de administrador).

``HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run``, valor ``Integrador Alumbra MQTT`` =
``"<caminho do .exe>" --auto-conectar``. O registro é a fonte da verdade (a caixa mostra o que está lá). Só vale
para o ``.exe`` empacotado (``sys.frozen``) no Windows; em desenvolvimento ou fora do Windows a caixa fica
desabilitada com a explicação na dica.

Sem atraso na partida: depois de faltar energia, o Mosquitto precisa subir o quanto antes (os DigiRail não
reconectam sozinhos se o broker demorar); o cliente MQTT já reconecta sozinho com backoff.

Se estiver ligado, a cada abertura o caminho é regravado (``atualizar_caminho``): a pasta muda a cada versão
descompactada do ``.zip``.

``winreg`` só é importado no Windows (``RegistroWindows``); os testes usam ``RegistroMemoria``.
"""
from __future__ import annotations

import logging
import sys
from typing import Protocol

from .vigia import ARG_AUTO

log = logging.getLogger("app.inicializacao")

CHAVE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
NOME_VALOR = "Integrador Alumbra MQTT"
MOTIVO_SO_WINDOWS = "Disponível só no Windows."
MOTIVO_SO_EXE = "Disponível só no programa instalado (MQTT-SQLServer.exe), não em desenvolvimento."


class Registro(Protocol):
    def ler(self, nome: str) -> str | None: ...
    def gravar(self, nome: str, valor: str) -> None: ...
    def apagar(self, nome: str) -> None: ...


class RegistroWindows:
    """Valores da chave Run do usuário atual (HKCU). Erros sobem como OSError."""

    def __init__(self, chave: str = CHAVE_RUN):
        self.chave = chave

    def ler(self, nome: str) -> str | None:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.chave, 0, winreg.KEY_READ) as k:
                valor, _tipo = winreg.QueryValueEx(k, nome)
        except FileNotFoundError:
            return None
        return str(valor)

    def gravar(self, nome: str, valor: str) -> None:
        import winreg

        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, self.chave, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, nome, 0, winreg.REG_SZ, valor)

    def apagar(self, nome: str) -> None:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.chave, 0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, nome)
        except FileNotFoundError:
            pass


class RegistroMemoria:
    """Registro falso para os testes (e para qualquer sistema sem winreg)."""

    def __init__(self, valores: dict[str, str] | None = None):
        self.valores: dict[str, str] = dict(valores or {})
        self.falhar: OSError | None = None

    def ler(self, nome: str) -> str | None:
        return self.valores.get(nome)

    def gravar(self, nome: str, valor: str) -> None:
        if self.falhar:
            raise self.falhar
        self.valores[nome] = valor

    def apagar(self, nome: str) -> None:
        if self.falhar:
            raise self.falhar
        self.valores.pop(nome, None)


def comando_para(executavel: str) -> str:
    return f'"{executavel}" {ARG_AUTO}'


class InicializacaoWindows:
    """Liga/desliga e consulta o início com o Windows. ``disponivel`` diz se a caixa pode ser usada."""

    def __init__(self, registro: Registro | None = None, executavel: str | None = None,
                 plataforma: str | None = None, congelado: bool | None = None):
        self.plataforma = sys.platform if plataforma is None else plataforma
        self.congelado = bool(getattr(sys, "frozen", False)) if congelado is None else bool(congelado)
        self.executavel = executavel or sys.executable
        if registro is None and self.disponivel:
            registro = RegistroWindows()
        self.registro = registro

    @property
    def disponivel(self) -> bool:
        return self.plataforma == "win32" and self.congelado

    @property
    def motivo_indisponivel(self) -> str:
        if self.plataforma != "win32":
            return MOTIVO_SO_WINDOWS
        if not self.congelado:
            return MOTIVO_SO_EXE
        return ""

    @property
    def comando(self) -> str:
        return comando_para(self.executavel)

    def ligado(self) -> bool:
        """Está no Run do usuário? (lê o registro; erro de leitura = desligado)"""
        if not self.disponivel or self.registro is None:
            return False
        try:
            return bool(self.registro.ler(NOME_VALOR))
        except OSError as exc:
            log.warning("Iniciar com o Windows: não consegui ler o registro (%s).", exc)
            return False

    def definir(self, ligar: bool) -> str | None:
        """Liga (grava o comando) ou desliga (apaga o valor). Devolve a mensagem de erro, ou None se deu certo."""
        if not self.disponivel or self.registro is None:
            return self.motivo_indisponivel or "Indisponível."
        try:
            if ligar:
                self.registro.gravar(NOME_VALOR, self.comando)
                log.info("Iniciar com o Windows: ligado (%s).", self.comando)
            else:
                self.registro.apagar(NOME_VALOR)
                log.info("Iniciar com o Windows: desligado.")
        except OSError as exc:
            return f"Não foi possível alterar a inicialização do Windows ({exc.strerror or exc})."
        return None

    def atualizar_caminho(self) -> bool:
        """Ligado com outro caminho (versão nova em outra pasta)? Regrava com o .exe atual. True se regravou."""
        if not self.disponivel or self.registro is None:
            return False
        try:
            atual = self.registro.ler(NOME_VALOR)
            if not atual or atual == self.comando:
                return False
            self.registro.gravar(NOME_VALOR, self.comando)
        except OSError as exc:
            log.warning("Iniciar com o Windows: não consegui atualizar o caminho (%s).", exc)
            return False
        log.info("Iniciar com o Windows: caminho atualizado de %s para %s.", atual, self.comando)
        return True
