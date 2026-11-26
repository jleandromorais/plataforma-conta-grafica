# Plataforma Conta Gráfica ARPE — API

API (FastAPI + SQLite) que apura a **Conta Gráfica do gás canalizado** da Copergás para a **ARPE — Agência de Regulação de Pernambuco**. Aqui ficam **todos os cálculos**, a leitura das notas (XML/PDF com OCR), o banco e a geração do Excel Final e da minuta da Nota Técnica.

- **Site (React):** repositório [PlataformaGrafica-Frontend-](https://github.com/jleandromorais/PlataformaGrafica-Frontend-), publicado na Vercel.
- **API:** publicada no Railway, em imagem Docker. Todas as rotas ficam em `/api` e exigem login (token JWT), menos `/api/auth/*` e `/api/health`.

## O que o sistema faz

Substitui a digitação manual e a cópia de planilhas na rotina mensal. O analista processa a pasta de notas do trimestre, confere a prévia e só então grava. Todo número tem origem (nota, planilha, mês e quem gravou). O objetivo é bater **centavo a centavo** com a planilha oficial. Saídas: **Excel Final** (visual da ARPE) e **minuta da Nota Técnica** (`.docx`, Quadros 1 a 8 e Anexo A).

`Src/Services/*` é a **fonte única dos cálculos**. A antiga stack Airflow + PostgreSQL e o app desktop foram descontinuados (o Airflow está arquivado em `_arquivado/`).

## O ciclo: 9 passos e o fechamento

As fórmulas são as da Nota Técnica da ARPE. Detalhes de cada módulo em [docs/MODULOS.md](docs/MODULOS.md).

| # | Passo | Fórmula / regra |
|---|---|---|
| 1 | **PMPV** | Preço médio ponderado por volume, por mês; gera o VP (volume) |
| 2 | **Auditoria CGR** | `CGR = (Σ valor − Σ ICMS) × (1 − PIS − COFINS)` sobre NF-e/CT-e de compra, comparada com a planilha oficial |
| 3 | **CGF** | Volume faturado − cancelados − devoluções − consumo próprio |
| 4 | **RET** | Encargos de transporte lidos de PDFs (EAT, EC, TOP, penalidades) |
| 5 | **RP** | Conciliação de receitas e despesas de penalidade (o TOP entra como receita) |
| 6 | **SCG** | `SCG = RPV + RET + RP`, com `RPV = CGR − CGF` (o RPV é calculado sozinho) |
| 7 | **SR** | `SR = (VP − VF) × PR × (1 + SELIC acumulada)`, por mês; SELIC buscada no Banco Central (série SGS 11) |
| 8 | **PR** | `PR = ROUND((Σ SCG × (1 + SELIC) + Σ SR com SELIC) ÷ VP; 4)` (Quadro 7) |
| 9 | **PV** | `PV = PMPV + PR` (Quadro 8) |
| Fechar | **Tarifa média** | Calculada a partir do PV gravado e da margem de distribuição (MB); fecha na tela do PMPV |
| Fechar | **Entregas** | Excel Final, minuta da Nota Técnica e relatório do trimestre |

Ordem de cálculo: CGR → CGF → RPV → RET → RP → SCG → SR → PR → PV. SR, PR e PV passam por aprovação do analista (a "cascata": o sistema calcula a prévia, o analista confere e aprova). A situação de cada passo, para o Painel do site, sai de `GET /api/ciclo/situacao` ([docs/SITUACAO_DO_CICLO.md](docs/SITUACAO_DO_CICLO.md)).

**Dois tipos de trimestre que nunca se misturam:**
- **Civil** (Jan–Mar, Abr–Jun, Jul–Set, Out–Dez): SCG, CGR, CGF, RET, RP e SR.
- **Do ciclo** (Nov–Jan, Fev–Abr, Mai–Jul, Ago–Out): PMPV, PR e PV.

O trimestre civil apurado define o PR 2 meses depois (ex.: Abr–Jun → Ago–Out). Regras em `Src/common/periodos.py`. Períodos são normalizados sozinhos (`Dez/25`, `DEZ/25` e `12/25` viram `Dez/2025`).

## Stack

Python 3.11 · FastAPI · Uvicorn · SQLite · pandas · openpyxl · python-docx · pdfplumber · Tesseract (OCR em português) · PyJWT · pytest. Versões em `requirements-api.txt`.

## Rodar no computador

Pré-requisito: Python 3.11 ou mais novo (a imagem de produção usa 3.11).

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-api.txt

$env:PLATAFORMA_DB = "C:\caminho\para\pmpv_data.db"   # banco SQLite a usar
python -m uvicorn Src.api.main:app --port 8080
```

- Documentação interativa: http://localhost:8080/docs (só com `API_DOCS=1`; em produção fica desligada)
- Teste de vida: http://localhost:8080/api/health (responde `{"status":"ok"}`)
- OCR de PDFs escaneados exige o **Tesseract** com o idioma português instalado (na imagem Docker já vem). Sem ele esses PDFs voltam sem valores.

**API e site juntos:** `iniciar_web.bat` na pasta `Plataforma/` (um nível acima). Ele usa uma **cópia** do banco, então o que for gravado não afeta os dados oficiais. Com `-Real` usa o banco real.

O banco não vai pelo git (`*.db` é ignorado); `seed/pmpv_data.db` é o banco inicial da imagem.

## Testes

```powershell
python -m pytest                          # suíte completa (pytest.ini já define tests/)
python -m pytest tests/test_selic.py -v   # um arquivo
python -m pytest --cov=Src --cov-report=html
```

São **1040 testes coletados** em 23/11/2026 (`pytest.ini` ignora `tests/test_dq_staging.py` e `tests/test_dashboard_resumo.py`). Testes que dependem de pastas reais de notas são pulados quando a pasta não existe. Regra do projeto: um teste por regra e por endpoint; erro de entrada nunca vira 500.

## Deploy

O deploy é um **push na `main`**: o Railway constrói o `Dockerfile` e roda `python -m Src.api.serve` (porta da variável `PORT`, padrão 8080).

- O banco fica no **volume persistente** montado em `/data` (`/data/pmpv_data.db`). Um deploy troca o programa, **não** o banco. Na primeira subida, se o arquivo não existir, ele é criado a partir do `seed/`.
- Variáveis: `JWT_SECRET` e `CORS_ORIGINS` (URL do site na Vercel) são obrigatórias; o auto-cadastro fica fechado por padrão (só abre com `PERMITIR_CADASTRO=1` ou enquanto não há nenhum usuário); `API_DOCS=1` liga o `/docs`; `JWT_EXPIRA_HORAS`, `PLATAFORMA_DB` e `PERFIS_ATIVOS` são opcionais.
- Depois de subir, confira `https://SEU-BACK/api/health`.
- Antes de juntar na `main`, faça backup do volume (ver [docs/BACKUP.md](docs/BACKUP.md)).
- Quando back e front mudam juntos, publique o **back-end primeiro**.

Passo a passo completo: [docs/DEPLOY.md](docs/DEPLOY.md). Perfis de acesso (consulta, operador, aprovador, analista, administrador): [docs/PERFIS.md](docs/PERFIS.md).

## Estrutura de pastas

```
plataforma-conta-grafica/
├── Src/
│   ├── api/              # FastAPI: main.py, serve.py, auth.py, perfis.py, errors.py, routers/, schemas/
│   ├── Services/         # Os cálculos (fonte única), uma pasta por etapa:
│   │   ├── tarifa/       #   PMPV, PR, PV, SELIC, margem, tarifa média, cascata, situação do ciclo
│   │   ├── auditoria/    #   CGR (XML), supridores
│   │   ├── cgf/  ret/  rp/
│   │   ├── apuracao/     #   RPV, SCG, SR, consolidação, trilha
│   │   └── comparacao/   #   comparadores da Auditoria (NT, planilha) e explicador de diferenças
│   ├── Database/         # DatabasePMPV (SQLite)
│   ├── application/      # casos de uso
│   ├── domain/           # contratos (ports)
│   ├── infrastructure/   # exporters (Excel Final, Nota Técnica, relatório), OCR, repositórios
│   └── common/           # períodos, formatação, utilitários
├── tests/                # pytest
├── docs/                 # DEPLOY, BACKUP, MODULOS, PERFIS, SITUACAO_DO_CICLO, SPEC_BACKEND_FASTAPI, ...
├── scripts/              # manutenção (backup do banco, reparos)
├── seed/                 # banco inicial da API
├── Dockerfile            # imagem da API (Railway)
├── requirements-api.txt  # dependências da API
├── ARCHITECTURE.md       # camadas do Src/
└── _arquivado/           # stack Airflow + PostgreSQL descontinuada (só referência)
```

**Módulos centrais** (mapa do código gerado com o graphify, `graphify-out/GRAPH_REPORT.md`, conferido no código):

| Módulo | Papel |
|---|---|
| `DatabasePMPV` (`Src/Database/database.py`) | O banco: é o nó mais ligado do projeto; tudo grava e lê por ele |
| `ServicosConsolidacao` (`Src/Services/apuracao/`) | Consolida CGR, CGF, RPV, RET, RP e SCG por mês; usado por PV, PR, CGF, SCG, cascata e situação do ciclo |
| `normalizar_periodo()` e `is_periodo_valido()` (`Src/common/periodos.py`) | Formato único de período; mexer aqui afeta quase tudo |
| `ServicosCascata` e `ServicosCiclo` (`Src/Services/tarifa/`) | Prévia e aprovação de SR, PR e PV; situação dos passos do Painel (`routers/cascata.py`, `routers/ciclo.py`) |
| `ServicosPR`, `ServicosPV`, `ServicosSCG`, `ServicosCGF` | Fórmulas de cada passo |

Pastas só desta máquina (fora do git): `Excel/`, `SCG-26 - Copia/`, `_dados_referencia/`, `backups/`, `_local/`.

## Contribuição

1. Branch a partir da `main`: `git checkout -b feat/minha-mudanca`
2. Implemente com testes e rode `python -m pytest`.
3. Commits em português: `feat(sr): ...`, `fix(servicos): ...`
4. Ao juntar na `main` o Railway publica sozinho (veja o backup acima).
