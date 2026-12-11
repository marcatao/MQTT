"""Diferenças entre PySide6 (Qt 6) e PyQt5 (Qt 5.15) que a camada ``qtpy`` não resolve sozinha.

A tela importa sempre de ``qtpy``; a versão normal usa PySide6 (Windows 10/11) e a variante "Server 2016" usa PyQt5
(o Qt 6 exige Windows 10 1809+; o Qt 5.15 ainda roda no Windows Server 2016). Tudo que depende da versão do Qt fica
aqui, com o mesmo comportamento visível nas duas:

- ``depois(ms, contexto, funcao)``: ``QTimer.singleShot`` com objeto de contexto (o PyQt5 não tem essa sobrecarga);
  não dispara se o contexto já foi destruído.
- ``ao_terminar_processo(proc, funcao)``: ``QProcess.finished`` com (código, status). No PyQt5 o sinal é sobrecarregado
  e o ``connect`` simples pegaria só ``finished(int)``.
- ``preparar_dpi()``: alta DPI do Windows antes de criar o ``QApplication`` (no Qt 6 já é padrão).
- ``sistema_esta_escuro()``: tema do sistema (Qt 6.5+ pelo ``colorScheme``; no Qt 5, registro do Windows).
- ``instalar_excepthook()``: exceção não tratada num slot vai para o log. No PyQt5, sem isso, o programa ABORTA
  (``qFatal``); o PySide6 só imprime. Para um programa 24/7, as duas ficam iguais: registra e segue.
"""
from __future__ import annotations

import logging
import sys
import traceback
from typing import Callable

import qtpy
from qtpy.QtCore import QObject, QProcess, QTimer, Qt

QT5 = bool(getattr(qtpy, "QT5", False))
API = str(getattr(qtpy, "API_NAME", "")).strip()

log = logging.getLogger("app.gui")


def depois(ms: int, contexto: QObject, funcao: Callable[[], object]) -> None:
    """Chama ``funcao`` daqui a ``ms`` na thread de ``contexto``; não chama se ``contexto`` for destruído antes."""
    if not QT5:
        QTimer.singleShot(int(ms), contexto, funcao)
        return
    timer = QTimer(contexto)  # filho do contexto: morre junto com ele, e aí não dispara
    timer.setSingleShot(True)

    def disparar() -> None:
        timer.deleteLater()
        funcao()

    timer.timeout.connect(disparar)
    timer.start(int(ms))


def ao_terminar_processo(proc: QProcess, funcao: Callable[[int, object], None]) -> None:
    """Liga ``proc.finished`` a ``funcao(codigo, status)`` nas duas bibliotecas."""
    sinal = proc.finished
    if QT5:
        try:
            sinal = proc.finished[int, QProcess.ExitStatus]
        except (KeyError, TypeError, AttributeError):  # processo falso dos testes: sinal sem sobrecarga
            pass
    sinal.connect(lambda codigo, status=QProcess.ExitStatus.NormalExit: funcao(codigo, status))


def preparar_dpi() -> None:
    """Antes do ``QApplication``: escala fracionária (125 %, 150 %) sem arredondar e, no Qt 5, alta DPI ligada."""
    from qtpy.QtGui import QGuiApplication
    from qtpy.QtWidgets import QApplication

    if QT5:
        for nome in ("AA_EnableHighDpiScaling", "AA_UseHighDpiPixmaps"):
            atributo = getattr(Qt, nome, None) or getattr(Qt.ApplicationAttribute, nome, None)
            if atributo is not None:
                QApplication.setAttribute(atributo, True)
    try:
        QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    except AttributeError:  # Qt < 5.14
        pass


def _registro_windows_escuro() -> bool | None:
    """Windows 10 1607+: ``AppsUseLightTheme`` = 0 é o modo escuro dos aplicativos. None se não der para ler."""
    if sys.platform != "win32":
        return None
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as chave:
            valor, _tipo = winreg.QueryValueEx(chave, "AppsUseLightTheme")
        return int(valor) == 0
    except (OSError, ValueError, TypeError):
        return None


def sistema_esta_escuro() -> bool:
    """True se o sistema está no modo escuro. Sem como saber (Qt 5 fora do Windows), claro."""
    from qtpy.QtGui import QGuiApplication

    try:
        esquema = QGuiApplication.styleHints().colorScheme()
    except AttributeError:  # Qt < 6.5 (inclui o Qt 5 da variante Server 2016)
        return bool(_registro_windows_escuro())
    return esquema == Qt.ColorScheme.Dark


def ligar_mudanca_de_tema(funcao: Callable[[], None]) -> bool:
    """Chama ``funcao`` quando o sistema troca claro/escuro (só Qt 6.5+). Devolve False se não há como saber."""
    from qtpy.QtGui import QGuiApplication

    try:
        QGuiApplication.styleHints().colorSchemeChanged.connect(lambda *_: funcao())
    except AttributeError:
        return False
    return True


def instalar_excepthook() -> None:
    """Exceção não tratada (ex.: num slot) vai para o log em arquivo e para o stderr; o programa continua."""
    anterior = sys.excepthook

    def gancho(tipo, valor, tb) -> None:
        if issubclass(tipo, KeyboardInterrupt):
            anterior(tipo, valor, tb)
            return
        texto = "".join(traceback.format_exception(tipo, valor, tb))
        log.error("Erro não tratado na tela:\n%s", texto)
        try:
            sys.stderr.write(texto)
        except Exception:  # noqa: BLE001 - .exe sem console: stderr pode ser None
            pass

    sys.excepthook = gancho
