# Apontamentos reais pelo IoT (MQTT.dbo.IOT001 → OEE.dbo.apontamentos_estado)

Decidido com o usuário em 12/11/2026. O integrador gera, a partir das leituras de contagem gravadas na `IOT001`, a
**timeline** de cada máquina no portal OEE (produzindo × microparada × macroparada) e atualiza a situação da máquina.
O objetivo é dizer **se a máquina trabalhou ou parou**. Depois, o operador vai apontar o motivo da parada no portal
(troca 98 por Setup, Manutenção etc.).

## Origem dos dados (portal OEE, repositório marcatao/OEE, só leitura do código)

- `OEE.dbo.maquinas`: `id`, `codigo`, `nome`, `ativo` (bit), `d_e_l_e_t_` (`'*'` = excluída no Protheus),
  `micro_parada_s`, `macro_parada_s` (int, segundos, `macro > micro`), `iot1_dispositivo_id`..`iot3_dispositivo_id`
  (FK `dispositivos_iot.id`), `iot1_canal`..`iot3_canal` (`chd1_value`..`chd6_value`), `iot1_tipo`..`iot3_tipo`
  (`producao` | `refugo` | NULL), `situacao` (`produzindo` | `parada` | NULL, CHECK), `situacao_desde` (UTC),
  `situacao_legenda_id` (FK legendas), `ordem_producao_id` (FK ordens_producao, OP atual), `atualizado_em`.
- `OEE.dbo.dispositivos_iot`: `id`, `codigo` (= `device_id` da IOT001), `ativo`.
- `OEE.dbo.legendas`: `id`, `codigo` (varchar 12), `descricao`, `tipo` (`produzindo` | `parada` | `planejada` |
  `desligada`), `ativo`. Usadas pelo integrador: **`'2'` Produção Normal**, **`'99'` Microparada**, **`'98'` Macro
  parada** (já cadastradas no portal; se faltar alguma, o ciclo não aponta e avisa no log); **`'97'` Sem
  apontamento IOT** quando o aparelho não responde ao diagnóstico (ver "Diagnóstico antes de apontar"); **`'96'` Fora de turno** para parada fora do horário
  de trabalho.
- `OEE.dbo.apontamentos_estado`: `id` (identity), `maquina_id`, `legenda_id`, `ordem_producao_id` (NULL ok),
  `inicio` (datetime, UTC), `fim` (NULL = ainda neste estado; CHECK `fim IS NULL OR fim > inicio`), `referencia`
  (40), `observacao` (500), `criado_em`, `criado_por_id`, `atualizado_em`, `atualizado_por_id` (usuários; o integrador
  deixa NULL).
- `OEE.dbo.ordens_producao`: `id`, `c2_datrf`, `c2_status`, `c2_quje`, `status` (`aberta` | `andamento` | `parada` |
  `fechada`).

Máquinas processadas: `ativo = 1`, `d_e_l_e_t_ <> '*'`, `micro_parada_s` e `macro_parada_s` preenchidos e pelo menos
um canal IoT com dispositivo ativo e tipo `producao` (tipo NULL conta como produção; `refugo` não entra no estado).
Máquina sem micro/macro: ignorada com 1 INFO por sessão.

## Regra do estado

Os canais são **contadores** (o DigiRail manda uma leitura a cada ~10 s mesmo parado). Uma **produção** é uma leitura
em que o valor do canal subiu em relação à leitura anterior do mesmo canal (contador zerado ou valor menor = nova
base, não é produção). Com mais de um canal de produção, vale a produção de qualquer um deles.

O **intervalo** é o tempo entre duas produções seguidas (`p` = anterior, `t` = seguinte, `gap = t − p`):

| Intervalo | Período `[p, t)` | Legenda |
| --- | --- | --- |
| `gap < micro_parada_s` | produzindo | **2** Produção Normal |
| `micro_parada_s ≤ gap < macro_parada_s` | microparada | **99** Microparada |
| `gap ≥ macro_parada_s` | parada | **98** Macro parada |

A parada começa na última produção `p` e termina na produção seguinte `t` (a partir de `t` a máquina volta a
"produzindo"). Se até agora não houve nova produção, o intervalo em aberto é `agora − p` e a mesma tabela vale: o
apontamento em aberto vira 99 quando passa da micro e 98 quando passa da macro (o início continua em `p`).

**Falta de linhas na IOT001** (aparelho sem mandar nada por um tempo) **não é tratada à parte** (regra revista em
13/11/2026): o intervalo é só o tempo sem o contador do canal aumentar, então um buraco sem linhas é máquina parada
como qualquer outra — `< micro` continua 2, entre micro e macro 99, `≥ macro` 98 e, fora do turno, 96. Máquina sem
nenhuma leitura na janela: parada (98/96) desde o início da janela. O único jeito de aparecer 97 é o diagnóstico
sem resposta (seção "Diagnóstico antes de apontar").

## Histórico — substituída em 13/11/2026: "Sem leitura do aparelho: 97" (regra de 12/11/2026, v0.1.17–v0.1.19)

> **Não vale mais.** O usuário viu na timeline da 1010 INJ33 um 97 curto perto das 05:00 e a máquina "PARADA 97 ·
> Sem apontamento IOT desde 13:33" com o aparelho mandando dados normalmente, e revisou a regra: falta de linhas na
> IOT001 é máquina parada (ver "Regra do estado"), e o 97 só vem do diagnóstico sem resposta. O código não tem mais
> `buracos_sem_leitura` nem o desconto do tempo sem leitura no intervalo; `[apontamentos] sem_leitura_segundos`
> continua aceito no `config.toml`, mas não é usado. Os trechos 97 antigos que ficaram no banco dentro da janela do
> ciclo (de ontem 00:00 até agora) são refeitos pela regra nova no ciclo normal; mais antigos que isso, só com o
> botão **Recalcular** da máquina (ou se chegarem leituras dentro deles: correção retroativa). Texto antigo, só
> para referência:

- **Sem leitura** = nenhuma linha na IOT001 de nenhum dos dispositivos da máquina por mais de
  `[apontamentos] sem_leitura_segundos` (padrão **120 s**; o DigiRail manda a cada ~10 s). O trecho vai da última
  leitura antes do buraco até a primeira leitura depois dele (ou até agora, se o aparelho ainda não voltou; ou do
  início da janela até a primeira leitura) e recebe a legenda **97 Sem apontamento IOT** (código em
  `[apontamentos] legenda_sem_iot = "97"`; situação da máquina = parada).
- Com buracos sem leitura, o intervalo entre produções conta **só o tempo com leitura**: para `[p, t)`, o intervalo
  observado é `(t − p) − tempo sem leitura dentro de [p, t)`, e os trechos com leitura dessa faixa são classificados
  (2 / 99 / 98) por esse intervalo observado. O mesmo vale para o intervalo em aberto (até agora).
- Máquina sem nenhuma leitura na janela: a janela inteira é 97 (antes era 98).
- **Correção retroativa**: se depois chegam leituras na IOT001 com `ts_unix` dentro de um apontamento 97 do integrador
  (o aparelho reenvia a memória quando volta), o trecho é recalculado com os dados reais. A cada ciclo, para cada
  máquina, procura o apontamento 97 do integrador mais antigo dos últimos `[apontamentos] dias_correcao` (padrão
  **7**) dias que tem leitura dentro dele (`ts_unix > inicio` e `<= fim`); se houver, a janela daquele ciclo começa
  às 00:00 local do dia dele (em vez de ontem/hoje). Sem leitura nova, a janela não muda (não relê 7 dias à toa).
- Legenda 97 ausente no portal: AVISO (1 vez até resolver) e os trechos sem leitura voltam a ser tratados como antes
  (sem leitura = sem produção → 99/98), para não parar a timeline.

## Fora de turno: 96 (decidido em 13/11/2026)

A máquina tem no portal um **calendário** e um **horário de trabalho**:

- `maquinas.calendario_id` → `calendarios` (`id`, `ano`, `ativo`) e `calendario_dias` (`calendario_id`, `data` date,
  `tipo`: `feriado` | `ponte` | `folga` = não útil; `compensacao` | `util` = útil). Padrão: dia útil se o dia da
  semana está nos dias de trabalho da máquina; uma exceção em `calendario_dias` para a data **manda no dia**
  (regra do portal em `App\Services\Calendario\DiasUteis::trabalha`). Sem calendário: só pelos dias da semana.
- `maquinas.horarios_semana` (varchar 200, JSON `{"1":["05:00","14:48"],…}`, dia ISO 1 = segunda … 7 = domingo,
  HH:MM local; fim antes do início = vira o dia). Sem `horarios_semana` (ou coluna ausente): `dias_semana`
  (ex.: `"12345"`) + `jornada_inicio`/`jornada_fim` para todos esses dias (regra de `App\Support\JornadaSemanal::de`).
  Dia útil por exceção (compensação/dia útil extra) que não tem horário próprio usa `jornada_inicio`/`jornada_fim`
  (ou o horário do primeiro dia de trabalho).
- **Dentro do turno** = dentro de `[início, fim)` de um dia de trabalho útil pelo calendário (o turno pertence ao dia
  em que começa; turno que vira o dia termina no dia seguinte).

Regra: todo trecho **parado** (98, 99 e 97) que cair **fora do turno** vira **96 Fora de turno**; dentro do turno
continua como está. Produção (2) fora do turno continua 2. Os trechos são cortados nas bordas do turno. Exemplo do
usuário: turno começa 05:00, máquina parada das 00:00 às 05:22 e depois produzindo → **96** 00:00–04:59:59, **98**
05:00–05:22, depois **2**. A classificação 99/98 continua pelo intervalo inteiro da parada (só a parte dentro do turno
fica 99/98).

- Máquina sem horário de trabalho cadastrado: não há 96 (tudo como antes) e a tela mostra "sem jornada".
- Legenda 96 ausente no portal: AVISO (1 vez até resolver) e segue sem 96.
- Código em `[apontamentos] legenda_fora_turno = "96"`. Situação da máquina com 96 = parada.

## Diagnóstico antes de apontar: a única origem do 97 (decidido em 13/11/2026, revisto no mesmo dia)

Antes de calcular os apontamentos, o ciclo manda o **diagnóstico** (`diag`, o mesmo da aba Clientes) a cada
dispositivo das máquinas elegíveis e espera as respostas (até `[dispositivos] timeout_comando_segundos`, 15 s, todos
em paralelo).

- **Respondeu** (chegou o ack do `diag`) → "ok": nada muda.
- **Sem o ack, mas com mensagem recente**: se o aparelho mandou **qualquer mensagem MQTT** (leitura, evento,
  resposta; mensagem retida não conta) nos últimos **60 s**, ele está na rede e conta como respondendo → "ok (dados
  recentes)" na linha da máquina, sem 97 e sem erro. É o caso do ack que vai para um tópico que o integrador não ouve
  (ex.: `NOÏUS/Teste_Alumbra/ack/command` sem o tópico salvo em "Tópicos…"). O log ganha 1 AVISO por aparelho (até
  um ack voltar a chegar) sugerindo conferir o tópico de confirmação.
- **Não responde** (sem ack e sem nenhuma mensagem há mais de 60 s) → "sem resposta": a parada **em aberto** das
  máquinas dele (99/98, o último trecho, depois da última produção) passa a ser **97 Sem apontamento IOT a partir da
  última notícia do aparelho** — a última linha dele na IOT001, se for depois da última produção; senão desde a
  última produção (se a última linha é de agora, o 97 começa agora). O trecho antes disso continua 99/98. Fora do
  turno continua **96**. Se a máquina está produzindo (último trecho 2), nada muda. 1 AVISO e 1 erro categoria
  `comando` por incidente (até ele voltar a responder).
- Quando o aparelho **volta a responder**, o próximo ciclo recalcula a janela normalmente: o trecho volta a ser
  calculado pelo contador (sem leitura nova = parada 98/99/96; com a memória reenviada = os dados reais).
- **Sem MQTT** conectado não há como perguntar: o ciclo segue sem essa regra ("sem MQTT", aviso na linha da máquina).
- Sem a legenda 97 no portal: AVISO (1 vez até resolver) e o aparelho sem resposta fica como parada (99/98).

**Correção retroativa** (continua valendo, agora para os 97 do diagnóstico): se depois chegam leituras na IOT001 com
`ts_unix` dentro de um apontamento 97 do integrador (o aparelho reenvia a memória quando volta), o trecho é
recalculado com os dados reais. Os 97 dentro da janela do ciclo (ontem 00:00 até agora) já são refeitos a cada ciclo;
para os mais antigos, a cada ciclo, para cada máquina, procura o apontamento 97 do integrador mais antigo dos últimos
`[apontamentos] dias_correcao` (padrão **7**) dias que tem leitura dentro dele (`ts_unix > inicio` e `<= fim`); se
houver, a janela daquele ciclo começa às 00:00 local do dia dele. Sem leitura nova, a janela não muda.

## Recalcular o dia de uma máquina (decidido em 13/11/2026)

Na aba, cada máquina tem o botão **Recalcular…**: escolhe o dia (de hoje até `dias_correcao` dias atrás), mostra a
confirmação "Os apontamentos MANUAIS desta máquina a partir de dd/mm serão apagados e a timeline será refeita pelo
IoT" e, confirmado, o integrador refaz a máquina desde 00:00 local daquele dia até agora (mesma reconciliação, com
`ini` = esse dia), sem esperar o ciclo. Resposta no sinal `recalculo_concluido` e no log.

## Ciclo médio (decidido em 17/11/2026)

`apontamentos_estado.ciclo_medio` (smallint NULL, segundos, 0–999; coluna criada pela migração
`2026_12_07_000001_ciclo_medio_dos_apontamentos_reais.php` do portal OEE). O integrador grava em **cada apontamento
do integrador** (criado ou atualizado) o tempo médio entre os **últimos 10 registros de alteração** do contador do
canal de produção da máquina, até o fim do apontamento (ou até agora, se em aberto):

- "Registro de alteração" = leitura em que o contador subiu (mesma regra das produções).
- Com as alterações `a0 < a1 < … < aN` (N ≤ 10 intervalos, as mais recentes até aquele instante):
  `ciclo_medio = round((t(aN) − t(a0)) / (contador(aN) − contador(a0)))` segundos por peça. Quando o contador sobe
  de 1 em 1, é exatamente a média dos intervalos entre os registros; quando sobe mais de 1 por leitura (máquina mais
  rápida que o envio de ~10 s), dá o tempo real por peça em vez de ~10 s.
- Zerar/reiniciar o contador (valor menor) quebra a sequência: só valem as alterações depois do reinício.
- Mais de um canal de produção: vale o primeiro canal de produção da máquina (iot1, depois iot2, iot3).
- Menos de 2 alterações disponíveis: NULL. Acima de 999 s: **999**.
- Para ter as 10 alterações mesmo no começo da janela, as leituras desse canal são lidas desde o que for mais antigo
  entre o início normal da leitura e as últimas 11 alterações antes da janela (consulta própria, limitada).
- Coluna ausente (migração não rodada): o integrador segue sem ela, em silêncio (1 INFO).
- Atualizar o `ciclo_medio` de um apontamento em aberto a cada ciclo é uma atualização normal (conta em "atualizados").

## Auditoria da edição e origem IoT (decidido em 18/11/2026)

- **Edição pelo portal** (tela Apontamento real, Timeline, aplicativo): o portal já grava `atualizado_por_id` (usuário
  logado) e `atualizado_em` (UTC) em toda alteração (trait `Auditavel`); as telas passam a mostrar "Alterado por X em
  dd/mm/aaaa hh:mm".
- **O integrador não apaga a auditoria humana**: ao atualizar um apontamento, nunca mexe em `atualizado_por_id`, e só
  grava `atualizado_em` quando `atualizado_por_id` é NULL (ninguém editou). Apontamento editado por um usuário guarda
  quem e quando editou, mesmo que o integrador depois estenda o `fim`, mude o `ciclo_medio` etc.
- **Origem IoT**: colunas novas `iot_dispositivo_id` (FK `dispositivos_iot`, NULL) e `iot_canal` (varchar 20, NULL,
  ex. `chd1_value`) em `apontamentos_estado`, criadas pela migração
  `2026_12_08_000001_origem_iot_dos_apontamentos_reais.php` do portal. O integrador grava em cada apontamento dele
  (inserir e atualizar) o dispositivo (`maquinas.iotN_dispositivo_id`) e o canal do **primeiro canal de produção** da
  máquina com coluna na IOT001 (o mesmo do `ciclo_medio`). Manual fica NULL. Colunas ausentes: segue sem elas (1 INFO).
  O portal mostra "Automático (IoT: <código do dispositivo> / <canal>)".

## Apontamentos únicos e encadeados (regras do portal, `HorarioApontamento`)

- Períodos seguidos com o mesmo estado formam **um único apontamento**, que vai crescendo; o último fica em aberto
  (`fim` NULL).
- Um apontamento não passa de um dia no fuso `America/Sao_Paulo`: na meia-noite local fecha às 23:59:59 e continua
  num novo apontamento às 00:00:00 com o mesmo estado.
- Encadeados: o seguinte começa 1 s depois do fim do anterior (`fim = próximo_inicio − 1 s`). Precisão de segundos;
  trecho com menos de 2 s é absorvido pelo anterior (respeita `fim > inicio`).
- Datas gravadas em UTC (`datetime`, sem fração).

## Reconciliação (a cada ciclo)

Janela por máquina: de **ontem 00:00 local** (se a máquina já tem apontamento do integrador ontem) ou de **hoje 00:00
local** (primeira execução) até agora. Leituras lidas a partir de `início_da_janela − macro_parada_s` (para saber a
última produção antes da janela; sem produção nesse trecho, o período até a primeira produção é macroparada).

1. Calcula os segmentos desejados na janela (regra acima, dividida por dia).
2. Compara com os apontamentos existentes da máquina que cruzam a janela:
   - **Do integrador** (marcados com `observacao` começando por `[IoT]`): o de mesmo `inicio` é reaproveitado
     (atualiza `fim` e `legenda_id`); os que sobram são reaproveitados ou excluídos; os que faltam são inseridos.
     Se o operador trocou a legenda de uma parada (98/99 → Setup, Manutenção...) e o trecho continua sendo parada, a
     legenda do operador é **mantida**; se o trecho virou produção, volta para 2.
     **Editado por uma pessoa** (09/12/2026): apontamento do IoT com `atualizado_por_id` preenchido (alguém salvou no
     portal/app) é ponto de corte, como os manuais dentro da parada: o trecho do IoT é dividido no `inicio` dele e
     a legenda dele **nunca** é trocada pelo integrador (nem se o trecho virar produção) nem ele é excluído como sobra.
     Antes a legenda só era mantida se o trecho recalculado começasse no MESMO segundo, e um início deslocado a
     devolvia para 98. Só o **Recalcular** refaz os editados.
   - **Manuais** (sem a marca): o **IoT prevalece**. Manual que cruza um segmento do integrador tem `inicio`/`fim`
     ajustados para fora do trecho; manual inteiramente coberto é excluído. Cada ajuste/exclusão vai para o log
     (AVISO) com máquina, legenda e horário.
3. Apontamento novo leva a OP atual da máquina (`maquinas.ordem_producao_id`); reaproveitado mantém a dele.
4. Tudo de uma máquina numa transação.

## Máquina e OP (o que o portal faz em `SituacaoMaquina` e `StatusOrdemProducao`)

- Depois da reconciliação, o apontamento **mais recente** da máquina (`ORDER BY inicio DESC, id DESC`) dá:
  `situacao` = `produzindo` se a legenda é do tipo `produzindo`, senão `parada`; `situacao_desde` = `inicio`;
  `situacao_legenda_id` = `legenda_id`; `ordem_producao_id` = a OP do apontamento. Só grava se algo mudou
  (`atualizado_em` = agora UTC).
- Status das OPs envolvidas (dos apontamentos criados, alterados ou excluídos): `fechada` se `c2_datrf` preenchido;
  `parada` se `c2_status = 'U'` ou o apontamento em aberto mais recente da OP não é `produzindo`; `andamento` se há
  apontamento em aberto produzindo, `c2_quje > 0` ou a OP tem algum apontamento; senão `aberta`. Só grava se mudou.

## SS automática pelo portal (aviso depois de gravar)

- O integrador grava `apontamentos_estado` direto no banco, então a regra do portal que roda ao salvar um apontamento
  (SS automática da legenda com "Abre SS") não roda sozinha. Depois de gravar (commit), no fim de cada ciclo e de cada
  Recalcular, o integrador chama `POST {portal_url}/api/iot/apontamentos/processar` com os ids dos apontamentos
  **criados** (`OUTPUT INSERTED.[id]`) e dos **atualizados com a legenda trocada** (ex.: 99 → 98). Os que só cresceram
  não vão. O portal aplica a `SsAutomatica` (a mesma das telas) e é idempotente.
- Configuração: `[oee] portal_url` (ex.: `https://www.alumbra.com.br/oee`) e `[oee] portal_token` (= `IOT_TOKEN` do
  `.env` do portal; ou a variável de ambiente `OEE_PORTAL_TOKEN`). Sem os dois: desligado, 1 INFO.
- Falha (rede, token recusado, portal fora): 1 AVISO por incidente, os ids ficam numa fila em memória (até 20.000) e vão
  no próximo ciclo; nunca derruba o ciclo. Lotes de até 500 ids. SS aberta: INFO "o portal abriu a SS ...".
- Código: `app/core/portal_oee.py` (`NotificadorPortal`, só biblioteca padrão).

## Peças produzidas (22/11/2026)

- Coluna `ciclos` de `apontamentos_estado` (criada pelo portal; sem ela, o integrador não grava nem avisa peças): em
  **cada** apontamento do integrador (qualquer legenda: ciclo mais lento que a microparada cai num 99 e ainda é peça),
  a soma dos **pulsos do contador** do 1º canal de produção da máquina (o mesmo do ciclo médio) de `inicio` a `fim`
  inclusive (o seguinte começa 1 s depois: nenhum pulso perdido nem contado duas vezes); o em aberto até agora.
  Contador que voltou para trás (zerado) conta o valor novo.
- **Divisão manual de uma parada** (23/11/2026): o operador encurta uma parada e aponta outra legenda (o portal
  preenche o buraco com 98). Apontamento manual que começa DENTRO de uma parada do IoT é ponto de corte: o trecho é
  dividido ali e o manual fica com a legenda dele (o IoT não o apaga mais). Manual em cima de produção continua coberto
  pelo IoT (excluído com aviso). O Recalcular continua apagando os manuais do período.
- **Troca de OP do portal** (modo "novo"): o apontamento manual com observação começando por "Troca de OP" é ponto de
  corte — o trecho do IoT é dividido nesse instante e esse apontamento é reaproveitado com a OP dele (antes o IoT o
  apagava e a máquina voltava para a OP antiga).
- Depois do commit, o aviso ao portal leva também `producao` (ids com `ciclos` novos) e `ops` (OPs afetadas). O portal
  calcula as **peças = ciclos × cavidades ativas do molde da OP** (sem molde = 1) e soma a **quantidade real** da OP.

## Execução e tela

- Thread própria no core (sem Qt), a cada **3 min** (`[apontamentos] minutos = 3`; a tela pode mudar, valor salvo em
  `QSettings`). Botão "Executar agora". Roda sempre que o SQL Server está configurado (com senha), mesmo sem MQTT.
- Sem banco/tabela/permissão do OEE: 1 INFO e tenta de novo no próximo ciclo (não é erro). Falha de SQL no meio do
  ciclo: erro categoria `"apontamentos"`, rollback da máquina, segue para a próxima.
- Aba **Apontamentos reais** (ao lado de Clientes): periodicidade, Executar agora, última/próxima execução, e uma
  linha por máquina com Máquina, Dispositivo/canal, Micro/Macro, Estado atual (legenda), Desde, Última produção,
  Apontamentos hoje e Última mensagem.
- Permissões: `sql/permissoes_oee.sql` (SELECT em maquinas, dispositivos_iot, legendas, ordens_producao;
  SELECT/INSERT/UPDATE/DELETE em apontamentos_estado; UPDATE em maquinas e ordens_producao) e SELECT na IOT001.

## Milissegundos (decidido com o usuário em 23/11/2026)

Máquinas que fazem mais de uma peça por segundo.

- **Micro/macro parada** em segundos com fração: o portal grava `maquinas.micro_parada_ms` e `macro_parada_ms`
  (0,5 s = 500); quando existem, valem mais que as colunas antigas em segundos (`COALESCE(ms / 1000.0, s)`).
- **Limite visível**: o `ts_unix` é de segundos e o aparelho manda uma leitura a cada ~10 s. Uma parada menor que o
  intervalo entre leituras não aparece nos dados. Por isso a micro usada é no mínimo **1,5 × o intervalo típico das
  leituras** do aparelho (mediana dos intervalos na janela; `limites_efetivos`), e a macro fica pelo menos 1 s acima
  dela. Sem isso, com micro de 0,5 s, toda produção viraria microparada. A aba mostra "(usa 15)" ao lado da micro
  cadastrada quando ela é ajustada.
- **Ciclo médio em ms**: com a coluna `apontamentos_estado.ciclo_medio_ms`, o integrador grava também o ciclo em
  milissegundos (ex.: 250 pulsos em 10 s = 40 ms por peça). O `ciclo_medio` antigo (s inteiros, 0–999) continua
  gravado. O portal usa o de ms para mostrar "0,040 s" e calcular as peças por minuto.
