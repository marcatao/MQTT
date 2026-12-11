"""Caixa "Iniciar junto com o Windows" (app/gui/inicializacao_windows.py) com um registro falso."""
from __future__ import annotations

import pytest

pytest.importorskip("qtpy.QtWidgets")

from qtpy.QtCore import QSettings  # noqa: E402

from app.config import Config  # noqa: E402
from app.gui.inicializacao_windows import (  # noqa: E402
    MOTIVO_SO_EXE,
    MOTIVO_SO_WINDOWS,
    NOME_VALOR,
    InicializacaoWindows,
    RegistroMemoria,
)
from tests.fake_bridge import FakePipelineBridge  # noqa: E402
from tests.test_janela import CofreFalso, qapp  # noqa: E402,F401

EXE = r"C:\Integrador\v0.1.40\MQTT-SQLServer\MQTT-SQLServer.exe"
EXE_ANTIGO = r"C:\Integrador\v0.1.39\MQTT-SQLServer\MQTT-SQLServer.exe"


def _ini(registro=None, exe=EXE, plataforma="win32", congelado=True):
    return InicializacaoWindows(registro if registro is not None else RegistroMemoria(), executavel=exe,
                                plataforma=plataforma, congelado=congelado)


def test_comando_com_aspas_e_auto_conectar():
    assert _ini().comando == f'"{EXE}" --auto-conectar'


def test_liga_desliga_no_registro():
    reg = RegistroMemoria()
    ini = _ini(reg)
    assert not ini.ligado()
    assert ini.definir(True) is None
    assert reg.valores == {NOME_VALOR: f'"{EXE}" --auto-conectar'}
    assert ini.ligado()
    assert ini.definir(False) is None
    assert reg.valores == {} and not ini.ligado()


def test_indisponivel_fora_do_exe_e_fora_do_windows():
    dev = _ini(congelado=False)
    assert not dev.disponivel and dev.motivo_indisponivel == MOTIVO_SO_EXE
    assert dev.definir(True) == MOTIVO_SO_EXE
    linux = _ini(plataforma="linux")
    assert not linux.disponivel and linux.motivo_indisponivel == MOTIVO_SO_WINDOWS
    assert not linux.ligado()


def test_regrava_o_caminho_quando_a_pasta_muda():
    reg = RegistroMemoria({NOME_VALOR: f'"{EXE_ANTIGO}" --auto-conectar'})
    ini = _ini(reg)
    assert ini.atualizar_caminho()
    assert reg.valores[NOME_VALOR] == f'"{EXE}" --auto-conectar'
    assert not ini.atualizar_caminho()  # já está certo


def test_desligado_nao_e_ligado_ao_atualizar_caminho():
    reg = RegistroMemoria()
    assert not _ini(reg).atualizar_caminho()
    assert reg.valores == {}


def test_erro_de_gravacao_vira_mensagem():
    reg = RegistroMemoria()
    reg.falhar = PermissionError(5, "Acesso negado")
    msg = _ini(reg).definir(True)
    assert msg and "Acesso negado" in msg


# ------------------------------------------------------------------ na janela
@pytest.fixture
def janela_com(qapp, tmp_path):  # noqa: F811
    criadas = []

    def _montar(ini):
        from app.gui.janela import JanelaPrincipal

        config = Config()
        config.mosquitto.iniciar_automaticamente = False
        settings = QSettings(str(tmp_path / "gui.ini"), QSettings.Format.IniFormat)
        j = JanelaPrincipal(FakePipelineBridge(config, ciclo=0, intervalo=3600), config, settings=settings,
                            tema="claro", cofre=CofreFalso(), inicializacao=ini)
        criadas.append(j)
        return j

    yield _montar
    for j in criadas:
        j.close()


def test_caixa_reflete_o_registro_e_regrava_o_caminho(janela_com):
    reg = RegistroMemoria({NOME_VALOR: f'"{EXE_ANTIGO}" --auto-conectar'})
    j = janela_com(_ini(reg))
    caixa = j.opcao_iniciar_windows
    assert caixa.isEnabled() and caixa.isChecked()
    assert reg.valores[NOME_VALOR] == f'"{EXE}" --auto-conectar'  # abriu de outra pasta: caminho atualizado
    assert "caminho do programa atualizado" in j.logs.texto()


def test_marcar_e_desmarcar_grava_no_registro(janela_com):
    reg = RegistroMemoria()
    j = janela_com(_ini(reg))
    caixa = j.opcao_iniciar_windows
    assert not caixa.isChecked()
    caixa.setChecked(True)
    assert reg.valores == {NOME_VALOR: f'"{EXE}" --auto-conectar'}
    assert "vai abrir junto com o Windows" in j.logs.texto()
    caixa.setChecked(False)
    assert reg.valores == {}


def test_falha_ao_gravar_desmarca_e_avisa(janela_com):
    reg = RegistroMemoria()
    j = janela_com(_ini(reg))
    reg.falhar = PermissionError(5, "Acesso negado")
    j.opcao_iniciar_windows.setChecked(True)
    assert not j.opcao_iniciar_windows.isChecked()  # o registro manda
    assert "Acesso negado" in j.logs.texto()


def test_em_desenvolvimento_a_caixa_fica_desabilitada_com_dica(janela_com):
    j = janela_com(_ini(congelado=False))
    caixa = j.opcao_iniciar_windows
    assert not caixa.isEnabled() and not caixa.isChecked()
    assert MOTIVO_SO_EXE in caixa.toolTip()
