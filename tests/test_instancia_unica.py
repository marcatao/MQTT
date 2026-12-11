"""Instância única (app/gui/instancia_unica.py) e o reinício do vigia com ela.

O segundo "clique no .exe" roda em outro processo (tests/instancia_aux.py), como na vida real; este processo faz o
papel da instância que já está aberta e processa eventos enquanto espera a resposta.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

pytest.importorskip("qtpy.QtWidgets")

from qtpy.QtCore import QCoreApplication  # noqa: E402

from app.gui.instancia_unica import InstanciaUnica, nome_padrao  # noqa: E402
from tests.test_janela import esperar, qapp  # noqa: E402,F401

RAIZ = Path(__file__).resolve().parent.parent


@pytest.fixture
def nome():
    return f"teste-instancia-{uuid.uuid4().hex[:8]}"


def _outro_processo(nome: str, pasta: Path, reinicio: bool = False, segurar: float = 0.0) -> subprocess.Popen:
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    return subprocess.Popen([sys.executable, "-m", "tests.instancia_aux", nome, str(pasta), "1" if reinicio else "0",
                             str(segurar)], cwd=str(RAIZ), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True)


def _resultado(proc: subprocess.Popen, timeout: float = 30.0) -> str:
    """Espera o outro processo terminar, processando os eventos desta instância (que responde pelo canal)."""
    fim = time.monotonic() + timeout
    while proc.poll() is None and time.monotonic() < fim:
        QCoreApplication.processEvents()
        time.sleep(0.02)
    if proc.poll() is None:
        proc.kill()
        pytest.fail("o outro processo não terminou")
    saida, erro = proc.communicate()
    assert proc.returncode == 0, erro
    return saida.strip()


def test_nome_por_usuario():
    assert nome_padrao().startswith("Alumbra-MQTT-SQLServer-")
    assert " " not in nome_padrao()


def test_trava_no_mesmo_processo(qapp, tmp_path, nome):  # noqa: F811
    a = InstanciaUnica(nome, str(tmp_path))
    b = InstanciaUnica(nome, str(tmp_path))
    assert a.adquirir()
    assert not b.adquirir(0)
    a.liberar()
    assert b.adquirir(0)
    b.liberar()


def test_segunda_abertura_mostra_a_primeira_e_sai(qapp, tmp_path, nome):  # noqa: F811
    a = InstanciaUnica(nome, str(tmp_path))
    pedidos = []
    a.pedido_mostrar.connect(lambda: pedidos.append(True))
    assert a.adquirir()
    try:
        assert _resultado(_outro_processo(nome, tmp_path)) == "saiu"
        assert esperar(lambda: pedidos == [True])
    finally:
        a.liberar()


def test_sem_outra_instancia_a_nova_roda(qapp, tmp_path, nome):  # noqa: F811
    assert _resultado(_outro_processo(nome, tmp_path)).startswith("primeira")


def test_abrir_enquanto_a_anterior_fecha_espera_e_abre(qapp, tmp_path, nome):  # noqa: F811
    a = InstanciaUnica(nome, str(tmp_path))
    assert a.adquirir()
    a.encerrando = True  # closeEvent em andamento (gravando o último lote, parando o Mosquitto)
    proc = _outro_processo(nome, tmp_path)
    fim = time.monotonic() + 1.5
    while time.monotonic() < fim:  # responde "encerrando" e só depois solta a trava
        QCoreApplication.processEvents()
        time.sleep(0.02)
    a.liberar()
    assert _resultado(proc).startswith("primeira")


def test_reinicio_espera_a_trava_da_anterior(qapp, tmp_path, nome):  # noqa: F811
    """--auto-conectar: a nova espera a anterior soltar a trava (em vez de mostrar a anterior e sair)."""
    a = InstanciaUnica(nome, str(tmp_path))
    assert a.adquirir()
    proc = _outro_processo(nome, tmp_path, reinicio=True)
    time.sleep(1.0)
    a.liberar()
    assert _resultado(proc).startswith("primeira")


def test_trava_de_processo_morto_nao_bloqueia(qapp, tmp_path, nome):  # noqa: F811
    """Programa que caiu (falta de energia, kill): a trava velha é reconhecida pelo PID e a nova abre."""
    proc = _outro_processo(nome, tmp_path, segurar=30)
    linha = ""
    fim = time.monotonic() + 15
    while not linha and time.monotonic() < fim:
        linha = proc.stdout.readline().strip()
    assert linha.startswith("primeira")
    proc.kill()
    proc.wait()
    b = InstanciaUnica(nome, str(tmp_path))
    assert b.adquirir(5000)
    b.liberar()


def test_reinicio_do_vigia_solta_a_trava_antes_de_abrir_a_nova(qapp, tmp_path, nome):  # noqa: F811
    """A janela solta a trava ANTES de abrir a nova instância: a nova (outro processo, --auto-conectar) abre na hora,
    sem esperar; e se a nova não abrir, a antiga pega a trava de volta."""
    from qtpy.QtCore import QSettings

    from app.config import Config
    from app.gui.janela import JanelaPrincipal
    from tests.fake_bridge import FakePipelineBridge
    from tests.test_janela import CofreFalso

    inst = InstanciaUnica(nome, str(tmp_path))
    assert inst.adquirir()
    vista = {}
    processos = []

    def iniciar(cmd):
        vista["trava_ao_abrir_nova"] = inst.ativa
        processos.append(_outro_processo(nome, tmp_path, reinicio=True))
        return True

    config = Config()
    config.mosquitto.iniciar_automaticamente = False
    settings = QSettings(str(tmp_path / "gui.ini"), QSettings.Format.IniFormat)
    janela = JanelaPrincipal(FakePipelineBridge(config, ciclo=0, intervalo=3600), config, settings=settings,
                             tema="claro", cofre=CofreFalso(), iniciar_processo=iniciar, sair=lambda: None)
    janela.definir_instancia(inst)
    try:
        janela._reiniciar("Sem leitura há 60 min — reiniciando o programa")
        assert vista["trava_ao_abrir_nova"] is False
        saida = _resultado(processos[0])
        assert saida.startswith("primeira")
        assert float(saida.split()[1]) < 3.0  # não precisou esperar a antiga
    finally:
        janela.close()
        inst.liberar()


def test_reinicio_que_falha_retoma_a_trava(qapp, tmp_path, nome):  # noqa: F811
    from qtpy.QtCore import QSettings

    from app.config import Config
    from app.gui.janela import JanelaPrincipal
    from tests.fake_bridge import FakePipelineBridge
    from tests.test_janela import CofreFalso

    inst = InstanciaUnica(nome, str(tmp_path))
    assert inst.adquirir()
    config = Config()
    config.mosquitto.iniciar_automaticamente = False
    settings = QSettings(str(tmp_path / "gui.ini"), QSettings.Format.IniFormat)
    janela = JanelaPrincipal(FakePipelineBridge(config, ciclo=0, intervalo=3600), config, settings=settings,
                             tema="claro", cofre=CofreFalso(), iniciar_processo=lambda cmd: False,
                             sair=lambda: None)
    janela.definir_instancia(inst)
    try:
        janela._reiniciar("teste")
        assert inst.ativa  # a janela continua aberta e continua sendo a instância única
    finally:
        janela.close()
    assert not inst.ativa  # fechar solta a trava
