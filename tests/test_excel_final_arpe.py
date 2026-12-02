"""Excel Final no visual ARPE: abas de resultado no formato dos Quadros da NT
(SCG, SR, PR, PV) e só as abas que o usuário usa (sem Dashboard/Resumo)."""
import openpyxl
import pytest

from Src.Database.database import DatabasePMPV
from Src.infrastructure.exporters.excel_sheets import arpe, sheet_resultados_nt as nt

MESES = ["Jan/2026", "Fev/2026", "Mar/2026"]
SR = [
    {"mes": "Jan/2026", "vp": 48143000, "vf": 41805735.80, "diferenca": 6337264.20, "pr": -0.021,
     "sr_parcela": -133082.55, "selic_mensal": 3.411174, "sr_selic": -137622.23},
    {"mes": "Fev/2026", "vp": 42224000, "vf": 39940612.96, "diferenca": 2283387.04, "pr": -0.0321,
     "sr_parcela": -73296.72, "selic_mensal": 2.221160, "sr_selic": -74924.76},
    {"mes": "Mar/2026", "vp": 46748000, "vf": 44979282.33, "diferenca": 1768717.67, "pr": -0.0321,
     "sr_parcela": -56775.84, "selic_mensal": 1.212054, "sr_selic": -57463.99},
]


def _valores(ws):
    return {str(r[0]).strip(): r[1:] for r in ws.iter_rows(values_only=True) if r and r[0]}


def test_sr_quadro6_total_igual_planilha():
    wb = openpyxl.Workbook()
    nt.sheet_sr(wb, MESES, SR)
    linhas = _valores(wb["SR"])
    assert linhas["Saldo Remanescente (SELIC)"][1:4] == (-137622.23, -74924.76, -57463.99)
    assert linhas["Total do trimestre"][1] == pytest.approx(-270010.98)


def test_scg_com_selic_usa_a_selic_do_sr():
    wb = openpyxl.Workbook()
    scg = [{"periodo": "Jan/2026", "scg": -458694.16}, {"periodo": "Fev/2026", "scg": 3318892.44},
           {"periodo": "Mar/2026", "scg": -2634822.30}]
    nt.sheet_scg(wb, MESES, scg, {r["mes"]: r["selic_mensal"] for r in SR})
    total = _valores(wb["SCG"])["SCG com SELIC"][-1]
    assert total == pytest.approx(251511.57, abs=0.05)


def test_pr_quadro7():
    wb = openpyxl.Workbook()
    nt.sheet_pr(wb, {"meses_pr": ["Mai/2026", "Jun/2026", "Jul/2026"], "meses_apurados": MESES,
                     "scg_selic": 251511.57, "meses": [{"periodo": m["mes"], "sr": m["sr_selic"]} for m in SR],
                     "saldo_total": -18499.41, "vp": 133749000.0, "pr": -0.0001, "pendencias": []})
    assert _valores(wb["PR"])["Parcela de Recuperação — PR"][1] == -0.0001


def test_tema_tira_emoji_e_fundo_escuro():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "📊 PMPV"
    c = ws.cell(1, 1, "🔍 Título")
    c.fill = openpyxl.styles.PatternFill("solid", fgColor="0F1A2E")
    arpe.aplicar_tema(ws)
    assert ws.title == "PMPV"
    assert c.value == "Título"
    assert c.fill.fgColor.rgb.endswith(arpe.AZUL)
    assert c.font.color.rgb.endswith("FFFFFF")


def test_excel_final_do_trimestre_so_tem_as_abas_usadas(tmp_path, monkeypatch):
    caminho = tmp_path / "t.db"
    with DatabasePMPV(db_path=str(caminho)):
        pass
    monkeypatch.setenv("PLATAFORMA_DB", str(caminho))
    from Src.infrastructure.exporters.excel_consolidado import ExcelConsolidado

    f = ExcelConsolidado.exportar(periodo="Mar/2026", nome_arquivo=str(tmp_path / "x.xlsx"),
                                  periodos_trimestre=MESES, abrir=False)
    nomes = openpyxl.load_workbook(f).sheetnames
    assert nomes[:4] == ["SCG", "SR", "PR", "PV"]
    assert not any("Dashboard" in n or "Resumo" in n for n in nomes)
    assert all(arpe.sem_emoji(n) == n for n in nomes)


def test_impressao_a4_e_percentual_sem_mudar_valores():
    wb = openpyxl.Workbook()
    nt.sheet_sr(wb, MESES, SR)
    ws = wb["SR"]
    assert ws.page_setup.paperSize == 9 and ws.page_setup.orientation == "landscape"
    assert ws.oddFooter.right.text == "Página &P de &N"
    linhas = _valores(ws)
    # o valor guardado continua o mesmo; só a máscara ganhou o "%"
    assert linhas["Variação da SELIC acumulada"][1:4] == (3.411174, 2.221160, 1.212054)
    celula = next(c for r in ws.iter_rows() for c in r if c.value == 3.411174)
    assert celula.number_format.endswith('"%"')
    assert linhas["Saldo Remanescente (SELIC)"][1:4] == (-137622.23, -74924.76, -57463.99)


def test_tema_aplica_impressao_a4():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = "x"
    arpe.aplicar_tema(ws)
    assert ws.page_setup.paperSize == 9


def test_aba_conferencia_tem_formulas_e_valores_do_sistema():
    wb = openpyxl.Workbook()
    pr = {"scg_selic": 251511.57, "sr": -270010.98, "saldo_total": -18499.41, "vp": 133749000.0, "pr": -0.0001}
    pv = {"pmpv": 2.3597, "pr": -0.0001, "pv": 2.3596}
    nt.sheet_conferencia(wb, MESES, pr, pv)
    ws = wb["Conferência"]
    todos = [c.value for r in ws.iter_rows() for c in r]
    for v in (251511.57, -270010.98, -18499.41, 133749000.0, 2.3597, 2.3596):
        assert v in todos
    formulas = [v for v in todos if isinstance(v, str) and v.startswith("=")]
    assert any("ROUND" in f for f in formulas) and any('"Confere"' in f for f in formulas)
    assert ws.freeze_panes is not None


def test_excel_final_tem_aba_conferencia_depois_do_pv(tmp_path, monkeypatch):
    caminho = tmp_path / "t.db"
    with DatabasePMPV(db_path=str(caminho)):
        pass
    monkeypatch.setenv("PLATAFORMA_DB", str(caminho))
    from Src.infrastructure.exporters.excel_consolidado import ExcelConsolidado

    f = ExcelConsolidado.exportar(periodo="Mar/2026", nome_arquivo=str(tmp_path / "x.xlsx"),
                                  periodos_trimestre=MESES, abrir=False)
    assert openpyxl.load_workbook(f).sheetnames[:5] == ["SCG", "SR", "PR", "PV", "Conferência"]


def test_cabecalho_congelado_so_no_primeiro_bloco():
    wb = openpyxl.Workbook()
    nt.sheet_sr(wb, MESES, SR)
    assert wb["SR"].freeze_panes is not None
    nt.sheet_sr(wb, MESES, SR)  # 2º trimestre na mesma aba
    assert wb["SR"].freeze_panes is None


def test_tema_congela_cabecalho_das_abas_de_detalhe():
    wb = openpyxl.Workbook()
    ws = wb.active
    for j, t in enumerate(["A", "B"], start=1):
        c = ws.cell(3, j, t)
        c.fill = openpyxl.styles.PatternFill("solid", fgColor="0F1A2E")
    arpe.aplicar_tema(ws)
    assert ws.freeze_panes == "A4"


# ── B2 (25/11): PR digitado à mão vale no Excel Final ────────────────────────

def test_excel_final_usa_o_pr_manual_e_nao_acusa_diverge(tmp_path, monkeypatch):
    caminho = tmp_path / "t.db"
    with DatabasePMPV(db_path=str(caminho)) as db:
        db.salvar_pr_manual("Mai - Jul/2026", -0.0321, "Valor oficial da planilha da NT")
    monkeypatch.setenv("PLATAFORMA_DB", str(caminho))
    from Src.infrastructure.exporters.excel_consolidado import ExcelConsolidado

    f = ExcelConsolidado.exportar(periodo="Mar/2026", nome_arquivo=str(tmp_path / "x.xlsx"),
                                  periodos_trimestre=MESES, abrir=False)
    wb = openpyxl.load_workbook(f)
    pr = [c.value for r in wb["PR"].iter_rows() for c in r]
    assert _valores(wb["PR"])["Parcela de Recuperação — PR"][1] == pytest.approx(-0.0321)
    assert "PR informado à mão: Valor oficial da planilha da NT" in pr
    linha = next(r for r in wb["Conferência"].iter_rows(values_only=True) if r[0] == "Saldo Total ÷ VP = PR (4 casas)")
    assert linha[4] == "PR manual"
