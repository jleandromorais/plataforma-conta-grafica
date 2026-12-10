# Arquitetura: Plataforma Conta Gráfica ARPE (back-end)

Este documento diz **como o código de `Src/` deve ser organizado** e **onde ele ainda não está assim**.
Leia antes de criar um módulo novo. Atualizado em 09/12/2026.

A meta é **Clean Architecture**. Ela vale para o código novo desde já e é cobrada por um teste
(`tests/test_arquitetura.py`). O código antigo converge aos poucos, e a lista do que falta está em
"Dívida medida" (mais abaixo).

> O app desktop (customtkinter) foi removido do repositório (commit `6c16160`). Hoje o back é só a API
> web (FastAPI), publicada no Railway, usada pelo site (`Front_end`, na Vercel).

## A regra que organiza tudo

**As dependências apontam sempre para dentro.** O miolo (as contas e as regras) não conhece banco,
arquivo, OCR nem HTTP. Quem conhece esses detalhes são as camadas de fora, e elas é que dependem do miolo.

```
        ┌──────────────────────────────────────────────────────────┐
        │  ENTRADA          Src/api/                               │
        │  routers + schemas Pydantic: só traduzem HTTP            │
        └───────────────────────────┬──────────────────────────────┘
                                    │ chama
        ┌───────────────────────────▼──────────────────────────────┐
        │  APLICAÇÃO        Src/application/use_cases/             │
        │                   Src/Services/<etapa>/                  │
        │  fluxos (carregar, calcular, gravar) e as FÓRMULAS       │
        └───────────────────────────┬──────────────────────────────┘
                                    │ depende só de contratos
        ┌───────────────────────────▼──────────────────────────────┐
        │  DOMÍNIO          Src/domain/                            │
        │  portas (Protocol) e, com o tempo, entidades e regras    │
        │  puras. Não importa nada de fora.                        │
        └───────────────────────────▲──────────────────────────────┘
                                    │ implementa
        ┌───────────────────────────┴──────────────────────────────┐
        │  INFRAESTRUTURA   Src/infrastructure/ + Src/Database/    │
        │  SQLite, Excel, Word, OCR de PDF                         │
        └──────────────────────────────────────────────────────────┘
```

Quem pode importar quem (o teste confere):

| A camada | pode importar | NÃO pode importar |
|---|---|---|
| `domain` | nada de `Src` nem biblioteca de fora | tudo |
| `application` e `Services` | `domain`, `common` | `api`, FastAPI, `Database`, SQL, Excel, Word, OCR |
| `infrastructure` e `Database` | `domain`, `common` (e as bibliotecas) | `api` |
| `api` | `application`, `Services`, `domain`, `common` | `Database`, SQL, `infrastructure` |

`Src/common/` é transversal: utilitários sem regra de negócio, que qualquer camada pode usar.

## Pastas de `Src/` (como está hoje)

| Pasta | Camada | O que tem |
|---|---|---|
| `api/` | Entrada | `main.py` (app, CORS, login em todas as rotas), `routers/` (uma rota por módulo), `schemas/` (Pydantic), `auth.py`, `perfis.py`, `deps.py`, `errors.py`, `erros_ciclo.py`, `uploads.py`, `limite_tentativas.py`, `dashboard_extra.py`, `serve.py` (sobe o servidor e prepara o banco) |
| `application/use_cases/` | Aplicação | Fluxos de várias etapas: `pmpv_use_cases.py`, `sr_use_cases.py`, `dashboard_use_cases.py` |
| `Services/tarifa/` | Aplicação | **Fórmulas da tarifa** (trimestres Nov–Jan, Fev–Abr…): PMPV, PR, PV, margem, SELIC, cascata, ciclo, tarifa média |
| `Services/apuracao/` | Aplicação | **Fórmulas da apuração** (trimestres civis): RPV, SCG, SR, consolidação, períodos, trilha |
| `Services/auditoria/`, `cgf/`, `ret/`, `rp/` | Aplicação | CGR, CGF, RET e RP, cada um com a versão "lote" (pasta inteira) usada pela API |
| `Services/comparacao/` | Aplicação | Comparadores da Auditoria com as planilhas oficiais |
| `domain/ports/` | Domínio | Contratos (`Protocol`): hoje só `ConsolidacaoRepository`, `PMPVRepository`, `SRRepository`, `PRRepository` |
| `infrastructure/repositories/` | Infraestrutura | `sqlite_repositories.py`: os contratos implementados sobre o SQLite |
| `infrastructure/exporters/` | Infraestrutura | Excel de cada módulo, Excel Final (`excel_sheets/`), Nota Técnica e relatório do trimestre em Word |
| `infrastructure/ocr/` | Infraestrutura | Leitura de PDF (`ocr_pdf.py`) |
| `Database/` | Infraestrutura | `database.py`: `DatabasePMPV`, o acesso de baixo nível ao SQLite |
| `common/` | Transversal | `periodos.py`, `precisao.py`, `formatting.py`, `duplicatas.py`, `excel_salvar.py`, `app_paths.py`, `excel_final_destino.py` |

Na raiz: `start.py`, `pipeline.py` + `notificador.py` + `instalar_agendamento.py` (automação pelo Agendador do
Windows), `Dockerfile` (API no Railway). O antigo `backend/` (Airflow + Postgres) está em `_arquivado/`, porque
tinha cópia paralela das contas, que divergiu da oficial.

## Regras para código novo

1. **Service ou caso de uso não abre o banco.** Em vez de `DatabasePMPV()`, defina um `Protocol` em
   `Src/domain/ports/repositories.py`, implemente em `infrastructure/repositories/` e receba por injeção:
   ```python
   def __init__(self, repo: MeuRepository | None = None):
       self._repo = repo or SqliteMeuRepository()
   ```
   O teste usa um fake do `Protocol`, sem tocar no banco real.
2. **A rota não faz conta nem SQL.** Fluxo: `router → schema Pydantic → caso de uso/Service → repositório`.
   Ela só traduz HTTP para uma chamada (contrato em `docs/SPEC_BACKEND_FASTAPI.md`).
3. **Arquivo gerado** (Excel, Word, PDF) vai em `infrastructure/exporters/`, não em `Services/`. O Service
   devolve os dados, e o exporter desenha o arquivo.
4. **Service novo entra na pasta da etapa dele** (`tarifa/`, `apuracao/`, `auditoria/`, `cgf/`, `ret/`, `rp/`,
   `comparacao/`). Não deixe arquivo solto na raiz de `Services/`.
5. **Conta pura é função pura**: recebe números, devolve números, sem ler banco nem arquivo. É o que dá para
   testar sem preparar nada, e o ideal é que ela vá morar no `domain/` com o tempo.

## Fonte única de verdade (cálculos)

**Toda regra de cálculo da conta gráfica vive em `Src/Services/`.** Nenhum outro módulo reimplementa a fórmula
de CGR, CGF, RET, RP, RPV, SCG, SR, PR, PV ou PMPV. Se precisar do cálculo em outro lugar, importe o Service.
O front não calcula: mostra o que a API devolve.

## Padrões transversais

- **Logging**: em blocos `except`, use `logger.exception(...)`, nunca `print`.
- **Banco**: `DatabasePMPV` é um context manager (`with DatabasePMPV() as db:`), usa WAL e tem `backup()`.
  Nomes de tabela em SQL são validados por allow-list. Local: `pmpv_data.db` na raiz; no Railway: volume `/data`
  (variável `PLATAFORMA_DB`); banco inicial em `seed/`.
- **Períodos**: sempre normalizados por `Src/common/periodos.py` ("Out/2025"). Há dois calendários: trimestres da
  tarifa (Nov–Jan, Fev–Abr, Mai–Jul, Ago–Out) para PMPV, PR e PV, e trimestres civis (Jan–Mar…) para SCG e SR.
- **Erros**: Service levanta `ValueError` (entrada inválida, vira 422) ou `LookupError` (não achou, vira 404), com
  mensagem em português que diz o que fazer. A API traduz em `errors.py`.

## Dívida medida (09/12/2026)

O teste `tests/test_arquitetura.py` guarda estas listas. Arquivo novo que quebre a regra **falha o teste**, e
arquivo que deixa de quebrar **também falha, até sair da lista**: a dívida só encolhe.

| Regra | Arquivos fora dela hoje | Onde |
|---|---|---|
| Miolo não abre o banco (`Src.Database`) | 14 | 10 Services (`servicos_cgf`, `servicos_auditoria_lote`, `servicos_ret_lote`, `servicos_concilia_lote`, `servicos_scg`, `servicos_margem`, `servicos_pmpv`, `servicos_periodos`, `servicos_trilha`, `servicos_cascata`), `api/routers/auditoria.py`, `api/dashboard_extra.py`, `api/perfis.py` e `common/excel_final_destino.py` |
| Miolo não importa adaptador (`Src.infrastructure`) | 14 | 11 Services e 3 casos de uso, em geral para o repositório SQLite padrão, o OCR ou um exporter |
| Miolo não usa Excel, Word, SQL ou OCR direto | 3 | os comparadores de `Services/comparacao/` (openpyxl) |
| Rota não acessa infraestrutura | 10 | `api/auth.py`, `errors.py`, `perfis.py`, `dashboard_extra.py` e os routers `auditoria`, `conciliacao`, `excel_final`, `nota_tecnica`, `relatorio_trimestral`, `ret` (a maioria chama um exporter ou o banco direto) |
| `domain` não importa nada | 0 | ✅ já está limpo |
| Miolo não importa FastAPI nem `api` | 0 | ✅ já está limpo |

Além das listas do teste:
- **O `domain/` só tem contratos.** Faltam as **entidades e as contas puras** (PR, PV, SR, SCG…), que hoje moram
  nos Services misturadas com leitura de banco. Só 4 repositórios têm contrato; os demais módulos ainda falam com
  o `DatabasePMPV`.
- **`DatabasePMPV` é grande** (~1.700 linhas na `main`) e conhece todas as tabelas. A branch `organizacao-back-excel`
  (e `organizacao-back-2`) já o divide em `Src/Database/tabelas/` por assunto, e ainda não entrou na `main`.
- **A API acessa banco ou adaptador** em 10 arquivos (lista acima). Login e perfis (`auth.py`, `perfis.py`) precisam de um repositório de usuários; os routers precisam chamar um caso de uso. A branch `organizacao-do-repo` tira
  isso da camada da API.
- **O `commit` é feito por método** no `DatabasePMPV`: transações que juntam várias tabelas ainda não são
  controladas por quem chama.

## Plano para pagar a dívida (um passo por vez, sem mudar resultado)

Cada passo é um PR pequeno, com os testes passando, e apaga linhas das listas do teste.

1. **Entrar na `main`** o que já está pronto nas branches: `organizacao-back-2` (divisão do `database.py`),
   `organizacao-back-excel` (abas do Excel) e, no front, `organizacao-do-repo`. Primeiro atualizar cada uma com a
   `main` atual.
2. ✅ **Repositórios do ciclo** (feito: porta `domain/ports/ciclo.py`, adaptador `sqlite_ciclo_repository.py`, ligação em `Src/composicao.py`): criar as portas e os adaptadores de CGF, RET, RP e Auditoria, e trocar o
   `DatabasePMPV()` dos 4 Services "lote" por injeção (`servicos_cgf`, `servicos_auditoria_lote`,
   `servicos_ret_lote`, `servicos_concilia_lote`). É o que o site mais usa.
3. **Rotas limpas**: `routers/auditoria.py` e `dashboard_extra.py` passam a chamar um caso de uso.
4. **Apuração e tarifa**: `servicos_scg`, `servicos_periodos`, `servicos_trilha`, `servicos_cascata`,
   `servicos_margem`, `servicos_pmpv` recebem o repositório por injeção.
5. **Comparadores**: ler a planilha em `infrastructure/` e deixar em `Services/comparacao/` só a comparação.
6. **Contas puras no `domain/`**: mover as fórmulas (PR, PV, SR, SCG…) para funções puras testadas, deixando
   nos Services só a orquestração.
7. **Listas vazias**: quando as listas do `tests/test_arquitetura.py` ficarem vazias, a regra vira definitiva.
