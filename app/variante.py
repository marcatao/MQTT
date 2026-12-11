"""Variante do programa (gravada pelo build; no repositório fica a versão normal).

- Normal (Windows 10/11): ``VARIANTE = ""`` e ``QT_API = "pyside6"`` (Qt 6).
- Windows Server 2016: ``build_exe.bat server2016`` grava ``VARIANTE = "Server 2016"`` e ``QT_API = "pyqt5"``
  (Qt 5.15, que ainda roda no Windows Server 2016 / Windows 10 1607). A variante aparece no título da janela.
"""
VARIANTE = ""
QT_API = "pyside6"
