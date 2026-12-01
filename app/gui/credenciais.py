"""Senhas no cofre do sistema (Gerenciador de Credenciais do Windows) via `keyring`.

Dois serviços: a senha do SQL Server (`SERVICO`, conta = login do SQL) e a do broker MQTT (`SERVICO_MQTT`,
conta = usuário MQTT).

A senha NUNCA vai para QSettings, config.toml ou log. Toda falha vira uma mensagem amigável para o log,
sem derrubar o app (keyring ausente, cofre indisponível no Linux etc.).
"""
from __future__ import annotations

SERVICO = "MQTT SQL Server"
SERVICO_MQTT = "MQTT Broker"


class CofreSenhas:
    """Interface mínima usada pela janela. Cada método devolve (resultado, erro_ou_None).

    `servico`: nome no cofre (padrão: o do SQL Server, para não perder senhas já salvas)."""

    def __init__(self, servico: str = SERVICO):
        self.servico = servico

    def ler(self, usuario: str) -> tuple[str | None, str | None]:
        try:
            import keyring

            return keyring.get_password(self.servico, usuario), None
        except Exception as exc:  # noqa: BLE001 - qualquer falha do cofre é só um aviso
            return None, _descrever(exc)

    def salvar(self, usuario: str, senha: str) -> str | None:
        try:
            import keyring

            keyring.set_password(self.servico, usuario, senha)
            return None
        except Exception as exc:  # noqa: BLE001
            return _descrever(exc)

    def apagar(self, usuario: str) -> str | None:
        try:
            import keyring
            from keyring.errors import PasswordDeleteError

            try:
                keyring.delete_password(self.servico, usuario)
            except PasswordDeleteError:
                pass  # não havia senha salva
            return None
        except Exception as exc:  # noqa: BLE001
            return _descrever(exc)


class CofreMemoria:
    """Cofre só em memória (não toca o keyring). Usado quando um teste injeta só o cofre do SQL."""

    def __init__(self):
        self.dados: dict[str, str] = {}

    def ler(self, usuario: str) -> tuple[str | None, str | None]:
        return self.dados.get(usuario), None

    def salvar(self, usuario: str, senha: str) -> str | None:
        self.dados[usuario] = senha
        return None

    def apagar(self, usuario: str) -> str | None:
        self.dados.pop(usuario, None)
        return None


def _descrever(exc: Exception) -> str:
    if isinstance(exc, ImportError):
        return "o pacote “keyring” não está instalado"
    return f"{type(exc).__name__}: {exc}".strip(": ")
