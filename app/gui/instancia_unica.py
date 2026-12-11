"""Uma instância só do programa por usuário do Windows.

Com "Iniciar junto com o Windows", abrir o programa de novo criaria duas instâncias brigando pelo Mosquitto (a
segunda fecharia o ``mosquitto.exe`` da primeira em ``fechar_anteriores``). Por isso:

- **Trava** (``QLockFile`` na pasta temporária do usuário): quem a tem é a instância que roda. Se o processo morrer, o
  Qt reconhece a trava velha pelo PID e a libera.
- **Canal** (``QLocalServer``, nome fixo por usuário): a segunda instância pede à primeira para aparecer (restaurar e
  trazer para a frente) e sai. A primeira responde ``ok`` ou, se estiver fechando, ``encerrando`` (aí a nova espera a
  trava ficar livre e abre normalmente).
- **Reinício do vigia**: a instância antiga solta a trava e o canal ANTES de abrir a nova (``liberar()``); a nova,
  aberta com ``--auto-conectar``, ainda espera até ``ESPERA_REINICIO_MS`` pela trava, por segurança. Se o reinício
  falhar, a antiga pega a trava de volta (``adquirir()``).
"""
from __future__ import annotations

import getpass
import logging
import os
import re
import sys

from qtpy.QtCore import QDir, QLockFile, QObject, Signal
from qtpy.QtNetwork import QLocalServer, QLocalSocket

log = logging.getLogger("app.instancia")

PREFIXO = "Alumbra-MQTT-SQLServer"
ESPERA_REINICIO_MS = 20_000   # a antiga grava o último lote e para o Mosquitto (até ~8 s) antes de sair
ESPERA_RESPOSTA_MS = 2_000
PEDIDO_MOSTRAR = b"mostrar"
RESPOSTA_OK = b"ok"
RESPOSTA_ENCERRANDO = b"encerrando"


def nome_padrao() -> str:
    """Nome por usuário (o servidor de nomes do Windows é global: sessões RDP de outros usuários não se misturam)."""
    try:
        usuario = getpass.getuser()
    except Exception:  # noqa: BLE001
        usuario = os.environ.get("USERNAME") or os.environ.get("USER") or "usuario"
    return f"{PREFIXO}-{re.sub(r'[^A-Za-z0-9_.-]', '_', usuario)}"


class InstanciaUnica(QObject):
    """``adquirir()`` na partida; se falhar, ``avisar_existente()`` e sair. Sinal ``pedido_mostrar`` na primeira."""

    pedido_mostrar = Signal()

    def __init__(self, nome: str | None = None, pasta_trava: str | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self.nome = nome or nome_padrao()
        pasta = pasta_trava or QDir.tempPath()
        self._trava = QLockFile(os.path.join(pasta, f"{self.nome}.lock"))
        self._trava.setStaleLockTime(0)  # trava velha só pelo PID morto, nunca pelo tempo (o programa roda 24/7)
        self._servidor: QLocalServer | None = None
        self.encerrando = False

    @property
    def ativa(self) -> bool:
        return self._trava.isLocked()

    def adquirir(self, espera_ms: int = 0) -> bool:
        """Tenta ser a instância que roda (esperando até ``espera_ms``). Abre o canal para as próximas."""
        if self.ativa:
            return True
        if not self._trava.tryLock(max(0, int(espera_ms))):
            return False
        self.encerrando = False
        servidor = QLocalServer(self)
        servidor.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        QLocalServer.removeServer(self.nome)  # restos de uma instância que caiu (Linux); temos a trava
        if not servidor.listen(self.nome):
            log.warning("Instância única: canal %s não abriu (%s); seguindo só com a trava.", self.nome,
                        servidor.errorString())
            servidor.deleteLater()
            return True
        servidor.newConnection.connect(self._nova_conexao)
        self._servidor = servidor
        return True

    def liberar(self) -> None:
        """Fecha o canal e solta a trava (antes de abrir a nova instância no reinício, ou ao fechar)."""
        if self._servidor is not None:
            self._servidor.close()
            self._servidor.deleteLater()
            self._servidor = None
        if self._trava.isLocked():
            self._trava.unlock()

    def _nova_conexao(self) -> None:
        servidor = self._servidor
        if servidor is None:
            return
        while servidor.hasPendingConnections():
            sock = servidor.nextPendingConnection()
            if sock is None:
                break
            sock.readyRead.connect(lambda s=sock: self._ler(s))
            sock.disconnected.connect(sock.deleteLater)
            if sock.bytesAvailable():
                self._ler(sock)

    def _ler(self, sock: QLocalSocket) -> None:
        pedido = bytes(sock.readAll()).strip()
        if not pedido:
            return
        if self.encerrando:
            sock.write(RESPOSTA_ENCERRANDO + b"\n")
        else:
            sock.write(RESPOSTA_OK + b"\n")
            if pedido == PEDIDO_MOSTRAR:
                log.info("Instância única: o programa foi aberto de novo; mostrando esta janela.")
                self.pedido_mostrar.emit()
        sock.flush()
        sock.disconnectFromServer()

    def avisar_existente(self, timeout_ms: int = ESPERA_RESPOSTA_MS) -> str:
        """Na segunda instância: pede à primeira para aparecer. Devolve "ok", "encerrando" ou "" (sem resposta)."""
        _permitir_primeiro_plano()
        sock = QLocalSocket()
        sock.connectToServer(self.nome)
        if not sock.waitForConnected(timeout_ms):
            return ""
        sock.write(PEDIDO_MOSTRAR + b"\n")
        sock.flush()
        resposta = b""
        if sock.waitForReadyRead(timeout_ms):
            resposta = bytes(sock.readAll()).strip()
        sock.disconnectFromServer()
        return resposta.decode("ascii", "replace")


def _permitir_primeiro_plano() -> None:
    """Windows: deixa a instância que já roda vir para a frente (senão o sistema só pisca o botão na barra)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY
    except Exception:  # noqa: BLE001 - só cosmético
        pass


def garantir_unica(instancia: InstanciaUnica, reinicio: bool) -> bool:
    """Decide na partida. True = esta é a instância que roda; False = já havia outra (foi avisada) e esta sai.

    ``reinicio`` (``--auto-conectar``: vigia ou inicialização do Windows): espera a antiga soltar a trava.
    """
    if instancia.adquirir(ESPERA_REINICIO_MS if reinicio else 0):
        return True
    resposta = instancia.avisar_existente()
    if resposta == RESPOSTA_ENCERRANDO.decode() and instancia.adquirir(ESPERA_REINICIO_MS):
        log.info("Instância única: a anterior estava fechando; abrindo esta.")
        return True
    log.info("Instância única: o programa já está aberto (resposta %r); esta instância sai.", resposta)
    return False
