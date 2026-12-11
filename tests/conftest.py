"""Configuração comum dos testes.

A suíte roda com as duas bibliotecas Qt suportadas (camada ``qtpy``):

    QT_QPA_PLATFORM=offscreen python -m pytest -q               # PySide6 (padrão)
    QT_API=pyqt5 QT_QPA_PLATFORM=offscreen python -m pytest -q  # PyQt5 (variante Windows Server 2016)

O padrão precisa ser definido antes do primeiro ``import qtpy`` (o pacote ``app`` faz o mesmo).
"""
import os

os.environ.setdefault("QT_API", "pyside6")

# Exceção não tratada num slot: o PyQt5 aborta o processo (qFatal) se o excepthook for o padrão; o PySide6 só
# imprime. O programa instala o mesmo gancho no main (registra e segue); nos testes, igual.
from app.gui.compat import instalar_excepthook  # noqa: E402

instalar_excepthook()
