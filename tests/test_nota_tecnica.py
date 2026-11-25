"""Minuta da Nota Técnica: com os números da NT 15/2026 (ciclo Abr–Jun/26,
PR Ago–Out/26) o documento traz os mesmos valores e textos da NT."""
from io import BytesIO

import docx
import pytest
from fastapi.testclient import TestClient

from Src.infrastructure.exporters import nota_tecnica as nt

MA = ["Abr/2026", "Mai/2026", "Jun/2026"]
SCG = {
    "Abr/2026": {"rpv": 4687274.80, "ret": 1192962.49, "rp": -484524.48, "scg": 5395712.81},
    "Mai/2026": {"rpv": -2645270.40, "ret": 448473.40, "rp": -632153.25, "scg": -2828950.25},
    "Jun/2026": {"rpv": -272855.03, "ret": 338345.75, "rp": -900148.73, "scg": -834658.02},
}
SELIC = {"Abr/2026": 3.319049, "Mai/2026": 2.204956, "Jun/2026": 1.119504}
SR_SELIC = {"Abr/2026": -30243.19, "Mai/2026": -10.09, "Jun/2026": -46.47}


def _dados():
    meses = [{"periodo": m, "scg": SCG[m]["scg"], "selic": SELIC[m], "sr": SR_SELIC[m],
              "scg_selic": SCG[m]["scg"] * (1 + SELIC[m] / 100)} for m in MA]
    return {
        "meses_apurados": MA, "meses_pr": nt.meses_do_pr(MA), "meses_pr_anterior": ["Mai/2026", "Jun/2026", "Jul/2026"],
        "scg": {m: {**SCG[m], "cgr": 0.0, "cgf": 0.0, "vf": 0.0, "pmpv": 0.0} for m in MA},
        "sr": [{"mes": m, "vp": 0, "vf": 0, "diferenca": 0, "pr": -0.0001, "sr_parcela": 0,
                "selic_mensal": SELIC[m], "sr_selic": SR_SELIC[m]} for m in MA],
        "pr": {"meses": meses, "scg_selic": 1839469.78, "sr": -30299.75, "saldo_total": 1809170.03,
               "vp": 133917011.0, "pr": 0.0135, "pendencias": []},
        "pv": {"pmpv": 2.3597, "pr": 0.0135, "pv": 2.3732, "avisos": []},
        "pv_anterior": {"pmpv": 2.2829},
    }


def _texto(conteudo: bytes) -> str:
    d = docx.Document(BytesIO(conteudo))
    partes = [p.text for p in d.paragraphs]
    partes += [c.text for t in d.tables for r in t.rows for c in r.cells]
    return "\n".join(partes)


def test_periodos_do_ciclo():
    assert nt.meses_do_pr(MA) == ["Ago/2026", "Set/2026", "Out/2026"]
    assert nt.por_extenso(["Ago/2026", "Set/2026", "Out/2026"]) == "1º de agosto de 2026 a 31 de outubro de 2026"
    assert nt.trimestre_pr_do_mes("Abr/2026") == ["Fev/2026", "Mar/2026", "Abr/2026"]
    assert nt.trimestre_pr_do_mes("Jan/2026") == ["Nov/2025", "Dez/2025", "Jan/2026"]
    assert nt.com_sinal(-30299.75) == "[-] R$ 30.299,75"


def test_minuta_traz_os_valores_da_nt_15_2026():
    texto = _texto(nt.montar(_dados()))
    assert "AGOSTO/2026 – OUTUBRO/2026" in texto
    assert "resultou no valor positivo de R$ 1.839.469,78 a ser acrescido à tarifa" in texto
    assert "[-] R$ 30.299,75" in texto
    assert "valor positivo de [+] R$ 0,0135/m³" in texto
    assert "5.395.712,81" in texto and "1.809.170,03" in texto and "133.917.011 m³" in texto
    assert "2,3732" in texto
    assert "um aumento de 3,36%" in texto  # 2,3597 / 2,2829 − 1
    assert "saldo remanescente de abril/2026 referente à PR (fev/26-abr/26)" in texto


def test_api_devolve_docx(monkeypatch):
    from Src.api.main import app
    monkeypatch.setattr(nt, "dados_do_ciclo", lambda meses: _dados())
    with TestClient(app) as c:
        r = c.post("/api/nota-tecnica/gerar", params={"periodo": "Jun/2026"})
    assert r.status_code == 200, r.text
    assert "Minuta_NT_Repasse_Ago-2026_a_Out-2026.docx" in r.headers["content-disposition"]
    assert "0,0135" in _texto(r.content)


@pytest.mark.parametrize("periodo", ["junho", "13/2026"])
def test_api_periodo_invalido(periodo):
    from Src.api.main import app
    with TestClient(app) as c:
        assert c.post("/api/nota-tecnica/gerar", params={"periodo": periodo}).status_code == 422


SUP = [
    {"empresa": "Petrobras", "pm": [1.758] * 3, "ptpl": [0.4983] * 3, "pg": [2.2563] * 3,
     "volume": [29378700.0, 28431000.0, 29378700.0]},
    {"empresa": "GALP", "pm": [2.1669] * 3, "ptpl": [0.4089] * 3, "pg": [2.5758] * 3,
     "volume": [310000.0, 300000.0, 310000.0]},
]


def test_quadros_1_a_4_do_pmpv():
    d = _dados()
    d["supridores"] = SUP
    d["supridores_anterior"] = [{**SUP[0], "pg": [2.2144] * 3}, {**SUP[1], "pg": [2.2386] * 3}]
    texto = _texto(nt.montar(d))
    assert "Quadro 1 – Preço do Gás praticado pelos Supridores" in texto
    assert "01/08/2026 a 31/10/2026" in texto
    assert "+1,89%" in texto and "+15,06%" in texto          # Quadro 2, como na NT 15/2026
    assert "947.700" in texto and "28.431.000" in texto       # Quadro 3: QDC = volume ÷ dias
    assert "196.723.186,92" in texto                          # Quadro 4: custo da Petrobras
    assert "Sessão de PMPV" not in texto


def test_sem_sessao_de_pmpv_avisa():
    d = _dados()
    d["supridores"] = None
    assert "Sessão de PMPV de ago/26-out/26 não encontrada" in _texto(nt.montar(d))


def test_redacao_padronizada():
    texto = _texto(nt.montar(_dados()))
    assert "NOTA TÉCNICA CTEEF Nº" in texto and "PROCESSO SEI Nº" in texto
    assert "Lei nº 15.900" in texto
    assert "a Copergás registra o Preço Médio Ponderado de Venda" in texto


def test_resumo_no_comeco_com_os_mesmos_numeros():
    texto = _texto(nt.montar(_dados()))
    i_resumo, i_objetivo = texto.index("Resumo"), texto.index("Objetivo")
    assert i_resumo < i_objetivo
    resumo = texto[i_resumo:i_objetivo]
    for n in ("2,3597", "2,3732", "1.839.469,78", "133.917.011 m³"):
        assert n in resumo


def test_siglas_sem_subscrito_no_texto_e_nas_tabelas():
    texto = _texto(nt.montar(_dados()))
    assert "PR (ago/26-out/26)" in texto and "PMPV (ago/26-out/26)" in texto
    assert "PV (ago/26-out/26) = PMPV + PR" in texto
    assert "PRago/26" not in texto and "PMPVago/26" not in texto


def test_quadro_9_tarifa_media_pv_mais_mb():
    d = _dados()
    d["margens"] = [{"ano": 2026, "margem": 0.5410}]
    texto = _texto(nt.montar(d))
    assert "Quadro 9 – Impacto na Tarifa Média Operacional" in texto
    assert "0,5410" in texto and "2,9142" in texto  # 2,3732 + 0,5410


def test_quadro_9_sem_mb_diz_que_nao_informada():
    d = _dados()
    d["margens"] = [{"ano": 2026, "margem": None}]
    texto = _texto(nt.montar(d))
    assert "não informada" in texto and "Informar a MB do ano" in texto


def test_quadro_10_conferencia_confere_e_diverge():
    d = _dados()
    d["pr"]["scg_selic"], d["pr"]["sr"], d["pr"]["saldo_total"] = 1839469.78, -30299.75, 1809170.03
    texto = _texto(nt.montar(d))
    assert "Quadro 10 – Conferência dos números" in texto and texto.count("Confere") == 3
    d["pr"]["saldo_total"] = 999.0
    assert "Diverge" in _texto(nt.montar(d))


def test_dados_do_ciclo_traz_mb_do_banco_temporario(tmp_path, monkeypatch):
    from Src.Database.database import DatabasePMPV
    caminho = tmp_path / "t.db"
    with DatabasePMPV(db_path=str(caminho)):
        pass
    monkeypatch.setenv("PLATAFORMA_DB", str(caminho))
    from Src.Services.tarifa import servicos_margem
    assert servicos_margem.buscar_margem(2026)["margem"] == 0.5410
    assert servicos_margem.buscar_margem(2027)["margem"] is None


# ── B2 (25/11): PR digitado à mão vale na minuta ─────────────────────────────

def test_dados_do_ciclo_usa_o_pr_manual_salvo(tmp_path, monkeypatch):
    from Src.Database.database import DatabasePMPV
    caminho = tmp_path / "t.db"
    with DatabasePMPV(db_path=str(caminho)) as db:
        db.salvar_pr_manual("Ago - Out/2026", -0.0321, "Valor oficial da planilha da NT")
    monkeypatch.setenv("PLATAFORMA_DB", str(caminho))
    d = nt.dados_do_ciclo(MA)  # Abr–Jun/2026 alimenta o PR Ago - Out/2026
    assert d["pr"]["manual"] is True and d["pr"]["pr"] == pytest.approx(-0.0321)
    assert d["pr"]["motivo"] == "Valor oficial da planilha da NT"
    assert d["pv"]["pr"] == pytest.approx(-0.0321)
    assert not any("difere do apurado" in a for a in d["pv"]["avisos"])


def test_minuta_com_pr_manual_mostra_o_motivo_e_nao_acusa_diverge():
    d = _dados()
    d["pr"].update(pr=-0.0321, manual=True, motivo="Valor oficial da planilha da NT")
    d["pv"].update(pr=-0.0321, pv=round(2.3597 - 0.0321, 4))
    texto = _texto(nt.montar(d))
    assert "PR informado à mão: Valor oficial da planilha da NT" in texto
    assert "PR manual" in texto and "Diverge" not in texto
