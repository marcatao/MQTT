"""Janela minimizada (servidor 24/7): Clientes, Apontamentos e as caixas não redesenham a cada evento; ao restaurar,
tudo aparece. Os dados continuam sendo processados (as regras não mudam)."""
from __future__ import annotations

import json
from datetime import datetime

import pytest

pytest.importorskip("qtpy.QtWidgets")

from qtpy.QtCore import QCoreApplication, QSettings  # noqa: E402

from app.config import Config  # noqa: E402
from tests.fake_bridge import FakePipelineBridge  # noqa: E402
from tests.test_janela import CofreFalso, esperar, qapp  # noqa: E402,F401


@pytest.fixture
def janela(qapp, tmp_path):  # noqa: F811
    from app.gui.janela import JanelaPrincipal

    config = Config()
    config.mosquitto.iniciar_automaticamente = False
    settings = QSettings(str(tmp_path / "gui.ini"), QSettings.Format.IniFormat)
    j = JanelaPrincipal(FakePipelineBridge(config, ciclo=0, intervalo=3600), config, settings=settings,
                        tema="claro", cofre=CofreFalso())
    j.show()
    yield j
    j.close()


def test_minimizada_acumula_e_restaura(janela):
    j = janela
    j.definir_pausado(True)
    sinais = []
    j.painel_clientes.modelo.dataChanged.connect(lambda *a: sinais.append(a))
    j.logs.adicionar("10:00:00", "INFO", "linha enquanto minimizada")
    j.painel_mosquitto.caixa.adicionar("saida", "saída enquanto minimizada")
    agora = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    j.bridge.dispositivo_visto.emit("Teste_Alumbra", "NOVUS/Teste_Alumbra/events", agora)
    QCoreApplication.processEvents()
    j.painel_clientes.tique()
    for _ in range(30):  # o lote das caixas (150 ms) não é descarregado enquanto minimizada
        QCoreApplication.processEvents()
    assert "linha enquanto minimizada" not in j.logs.caixa.toPlainText()
    assert "saída enquanto minimizada" not in j.painel_mosquitto.caixa.toPlainText()
    assert sinais == []                                  # tique e dados novos: nada repassado à tabela
    assert j.painel_clientes.registro.linhas            # mas o dispositivo foi registrado (regras seguem)
    assert j.painel_clientes.modelo.sujo

    j.definir_pausado(False)
    assert esperar(lambda: "linha enquanto minimizada" in j.logs.caixa.toPlainText())
    assert esperar(lambda: "saída enquanto minimizada" in j.painel_mosquitto.caixa.toPlainText())
    assert sinais and not j.painel_clientes.modelo.sujo
    assert j.painel_clientes.filtro.rowCount() == 1


def test_texto_e_salvar_funcionam_minimizada(janela):
    j = janela
    j.definir_pausado(True)
    j.logs.adicionar("10:00:00", "ERRO", "erro importante")
    assert "erro importante" in j.logs.texto()  # Copiar/Salvar descarregam antes


def test_apontamentos_remede_colunas_ao_restaurar(janela):
    j = janela
    painel = j.painel_apontamentos
    j.definir_pausado(True)
    ciclo = {"quando": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"), "proxima": None, "minutos": 3, "ok": True,
             "mensagem": "", "criados": 0, "alterados": 0, "excluidos": 0,
             "maquinas": [{"maquina_id": 1, "codigo": "INJ-01", "nome": "Injetora 1", "canais": ["chd1"]}]}
    painel.ao_ciclo(json.dumps(ciclo))
    assert painel.modelo.rowCount() == 1  # os dados entram
    assert painel._colunas_sujas
    j.definir_pausado(False)
    assert not painel._colunas_sujas


def test_evento_de_minimizar_pausa(janela):
    j = janela
    j.showMinimized()
    QCoreApplication.processEvents()
    if not j.isMinimized():  # plataforma offscreen pode ignorar o estado da janela
        pytest.skip("a plataforma não minimiza janelas")
    assert j._pausado
    j.showNormal()
    QCoreApplication.processEvents()
    assert not j._pausado
