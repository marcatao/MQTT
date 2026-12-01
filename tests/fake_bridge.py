"""PipelineBridge falso para desenvolver e testar a GUI sem broker nem banco.

Segue exatamente o contrato de `app/bridge.py` descrito no CLAUDE.md e emite os sinais a partir de uma
thread própria, como o bridge real (o Qt entrega na thread da GUI por conexão enfileirada).
"""
from __future__ import annotations

import json
import math
import random
import threading
import time
from datetime import datetime

from paho.mqtt.client import topic_matches_sub
from PySide6.QtCore import QObject, Signal

from app.config import Config, SqlServerConfig

# Tópicos por dispositivo (CLAUDE.md, "Tópicos por dispositivo e tópicos não ouvidos"): os que o aparelho publica e
# os que ele recebe (o integrador publica neles).
CHAVES_TOPICOS = ("events", "config", "ack_config", "command", "ack_command")
CHAVES_PUBLICADAS = ("events", "ack_config", "ack_command")

AMOSTRAS = [
    ("NOVUS/Teste_Alumbra/logbox01", "JSON", 6),
    ("NOVUS/Teste_Alumbra/logbox02", "JSON", 4),
    ("NOVUS/Teste_Alumbra/fieldlogger", "tabular (;)", 8),
]


class FakePipelineBridge(QObject):
    status_alterado = Signal(str, str)
    log = Signal(str, str, str)
    contadores = Signal(int, int, int)
    teste_sql_concluido = Signal(bool, str)
    proxima_gravacao = Signal(float)   # epoch do próximo ciclo (alinhado ao relógio)
    ultima_gravacao_ok = Signal(str)   # ISO local da última gravação com sucesso no SQL
    ultima_leitura = Signal(str)       # ISO local da última mensagem recebida
    dispositivo_visto = Signal(str, str, str)  # (device_id, tópico, ISO local); máx. 1 a cada 5 s por device
    erro_registrado = Signal(str)      # JSON de UM erro; 1 sinal para cada +1 no contador de erros
    canais_vistos = Signal(str, str)   # (device_id, JSON lista ["chd1","chd2"]) quando o conjunto de canais muda
    diagnostico_dispositivo = Signal(str, str)  # (device_id, JSON do objeto "diag" do DigiRail)
    resposta_comando = Signal(str, str, bool, str)  # (device_id, "reset_counters"|"diag"|"reiniciar", sucesso, msg)
    reinicio_etapa = Signal(str, str)  # (device_id, "Relé acionado" | "Aguardando o aparelho voltar…")
    # JSON lista de {codigo, nome, endereco, topico, ultimo_sinal_em, protocolo, maquina, unidade}
    dispositivos_oee = Signal(str)
    apontamentos_atualizados = Signal(str)  # JSON do ciclo dos apontamentos reais (ver app/bridge.py)
    recalculo_concluido = Signal(int, str, bool, str)  # (maquina_id, dia, sucesso, mensagem)

    def __init__(self, config: Config, parent=None, *, atraso_conexao: float = 0.2,
                 intervalo: float = 0.05, falhar_conexao: bool = False, sql_ok: bool = True,
                 semente: int | None = 7, ciclo: float = 60.0, responder_comandos: bool = True,
                 atraso_resposta: float = 0.3, comandos_ok: bool = True, reinicio_ok: bool = True):
        super().__init__(parent)
        self.config = config
        self.atraso_conexao = atraso_conexao
        self.intervalo = intervalo
        self.falhar_conexao = falhar_conexao
        self.sql_ok = sql_ok
        self.ciclo = ciclo  # segundos entre gravações (0 = sem ciclo: não emite proxima_gravacao)
        self._rng = random.Random(semente)
        self._parar = threading.Event()
        self._thread: threading.Thread | None = None
        self.chamadas: list[tuple] = []
        self.credenciais_conectar: list[tuple[str | None, str | None]] = []  # (usuario, senha) de cada conectar
        self.sql: SqlServerConfig | None = None
        self.recebidas = self.gravadas = self.erros = 0
        self._visto_em: dict[str, float] = {}
        # Comandos ao dispositivo: com responder_comandos=False os testes emitem a resposta à mão.
        self.responder_comandos = responder_comandos
        self.atraso_resposta = atraso_resposta
        self.comandos_ok = comandos_ok
        self.reinicio_ok = reinicio_ok
        self._diag_enviado: set[str] = set()
        # Tópicos por dispositivo, em memória (o bridge real grava em dispositivos.json).
        self._topicos_salvos: dict[str, dict[str, str]] = {}
        self._assinatura = config.mqtt.topico  # última assinatura usada (antes de conectar: a do config)
        self.conectado_broker = False

    # ----- ajudas para testes e capturas (emitem como o bridge real) -----
    def emitir_dispositivo(self, device_id: str, topico: str, iso: str | None = None) -> None:
        """Emite `dispositivo_visto` direto: use só para simular uma LEITURA DE CONTAGEM (channels)."""
        self.dispositivo_visto.emit(device_id, topico, iso or _iso_agora())

    def emitir_mensagem(self, device_id: str, topico: str, tipo: str = "contagem", iso: str | None = None) -> bool:
        """Simula uma mensagem recebida, como o core (CLAUDE.md, 11/11/2026): só a leitura de contagem
        (`tipo="contagem"`, objeto `channels`) emite `dispositivo_visto`; "diag", "resposta" e "evento" não.
        Devolve True se emitiu."""
        if tipo != "contagem":
            return False
        self.emitir_dispositivo(device_id, topico, iso)
        return True

    def emitir_erro(self, categoria: str, mensagem: str, topico: str | None = None, detalhe: str | None = None,
                    payload: str | None = None, quando: str | None = None) -> None:
        self.erro_registrado.emit(json.dumps({
            "quando": quando or _iso_agora(), "categoria": categoria, "mensagem": mensagem, "topico": topico,
            "detalhe": detalhe, "payload": payload[:2000] if payload else None}, ensure_ascii=False))

    def emitir_canais(self, device_id: str, canais: list[str]) -> None:
        self.canais_vistos.emit(device_id, json.dumps(list(canais)))

    def emitir_diag(self, device_id: str, diag: dict) -> None:
        self.diagnostico_dispositivo.emit(device_id, json.dumps(diag, ensure_ascii=False))

    def emitir_resposta(self, device_id: str, comando: str, sucesso: bool, mensagem: str) -> None:
        self.resposta_comando.emit(device_id, comando, sucesso, mensagem)

    def emitir_etapa(self, device_id: str, texto: str) -> None:
        self.reinicio_etapa.emit(device_id, texto)

    def emitir_oee(self, itens: list[dict] | None = None) -> list[dict]:
        """Emite `dispositivos_oee` com a lista dada (ou a de exemplo); devolve a lista."""
        lista = list(itens) if itens is not None else dispositivos_oee_exemplo()
        self.dispositivos_oee.emit(json.dumps(lista, ensure_ascii=False))
        return lista

    def emitir_apontamentos(self, resultado: dict | None = None, **campos) -> dict:
        """Emite `apontamentos_atualizados` com um ciclo de exemplo (ou o `resultado` dado); devolve o dict."""
        dados = dict(resultado) if resultado is not None else apontamentos_exemplo(self.minutos_apontamentos)
        dados.update(campos)
        self.apontamentos_atualizados.emit(json.dumps(dados, ensure_ascii=False))
        return dados

    # ----- contrato -----
    minutos_apontamentos: float = 3.0

    def definir_periodicidade_apontamentos(self, minutos: float) -> None:
        self.chamadas.append(("definir_periodicidade_apontamentos", float(minutos)))
        self.minutos_apontamentos = float(minutos)

    def executar_apontamentos_agora(self) -> None:
        self.chamadas.append(("executar_apontamentos_agora",))
        if not self.responder_comandos:
            return

        def trabalho():
            time.sleep(self.atraso_resposta)
            self.emitir_apontamentos()

        threading.Thread(target=trabalho, daemon=True).start()

    def recalcular_dia_apontamentos(self, maquina_id: int, dia: str) -> None:
        self.chamadas.append(("recalcular_dia_apontamentos", int(maquina_id), str(dia)))
        if not self.responder_comandos:
            return

        def trabalho():
            time.sleep(self.atraso_resposta)
            d = datetime.strptime(dia, "%Y-%m-%d")
            self.recalculo_concluido.emit(int(maquina_id), dia, True,
                                          f"Recalculado desde {d:%d/%m}: 2 criados, 3 atualizados, 1 excluídos "
                                          "(1 manual apagado).")
            self.emitir_apontamentos()

        threading.Thread(target=trabalho, daemon=True).start()

    def definir_sql(self, sql: SqlServerConfig) -> None:
        self.chamadas.append(("definir_sql", sql))
        self.sql = sql

    def testar_sql(self, sql: SqlServerConfig) -> None:
        self.chamadas.append(("testar_sql", sql))

        def trabalho():
            time.sleep(0.15)
            if self.sql_ok:
                self.teste_sql_concluido.emit(
                    True, f"Conectado a {sql.servidor}, banco {sql.banco}.\nSQL Server 2019 (15.0.4375.4)")
            else:
                self.teste_sql_concluido.emit(
                    False, "Falha no login do usuário.\nConfira o usuário e a senha (erro 18456).")

        threading.Thread(target=trabalho, daemon=True).start()

    def conectar(self, broker: str, porta: int, topico: str, qos: int,
                 usuario: str | None = None, senha: str | None = None) -> None:
        # A tupla de `chamadas` não muda (testes antigos); as credenciais ficam em `credenciais_conectar`.
        self.chamadas.append(("conectar", broker, porta, topico, qos))
        self.credenciais_conectar.append((usuario, senha))
        self._assinatura = topico
        self._parar_thread()
        self._parar.clear()
        self._thread = threading.Thread(target=self._rodar, args=(broker, porta, topico, qos), daemon=True)
        self._thread.start()

    def desconectar(self) -> None:
        self.chamadas.append(("desconectar",))

        def trabalho():
            self._parar_thread()
            self.conectado_broker = False
            self._log("INFO", "Desconectado do broker.")
            self.status_alterado.emit("desconectado", "")

        threading.Thread(target=trabalho, daemon=True).start()

    def encerrar(self, timeout: float = 5.0) -> None:
        self.chamadas.append(("encerrar", timeout))
        self._parar_thread(timeout)

    def zerar_contadores(self, device_id: str, canais: list[int]) -> None:
        self.chamadas.append(("zerar_contadores", device_id, list(canais)))
        if not self.responder_comandos:
            return

        def trabalho():
            time.sleep(self.atraso_resposta)
            nomes = ", ".join(f"chd{n}" for n in canais)
            if self.comandos_ok:
                self.resposta_comando.emit(device_id, "reset_counters", True, f"Contadores zerados ({nomes}).")
            else:
                msg = "Sem resposta do dispositivo em 15 s."
                self.resposta_comando.emit(device_id, "reset_counters", False, msg)
                self.emitir_erro("comando", f"Falha ao zerar contadores em {device_id}: {msg}",
                                 f"NOVUS/{device_id}/command", f"Canais: {nomes}")

        threading.Thread(target=trabalho, daemon=True).start()

    def pedir_diagnostico(self, device_id: str) -> None:
        self.chamadas.append(("pedir_diagnostico", device_id))
        if not self.responder_comandos:
            return

        def trabalho():
            time.sleep(self.atraso_resposta)
            self.diagnostico_dispositivo.emit(device_id, json.dumps(diag_exemplo(device_id)))

        threading.Thread(target=trabalho, daemon=True).start()

    def reiniciar_dispositivo(self, device_id: str) -> None:
        """Como o core (CLAUDE.md, "Reiniciar pelo relé"): etapas "Relé acionado" e "Aguardando o aparelho
        voltar…", e depois resposta_comando(device, "reiniciar", …)."""
        self.chamadas.append(("reiniciar_dispositivo", device_id))
        if not self.responder_comandos:
            return

        def trabalho():
            time.sleep(self.atraso_resposta)
            self.reinicio_etapa.emit(device_id, "Relé acionado")
            time.sleep(self.atraso_resposta)
            self.reinicio_etapa.emit(device_id, "Aguardando o aparelho voltar…")
            time.sleep(self.atraso_resposta)
            if self.reinicio_ok:
                self.resposta_comando.emit(device_id, "reiniciar", True, "Reiniciado: voltou em 42 s")
            else:
                msg = "Não voltou em 3 min"
                self.resposta_comando.emit(device_id, "reiniciar", False, msg)
                self.emitir_erro("comando", f"Falha ao reiniciar {device_id}: {msg}",
                                 f"NOVUS/{device_id}/command", "Saída out1 ligada; o aparelho não voltou.")

        threading.Thread(target=trabalho, daemon=True).start()

    # ----- tópicos por dispositivo (versão em memória, fiel ao contrato) -----
    def topicos_padrao(self, device_id: str) -> dict[str, str]:
        d = self.config.dispositivos
        return {
            "events": f"NOVUS/{device_id}/events",
            "config": f"NOVUS/{device_id}/config",
            "ack_config": f"NOVUS/{device_id}/ack/config",
            "command": d.topico_comando.replace("{id}", device_id),
            "ack_command": d.topico_resposta.replace("{id}", device_id),
        }

    def topicos_do_dispositivo(self, device_id: str) -> dict[str, str]:
        self.chamadas.append(("topicos_do_dispositivo", device_id))
        salvos = self._topicos_salvos.get(device_id)
        return dict(salvos) if salvos is not None else self.topicos_padrao(device_id)

    def salvar_topicos_dispositivo(self, device_id: str, topicos: dict[str, str]) -> None:
        self.chamadas.append(("salvar_topicos_dispositivo", device_id, dict(topicos)))
        faltando = [k for k in CHAVES_TOPICOS if not str(topicos.get(k) or "").strip()]
        if faltando:
            raise ValueError(f"Tópicos vazios: {', '.join(faltando)}.")
        invalidos = [k for k in CHAVES_TOPICOS if any(c in topicos[k] for c in "+#")]
        if invalidos:
            raise ValueError(f"Tópico com + ou #: {', '.join(invalidos)}.")
        # Exatamente como veio (só strip nas pontas): "NOÏUS" continua "NOÏUS".
        self._topicos_salvos[device_id] = {k: str(topicos[k]).strip() for k in CHAVES_TOPICOS}

    def restaurar_topicos_padrao(self, device_id: str) -> None:
        self.chamadas.append(("restaurar_topicos_padrao", device_id))
        self._topicos_salvos.pop(device_id, None)

    def topicos_ouvidos(self) -> list[str]:
        """Filtros assinados agora: vazio sem conexão (como o bridge real)."""
        return self._filtros() if self.conectado_broker else []

    def _filtros(self) -> list[str]:
        """Assinatura do usuário + os tópicos publicados pelos aparelhos (salvos) que ela não cobre."""
        filtros = [self._assinatura] if self._assinatura else []
        for topicos in self._topicos_salvos.values():
            for chave in CHAVES_PUBLICADAS:
                t = topicos[chave]
                if t not in filtros and not any(_casa(f, t) for f in filtros):
                    filtros.append(t)
        return filtros

    def topico_coberto(self, topico: str) -> bool:
        """Mesmo desconectado responde pela última assinatura usada + os extras (como o bridge real)."""
        return any(_casa(f, topico) for f in self._filtros())

    # ----- simulação -----
    def _parar_thread(self, timeout: float = 2.0) -> None:
        self._parar.set()
        t = self._thread
        if t is not None and t is not threading.current_thread():
            t.join(timeout)
        self._thread = None

    def _emitir_proxima(self) -> float | None:
        if self.ciclo <= 0:
            return None
        agora = time.time()
        proxima = math.floor(agora / self.ciclo + 1) * self.ciclo  # alinhado: hh:mm:00 com ciclo de 60 s
        self.proxima_gravacao.emit(float(proxima))
        return proxima

    def _log(self, nivel: str, msg: str) -> None:
        self.log.emit(datetime.now().strftime("%H:%M:%S"), nivel, msg)

    def _rodar(self, broker: str, porta: int, topico: str, qos: int) -> None:
        self.status_alterado.emit("conectando", f"{broker}:{porta}")
        self._log("INFO", f"Conectando a {broker}:{porta}…")
        if self._parar.wait(self.atraso_conexao):
            return
        if self.falhar_conexao:
            self._log("ERRO", f"Não foi possível conectar a {broker}:{porta}: conexão recusada.")
            self.status_alterado.emit("erro", "Conexão recusada pelo broker")
            return
        self.conectado_broker = True
        self.status_alterado.emit("conectado", f"{broker}:{porta} · {topico}")
        self._log("INFO", f"Conectado. Assinando “{topico}” com QoS {qos}.")
        if self.sql and self.sql.habilitado:
            self._log("INFO", f"Gravando em {self.sql.servidor} / {self.sql.banco} ({self.sql.tabela}).")
        ultimo = 0.0
        n = 0
        proxima = self._emitir_proxima()
        while not self._parar.wait(self.intervalo):
            n += 1
            self.ultima_leitura.emit(_iso_agora())
            if proxima is not None and time.time() >= proxima:
                if self.sql and self.sql.habilitado and self.sql_ok:
                    self.ultima_gravacao_ok.emit(_iso_agora())
                proxima = self._emitir_proxima()
            sub, formato, campos = AMOSTRAS[n % len(AMOSTRAS)]
            self.recebidas += 1
            self._log("INFO", f"Mensagem em {sub} · {formato} · {campos} campos")
            device = sub.rsplit("/", 1)[-1]
            agora_m = time.monotonic()
            if n % 7 == 0:
                # Como o core: resposta de diagnóstico (ack/command) não é leitura → sem dispositivo_visto.
                self.emitir_mensagem(device, f"NOVUS/{device}/ack/command", "diag")
            elif agora_m - self._visto_em.get(device, -1e9) >= 5.0:  # como o bridge real: 1 a cada 5 s por device
                self._visto_em[device] = agora_m
                self.emitir_mensagem(device, sub, "contagem")
                if device not in self._diag_enviado:  # como o core: canais e diag na primeira vez que vê o device
                    self._diag_enviado.add(device)
                    self.emitir_canais(device, ["chd1", "chd2", "chd3"])
                    self.diagnostico_dispositivo.emit(device, json.dumps(diag_exemplo(device)))
            if n % 9 == 0:
                self.erros += 1
                self._log("AVISO", f"Campo “temp_3” sem valor numérico em {sub}; gravado como texto.")
                self.emitir_erro("payload", f"Leitura incompleta em {sub}: falta ts_unix.", sub,
                                 "Campos obrigatórios: pid, device_id, ts_unix. Enviada para a contingência.",
                                 json.dumps({"pid": 51387400 + n, "device_id": device,
                                             "channels": {"chd1_value": 67, "chd2_value": 119}}))
            elif n % 23 == 0:
                self.erros += 1
                self._log("ERRO", "Payload inválido em NOVUS/Teste_Alumbra/logbox02: JSON truncado (posição 118).")
                self.emitir_erro("payload", "Payload inválido: JSON truncado (posição 118).",
                                 "NOVUS/Teste_Alumbra/logbox02", "Expecting ',' delimiter: line 1 column 118",
                                 '{"pid":51387408,"device_id":"logbox02","channels":{"timestamp":17933867')
            else:
                self.gravadas += campos
            if n % 4 == 0:
                self._log("INFO", f"Lote gravado: {self._rng.randint(12, 40)} registros em {self._rng.randint(8, 30)} ms.")
            agora = time.monotonic()
            if agora - ultimo >= 0.2:
                ultimo = agora
                self.contadores.emit(self.recebidas, self.gravadas, self.erros)
        self.contadores.emit(self.recebidas, self.gravadas, self.erros)


def diag_exemplo(device_id: str) -> dict:
    """Objeto "diag" no formato do manual do DigiRail (p. 20–21): RSSI em texto, ipv4 em lista."""
    n = sum(map(ord, device_id)) % 40
    return {"error": 0, "title": f"DigiRail {device_id}", "location": "Fábrica", "curr_timestamp": int(time.time()),
            "cfg_timestamp": int(time.time()) - 86400, "fw_v": "1.23", "mqtt_queue": 0, "sn": f"{21000000 + n:08d}",
            "curr_rssi": str(50 + n % 20), "min_rssi": "-46", "max_rssi": "-87", "avg_rssi": "-58",
            "ipv4": [192, 168, 100, 50 + n], "gateway": [192, 168, 100, 1], "mask": [255, 255, 255, 0]}


def dispositivos_oee_exemplo() -> list[dict]:
    """Cadastro OEE.dbo.dispositivos_iot no formato de `dispositivos_oee` (como o core: `ultimo_sinal_em` já em ISO
    na hora local, convertido do UTC do OEE; `maquina` = "código – nome")."""
    agora = time.time()

    def local(segundos: float) -> str:  # o OEE grava UTC; o sinal leva a hora local
        return _iso(agora - segundos)

    return [
        {"codigo": "Teste_Alumbra", "nome": "Teste_Alumbra", "endereco": "192.168.100.50",
         "topico": "NOVUS/Teste_Alumbra/events", "ultimo_sinal_em": local(30), "protocolo": "mqtt",
         "maquina": "INJ01 – Injetora 01", "unidade": "manutencao"},
        {"codigo": "Prensa_07", "nome": "Prensa 07", "endereco": "192.168.100.64",
         "topico": "NOVUS/Prensa_07/events", "ultimo_sinal_em": local(3 * 3600 + 120), "protocolo": "mqtt",
         "maquina": "PRE07 – Prensa 07", "unidade": "manutencao"},
        {"codigo": "Embaladora_02", "nome": "Embaladora 02", "endereco": None,
         "topico": "NOVUS/Embaladora_02/events", "ultimo_sinal_em": None, "protocolo": "mqtt",
         "maquina": None, "unidade": "manutencao"},
    ]


def apontamentos_exemplo(minutos: float = 3.0) -> dict:
    """Resultado de um ciclo de apontamentos reais no formato de `apontamentos_atualizados`."""
    agora = time.time()
    return {
        "quando": _iso(agora), "proxima": _iso(agora + minutos * 60), "minutos": float(minutos), "ok": True,
        "mensagem": "Apontamentos reais: 2 máquinas, 1 criados, 2 atualizados, 0 excluídos",
        "criados": 1, "alterados": 2, "excluidos": 0,
        "maquinas": [
            {"maquina_id": 1, "codigo": "INJ01", "nome": "Injetora 01", "canais": "Teste_Alumbra/chd1_value",
             "micro_s": 60, "macro_s": 300, "legenda": "2", "legenda_descricao": "Produção Normal",
             "desde": _iso(agora - 1800), "ultima_producao": _iso(agora - 12), "apontamentos_hoje": 7,
             "ultima_leitura": _iso(agora - 5), "aviso": None, "diag": "ok", "turno": "dentro",
             "jornada": "Seg–Sex 05:00–14:48"},
            {"maquina_id": 2, "codigo": "INJ02", "nome": "Injetora 02",
             "canais": "Teste_Alumbra/chd2_value, Teste_Alumbra/chd3_value", "micro_s": 60, "macro_s": 300,
             "legenda": "98", "legenda_descricao": "Macro parada", "desde": _iso(agora - 3600),
             "ultima_producao": _iso(agora - 3600), "apontamentos_hoje": 4, "ultima_leitura": _iso(agora - 5),
             "aviso": None, "diag": "ok", "turno": "dentro",
             "jornada": "Seg–Qui 05:00–14:48, Sex 05:00–13:48"},
        ],
    }


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t).strftime("%Y-%m-%dT%H:%M:%S")


def _casa(filtro: str, topico: str) -> bool:
    try:
        return topic_matches_sub(filtro, topico)
    except (ValueError, TypeError):
        return False


def _iso_agora() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
