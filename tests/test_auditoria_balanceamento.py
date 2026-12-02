"""Balanceamento de Portfólio (empresa que SÓ SUBTRAI do CGR), pasta Termos/ESTORNO ignoradas,
item "N/A" fora do total e estorno negativo (docs/specs/SPEC_CGR_BALANCEAMENTO_PORTFOLIO.md).

Tudo em pasta/banco temporários: nada toca o banco real."""
from __future__ import annotations

from pathlib import Path

import pytest

from Src.Database.database import DatabasePMPV
from Src.Services.auditoria import servicos_auditoria_lote as lote
from Src.Services.auditoria.servicos_auditoria import RegrasAuditoria, XMLItem

NFE = """<?xml version="1.0" encoding="UTF-8"?>
<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe"><NFe><infNFe>
<ide><nNF>{numero}</nNF></ide>
<det><prod><uCom>M3</uCom><qCom>{volume}</qCom></prod><imposto><ICMS><ICMS00><pICMS>12.00</pICMS></ICMS00></ICMS></imposto></det>
<total><ICMSTot><vNF>{valor}</vNF><vICMS>0</vICMS><vPIS>0</vPIS><vCOFINS>0</vCOFINS></ICMSTot></total>
</infNFe></NFe></nfeProc>"""

CTE = """<?xml version="1.0" encoding="UTF-8"?>
<cteProc xmlns="http://www.portalfiscal.inf.br/cte"><CTe><infCte>
<ide><nCT>{numero}</nCT></ide>
<vPrest><vTPrest>{valor}</vTPrest></vPrest>
<imp><ICMS><ICMS00><CST>00</CST><pICMS>0.00</pICMS><vICMS>0.00</vICMS></ICMS00></ICMS></imp>
</infCte></CTe></cteProc>"""

# Valor s/ tributos de uma NF-e com ICMS 12 % e PIS/COFINS 9,25 %: valor × 0,88 × 0,9075
FATOR = 0.88 * (1 - 0.0925)


def _item(empresa="Petrobras", valor=1000.0, caminho="", taxa=0.12, tipo="NF-e", numero="1") -> XMLItem:
    return XMLItem(empresa, tipo, numero, valor, 0.0, taxa, 0.0, 0.0, 0, "OK", 0.0, caminho)


def _nfe(pasta: Path, nome: str, numero: str, valor: float, volume: float = 1000.0) -> None:
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / nome).write_text(NFE.format(numero=numero, valor=valor, volume=volume), encoding="utf-8")


def _cte(pasta: Path, nome: str, numero: str, valor: float) -> None:
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / nome).write_text(CTE.format(numero=numero, valor=valor), encoding="utf-8")


# ── 1. sinal_cgr ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("pasta", ["Balanceamento de Portifólio", "Balanceamento de Portfólio",
                                   "Balanceamento de Portfolio", "BALANCEAMENTO DE PORTIFOLIO"])
def test_balanceamento_subtrai_nas_grafias(pasta):
    assert lote.sinal_cgr(_item(empresa=pasta)) == -1


@pytest.mark.parametrize("empresa", ["Petrobras", "TAG", "Eneva", "3R Brava"])
def test_demais_empresas_somam(empresa):
    assert lote.sinal_cgr(_item(empresa=empresa)) == 1


def test_devolucao_continua_subtraindo_pelo_caminho():
    assert lote.sinal_cgr(_item(empresa="Petrobras", caminho="Petrobras/Devolvidas/1.xml")) == -1


def test_devolucao_dentro_do_balanceamento_nao_inverte_duas_vezes_para_o_valor_gravado():
    # Duas inversões = +1 (estorna o abatimento): regra explícita da spec §7.
    assert lote.sinal_cgr(_item(empresa="Balanceamento de Portifólio", caminho="x/Devolucao/1.xml")) == 1


def test_cgr_liquido_item_do_balanceamento_e_negativo():
    i = _item(empresa="Balanceamento de Portifólio", valor=125220.0)
    assert lote.cgr_liquido_item(i) == pytest.approx(-125220.0 * FATOR)
    assert lote.eh_devolucao(i) is False


# ── 2/3. totais com Balanceamento negativo ───────────────────────────────────

def test_calcular_totais_abate_o_balanceamento():
    itens = [_item("Petrobras", 10000.0, numero="1"),
             _item("Balanceamento de Portifólio", 1000.0, numero="2"),
             _item("Balanceamento de Portifólio", 500.0, numero="3")]
    t = lote.calcular_totais(itens)
    assert t["cgr_liquido"] == pytest.approx((10000.0 - 1500.0) * FATOR)
    emp = {e["empresa"]: e for e in t["por_empresa"]}
    assert emp["Balanceamento de Portifólio"]["cgr_liquido"] == pytest.approx(-1500.0 * FATOR)
    assert t["qtd_devolucoes"] == 0
    # a soma das empresas bate com o total
    assert sum(e["cgr_liquido"] for e in t["por_empresa"]) == pytest.approx(t["cgr_liquido"])


def test_itens_para_banco_grava_balanceamento_negativo():
    [g] = lote.itens_para_banco([_item("Balanceamento de Portifólio", 1000.0)])
    assert g["cgr_liquido"] == pytest.approx(-1000.0 * FATOR)


def test_gravar_e_reler_nao_inverte_duas_vezes():
    itens = [_item("Balanceamento de Portifólio", 1000.0), _item("Petrobras", 2000.0, numero="2"),
             _item("Petrobras", 300.0, numero="3", caminho="Petrobras/Devolvidas/3.xml")]
    gravados = lote.itens_para_banco(itens)
    voltou = lote.itens_gravados_como_xml(gravados)
    for original, reconstruido in zip(itens, voltou):
        assert lote.cgr_liquido_item(reconstruido) == pytest.approx(lote.cgr_liquido_item(original))
    assert lote.calcular_totais(voltou)["cgr_liquido"] == pytest.approx(lote.calcular_totais(itens)["cgr_liquido"])


# ── 4. Comparação por nota (modelo da planilha de apuração) ──────────────────

def test_comparador_agrupa_balanceamento_negativo():
    from Src.Services.comparacao.comparador_modelo_alexandre import _agrupar_auditoria

    g = _agrupar_auditoria([_item("Balanceamento de Portifólio", 1000.0, numero="275.478")])
    [v] = g.values()
    assert v["cgr"] == pytest.approx(-1000.0 * FATOR)
    assert v["valor_com_tributos"] == pytest.approx(-1000.0)


def test_explicador_trata_balanceamento_como_negativo():
    from Src.Services.comparacao import explicador_diferencas as exp

    assert exp.cgr_nota(_item("Balanceamento de Portifólio", 1000.0)) == pytest.approx(-1000.0 * FATOR)


# ── 5. pasta real mínima: 2 XML Balanceamento + 1 CT-e TAG + PDF em Termos ───

@pytest.fixture()
def pasta_mes(tmp_path):
    base = tmp_path / "Out-2026"
    bal = base / "Balanceamento de Portifólio"
    _nfe(bal, "NF1.xml", "275478", 1387437.60, 554000)
    _nfe(bal, "NF2.xml", "275504", 125220.00, 50000)
    (bal / "Termos").mkdir()
    (bal / "Termos" / "termo.pdf").write_bytes(b"%PDF-1.4 nao e um pdf de verdade")
    _cte(base / "TAG" / "CTE_XML", "cte1.xml", "100", 1000.0)
    est = base / "TAG" / "ESTORNO NA CONTA GRÁFICA"
    est.mkdir(parents=True)
    (est / "SOP_550499.pdf").write_bytes(b"%PDF-1.4 estorno")
    _nfe(base / "Petrobras", "p1.xml", "9001", 100000.0)
    return base


def test_termos_e_estorno_sao_ignorados_em_qualquer_nivel(pasta_mes, monkeypatch):
    lidos: list[str] = []

    def falso(pdf):
        lidos.append(pdf.name)
        return {"tipo": "NF-e", "numero": "N/A", "valor_total": 156000.0, "icms": 0.0, "icms_taxa": 0.0}

    monkeypatch.setattr(RegrasAuditoria, "parse_pdf_ocr", staticmethod(falso))
    problemas: list[dict] = []
    for emp in ("Balanceamento de Portifólio", "TAG"):
        itens, _x, n_pdf = lote.auditar_empresa(pasta_mes / emp, emp, False, problemas=problemas)
        assert lidos == [] and n_pdf == 0
        assert not any(i.numero == "N/A" for i in itens)


def test_pasta_termos_na_raiz_nao_vira_empresa(tmp_path):
    (tmp_path / "Petrobras").mkdir()
    (tmp_path / "Termos").mkdir()
    _pasta, empresas, ignoradas = lote.pasta_das_empresas(tmp_path)
    assert empresas == ["Petrobras"] and "Termos" in ignoradas


def test_total_do_mes_com_balanceamento_cte_tag_e_termos_ignorado(pasta_mes):
    pasta, empresas, _ = lote.pasta_das_empresas(pasta_mes)
    itens, _x, _p = lote.auditar_pasta(pasta, empresas, usar_pdf=False)
    esperado = (100000.0 - 1387437.60 - 125220.00) * FATOR + 1000.0 * (1 - 0.0925)  # CT-e TAG com ICMS 0 %
    assert lote.calcular_totais(itens)["cgr_liquido"] == pytest.approx(esperado, abs=0.01)


# ── RF7: item "N/A" ─────────────────────────────────────────────────────────

def test_item_sem_numero_nao_entra_no_total_e_e_contado():
    itens = [_item("Petrobras", 1000.0, numero="1"), _item("TAG", 156000.0, numero="N/A")]
    t = lote.calcular_totais(itens)
    assert t["cgr_liquido"] == pytest.approx(1000.0 * FATOR)
    assert t["qtd_sem_numero"] == 1


# ── Banco temporário: salvar / incluir_nota / prova_real ─────────────────────

@pytest.fixture()
def banco(tmp_path, monkeypatch):
    caminho = tmp_path / "balanceamento.db"
    with DatabasePMPV(db_path=str(caminho)):
        pass
    monkeypatch.setenv("PLATAFORMA_DB", str(caminho))
    return caminho


PER = "Jul/2026"  # banco temporário: não é o banco real


def _cgr_gravado() -> float:
    with DatabasePMPV() as db:
        return float((db.buscar_consolidacao(PER) or {}).get("cgr") or 0.0)


def test_salvar_grava_cgr_liquido_com_balanceamento_e_prova_real_confere(banco):
    itens = [_item("Petrobras", 10000.0, numero="1"), _item("Balanceamento de Portifólio", 1000.0, numero="2")]
    r = lote.salvar(PER, itens)
    assert r["cgr_liquido"] == pytest.approx(9000.0 * FATOR)
    assert _cgr_gravado() == pytest.approx(9000.0 * FATOR)
    p = lote.prova_real(PER)
    assert p["confere"] is True and p["cgr_das_notas"] == pytest.approx(9000.0 * FATOR)


def test_salvar_bloqueia_item_sem_numero(banco):
    with pytest.raises(ValueError, match="sem número"):
        lote.salvar(PER, [_item("Petrobras", 1000.0, numero="1"), _item("TAG", 156000.0, numero="N/A")])
    assert _cgr_gravado() == 0.0


def test_incluir_nota_aceita_estorno_negativo(banco):
    lote.salvar(PER, [_item("TAG", 1000.0, numero="1", tipo="CT-e", taxa=0.0)])
    antes = _cgr_gravado()
    r = lote.incluir_nota(PER, empresa="TAG", numero="Estorno ND 550499", cgr_liquido=-481319.89,
                          valor_total=-530380.04, motivo="Estorno ND 550499 – SOP TAG", linha_excel=95)
    assert r["valor_gravado"] == pytest.approx(antes - 481319.89)
    assert lote.prova_real(PER)["confere"] is True
    assert _cgr_gravado() == pytest.approx(antes - 481319.89)


def test_salvar_com_faltante_negativo_incluir(banco):
    falt = {"empresa": "TAG", "numero": "Estorno ND 550499", "cgr_liquido": -481319.89,
            "valor_total": -530380.04, "volume_total": 0.0, "linha_excel": 95}
    r = lote.salvar(PER, [_item("TAG", 1000.0, numero="1", tipo="CT-e", taxa=0.0)], [falt], "incluir", "Estorno ND 550499")
    assert r["cgr_liquido"] == pytest.approx(1000.0 * (1 - 0.0925) - 481319.89)
    assert lote.prova_real(PER)["confere"] is True


def test_gravado_do_balanceamento_volta_negativo_na_comparacao(banco):
    lote.salvar(PER, [_item("Petrobras", 10000.0, numero="1"), _item("Balanceamento de Portifólio", 1000.0, numero="2")])
    with DatabasePMPV() as db:
        gravados = db.listar_auditoria_itens(PER)
    voltou = lote.itens_gravados_como_xml(gravados)
    assert lote.calcular_totais(voltou)["cgr_liquido"] == pytest.approx(9000.0 * FATOR)


# ── Aceite com a pasta real de Out/2026 (lento: lê ~80 PDFs) ─────────────────
# Rode com:  set RODAR_ACEITE_REAL=1  &&  pytest tests/test_auditoria_balanceamento.py -k aceite
_RAIZ = Path(__file__).resolve().parents[1] / "Excel"
_PLANILHA = _RAIZ / "Alexandre Conta Gráfica e Apuração de Custos (até out26) copy.xlsx"
_NOTAS = _RAIZ / "Notas Fiscais"


@pytest.mark.skipif(not (__import__("os").environ.get("RODAR_ACEITE_REAL") and _PLANILHA.exists() and _NOTAS.exists()),
                    reason="aceite com a pasta real: defina RODAR_ACEITE_REAL=1")
def test_aceite_out26_cgr_fecha_com_a_planilha(banco):
    pasta, empresas, _ = lote.pasta_das_empresas(_NOTAS)
    itens, _x, _p = lote.auditar_pasta(pasta, empresas, usar_pdf=False)
    assert not any(lote.sem_numero(i) for i in itens)  # Termos e ESTORNO não viraram "N/A"
    comp = lote.comparar_com_planilha(itens, str(_PLANILHA), "Out/2026")
    assert comp.qtd_em_ambas == 81
    [estorno] = comp.notas_apenas_conta_grafica
    assert estorno["cgr_planilha"] == pytest.approx(-481319.89)
    falt = {"empresa": "TAG", "numero": "Estorno ND 550499", "cgr_liquido": -481319.89,
            "valor_total": -530380.04, "volume_total": 0.0, "linha_excel": 95}
    r = lote.salvar("Jul/2026", itens, [falt], "incluir", "Estorno ND 550499 – SOP TAG")  # banco temporário
    assert r["cgr_liquido"] == pytest.approx(85510773.51, abs=0.05)
    assert lote.prova_real("Jul/2026")["confere"] is True
