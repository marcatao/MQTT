"""Integrador Alumbra MQTT + SQL + Mosquitto.

Escolha da biblioteca Qt (camada `qtpy`): o código da tela importa sempre de ``qtpy`` e roda com
PySide6 (Qt 6, versão normal, Windows 10/11) ou PyQt5 (Qt 5.15, variante Windows Server 2016). Isto precisa valer
antes do primeiro ``import qtpy``; por isso fica no pacote ``app`` (o core também o importa, mas não usa Qt).

- Variável de ambiente ``QT_API`` (``pyside6`` | ``pyqt5``) manda, se estiver definida.
- Senão, o padrão vem de ``app/variante.py`` (gravado pelo build): PySide6 na versão normal, PyQt5 na Server 2016.
"""
import os

try:
    from app.variante import QT_API as _QT_API_PADRAO
except ImportError:  # pragma: no cover - arquivo sempre existe no repositório
    _QT_API_PADRAO = "pyside6"

os.environ.setdefault("QT_API", _QT_API_PADRAO)
