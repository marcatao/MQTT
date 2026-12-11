"""Ponto de entrada: `python -m app.main` abre a janela do Integrador Alumbra MQTT + SQL + Mosquitto.

Por padrão inicia o Mosquitto local (`[mosquitto] iniciar_automaticamente`, aba Mosquitto) e conecta sozinho ao
abrir (`[inicio] conectar_automaticamente = true` no config.toml).

    --auto-conectar   força a conexão automática mesmo com a opção desligada (usado pelo vigia ao reiniciar e
                      pela opção "Iniciar junto com o Windows")

Uma instância só por usuário (app/gui/instancia_unica.py): aberto de novo, o programa mostra a janela que já está
aberta e sai.
"""
from __future__ import annotations

import argparse
import logging
import sys
from logging.handlers import RotatingFileHandler

import app as _pacote_app  # noqa: F401 - define QT_API (app/__init__.py) antes do primeiro import do qtpy; no .exe este
# arquivo roda como script, sem passar pelo pacote
from qtpy import QT_VERSION
from qtpy.QtCore import QSettings
from qtpy.QtWidgets import QApplication

from app.bridge import PipelineBridge
from app.config import Config, carregar, pasta_base
from app.gui import compat, estilo
from app.gui.janela import APLICACAO, ORGANIZACAO, TITULO, JanelaPrincipal
from app.gui.instancia_unica import InstanciaUnica, garantir_unica
from app.gui.recursos import icone_app
from app.gui.vigia import ARG_AUTO


def _preparar_windows() -> None:
    """Ícone próprio na barra de tarefas (sem isso o Windows agrupa com o python.exe)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Alumbra.MqttSqlServer")
    except Exception:  # noqa: BLE001 - só cosmético
        pass


def _configurar_log_arquivo() -> None:
    """Arquivo rotativo em logs/. A caixa de logs da tela recebe SÓ o sinal bridge.log, por isso nenhum
    handler do logging escreve na tela (senão cada linha apareceria duas vezes)."""
    try:
        pasta = pasta_base() / "logs"
        pasta.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(pasta / "mqtt-sqlserver.log", maxBytes=2_000_000, backupCount=5,
                                      encoding="utf-8")
    except OSError:
        return  # pasta sem permissão de escrita: segue sem arquivo de log
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    raiz = logging.getLogger()
    raiz.addHandler(handler)
    raiz.setLevel(logging.INFO)


def ler_argumentos(argv: list[str]) -> argparse.Namespace:
    """Só as opções do app; o resto (opções do Qt, como -platform) fica para o QApplication."""
    p = argparse.ArgumentParser(prog="MQTT-SQLServer", add_help=False)
    p.add_argument(ARG_AUTO, dest="auto_conectar", action="store_true")
    args, _ = p.parse_known_args(argv[1:])
    return args


ATRASO_AUTO_MS = 300  # conexão automática só depois de a janela aparecer (a tela não abre travada)


def montar_janela(argv: list[str], config: Config | None = None, bridge_cls=PipelineBridge,
                  settings: QSettings | None = None, **kw_janela) -> JanelaPrincipal:
    """Cria bridge e janela, mostra e agenda a conexão automática.

    Conecta sozinho quando `[inicio] conectar_automaticamente` está ligado (padrão) ou com --auto-conectar
    (reinício pelo vigia, que força mesmo com a opção desligada). Toda abertura conecta: o estado não é lembrado.
    """
    args = ler_argumentos(argv)
    config = config or carregar()
    bridge = bridge_cls(config)
    janela = JanelaPrincipal(bridge, config, settings=settings, **kw_janela)
    janela.show()
    # Mosquitto local primeiro (aba Mosquitto); o cliente MQTT reconecta sozinho se o broker demorar a subir.
    janela.iniciar_mosquitto_ao_abrir()
    inicio = getattr(config, "inicio", None)
    if args.auto_conectar or getattr(inicio, "conectar_automaticamente", True):
        origem = f"reinício ({ARG_AUTO})" if args.auto_conectar else "[inicio] conectar_automaticamente"
        logging.getLogger("app.main").info("Conexão automática ao abrir (%s): usando os valores salvos.", origem)
        reinicio = args.auto_conectar
        compat.depois(ATRASO_AUTO_MS, janela, lambda: janela.auto_conectar(reinicio=reinicio))
    return janela


def main(argv: list[str] | None = None) -> int:
    argv = list(argv if argv is not None else sys.argv)
    _preparar_windows()
    _configurar_log_arquivo()
    compat.instalar_excepthook()  # exceção num slot vai para o log (no PyQt5, sem isso, o programa abortaria)
    compat.preparar_dpi()
    app = QApplication(argv)
    app.setOrganizationName(ORGANIZACAO)
    app.setApplicationName(APLICACAO)  # identificador do QSettings: não muda com o título
    app.setApplicationDisplayName(TITULO)

    # Uma instância só: aberto de novo, mostra a janela que já está aberta e sai. Com --auto-conectar (reinício do
    # vigia ou início com o Windows) espera a anterior soltar a trava.
    instancia = InstanciaUnica()
    if not garantir_unica(instancia, reinicio=ler_argumentos(argv).auto_conectar):
        return 0
    logging.getLogger("app.main").info("Qt: %s (%s).", compat.API or "?", QT_VERSION)

    app.setWindowIcon(icone_app())
    app.setStyle("Fusion")
    app.setFont(estilo.fonte_interface())

    janela = montar_janela(argv)
    janela.definir_instancia(instancia)
    try:
        return app.exec()
    finally:
        instancia.liberar()


if __name__ == "__main__":
    sys.exit(main())
