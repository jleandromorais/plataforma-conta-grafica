"""GET /ciclo/situacao, campo `etapas`: a lista de 9 passos do Painel (aditivo, só lê).

Valores fictícios; banco temporário (nunca o banco real); Banco Central simulado e "hoje" fixado.
Reaproveita as fixtures e os ajudantes de test_ciclo_situacao.py.
"""
# As fixtures `banco` e `client` são importadas de test_ciclo_situacao.py e pedidas como parâmetro
# dos testes: é assim que o pytest as injeta, mas o ruff lê o parâmetro como "redefinição" (F811).
# ruff: noqa: F811
from __future__ import annotations

from datetime import date

import pytest

from Src.Database.database import DatabasePMPV
from Src.Services.apuracao.servicos_consolidacao import ServicosConsolidacao
from tests.test_ciclo_situacao import (  # noqa: F401  (as fixtures precisam estar no escopo do módulo)
    CIVIL, TRIM, _bc, _estado, _hoje, _passos, _popular, _situacao, banco, client,
)

CHAVES_9 = ["pmpv", "auditoria", "cgf", "ret", "rp", "scg", "sr", "pr", "pv"]
MENSAIS = ["pmpv", "auditoria", "cgf", "ret", "rp", "scg"]


def _etapas(corpo: dict) -> dict:
    return {e["chave"]: e for e in corpo["etapas"]}


def _semear_modulos(banco: str, meses=CIVIL, devolucoes: float = 5.0, rp_gravado_extra: float = 0.0) -> None:
    """CGR (itens), CGF, RET, RP e PMPV dos meses, coerentes entre si (o SCG não diverge)."""
    from Src.Services.rp.servicos_concilia import FATOR_PIS_COFINS

    with DatabasePMPV(db_path=banco) as db:
        for mes in meses:
            db.salvar_auditoria_itens(mes, [{"empresa": "Fornecedor A", "tipo": "NF-e", "numero": "1", "cgr_liquido": 0.0}])
            db.salvar_cgf_resumo(mes, 1000.0, 0, devolucoes, 0, 900.0)
            db.salvar_ret_itens(mes, [{"arquivo": "ret.pdf", "tipo_encargo": "EAT", "empresa": "TAG", "valor_total": 10.0}])
            db.salvar_concilia_itens(mes, [{"arquivo": "rp.pdf", "categoria": "Despesa", "valor": 100.0,
                                            "status": "ok", "metodo": "pdf"}])
            db.salvar_pmpv_mensal(mes, 2.1)
    with ServicosConsolidacao() as cons:
        for mes in meses:
            cons.salvar_valores(mes, ret=10.0, rp=100.0 * FATOR_PIS_COFINS + rp_gravado_extra)


def test_etapas_vem_na_ordem_dos_9_passos_com_numero_e_rota(client, monkeypatch):
    _hoje(monkeypatch, date(2026, 9, 15))
    etapas = _situacao(client)["etapas"]
    assert [e["chave"] for e in etapas] == CHAVES_9
    assert [e["numero"] for e in etapas] == list(range(1, 10))
    # PR e PV bloqueados apontam a tela que destrava (aqui o SCG); as outras 7 sempre a própria tela
    assert [e["rota"] for e in etapas[:7]] == ["/pmpv", "/auditoria", "/cgf", "/ret", "/conciliacao", "/scg", "/sr"]
    assert all(e["estado"] in {"pronto", "atencao", "falta", "bloqueado"} and e["motivo"] for e in etapas)


def test_banco_vazio_etapas_mensais_faltam_e_o_resto_bloqueia(client, monkeypatch):
    _hoje(monkeypatch, date(2026, 10, 2))
    _bc(monkeypatch, date(2026, 9, 30))
    por = _etapas(_situacao(client))
    for chave in MENSAIS:
        assert por[chave]["estado"] == "falta", chave
        assert por[chave]["meses_que_faltam"] == CIVIL, chave
    for chave in ("sr", "pr", "pv"):
        assert por[chave]["estado"] == "bloqueado", chave
        assert por[chave]["meses_que_faltam"] == [], chave
    assert "Jul/2026" in por["auditoria"]["motivo"]
    assert por["pr"]["rota"] == "/scg" and "SCG" in por["pr"]["motivo"]


def test_com_tudo_gravado_as_9_etapas_ficam_prontas(client, banco, monkeypatch):
    _popular(banco)
    _semear_modulos(banco)
    _hoje(monkeypatch, date(2026, 10, 2))
    _bc(monkeypatch, date(2026, 9, 30))
    assert client.post("/api/cascata/aplicar", json={"periodos": ["Jul/2026"], "ate": "sr"}).status_code == 200
    assert client.post("/api/cascata/aplicar", json={"periodos": ["Jul/2026"], "a_partir_de": "pr"}).status_code == 200
    corpo = _situacao(client)
    assert {e["chave"]: e["estado"] for e in corpo["etapas"]} == {c: "pronto" for c in CHAVES_9}
    assert corpo["proximo_passo"] is None


def test_etapas_concordam_com_o_roteiro_de_5_passos(client, banco, monkeypatch):
    _popular(banco)
    _semear_modulos(banco)
    _hoje(monkeypatch, date(2026, 10, 2))
    _bc(monkeypatch, date(2026, 9, 30))
    corpo = _situacao(client)
    por, passos = _etapas(corpo), _passos(corpo)
    assert por["sr"]["estado"] == passos["sr"]["estado"] == "atencao"
    assert por["sr"]["motivo"] == passos["sr"]["motivo"]
    assert por["pr"]["estado"] == "bloqueado" and "SR" in por["pr"]["motivo"]  # o SR ainda não está gravado
    assert por["pv"]["estado"] == "bloqueado"


def test_pr_e_pv_sao_etapas_separadas(client, banco, monkeypatch):
    _popular(banco)
    _semear_modulos(banco)
    _hoje(monkeypatch, date(2026, 10, 2))
    _bc(monkeypatch, date(2026, 9, 30))
    assert client.post("/api/cascata/aplicar", json={"periodos": ["Jul/2026"], "ate": "sr"}).status_code == 200
    por = _etapas(_situacao(client))
    assert por["sr"]["estado"] == "pronto"
    assert por["pr"]["estado"] == "atencao" and "ainda não gravado" in por["pr"]["motivo"]
    assert por["pv"]["estado"] == "bloqueado" and "PR" in por["pv"]["motivo"]  # o PV espera o PR gravado

    r = client.post("/api/cascata/aplicar", json={"periodos": ["Jul/2026"], "a_partir_de": "pr", "ate": "pr"})
    assert r.status_code == 200, r.text
    por = _etapas(_situacao(client))
    assert por["pr"]["estado"] == "pronto"
    assert por["pv"]["estado"] == "atencao"


def test_pmpv_novo_ausente_bloqueia_o_pr_com_a_rota_do_pmpv(client, banco, monkeypatch):
    _popular(banco, com_pmpv_novo=False)
    _semear_modulos(banco)
    _hoje(monkeypatch, date(2026, 10, 2))
    _bc(monkeypatch, date(2026, 9, 30))
    assert client.post("/api/cascata/aplicar", json={"periodos": ["Jul/2026"], "ate": "sr"}).status_code == 200
    por = _etapas(_situacao(client))
    assert por["pr"]["estado"] == "bloqueado" and por["pr"]["rota"] == "/pmpv" and "Nov/2026" in por["pr"]["motivo"]


def test_etapa_mensal_diz_quais_meses_faltam_e_o_que_pede_atencao(client, banco, monkeypatch):
    _semear_modulos(banco, meses=["Jul/2026", "Ago/2026"], devolucoes=0.0)  # Set não tem nada
    _hoje(monkeypatch, date(2026, 9, 15))
    por = _etapas(_situacao(client))
    for chave in ("pmpv", "auditoria", "cgf", "ret", "rp"):
        assert por[chave]["estado"] == "falta" and por[chave]["meses_que_faltam"] == ["Set/2026"], chave
    assert "Set/2026" in por["cgf"]["motivo"]

    _semear_modulos(banco, devolucoes=0.0)  # agora os 3 meses, mas sem devoluções no CGF
    por = _etapas(_situacao(client))
    assert por["cgf"]["estado"] == "atencao" and por["cgf"]["meses_que_faltam"] == []
    assert "devoluções" in por["cgf"]["motivo"].lower()
    assert por["auditoria"]["estado"] == por["ret"]["estado"] == por["rp"]["estado"] == "pronto"


def test_rp_gravado_diferente_da_soma_dos_itens_pede_atencao(client, banco, monkeypatch):
    _semear_modulos(banco, rp_gravado_extra=50.0)
    _hoje(monkeypatch, date(2026, 9, 15))
    por = _etapas(_situacao(client))
    assert por["rp"]["estado"] == "atencao" and "soma dos itens" in por["rp"]["motivo"]


def test_scg_que_diverge_dos_modulos_pede_atencao(client, banco, monkeypatch):
    _semear_modulos(banco)
    with DatabasePMPV(db_path=banco) as db:  # o CGR dos itens de Ago passa a diferir do CGR gravado
        db.salvar_auditoria_itens("Ago/2026", [{"empresa": "Fornecedor A", "tipo": "NF-e", "numero": "1", "cgr_liquido": 500.0}])
    _hoje(monkeypatch, date(2026, 9, 15))
    por = _etapas(_situacao(client))
    assert por["scg"]["estado"] == "atencao" and "Ago/2026" in por["scg"]["motivo"]
    assert por["scg"]["meses_que_faltam"] == []


@pytest.mark.parametrize("trimestre, esperado", [
    ("Jan/2026_Mar/2026", [("Nov/2025 a Jan/2026", ["Jan/2026"]), ("Fev a Abr/2026", ["Fev/2026", "Mar/2026"])]),
    ("Abr/2026_Jun/2026", [("Fev a Abr/2026", ["Abr/2026"]), ("Mai a Jul/2026", ["Mai/2026", "Jun/2026"])]),
    ("Jul/2026_Set/2026", [("Mai a Jul/2026", ["Jul/2026"]), ("Ago a Out/2026", ["Ago/2026", "Set/2026"])]),
    ("Out/2026_Dez/2026", [("Ago a Out/2026", ["Out/2026"]), ("Nov/2026 a Jan/2027", ["Nov/2026", "Dez/2026"])]),
])
def test_todo_trimestre_civil_toca_dois_do_ciclo(client, monkeypatch, trimestre, esperado):
    _hoje(monkeypatch, date(2026, 9, 15))
    por = _etapas(_situacao(client, trimestre))
    tocados = por["pmpv"]["trimestres_do_ciclo"]
    assert [(t["rotulo"], t["meses_cobertos"]) for t in tocados] == esperado
    assert all(t["pronto"] is False for t in tocados)
    assert all(e["trimestres_do_ciclo"] == [] for c, e in por.items() if c != "pmpv")


def test_pmpv_pronto_por_trimestre_do_ciclo(client, banco, monkeypatch):
    with DatabasePMPV(db_path=banco) as db:
        db.salvar_pmpv_mensal("Jul/2026", 2.0)  # só Mai–Jul cobre Jul
    _hoje(monkeypatch, date(2026, 9, 15))
    pmpv = _etapas(_situacao(client))["pmpv"]
    assert [(t["rotulo"], t["pronto"]) for t in pmpv["trimestres_do_ciclo"]] == [
        ("Mai a Jul/2026", True), ("Ago a Out/2026", False)]
    assert pmpv["estado"] == "falta" and pmpv["meses_que_faltam"] == ["Ago/2026", "Set/2026"]


def test_etapas_e_aditivo_o_formato_antigo_continua_valido():
    from Src.api.schemas.ciclo import CicloSituacao

    antigo = {"trimestre": TRIM, "meses": CIVIL,
              "trimestre_pr": {"meses": [], "chave_pr": "", "chave_pv": ""},
              "selic": {"fechada": False, "estado": "aberta", "fecha_em": "2026-09-30",
                        "ultimo_dia_util": "2026-09-30", "libera_em": "2026-10-01"},
              "pmpv_novo": {"existe": False, "meses": []}, "passos": []}
    assert CicloSituacao(**antigo).etapas == []


def test_etapas_so_le_nada_e_gravado(client, banco, monkeypatch):
    _popular(banco)
    _semear_modulos(banco)
    _hoje(monkeypatch, date(2026, 10, 2))
    _bc(monkeypatch, date(2026, 9, 30))
    antes = _estado(banco)
    _situacao(client)
    _situacao(client)
    assert _estado(banco) == antes


def test_nenhuma_rota_nova_de_ciclo_grava():
    from Src.api.main import app

    rotas = {caminho: sorted(metodos) for caminho, metodos in app.openapi()["paths"].items() if "/ciclo" in caminho}
    assert rotas == {"/api/ciclo/situacao": ["get"]}
