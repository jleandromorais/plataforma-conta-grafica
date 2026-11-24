# SPEC — CGR com "Balanceamento de Portfólio" (empresa que só subtrai) — Out/2026

Status: rascunho para aprovação do Leandro · Data: 24/11/2026 · Autor: Leandro CG
Escopo: Auditoria CGR (NF-e de compra de gás + CT-e da TAG). Não muda fórmula de cálculo; muda o **sinal** de um tipo de documento e como ele é identificado, comparado e mostrado.

## 1. Contexto e objetivo

Em Out/2026 a planilha oficial passou a ter uma "empresa" nova, **Balanceamento de Portifólio** (grafia da planilha). Não é supridor: são notas que a Copergás **emite** (venda, CFOP 6655, "TROCA DE TITULARIDADE" no ponto de entrada Manati) para Cegás, ESGÁS, Eneva e Saturno, para reduzir penalidades e encargos de capacidade (nota de rodapé da aba Out26, B107). Na planilha essas notas entram **negativas** e **abatem** o CGR do mês.

Objetivo: o analista sobe a pasta do mês (com a subpasta "Balanceamento de Portifólio"), audita, compara com a planilha e o CGR de Out/2026 do sistema bate **centavo a centavo** (ou a lista de diferenças explica cada centavo), sem ajuste manual.

## 2. O que o dado real mostra

Fontes: `plataforma-conta-grafica\Excel\Alexandre Conta Gráfica e Apuração de Custos (até out26) copy.xlsx` (aba `Out26`) e `Excel\Notas Fiscais\` (9 subpastas: Balanceamento de Portifólio, Brava, Eneva, Galp, GNLink, Orizon, Petrobras, Petroreconcavo, TAG). Leitura somente; nada foi gravado.

**Planilha, aba Out26** (82 linhas de nota, linhas 21–102; total na linha 104):
- Balanceamento: 7 linhas (96–102), números `000.275.478`, `.504`, `.505`, `.360`, `.506`, `.589`, `.590`; volume e valores **negativos**; ICMS 12%; PIS 1,65%; COFINS 7,6%.
- Soma G96:G102 = **−13.792.619,03** (resumo G13); volume E13 = −7.137.001,66 m³.
- TAG: 59 CT-e (linhas 36–94) + linha 95 "Estorno ND 550499" = −530.380,04 c/ tributos, −481.319,89 s/ tributos (ICMS 0%). Resumo G12 = 4.655.826,16.
- **CGR do mês (G104 = G18) = 85.510.773,51**; sem a 3R Brava (G17 = 7.833.957,66) dá 77.676.815,85 (G14, custo médio real).
- Fórmula por nota: s/ tributos = c/ tributos × (1 − ICMS) × (1 − 9,25%). É a mesma do sistema (`RegrasAuditoria.calcular_s_tributos`, `servicos_auditoria.py:106`).

**Arquivos "Balanceamento de Portifólio"** (7 XML + 7 PDF das NFs + 4 PDFs em `Termos\`):

| NF | Destinatário | vNF (R$) | Volume | Linha planilha | Bate? |
|---|---|---:|---:|---|---|
| 275478 | Cegás | 1.387.437,60 | 554.000 m³ | 96 | sim |
| 275504 | Cegás | 125.220,00 | 50.000 | 97 | sim |
| 275505 | Cegás | 100.176,00 | 40.000 | 98 | sim |
| 275360 | Eneva | 8.144.279,00 | 3.370.000 | 99 | sim |
| 275506 | ESGÁS | 195.343,20 | 78.000 | 100 | sim |
| 275589 | Saturno | 2.504.401,15 | XML em MMBTU (37.302,179); planilha −1.000.000,54 m³ | 101 | valor sim; **volume não** |
| 275590 | Saturno | 4.814.141,08 | XML em MMBTU (76.282,9561); planilha −2.045.001,12 m³ | 102 | valor sim; **volume não** |

Soma dos 7 vNF = 17.270.998,03; s/ tributos = **13.792.619,03** (= G13 em módulo, centavo a centavo).
Em todos: emitente = Copergás (CNPJ 41025313000181), tpNF 1, CFOP 6655, ICMS 12%, emissão 31/10/2026, sem refNFe, sem cancelamento.

**O que o sistema atual faz hoje** (rodei `auditar_empresa` + `comparar_com_planilha` sem gravar nada):
- A pasta vira a empresa "Balanceamento de Portifólio": 7 NF-e lidas dos XML. Casa 7 × 7 com a planilha (por nome da empresa e número). Sem código novo, já reconhece a "empresa".
- **Sinal errado**: as 7 entram **positivas** (+13.792.619,03). Comparação: CGR auditoria **113.577.331,48** × planilha **85.510.773,51** → diferença 28.066.557,97 (+32,82%).
- Decomposição exata: 2 × 13.792.619,03 = 27.585.238,05 (sinal do Balanceamento) + 481.319,91 (estorno da TAG) = 28.066.557,96.
- Com o sinal corrigido e o estorno tratado: 85.510.773,54 × 85.510.773,51 → resíduo de **R$ 0,03** (TAG CT-e R$ 0,024 e Orizon R$ 0,005, arredondamento). As outras 7 empresas (Petrobras, Galp, Petrorecôncavo, Orizon, Eneva, GNL Link, Brava) já conferem.
- Volume: 7.137.001,66 na planilha × 4.092.000 nas notas (Saturno vira 0 porque o XML traz MMBTU, não m³).
- **Estorno TAG**: o PDF `TAG\ESTORNO NA CONTA GRÁFICA\...SOP_550499.pdf` é lido por OCR como NF-e "N/A" **positiva** de 530.380,04 (CGR +481.319,89); a planilha tem −481.319,89 e o comparador o lista como "só na planilha".
- **Lixo da pasta Termos**: os 4 PDFs de `Termos\` (escaneados, sem texto) são lidos por OCR e viram uma NF-e fantasma "N/A" de R$ 156.000,00 (CGR +141.570,00). O comparador descarta número "N/A", mas `calcular_totais`/`salvar` não: o total que seria gravado fica em 114.200.221,36 (e não 113.577.331,48). **A conferir no fluxo real da tela (ver perguntas).**

## 3. Onde cada fornecedor é identificado hoje

| Camada | Como identifica | Arquivo |
|---|---|---|
| Auditoria | **Nome da subpasta** = empresa (não há CNPJ nem padrão de nome de arquivo) | `servicos_auditoria_lote.py:69` (`pasta_das_empresas`), `:150` |
| Entra no CGR? | `item.tipo == "NF-e"` ou empresa TAG/MASTERGAS por regex no nome (CT-e) | `servicos_auditoria_lote.py:99`, `servicos_auditoria.py:39-44` |
| Sinal | **Só** se o caminho contém "devolu"/"devolv" → valor negativo | `servicos_auditoria_lote.py:94-108` |
| Nome canônico (comparar) | 1ª palavra-chave do nome (lista fixa; sem "balanceamento" cai no próprio nome) | `Src/Services/auditoria/supridores.py:12-29` |
| Leitura da planilha | cabeçalho "Supridor / Nota Fiscal / Compra s/ tributos"; abas `MesAA`; aceita negativos | `comparador_modelo_apuracao.py:30-76` |
| Front | mostra o que o back devolve; faltantes/incluir em `notasFaltantes.ts`, comparação em `CompararPlanilha.tsx` | `Front_end/src/pages/Ciclo/` |

Busca por "balanceamento|portif" em `Src/` e `Front_end/src/`: **0 ocorrências**. O código não conhece a empresa; funciona porque o nome é igual nos dois lados.

## 4. Regra de negócio proposta

1. Existe o conceito **"empresa que só subtrai"** (hoje: Balanceamento de Portfólio). Todo documento dela tem `sinal = −1`.
2. `CGR_mês = Σ NF-e de compra + Σ CT-e TAG/Mastergás − Σ NF-e do Balanceamento ± estornos`. Confirmado no dado: 85.510.773,51 ≈ 99.784.712,45 (demais notas) − 13.792.619,03 − 481.319,89 (estorno TAG), resíduo R$ 0,03.
3. O sinal vem do **cadastro da empresa** (lista pequena no back), não do caminho do arquivo. "Devolução" continua pelo caminho e passa pelo mesmo mecanismo (`sinal`).
4. Identificação: palavra-chave `balanceamento` no nome da pasta/coluna (aceita Portifólio/Portfólio/Portfolio). Salvaguarda (aviso, não bloqueio): NF-e cujo **emitente** é a própria Copergás (41025313000181) em pasta que não é de "só subtrai" → "nota de venda da Copergás; confira o sinal".
5. Estorno/nota de débito (TAG ND 550499): documento negativo, tratado como **estorno** (sinal −1), não como NF-e "N/A" positiva. Decidido: entra negativo, por lançamento manual (ver 5b).
6. Volume e custo médio: o Balanceamento reduz o volume (E13) e entra no custo médio ponderado (G14/E14). Para NF em MMBTU (Saturno) o volume em m³ não está no XML (pergunta 1). O CGR (valor) **não** depende do volume.

## 5. Impacto por tela/etapa

| Onde | Hoje | Depois |
|---|---|---|
| Auditoria (AuditarMes) | soma positiva; Termos viram nota fantasma | grupo "Abate o CGR (−)", valores negativos, subtotal; PDFs de `Termos\` ignorados com aviso |
| Comparar com a planilha | 7 notas "divergem" por sinal; 28 mi de diferença | 7 conferem; sobra só o que for real (estorno, centavos) |
| Faltantes / incluir | estorno TAG aparece como "só na planilha" | estorno reconhecido; ou "incluir" aceita valor negativo |
| Processar (`salvar`) | grava CGR somando tudo positivo | grava o CGR líquido com sinal; prévia mostra a linha "− Balanceamento" antes de gravar |
| Relatórios / Excel de auditoria | a verificar | linha do Balanceamento negativa, subtotal e total batendo com G104 |
| Trilha | — | registrar "empresa que subtrai" na decisão |

## 5b. Decisões do usuário (24/11/2026)

1. **Balanceamento SEMPRE subtrai**: toda nota da pasta "Balanceamento de Portifólio/Portfólio/Portfolio" entra com sinal −1, sem exceção por mês.
2. **Subpasta `Termos` é sempre ignorada** na leitura do CGR (qualquer nível, qualquer empresa). Sem aviso obrigatório.
3. **Planilha de referência**: `Alexandre Conta Gráfica e Apuração de Custos (até out26) copy.xlsx`.
4. **Estorno TAG ND 550499 entra NEGATIVO** (−481.319,89 s/ tributos; −530.380,04 c/ tributos) em Out/26.

**Como o sistema obtém o sinal da ND 550499** (o PDF é escaneado; o OCR o lê como NF-e "N/A" positiva, então leitura automática não serve):
- Via escolhida: **lançamento manual com motivo**, reutilizando "Incluir esta nota" (`incluir_nota` em `servicos_auditoria_lote.py:489`, `POST /auditoria/incluir-nota`, `IncluirNotaRequest.cgr_liquido: float` em `schemas/auditoria.py:167`) com `empresa=TAG`, `numero="Estorno ND 550499"` (mesmo texto da planilha, linha 95), `cgr_liquido=-481319.89`, `valor_total=-530380.04`, motivo "Estorno ND 550499 – SOP TAG (planilha, linha 95)".
- **Já é suportado no back?** Sim, por leitura do código: o único bloqueio é `cgr_liquido == 0` (`:509`); negativo passa; `tipo` vira CT-e por ser TAG e `_integra_cgr_gravado` o soma ao CGR. O caminho "faltante → incluir" do `salvar` (`:402-413`) também só rejeita zero. **Não testado** e **não verificado no front** (campo pode bloquear número negativo). Vira teste na implementação.
- Ressalva já existente: regravar o mês pelos arquivos apaga notas digitadas; é preciso incluir de novo.
- Consequência: o PDF `TAG\ESTORNO NA CONTA GRÁFICA\...` deve ser **ignorado** pela leitura (senão entra como NF-e "N/A" positiva). Regra: pasta de nome "ESTORNO..." dentro de empresa é tratada como `Termos` (ignorada), e o estorno vem só pelo lançamento manual, sugerido pela comparação ("só na planilha": Estorno ND 550499, −481.319,89).

## 6. Requisitos funcionais e critérios de aceite

- **RF1** Sinal por pasta. Toda nota cuja empresa (pasta) contém "balanceamento" tem `sinal = −1`; as demais +1; devolução (caminho) continua −1. *Aceite:* `sinal_cgr(item)` = −1 para as 3 grafias da pasta, +1 para Petrobras/TAG etc.
- **RF2** `cgr_liquido_item`, `calcular_totais`, `salvar`, `prova_real` e `itens_gravados_como_xml` usam o mesmo `sinal_cgr`. *Aceite:* as 7 NF somam −13.792.619,03; gravar e reler devolve o mesmo valor (sem dupla inversão).
- **RF3** Comparação: as 7 notas aparecem em "em ambas" com diferença 0,00 de CGR e de valor c/ tributos (sinal igual nos dois lados).
- **RF4** Subpasta `Termos` (e pasta "ESTORNO..." dentro de empresa) é ignorada em qualquer nível, em modo XML e PDF. *Aceite:* nenhum item "N/A" de R$ 156.000,00; total auditado não inclui o PDF do estorno.
- **RF5** Estorno ND 550499: lançado via "Incluir esta nota" com −481.319,89 (ver 5b). *Aceite:* `incluir_nota` aceita negativo e o CGR do mês cai 481.319,89; teste cobre também o caminho faltante → `salvar(decisao="incluir")`; o front aceita digitar/confirmar valor negativo.
- **RF6** **Fechamento Out/2026:** com RF1–RF5, CGR do sistema = **85.510.773,51** (planilha G104 da `copy.xlsx`). *Aceite:* diferença total ≤ R$ 0,05 (resíduo esperado R$ 0,03: TAG CT-e e Orizon), e cada nota com diferença > 0 aparece em lista.
- **RF7** Item "N/A" (número ilegível) nunca entra no total gravado sem o analista decidir (aviso e bloqueio de gravação).
- **RF8** Volume do Balanceamento negativo no resumo; para MMBTU sem m³ no XML, mostrar "volume não informado no XML" (não 0) e não tratar como divergência de CGR. Conversão final depende da pergunta 1.
- **RF9** UX: grupo "Abate o CGR (−)" com uma frase ("Venda emitida pela Copergás; abate o CGR") e subtotal negativo; a prévia antes de gravar mostra a linha "− Balanceamento" e a linha do estorno.

## 7. Casos de borda

- **Nota cancelada** do Balanceamento (evento no XML): hoje "evento ignorado". Se vier a NF original e o cancelamento, a original **não pode** abater. Regra a definir (pergunta 2).
- **Devolução dentro da pasta Balanceamento**: duas inversões = +1 (estorna o abatimento). Teste explícito, ou bloquear com aviso até haver regra.
- **Nota de outro mês** (emissão ≠ mês da pasta): aviso se `dhEmi` fora do mês. As 7 são de 31/10/2026.
- **Nota só na planilha** (estorno TAG) e **só no sistema**: seguem o fluxo "incluir / seguir sem".
- **Sinal no XML**: vNF não vem negativo (confirmado); ICMS 0% → `(1 − 0)`, ok.
- **Grafias**: Portifólio × Portfólio × Portfolio, com/sem acento (`token()` já normaliza).
- **Volume 0 / MMBTU**: não pode virar divisão por zero no custo médio.
- **TAG**: NF-e "N/A" por OCR no mesmo grupo dos CT-e não pode ser somada como NF-e.

## 8. Dados / migração

- Sem tabela nova obrigatória: a lista "só subtrai" fica no código (`supridores.py`). Opcional: coluna `sinal` (INTEGER, `DEFAULT 1`) em `auditoria_itens` para gravar o sinal usado. Migração idempotente; meses antigos não mudam.
- **Meses anteriores não podem mudar**: Fev–Set/2026 recalculados devem dar exatamente o mesmo (teste de regressão).
- O banco não foi tocado nesta análise.

## 9. Testes

Back (pytest, novo `tests/test_auditoria_balanceamento.py`):
1. `sinal_cgr` por nome de pasta (3 grafias) e por devolução.
2. As 7 NF reais (ou fixture reduzida) somam −13.792.619,03.
3. `calcular_totais` com Balanceamento negativo.
4. Comparação por nota: 7 em ambas, diferença 0.
5. Fixture Out26 completa: CGR = 85.510.773,51 ± 0,05.
6. Item "N/A" e PDF de Termos não entram no total.
7. Estorno com valor negativo.
8. `salvar`/`prova_real` não invertem duas vezes.
9. Regressão: Set/2026 e Fev–Mai/2026 inalterados.
10. Erro de arquivo nunca vira 500.

Front (Vitest): grupo "Abate o CGR" com subtotal negativo; `notasFaltantes` aceita valor negativo; texto da conferência quando só sobram centavos. Rodar `pytest tests/ -q` no back e `npm run test`, build e lint no front.

## 10. Riscos

- Inverter o sinal no lugar errado muda o CGR de meses antigos (mitigação: `sinal_cgr` único + teste de regressão).
- Total gravado diferente do total comparado (itens "N/A"): possível hoje; resolvido em RF5.
- OCR de PDFs escaneados lendo Termos/estornos como NF: pode se repetir em outros meses.
- Dupla contagem do estorno ND 550499 (a própria planilha avisa: contabilizado em jul/26 e ago/26).
- Há três versões da planilha em `Excel\` ("copy", "copy 2" e a sem "copy"); usei a indicada.

## 11. Perguntas ainda em aberto

1. **MMBTU → m³ do Saturno**: de onde vêm 1.000.000,54 e 2.045.001,12 m³ (XML só traz MMBTU; texto da nota diz "equivalente a 1.000.000 m³" e "2.045.000 m³")? Recomendo, por ora, mostrar "volume não informado" e não tocar no custo médio até saber o fator.
2. **Nota cancelada ou devolvida do Balanceamento**: como lança na planilha? Recomendo bloquear com aviso (sem inverter duas vezes) até haver regra.
3. **Tolerância de R$ 0,05** no total do mês serve para "centavo a centavo" (resíduo atual R$ 0,03)?
4. **Custo médio / SCG / RPV**: o Balanceamento entra no custo médio ponderado (G14) e no SCG/RPV do mês? Se sim, vira outra spec.
5. **Grafia**: "Portifólio" (planilha e pastas) ou "Portfólio" (correto) na tela? Recomendo "Portfólio" na tela, aceitando as duas na leitura.

Pendência de verificação (não é pergunta): o front aceita valor negativo no "Incluir esta nota"?

## 12. Plano de hoje (≈ 3 h) — já dá para implementar o que as decisões liberam

Ordem, sempre vermelho → verde, back primeiro (`pytest tests/ -q` ao fim de cada passo).

| # | Tempo | Ação |
|---|---|---|
| 1 | 30 min | Testes vermelhos (§9, itens 1–8) com fixtures mínimas: 2 XML do Balanceamento, 1 CT-e TAG, 1 PDF em `Termos\` |
| 2 | 40 min | `sinal_cgr` + cadastro "só subtrai" em `supridores.py` (palavra "balanceamento"); aplicar em `cgr_liquido_item`, `calcular_totais`, `salvar`, `prova_real`, `itens_gravados_como_xml` e comparador |
| 3 | 25 min | Ignorar `Termos` e pasta "ESTORNO..." em `auditar_empresa`/`pasta_das_empresas`; bloquear item "N/A" no total |
| 4 | 20 min | Teste de `incluir_nota` e de `salvar(decisao="incluir")` com valor negativo (estorno TAG); corrigir se falhar |
| 5 | 30 min | Teste de aceite com a pasta real: CGR Out/26 = 85.510.773,51 ± 0,05 contra a `copy.xlsx`; regressão Fev–Set/2026 inalterados |
| 6 | 15 min | Atualizar `docs/plano.md` do front e entregar comandos de commit do back |

Nada grava no banco em mês de ciclo durante os testes (usar banco temporário).

## 13. Plano de amanhã (≈ 4 h) — front, conferência real e deploy

| Ordem | Tempo | Item |
|---|---|---|
| 1 | 60 min | Front: grupo "Abate o CGR (−)", subtotal negativo, texto de ajuda; `notasFaltantes`/"Incluir esta nota" aceitam negativo; Vitest + build + lint |
| 2 | 30 min | Prévia antes de gravar mostra "− Balanceamento" e o estorno; textos em português simples |
| 3 | 30 min | Conferir no navegador (tema escuro; vazio/erro/parcial) com a pasta real de Out/26, sem gravar |
| 4 | 30 min | Resolver o que as perguntas 1 a 5 liberarem (volume Saturno, tolerância, grafia) |
| 5 | 20 min | `docs/plano.md` e comandos de commit (back primeiro, front depois, mensagens separadas) |
| 6 | 30 min | Deploy do back → auditoria de Out/26 em produção, sem gravar → deploy do front → analista confere a prévia e grava |

O Leandro faz commit e push. Nada grava em mês de ciclo sem o analista conferir a prévia.

## 14. Implementado em 24/11/2026 (back)

- `supridores.empresa_so_subtrai()` (palavra "balanceamento"; Portifólio/Portfólio/Portfolio) e `servicos_auditoria_lote.sinal_cgr()` (fonte única: devolução × empresa que só subtrai). Usado em `cgr_liquido_item` (logo em `calcular_totais`, `salvar`, `itens_para_banco`, `diferencas_auditoria`), em `itens_gravados_como_xml` (sem dupla inversão ao reler), no comparador do modelo Alexandre e no explicador. `prova_real` lê o `cgr_liquido` gravado (já negativo): sem mudança.
- Arquivos em `Termos\` e em pasta "ESTORNO..." (qualquer nível) não são lidos; vira aviso `pasta_ignorada` (info). Pasta `Termos` na raiz não vira empresa.
- Item de número ilegível ("N/A") sai do total (`qtd_sem_numero` em `totais`) e `salvar` recusa gravar com ele.
- `incluir_nota` e `salvar(decisao="incluir")` já aceitavam valor negativo; agora cobertos por teste.
- Testes: `tests/test_auditoria_balanceamento.py` (25 rápidos + 1 de aceite real, opt-in com `RODAR_ACEITE_REAL=1`).
- Aceite Out/26 (pasta e `copy.xlsx` reais): sem o estorno 85.992.093,42; com o estorno lançado (−481.319,89) 85.510.773,53 × planilha 85.510.773,51 (dif. R$ 0,02). 81 notas em ambas; só sobra o estorno "só na planilha". Notas Saturno 275589/275590 aparecem com divergência de volume (MMBTU), não de CGR (pergunta 1).
- Fora de escopo/pendente: front (§13), `prova_real` mostra o Balanceamento na coluna "devoluções", comparador genérico (sem modelo) não aplica sinal.
