# Situação do ciclo (`GET /api/ciclo/situacao`)

Só lê. Serviço: `Src/Services/tarifa/servicos_ciclo.py`. Não faz conta nova: usa a prévia da cascata
(`ServicosCascata.previa`), o VP e o SCG gravados e a SELIC do Banco Central.

## O roteiro de 5 passos de um trimestre civil T (ex.: Jul–Set/2026)

| # | chave | pronto quando | bloqueado por |
|---|---|---|---|
| 1 | `pmpv_anterior` | VP dos 3 meses de T gravado | (nunca; vira `falta`) |
| 2 | `pasta_scg` | SCG dos 3 meses de T gravado | (nunca; vira `falta`) |
| 3 | `sr` | SELIC fechada e SR gravado igual ao recalculado | SELIC aberta/sem publicação, ou passo 1 ou 2 incompleto |
| 4 | `pr_pv` | PR e PV do trimestre do ciclo seguinte gravados | SR não gravado, ou PMPV novo ausente |
| 5 | `tarifa_media` | PV gravado (só leitura; a conta e o fechamento ficam no PMPV) | PV não gravado |

Estados: `pronto`, `atencao` (calculado, falta aprovar ou o gravado difere), `falta` (o analista precisa
fazer algo), `bloqueado` (depende de outro passo ou de uma data). O SR **não** exige o PMPV seguinte.

## `etapas`: os 9 passos do Painel (campo aditivo)

A resposta traz, além de `passos` e `proximo_passo` (que não mudaram), a lista `etapas` com os 9 passos do
Painel, na mesma ordem e numeração do front (`src/utils/etapasDoCiclo.ts`). O site antigo ignora o campo; o novo
cai no cálculo local se ele não vier (back antigo) ou vier vazio. Nenhuma rota nova; continua só leitura.

| # | chave | rota | pronto quando | `atencao` | `falta` | `bloqueado` |
|---|---|---|---|---|---|---|
| 1 | `pmpv` | `/pmpv` | PMPV mensal salvo nos 3 meses | nunca | falta algum mês | nunca |
| 2 | `auditoria` | `/auditoria` | CGR gravado nos 3 meses | nunca | falta algum mês | nunca |
| 3 | `cgf` | `/cgf` | CGF gravado nos 3 meses | devoluções = 0 | falta algum mês | nunca |
| 4 | `ret` | `/ret` | RET gravado nos 3 meses | nunca | falta algum mês | nunca |
| 5 | `rp` | `/conciliacao` | RP gravado nos 3 meses | RP gravado difere da soma dos itens (> R$ 1) | falta algum mês | nunca |
| 6 | `scg` | `/scg` | SCG gravado nos 3 meses | módulos e gravado não batem | falta algum mês | nunca |
| 7 | `sr` | `/sr` | igual ao passo `sr` do roteiro de 5 | idem | idem | idem (SELIC aberta, passo 1 ou 2 incompleto) |
| 8 | `pr` | `/pr` | PR do trimestre do ciclo gravado | calculado e não gravado, ou diferente | pendência da prévia | falta SCG (rota `/scg`), SR não gravado, ou PMPV novo ausente (rota `/pmpv`) |
| 9 | `pv` | `/pv` | PV gravado | calculado e não gravado, ou diferente | pendência da prévia | PR não gravado |

- `meses_que_faltam`: só nos passos 1 a 6 (meses sem o dado). `[]` nos demais.
- `trimestres_do_ciclo`: só no passo 1. Um item por trimestre do ciclo (Nov–Jan, Fev–Abr, Mai–Jul, Ago–Out) que cobre
  mês apurado: `rotulo` ("Fev a Abr/2026"; se cruza o ano, "Nov/2026 a Jan/2027"), `meses_cobertos`, `pronto`.
  Todo trimestre civil toca dois (Jan–Mar, Abr–Jun, Jul–Set e Out–Dez).
- PR e PV são etapas separadas, cada uma com a sua aprovação: o PV só sai de `bloqueado` quando o PR está gravado.
- As leituras são as mesmas dos históricos das telas (`/auditoria/historico`, `/cgf/historico`, `/ret/historico`,
  `/conciliacao/historico`, `/scg/historico` com a regra `scg_diverge`), então o estado concorda com o que o Painel mostra.
- O custo de uma consulta é o do roteiro de 5 mais os 5 históricos; a prévia do PR/PV é calculada uma vez só.

## Quando a SELIC "fechou"

Regra nova (só na situação): `hoje > último dia do trimestre` **e** a série do Banco Central (SGS 11) traz os
3 meses **e** uma data igual ou posterior ao **último dia útil** do trimestre (seg–sex).
`libera_em` é uma **estimativa**: o 1º dia útil depois do fim do trimestre.

## Dúvidas abertas (precisam de confirmação)

1. **Publicação do Banco Central:** não verificamos em quantos dias úteis depois do fim do trimestre a
   série 11 passa a trazer o último dia. `libera_em` assume o dia seguinte; o estado `aguardando_publicacao`
   cobre a diferença com os dados reais.
2. **Feriados:** o "último dia útil" só considera fim de semana. Se a série do BC não traz uma data de feriado
   que caia no último dia (ex.: 31/12), a situação ficaria em `aguardando_publicacao` para sempre.
   Conferir com a série real em 31/12/2026 e, se for o caso, aceitar o dia útil anterior nessa data.
3. **Fora da situação:** `POST /cascata/aplicar` e a proposta do SR ainda usam a regra antiga
   (`hoje > fim do trimestre`, em `selic_do_trimestre`). Levar a nova regra para lá é decisão do Leandro,
   porque pode recusar um SR que hoje grava.
4. **SCG divergente da soma dos módulos** (caso de Jul): o passo 2 só confere se o SCG existe; não compara.
