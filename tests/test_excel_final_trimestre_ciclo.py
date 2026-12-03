"""Excel Final pedido para um trimestre do ciclo (Fev–Abr, Mai–Jul, Ago–Out):
antes quebrava com StopIteration ao procurar o trimestre do PR."""
import openpyxl
import pytest

from Src.Database.database import DatabasePMPV

TRIMESTRES_DO_CICLO = [
    ["Nov/2025", "Dez/2025", "Jan/2026"],
    ["Fev/2026", "Mar/2026", "Abr/2026"],
    ["Mai/2026", "Jun/2026", "Jul/2026"],
    ["Ago/2026", "Set/2026", "Out/2026"],
]


@pytest.mark.parametrize("meses", TRIMESTRES_DO_CICLO, ids=lambda m: f"{m[0]}-{m[-1]}")
def test_excel_final_de_trimestre_do_ciclo_nao_quebra(tmp_path, monkeypatch, meses):
    caminho = tmp_path / "t.db"
    with DatabasePMPV(db_path=str(caminho)):
        pass
    monkeypatch.setenv("PLATAFORMA_DB", str(caminho))
    from Src.infrastructure.exporters.excel_consolidado import ExcelConsolidado

    f = ExcelConsolidado.exportar(periodo=meses[-1], nome_arquivo=str(tmp_path / "x.xlsx"),
                                  periodos_trimestre=meses, abrir=False)
    assert openpyxl.load_workbook(f).sheetnames[:5] == ["SCG", "SR", "PR", "PV", "Conferência"]


# Parecer da Amanda (03/12): trimestre do ciclo → PR/PV desse ciclo e SCG/SR do civil que o alimenta.
@pytest.mark.parametrize("pedido, civil, ciclo", [
    (["Jan/2026", "Fev/2026", "Mar/2026"], ["Jan/2026", "Fev/2026", "Mar/2026"], ["Mai/2026", "Jun/2026", "Jul/2026"]),
    (["Mai/2026", "Jun/2026", "Jul/2026"], ["Jan/2026", "Fev/2026", "Mar/2026"], ["Mai/2026", "Jun/2026", "Jul/2026"]),
    (["Nov/2025", "Dez/2025", "Jan/2026"], ["Jul/2025", "Ago/2025", "Set/2025"], ["Nov/2025", "Dez/2025", "Jan/2026"]),
    (["Fev/2026", "Mar/2026", "Abr/2026"], ["Out/2025", "Nov/2025", "Dez/2025"], ["Fev/2026", "Mar/2026", "Abr/2026"]),
], ids=lambda m: f"{m[0]}-{m[-1]}")
def test_excel_final_escolhe_civil_e_ciclo_certos(tmp_path, monkeypatch, pedido, civil, ciclo):
    from Src.infrastructure.exporters import excel_consolidado as ec
    from Src.Services.tarifa import servicos_pr, servicos_pv

    visto = {}
    monkeypatch.setattr(ec._resultados_nt, "sheet_scg", lambda wb, meses, *a: visto.setdefault("scg", meses))
    monkeypatch.setattr(ec._resultados_nt, "sheet_sr", lambda wb, meses, *a: visto.setdefault("sr", meses))
    monkeypatch.setattr(ec._resultados_nt, "sheet_pr", lambda wb, pr: None)
    monkeypatch.setattr(ec._resultados_nt, "sheet_pv", lambda wb, pv, meses_pr: visto.setdefault("pv", meses_pr))
    monkeypatch.setattr(ec._resultados_nt, "sheet_conferencia", lambda *a: None)
    monkeypatch.setattr(servicos_pr.ServicosPR, "apurar_trimestre",
                        lambda self, meses_pr: visto.setdefault("pr", meses_pr) and {})
    chaves = {}
    monkeypatch.setattr(servicos_pv.ServicosPV, "buscar_trimestre",
                        lambda self, label, ano: chaves.setdefault("pv", (label, ano)))

    caminho = tmp_path / "t.db"
    with DatabasePMPV(db_path=str(caminho)) as db:
        monkeypatch.setenv("PLATAFORMA_DB", str(caminho))
        ec.ExcelConsolidado._sheets_resultado_nt(openpyxl.Workbook(), db, pedido)

    assert visto["scg"] == civil and visto["sr"] == civil
    assert visto["pr"] == ciclo and visto["pv"] == ciclo
    assert chaves["pv"][1] == int(ciclo[0].split("/")[1])  # PV usa o ano do 1º mês (Nov - Jan/2025)


def test_meses_soltos_nao_geram_abas_de_resultado_nem_quebram():
    from Src.infrastructure.exporters import excel_consolidado as ec

    wb = openpyxl.Workbook()
    ec.ExcelConsolidado._sheets_resultado_nt(wb, None, ["Mar/2026", "Abr/2026", "Mai/2026"])
    assert wb.sheetnames == ["Sheet"]
