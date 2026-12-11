"""Usuário e senha do broker MQTT no cartão "Broker MQTT" (decidido com o usuário em 01/12/2026).

Roda sem tela (QT_QPA_PLATFORM=offscreen) com o bridge falso e cofres falsos: o keyring real nunca é tocado.
Nenhuma senha real: só as fictícias dos testes.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("qtpy.QtWidgets")

from qtpy.QtCore import QSettings  # noqa: E402
from qtpy.QtWidgets import QLineEdit  # noqa: E402

from app.config import Config  # noqa: E402
from app.gui import credenciais  # noqa: E402
from app.gui.janela import AVISO_MQTT_SEM_SENHA, JanelaPrincipal  # noqa: E402
from tests.fake_bridge import FakePipelineBridge  # noqa: E402
from tests.test_janela import CofreFalso, esperar, qapp  # noqa: E402,F401

SENHA_BROKER = "senha-broker-ficticia"


@pytest.fixture
def montar(qapp, tmp_path):  # noqa: F811
    criadas = []

    def _montar(config=None, cofre_mqtt=None, valores=None, nome="gui.ini"):
        settings = QSettings(str(tmp_path / nome), QSettings.Format.IniFormat)
        for chave, valor in (valores or {}).items():
            settings.setValue(chave, valor)
        settings.sync()
        config = config or Config()
        config.mosquitto.iniciar_automaticamente = False
        bridge = FakePipelineBridge(config)
        cofre_mqtt = cofre_mqtt if cofre_mqtt is not None else CofreFalso()
        janela = JanelaPrincipal(bridge, config, settings=settings, tema="claro", cofre=CofreFalso(),
                                 cofre_mqtt=cofre_mqtt)
        janela.show()
        criadas.append(janela)
        return janela, bridge, settings, cofre_mqtt

    yield _montar
    for j in criadas:
        j.close()


def _textos_atividade(janela) -> str:
    janela.logs.descarregar()
    return janela.logs.caixa.toPlainText()


def test_campos_existem_e_senha_oculta(montar):
    janela, *_ = montar()
    assert janela.campo_usuario_mqtt.text() == ""
    assert janela.campo_senha_mqtt.echoMode() == QLineEdit.EchoMode.Password
    assert "anônima" in janela.campo_usuario_mqtt.toolTip()
    assert "anônima" in janela.campo_senha_mqtt.toolTip()
    assert not janela.opcao_lembrar_mqtt.isChecked()
    janela._acao_olho_mqtt.trigger()
    assert janela.campo_senha_mqtt.echoMode() == QLineEdit.EchoMode.Normal
    janela._acao_olho_mqtt.trigger()
    assert janela.campo_senha_mqtt.echoMode() == QLineEdit.EchoMode.Password


def test_conectar_passa_credenciais(montar):
    janela, bridge, *_ = montar()
    janela.campo_usuario_mqtt.setText(" integrador ")
    janela.campo_senha_mqtt.setText(SENHA_BROKER)
    janela.botao_conectar.click()
    assert bridge.chamadas[-1][0] == "conectar"
    assert bridge.credenciais_conectar[-1] == ("integrador", SENHA_BROKER)


def test_usuario_vazio_e_anonimo(montar):
    janela, bridge, *_ = montar()
    janela.campo_senha_mqtt.setText("sobrou")  # sem usuário a senha não vai
    janela.botao_conectar.click()
    assert bridge.credenciais_conectar[-1] == ("", "")


def test_campos_travados_enquanto_conectado(montar):
    janela, bridge, *_ = montar()
    janela.botao_conectar.click()
    assert esperar(lambda: janela.estado == "conectado")
    for w in (janela.campo_usuario_mqtt, janela.campo_senha_mqtt, janela.opcao_lembrar_mqtt):
        assert not w.isEnabled()
    janela.botao_conectar.click()
    assert esperar(lambda: janela.estado == "desconectado")
    for w in (janela.campo_usuario_mqtt, janela.campo_senha_mqtt, janela.opcao_lembrar_mqtt):
        assert w.isEnabled()


def test_senha_nunca_no_qsettings(montar, tmp_path):
    janela, _, settings, cofre = montar()
    janela.campo_usuario_mqtt.setText("integrador")
    janela.campo_senha_mqtt.setText(SENHA_BROKER)
    janela.opcao_lembrar_mqtt.setChecked(True)
    janela.botao_conectar.click()
    janela.close()
    settings.sync()
    assert settings.value("mqtt/usuario") == "integrador"
    assert str(settings.value("mqtt/lembrar_senha")).lower() == "true"
    assert settings.value("mqtt/senha") is None
    assert SENHA_BROKER not in (tmp_path / "gui.ini").read_text(encoding="utf-8")
    assert SENHA_BROKER not in _textos_atividade(janela)
    assert cofre.dados == {"integrador": SENHA_BROKER}


def test_lembrar_e_esquecer_no_cofre(montar):
    cofre = CofreFalso()
    janela, *_ = montar(cofre_mqtt=cofre, nome="a.ini")
    janela.campo_usuario_mqtt.setText("integrador")
    janela.campo_senha_mqtt.setText(SENHA_BROKER)
    janela.opcao_lembrar_mqtt.setChecked(True)
    janela.close()
    assert cofre.dados == {"integrador": SENHA_BROKER}

    # reabrir: usuário do QSettings e senha do cofre
    janela2, *_ = montar(cofre_mqtt=cofre, nome="a.ini")
    assert janela2.campo_usuario_mqtt.text() == "integrador"
    assert janela2.campo_senha_mqtt.text() == SENHA_BROKER
    assert janela2.opcao_lembrar_mqtt.isChecked()

    # desmarcar apaga do cofre
    janela2.opcao_lembrar_mqtt.setChecked(False)
    janela2.close()
    assert cofre.dados == {}

    janela3, *_ = montar(cofre_mqtt=cofre, nome="a.ini")
    assert janela3.campo_usuario_mqtt.text() == "integrador"
    assert janela3.campo_senha_mqtt.text() == ""
    assert not janela3.opcao_lembrar_mqtt.isChecked()


def test_trocar_usuario_apaga_senha_do_anterior(montar):
    cofre = CofreFalso({"antigo": "x"})
    janela, *_ = montar(cofre_mqtt=cofre, valores={"mqtt/usuario": "antigo", "mqtt/lembrar_senha": True})
    assert janela.campo_senha_mqtt.text() == "x"
    janela.campo_usuario_mqtt.setText("novo")
    janela.campo_senha_mqtt.setText(SENHA_BROKER)
    janela.close()
    assert cofre.dados == {"novo": SENHA_BROKER}


def test_fallback_do_config(montar):
    config = Config()
    config.mqtt.usuario = "do_config"
    config.mqtt.senha = SENHA_BROKER
    janela, bridge, *_ = montar(config=config)
    assert janela.campo_usuario_mqtt.text() == "do_config"
    assert janela.campo_senha_mqtt.text() == SENHA_BROKER
    janela.botao_conectar.click()
    assert bridge.credenciais_conectar[-1] == ("do_config", SENHA_BROKER)


def test_qsettings_vale_mais_que_config_e_cofre_mais_que_config(montar):
    config = Config()
    config.mqtt.usuario = "do_config"
    config.mqtt.senha = "senha-config"
    cofre = CofreFalso({"da_tela": SENHA_BROKER})
    janela, *_ = montar(config=config, cofre_mqtt=cofre,
                        valores={"mqtt/usuario": "da_tela", "mqtt/lembrar_senha": True})
    assert janela.campo_usuario_mqtt.text() == "da_tela"
    assert janela.campo_senha_mqtt.text() == SENHA_BROKER


def test_cofre_sem_senha_usa_config(montar):
    config = Config()
    config.mqtt.senha = "senha-config"
    janela, *_ = montar(config=config, cofre_mqtt=CofreFalso(),
                        valores={"mqtt/usuario": "integrador", "mqtt/lembrar_senha": True})
    assert janela.campo_senha_mqtt.text() == "senha-config"


def test_auto_conectar_com_credenciais_salvas(montar):
    cofre = CofreFalso({"integrador": SENHA_BROKER})
    janela, bridge, *_ = montar(cofre_mqtt=cofre, valores={"mqtt/usuario": "integrador", "mqtt/lembrar_senha": True})
    janela.auto_conectar(reinicio=True)
    assert bridge.credenciais_conectar[-1] == ("integrador", SENHA_BROKER)
    assert AVISO_MQTT_SEM_SENHA not in _textos_atividade(janela)


def test_auto_conectar_usuario_sem_senha_avisa_e_conecta(montar):
    janela, bridge, *_ = montar(valores={"mqtt/usuario": "integrador"})
    janela.auto_conectar()
    assert bridge.credenciais_conectar[-1] == ("integrador", "")
    assert AVISO_MQTT_SEM_SENHA in _textos_atividade(janela)


def test_cofre_real_usa_servico_do_broker(monkeypatch):
    """CofreSenhas("MQTT Broker") fala com o keyring nesse serviço (keyring falso, nunca o real)."""
    import sys
    import types

    guardado: dict = {}
    falso = types.ModuleType("keyring")
    falso.get_password = lambda servico, conta: guardado.get((servico, conta))
    falso.set_password = lambda servico, conta, senha: guardado.__setitem__((servico, conta), senha)

    def apagar(servico, conta):
        guardado.pop((servico, conta), None)

    falso.delete_password = apagar
    erros = types.ModuleType("keyring.errors")
    erros.PasswordDeleteError = type("PasswordDeleteError", (Exception,), {})
    falso.errors = erros
    monkeypatch.setitem(sys.modules, "keyring", falso)
    monkeypatch.setitem(sys.modules, "keyring.errors", erros)

    cofre = credenciais.CofreSenhas(credenciais.SERVICO_MQTT)
    assert cofre.salvar("integrador", SENHA_BROKER) is None
    assert guardado == {("MQTT Broker", "integrador"): SENHA_BROKER}
    assert cofre.ler("integrador") == (SENHA_BROKER, None)
    assert cofre.apagar("integrador") is None
    assert guardado == {}
    # o do SQL continua no serviço antigo
    assert credenciais.CofreSenhas().servico == "MQTT SQL Server"


def test_sem_cofre_mqtt_injetado_nao_toca_keyring(qapp, tmp_path):  # noqa: F811
    settings = QSettings(str(tmp_path / "x.ini"), QSettings.Format.IniFormat)
    config = Config()
    config.mosquitto.iniciar_automaticamente = False
    janela = JanelaPrincipal(FakePipelineBridge(config), config, settings=settings, tema="claro", cofre=CofreFalso())
    try:
        assert isinstance(janela.cofre_mqtt, credenciais.CofreMemoria)
    finally:
        janela.close()
