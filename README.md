# Integrador Alumbra MQTT + SQL + Mosquitto

Iniciativa da Alumbra para **gerenciar os dispositivos IoT de um lugar só**. O integrador é um aplicativo desktop para
Windows que:

- **captura todas as leituras** que os dispositivos publicam pelo protocolo **MQTT**;
- **grava cada leitura** num banco **SQL Server**, assim que ela chega;
- **traz o broker Mosquitto acoplado**: o próprio programa inicia o Mosquitto e mostra o que acontece nele;
- **acompanha e comanda os dispositivos**: status, sinal Wi-Fi, firmware, fila de envio, tópicos e zerar contadores.

Em vez de manter um prompt com o Mosquitto, um fluxo no Node-RED e consultas soltas no banco, tudo fica numa janela
só, que abre, conecta e começa a gravar sozinha.

```
 Dispositivos IoT ──MQTT──▶ Mosquitto (aba Mosquitto) ──▶ Integrador ──▶ SQL Server
 (NOVUS DigiRail)  ◀──comandos (diagnóstico, zerar contadores)──┘
```

## O que o integrador faz

| Área | O que oferece |
| --- | --- |
| **Broker MQTT** | Conecta no broker, assina o tópico (curingas `+` e `#`), escolhe o QoS e reconecta sozinho. |
| **Banco de dados** | Conexão com o SQL Server (autenticação do Windows ou do SQL), botão **Testar conexão** e senha guardada no Gerenciador de Credenciais do Windows. |
| **Gravação** | Cada leitura completa vai para o banco assim que chega. Rajadas, como o reenvio da memória do dispositivo depois de uma queda, viram um único lote. A mesma leitura nunca é gravada duas vezes. |
| **Aba Atividade** | Log ao vivo do que foi recebido e gravado, a última gravação com sucesso e a contagem regressiva do reinício automático. É limpa todo dia à meia-noite. |
| **Aba Mosquitto** | Console com o Mosquitto rodando dentro do programa (`mosquitto -c "<pasta>\mosquitto.conf" -v`), campo **Endereço Mosquitto** (salvo) e linha de comando para `mosquitto_sub`, `mosquitto_pub` e outros. |
| **Aba Clientes** | Lista dos dispositivos: nome, IP, MAC, último envio, Wi-Fi, fila no aparelho, nº de série, firmware e diagnóstico. Também os botões **Zerar contadores** (por canal) e **Tópicos…** (tópicos de cada aparelho). |
| **Erros** | O card **ERROS** abre a lista detalhada (payload, banco, broker, comandos), com filtro, busca e exportação CSV. Cada queda do broker conta um erro. |
| **Operação contínua** | Abre já conectado. Se passar 1 hora sem gravar, o programa se reinicia e reconecta sozinho. Sem banco, as leituras ficam guardadas em `contingencia/`. |

## Dispositivos suportados

Os clientes atuais são **NOVUS DigiRail IoT** (firmware V1.2x). O manual está em `docs/Manual_DigiRail_IoT.pdf` e
o resumo técnico do MQTT em `docs/digirail_iot_mqtt.md`. O integrador:

- separa **leituras** (`channels`), **eventos** (`events`) e **respostas** (`ack/command`, `ack/config`): só as leituras vão para o banco;
- pede o **diagnóstico** ao aparelho (Wi-Fi, firmware, nº de série, fila) ao conectar e a cada 30 min;
- envia **zerar contadores** por canal (`chd1`–`chd6`), desde que o canal tenha "reset por MQTT" habilitado no NXperience;
- aceita **tópicos próprios por aparelho**, quando o aparelho usa tópicos diferentes do padrão `NOVUS/{id}/...`. Os tópicos ficam salvos em `dispositivos.json`.

Outros dispositivos que publiquem JSON ou texto tabular (CSV) também funcionam: as chaves aceitas para cada coluna
são configuráveis na seção `[mapeamento]`.

## Instalação (usuário)

1. Baixe o `MQTT-SQLServer-windows.zip` da versão mais recente em **Releases** deste repositório.
2. Descompacte numa pasta, por exemplo `C:\IntegradorAlumbra`, e abra `MQTT-SQLServer.exe`. Não precisa instalar Python.
3. Requisitos no computador:
   - Windows 10 ou 11;
   - **ODBC Driver 18 for SQL Server** (ou o 17);
   - Mosquitto instalado, se o broker roda nesta máquina.
4. Na primeira vez:
   - confira os campos do broker e do banco;
   - digite a senha e marque **Lembrar senha neste computador**;
   - clique em **Testar conexão**.

   Das próximas vezes, o programa conecta sozinho.

Para atualizar, descompacte o `.zip` novo por cima da pasta. Não se perdem:
- a configuração, que fica em `config.toml`, `dispositivos.json` e nas preferências do Windows;
- a senha;
- os arquivos `logs/` e `contingencia/`.

### Arquivos que o programa cria na pasta dele

| Arquivo / pasta | Conteúdo |
| --- | --- |
| `config.toml` | Configuração opcional. Copie de `config.example.toml`; sem ele, valem os padrões. |
| `dispositivos.json` | Tópicos salvos de cada dispositivo. |
| `logs/` | Log completo (arquivo rotativo) e `erros_AAAAMMDD.jsonl`, com os erros detalhados do dia. |
| `contingencia/` | Leituras que não puderam ir para o banco, em JSON Lines, para gravar depois. |

## Banco de dados

O integrador **não cria nem altera** tabelas; só insere. A tabela de leituras (padrão `dbo.IOT001`) tem uma linha por
leitura:

| Coluna | Conteúdo |
| --- | --- |
| `pid` | Código do modelo do dispositivo. |
| `device_id` | Identificação do dispositivo. |
| `ts_unix` | Hora da leitura, em segundos UTC. |
| `chd1_value`…`chd3_value` | Valores dos canais. |
| `payload_json` | Mensagem original. |
| `recebido_em` | Hora em que o integrador recebeu, em UTC. |

Scripts em `sql/`, para rodar uma vez como administrador do banco:

- `permissoes_iot001.sql`: dá ao usuário do integrador permissão de `INSERT` e `SELECT` na tabela.
- `data_hora_local_iot001.sql`: acrescenta a coluna calculada `data_hora_local`, que é a hora da leitura no fuso de Brasília.

## Configuração (`config.toml`)

Todas as opções estão comentadas em `config.example.toml`. As principais seções:

| Seção | Para quê |
| --- | --- |
| `[mqtt]` | Broker, porta, tópico, QoS, usuário e senha do broker. |
| `[sqlserver]` | Servidor, banco, tabela, autenticação e criptografia. A senha **não** vai aqui: use "Lembrar senha". |
| `[gravacao]` | Gravação imediata (padrão) ou amostragem por minuto, tamanho do lote, pastas de logs e contingência. |
| `[mapeamento]` | Nomes de chaves aceitos para cada coluna da tabela. |
| `[vigia]` | Minutos sem gravar antes do reinício automático (padrão 60; 0 desliga). |
| `[inicio]` | Conectar sozinho ao abrir (padrão: sim). |
| `[mosquitto]` | Pasta e comando do Mosquitto e início automático. O campo da aba Mosquitto vale mais que o arquivo. |
| `[dispositivos]` | Modelos de tópico (`NOVUS/{id}/...`), intervalo do diagnóstico e tempo limite dos comandos. |

Os campos digitados na tela valem mais que o `config.toml`, que vale mais que os padrões do programa.

## Histórico de versões

Cada versão fica em **Releases** (https://github.com/marcatao/MQTT/releases), com o `MQTT-SQLServer-windows.zip`
pronto para baixar. O número vem da contagem de builds do GitHub, por isso alguns números são pulados.

| Versão | Data | Principais melhorias |
| --- | --- | --- |
| **v0.1.37** | 11/12/2026 | **Aba Clientes mais completa**: Último envio, Fila, Nº série, Firmware e Diagnóstico já aparecem ao abrir (antes ficavam escondidos no menu Colunas). O Status mostra **Conectado** para o aparelho que mandou leitura nos últimos 2 min, mesmo quando o Mosquitto grava o log só em arquivo. |
| **v0.1.36** | 11/12/2026 | **Versão para Windows Server 2016**: cada release traz também o `MQTT-SQLServer-windows-server2016.zip` (o Windows Server 2016 não abria o programa: "DLL load failed while importing QtCore"); mesmo programa e regras. Nova caixa **Iniciar junto com o Windows** no cabeçalho. Abrir o programa de novo só traz a janela aberta para a frente (uma instância só). Mais leve com a janela minimizada. |
| **v0.1.35** | 09/12/2026 | **Motivo do operador não volta mais para 98**: apontamento do IoT que alguém editou no portal ou no app (ex.: 98 trocado por Setup) mantém a legenda dele; antes, se o trecho recalculado começasse um segundo diferente, o integrador devolvia 98. Só o **Recalcular** refaz esses apontamentos. |
| **v0.1.34** | 01/12/2026 | **Broker com usuário e senha**: o cartão Broker MQTT ganhou **Usuário**, **Senha** e **Lembrar senha** (a senha fica só no Gerenciador de Credenciais do Windows). Necessário quando o Mosquitto tem `allow_anonymous false`; vale também na conexão automática e no reinício do vigia. Em branco = conexão anônima, como antes. |
| **v0.1.33** | 25/11/2026 | **Até 3 turnos por dia**: o integrador lê os turnos do cadastro da máquina no portal e o intervalo entre turnos (ex.: almoço entre o turno 1 e o 2) vira **96 Fora de turno**, sem contar como parada. Sem turnos no cadastro, vale a jornada antiga. |
| **v0.1.32** | 23/11/2026 | Quando o IoT corrige um trecho (ex.: **97 Sem resposta** depois que o aparelho voltou) e o apontamento antigo tinha aberto **SS automática**, o integrador pede ao portal para excluí-lo com a SS junto (antes ele ficava no meio da produção). Também encerra um apontamento em aberto que não é o último. |
| **v0.1.31** | 23/11/2026 | **Só um apontamento em aberto por máquina**: se ficar um apontamento antigo em aberto (manual do portal/app ou do IoT), o integrador o encerra 1 s antes do seguinte a cada ciclo e avisa no log. |
| **v0.1.30** | 23/11/2026 | Ao abrir (e ao clicar em Iniciar na aba Mosquitto), se já houver um **Mosquitto aberto** ele é **fechado antes** e só então o integrador inicia o dele — assim a porta 1883 fica livre. O console avisa qual foi fechado. |
| **v0.1.29** | 23/11/2026 | **Milissegundos**: micro e macro parada aceitam fração de segundo (0,5 s = 500 ms) e o ciclo médio é gravado também em milissegundos (máquinas com mais de uma peça por segundo). Como o aparelho manda uma leitura a cada ~10 s, a microparada usada é no mínimo 1,5 × esse intervalo (a aba mostra "usa 15"). |
| **v0.1.28** | 23/11/2026 | Apontamentos reais: quando o operador **divide uma parada** no portal (encurta e aponta outra legenda), o integrador **mantém a divisão** e a legenda escolhida, em vez de apagar o apontamento manual. Em produção o IoT continua prevalecendo. |
| **v0.1.27** | 22/11/2026 | Peças: os pulsos do contador contam em **todos** os apontamentos (ciclo mais lento que a microparada também é peça), sem perder nem contar duas vezes. A **Trocar OP** feita no portal ou no app **não é mais desfeita** pelo integrador: a OP nova fica. |
| **v0.1.26** | 22/11/2026 | Apontamentos reais: conta os **ciclos (pulsos do contador)** de cada apontamento de produção e avisa o portal, que calcula as **peças** (ciclos × cavidades ativas do molde da OP) e a **quantidade real da OP**. Precisa do portal atualizado (`php artisan migrate`). |
| **v0.1.25** | 22/11/2026 | Apontamentos reais: depois de gravar, o integrador **avisa o portal OEE**, que abre a **SS automática** das legendas com "Abre SS" (antes ela não abria para os apontamentos do IoT). Configurar em `config.toml`, seção `[oee]`: `portal_url` e `portal_token` (o mesmo `IOT_TOKEN` do portal). |
| **v0.1.24** | 18/11/2026 | Apontamentos reais: o integrador **não apaga mais quem editou** o apontamento no portal (usuário e data da alteração ficam guardados) e grava o **dispositivo IoT e o canal** em cada apontamento automático (colunas novas do portal; rodar `php artisan migrate`). |
| **v0.1.23** | 17/11/2026 | A **versão aparece depois do nome do programa** no título da janela e no cabeçalho (ex.: "Integrador Alumbra MQTT + SQL + Mosquitto v0.1.23"). |
| **v0.1.22** | 17/11/2026 | Apontamentos reais: grava o **ciclo médio** (segundos por peça nas últimas 10 alterações do contador, máx. 999) em cada apontamento do integrador, na coluna nova `ciclo_medio` do portal OEE (rodar `php artisan migrate` no portal). |
| **v0.1.21** | 13/11/2026 | Mosquitto: pasta padrão `C:\Program Files\Mosquitto` e comando `mosquitto -c "<pasta>\mosquitto.conf" -v`, com a pasta tirada do campo **Endereço Mosquitto**. |
| **v0.1.20** | 13/11/2026 | Apontamentos reais: a legenda **97 Sem apontamento IOT** passa a vir só do diagnóstico sem rede no fechamento do ciclo; trechos sem dados viram **98** (dentro do turno) ou **96** (fora do turno). Aparelho que mandou dados no último minuto conta como respondendo. Os 97 antigos são refeitos no primeiro ciclo. |
| **v0.1.19** | 13/11/2026 | Botão **Reiniciar** na aba Clientes: liga a saída 1 do DigiRail, que aciona o relé e corta a energia do aparelho, acompanha a volta e desliga a saída. Aparelhos do **cadastro OEE** desconectados aparecem na aba Clientes, com a coluna **Máquina**. **Diagnóstico a cada 1 min.** |
| **v0.1.18** | 13/11/2026 | Apontamentos reais: parada **fora do turno** (pelo calendário e horário de trabalho da máquina no portal) vira **96 Fora de turno**; dentro do turno continua 98. Antes de apontar, o integrador manda o **diagnóstico** ao aparelho; se ele não responde, a parada atual vira **97**. Botão **Recalcular…** por máquina (até 7 dias), avisando que os apontamentos manuais serão apagados. Colunas Turno e Diagnóstico na aba. |
| **v0.1.17** | 12/11/2026 | Apontamentos reais: período em que o aparelho não manda nenhuma leitura (desligado ou fora da rede, mais de 2 min) vira **97 Sem apontamento IOT**, e esse tempo não conta como parada. Se o aparelho voltar e mandar os dados guardados, o trecho é **corrigido** com os dados reais (até 7 dias). |
| **v0.1.16** | 12/11/2026 | Nova aba **Apontamentos reais**: a cada 3 min (dá para mudar na tela) o integrador monta no portal OEE a timeline de cada máquina ativa com IoT, comparando o tempo sem o contador subir com a micro e a macro parada do cadastro (**2** Produção Normal, **99** Microparada, **98** Macro parada). Um apontamento por estado, que vai crescendo; atualiza também a situação da máquina e o status da OP. Botão **Executar agora**. |
| **v0.1.15** | 11/11/2026 | **Canais 4 a 6** (`chd4`–`chd6`) gravados na tabela, com script `sql/canais_4_a_6_iot001.sql`; canal não enviado fica vazio (NULL). **Diagnóstico a cada 3 min.** **Último envio** só muda com dados de contagem. **Cadastro automático no portal OEE** (`dispositivos_iot`): cria ou atualiza o aparelho a cada diagnóstico, sem nunca alterar a Máquina. |
| **v0.1.14** | 05/11/2026 | Primeira versão publicada a partir da `main`, com o README novo. O programa é igual ao da v0.1.13. |
| **v0.1.13** | 04/11/2026 | **Gravação imediata:** cada leitura vai para o banco assim que chega, sem a amostragem de 1 min. **Reinício automático** depois de 1 h sem gravar, com contador regressivo na aba Atividade. Campo **Endereço Mosquitto**, com seletor de pasta, salvo entre aberturas. (A v0.1.12 falhou no build e não foi publicada.) |
| **v0.1.11** | 04/11/2026 | **Tópicos por dispositivo**, editáveis e salvos em `dispositivos.json`, para aparelhos que usam tópicos fora do padrão (caso `NOÏUS`). Aviso de **tópicos não ouvidos**, com ⚠ na aba Clientes. Coluna Diagnóstico mostra **"sem resposta"**. |
| **v0.1.10** | 04/11/2026 | Suporte ao **NOVUS DigiRail IoT**: leituras, eventos e respostas separados; leituras reenviadas pela memória do aparelho sem buracos; sem gravar duas vezes a mesma leitura. **Diagnóstico** (Wi-Fi, firmware, nº de série, fila) e botão **Zerar contadores** por canal na aba Clientes. |
| **v0.1.9** | 04/11/2026 | Manual do DigiRail IoT incluído no repositório. O programa é igual ao da v0.1.8. |
| **v0.1.8** | 03/11/2026 | Cada **queda do broker** conta como erro (um por queda), com o motivo e a mensagem "Broker voltou após…". |
| **v0.1.7** | 03/11/2026 | Aba **Clientes**, com nome, IP, MAC, último envio e status. Card **ERROS** clicável, com a lista detalhada, filtro e exportação CSV. |
| **v0.1.6** | 03/11/2026 | Aba **Mosquitto**, com o `mosquitto -v` rodando dentro do programa e linha de comando. Novo nome: **Integrador Alumbra MQTT + SQL + Mosquitto**. |
| **v0.1.5** | 03/11/2026 | **Conexão automática** ao broker e ao banco ao abrir o programa. |
| **v0.1.4** | 03/11/2026 | Gravação de 1 em 1 minuto, contador da próxima gravação, limpeza diária da atividade e primeiro reinício automático (10 min). |
| **v0.1.3** | 30/10/2026 | Leitura correta do payload real do NOVUS, com timestamp e canais dentro de `channels`. |
| **v0.1.2** | 30/10/2026 | Primeira versão publicada em Releases: tela com broker, banco, teste de conexão e log; gravação na `dbo.IOT001`. |

## Desenvolvimento

Requer Python 3.12 ou mais novo.

```sh
python -m venv .venv
.venv\Scripts\activate                      # Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
python -m app.main                          # abre o integrador
python -m pytest -q                         # testes (no Linux sem tela: QT_QPA_PLATFORM=offscreen)
build_exe.bat                               # gera dist\MQTT-SQLServer\MQTT-SQLServer.exe (Windows)
```

A cada push, o GitHub Actions (`.github/workflows/build-windows.yml`) roda os testes no Windows, gera o `.exe` e
publica o `.zip` em **Releases**.

### Estrutura

```
app/
  main.py            ponto de entrada
  config.py          leitura do config.toml e padrões
  bridge.py          ponte entre o núcleo e a tela (sinais do Qt)
  core/              núcleo, sem Qt: MQTT, interpretação das mensagens, gravação no SQL Server
    mqtt_client.py   conexão, assinatura, reconexão e publicação
    parser.py        detecção de JSON, tabular, texto e binário
    mapeamento.py    mensagem → linhas da tabela; separa leituras, eventos e respostas
    digirail.py      protocolo do NOVUS DigiRail (comandos, diagnóstico, eventos)
    topicos.py       tópicos por dispositivo (dispositivos.json)
    pipeline.py      fila, gravação, duplicatas, comandos e erros
    sink_sqlserver.py  gravação em lote e contingência
    sql_conexao.py   conexão, teste e tradução de erros do SQL Server
    erros.py         registro dos erros detalhados
  gui/               tela em PySide6: janela, abas Atividade/Mosquitto/Clientes, erros, tópicos, vigia
sql/                 scripts para o banco
docs/                manual do DigiRail e referência MQTT
tests/               testes automatizados (pytest)
```

O `CLAUDE.md` guarda as decisões do projeto e o combinado entre núcleo e tela. Ele é a referência para quem for
evoluir o integrador.
