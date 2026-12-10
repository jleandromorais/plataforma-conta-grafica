"""Teste de arquitetura: a regra de dependência da Clean Architecture (docs: ARCHITECTURE.md).

Dentro para fora: domain ← application/Services ← api (entrada) e infrastructure (saída). O miolo (domain, Services,
application) não pode conhecer banco, arquivo, OCR nem HTTP.

Hoje existem desvios antigos. Cada lista abaixo é a DÍVIDA CONHECIDA, em ordem alfabética:
- arquivo novo que quebre a regra falha o teste (a dívida não cresce);
- arquivo que deixou de quebrar também falha, até sair da lista (a lista só encolhe).
Ao pagar um item, apague a linha daqui. O objetivo é chegar a listas vazias.
"""
from __future__ import annotations

import ast
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SRC = RAIZ / "Src"


def _imports(arquivo: Path) -> set[str]:
    achados: set[str] = set()
    for no in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8-sig"))):
        if isinstance(no, ast.Import):
            achados |= {a.name for a in no.names}
        elif isinstance(no, ast.ImportFrom) and no.module:
            achados.add(no.module)
    return achados


def _quem_importa(proibidos: list[str], camadas: list[str], fora: tuple[str, ...] = ()) -> list[str]:
    achados = []
    for camada in camadas:
        for arq in sorted((SRC / camada).rglob("*.py")):
            rel = arq.relative_to(RAIZ).as_posix()
            if rel in fora:
                continue
            if any(m == p or m.startswith(p + ".") for m in _imports(arq) for p in proibidos):
                achados.append(rel)
    return achados


def _confere(achados: list[str], divida: list[str], regra: str) -> None:
    novos = sorted(set(achados) - set(divida))
    pagos = sorted(set(divida) - set(achados))
    assert not novos, f"{regra}: novo desvio de arquitetura (veja ARCHITECTURE.md): {novos}"
    assert not pagos, f"{regra}: já está limpo, apague da lista de dívida deste teste: {pagos}"


# 1. domain não conhece ninguém: nem outras camadas, nem biblioteca de fora.
def test_domain_nao_importa_nada_de_fora():
    fora_do_domain = _quem_importa(["Src.Services", "Src.application", "Src.api", "Src.infrastructure", "Src.Database",
                                    "fastapi", "pydantic", "sqlite3", "openpyxl", "docx"], ["domain"])
    assert fora_do_domain == []


# 2. O miolo não conhece HTTP.
def test_miolo_nao_importa_api_nem_fastapi():
    assert _quem_importa(["Src.api", "fastapi"], ["domain", "application", "Services", "infrastructure"]) == []


# 3. O miolo não abre o banco: fala com um repositório (porta), não com o DatabasePMPV.
DIVIDA_BANCO_NO_MIOLO = [
    "Src/Services/apuracao/servicos_periodos.py",
    "Src/Services/apuracao/servicos_scg.py",
    "Src/Services/apuracao/servicos_trilha.py",
    "Src/Services/auditoria/servicos_auditoria_lote.py",
    "Src/Services/cgf/servicos_cgf.py",
    "Src/Services/ret/servicos_ret_lote.py",
    "Src/Services/rp/servicos_concilia_lote.py",
    "Src/Services/tarifa/servicos_cascata.py",
    "Src/Services/tarifa/servicos_margem.py",
    "Src/Services/tarifa/servicos_pmpv.py",
    "Src/api/dashboard_extra.py",
    "Src/api/perfis.py",
    "Src/api/routers/auditoria.py",
    "Src/common/excel_final_destino.py",
]


def test_banco_so_pela_infraestrutura():
    achados = _quem_importa(["Src.Database"], ["Services", "application", "api", "common", "domain"],
                            fora=("Src/api/serve.py",))
    _confere(achados, DIVIDA_BANCO_NO_MIOLO, "banco fora da infraestrutura")


# 4. Service e caso de uso dependem de contrato, não de adaptador (SQLite, Excel, OCR).
DIVIDA_ADAPTADOR_NO_MIOLO = [
    "Src/Services/apuracao/servicos_consolidacao.py",
    "Src/Services/apuracao/servicos_sr.py",
    "Src/Services/auditoria/servicos_auditoria.py",
    "Src/Services/cgf/servicos_cgf.py",
    "Src/Services/ret/servicos_ret.py",
    "Src/Services/rp/servicos_concilia.py",
    "Src/Services/tarifa/servicos_cascata.py",
    "Src/Services/tarifa/servicos_ciclo.py",
    "Src/Services/tarifa/servicos_pr.py",
    "Src/Services/tarifa/servicos_pr_automatico.py",
    "Src/Services/tarifa/servicos_pv.py",
    "Src/application/use_cases/dashboard_use_cases.py",
    "Src/application/use_cases/pmpv_use_cases.py",
    "Src/application/use_cases/sr_use_cases.py",
]


def test_miolo_nao_importa_adaptador():
    achados = _quem_importa(["Src.infrastructure"], ["Services", "application", "domain"])
    _confere(achados, DIVIDA_ADAPTADOR_NO_MIOLO, "adaptador no miolo")


# 5. O miolo não lê nem escreve arquivo de Excel/Word, nem usa SQL ou OCR direto.
DIVIDA_BIBLIOTECA_NO_MIOLO = [
    "Src/Services/comparacao/comparador_modelo_alexandre.py",
    "Src/Services/comparacao/comparador_modelo_apuracao.py",
    "Src/Services/comparacao/comparador_modelo_nt.py",
]


def test_miolo_nao_usa_biblioteca_de_arquivo_ou_banco():
    achados = _quem_importa(["openpyxl", "docx", "sqlite3", "pytesseract"], ["Services", "application", "domain"])
    _confere(achados, DIVIDA_BIBLIOTECA_NO_MIOLO, "biblioteca de infraestrutura no miolo")


# 6. A rota só traduz HTTP: não abre banco, SQL nem adaptador; chama Service/caso de uso.
DIVIDA_ROTA_COM_INFRA = [
    "Src/api/auth.py",
    "Src/api/dashboard_extra.py",
    "Src/api/errors.py",
    "Src/api/perfis.py",
    "Src/api/routers/auditoria.py",
    "Src/api/routers/conciliacao.py",
    "Src/api/routers/excel_final.py",
    "Src/api/routers/nota_tecnica.py",
    "Src/api/routers/relatorio_trimestral.py",
    "Src/api/routers/ret.py",
]


def test_rota_nao_acessa_infraestrutura():
    achados = _quem_importa(["Src.Database", "sqlite3", "Src.infrastructure"], ["api"], fora=("Src/api/serve.py",))
    _confere(achados, DIVIDA_ROTA_COM_INFRA, "rota com infraestrutura")
