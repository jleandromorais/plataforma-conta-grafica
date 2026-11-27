"""Processar a pasta (Painel do Ciclo) com nota digitada no mês: a nota incluída à mão não vira
divergência na comparação com o gravado e é mantida ao gravar (como o "Gravar o mês" faz ao reincluir).

Caso real: Out/2026 tem o estorno ND 550499 (−R$ 481.319,89) incluído à mão. Tudo em banco temporário."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from Src.Database.database import DatabasePMPV
from Src.Services.auditoria import servicos_auditoria_lote as lote
from Src.Services.auditoria.servicos_auditoria import XMLItem
from Src.Services.comparacao.diferencas_auditoria import comparar_com_gravado

PER = "Out/2026"
ESTORNO = dict(empresa="TAG", numero="Estorno ND 550499", cgr_liquido=-481319.89,
               motivo="Estorno da nota 550499 de Jul/26", linha_excel=114)


def _item(empresa="TAG", valor=1000.0, numero="1", tipo="CT-e") -> XMLItem:
    return XMLItem(empresa, tipo, numero, valor, 0.0, 0.0, 0.0, 0.0, 0, "OK", 0.0, "")


@pytest.fixture()
def banco(tmp_path, monkeypatch):
    caminho = tmp_path / "manter_digitadas.db"
    with DatabasePMPV(db_path=str(caminho)):
        pass
    monkeypatch.setenv("PLATAFORMA_DB", str(caminho))
    return caminho


@pytest.fixture()
def client(banco):
    from Src.api.main import app
    with TestClient(app) as c:
        yield c


def _gravados():
    with DatabasePMPV() as db:
        return db.listar_auditoria_itens(PER) or [], float((db.buscar_consolidacao(PER) or {}).get("cgr") or 0.0)


def _mes_com_estorno() -> float:
    lote.salvar(PER, [_item("TAG", 1000.0, "1")])
    return lote.incluir_nota(PER, **ESTORNO)["valor_gravado"]


# ── Gravar ────────────────────────────────────────────────────────────────────

def test_manter_digitadas_regrava_pelos_arquivos_sem_apagar_o_estorno(banco):
    gravado = _mes_com_estorno()
    r = lote.salvar(PER, [_item("TAG", 1000.0, "1")], manter_digitadas=True)
    assert r["cgr_liquido"] == pytest.approx(gravado)
    assert r["qtd_itens"] == 2
    itens, cgr = _gravados()
    [dig] = [g for g in itens if g.get("origem") == lote.ORIGEM_DIGITADA]
    assert dig["numero"] == "Estorno ND 550499"
    assert float(dig["cgr_liquido"]) == pytest.approx(-481319.89)
    assert "Estorno da nota 550499" in dig["motivo"]  # o motivo original fica
    assert cgr == pytest.approx(gravado)
    assert lote.prova_real(PER)["confere"] is True


def test_manter_digitadas_soma_a_nota_nova_dos_arquivos(banco):
    _mes_com_estorno()
    r = lote.salvar(PER, [_item("TAG", 1000.0, "1"), _item("TAG", 2000.0, "2")], manter_digitadas=True)
    novas = lote.calcular_totais([_item("TAG", 1000.0, "1"), _item("TAG", 2000.0, "2")])["cgr_liquido"]
    assert r["cgr_liquido"] == pytest.approx(novas - 481319.89)


def test_digitada_que_chegou_nos_arquivos_e_trocada_pela_nota_real(banco):
    lote.salvar(PER, [_item("TAG", 1000.0, "1")])
    lote.incluir_nota(PER, empresa="TAG", numero="99", cgr_liquido=500.0, motivo="Fornecedor não mandou")
    r = lote.salvar(PER, [_item("TAG", 1000.0, "1"), _item("TAG", 600.0, "99")], manter_digitadas=True)
    itens, _ = _gravados()
    assert r["qtd_itens"] == 2
    assert not [g for g in itens if g.get("origem") == lote.ORIGEM_DIGITADA]


def test_sem_manter_digitadas_o_comportamento_antigo_continua(banco):
    _mes_com_estorno()
    lote.salvar(PER, [_item("TAG", 1000.0, "1")])
    [linha] = [h for h in lote.historico() if h["periodo"] == PER]
    assert linha["qtd_digitadas"] == 0


def test_manter_digitadas_nao_duplica_a_faltante_reincluida(banco):
    _mes_com_estorno()
    faltantes = [{"empresa": "TAG", "numero": "Estorno ND 550499", "cgr_liquido": -481319.89,
                  "valor_total": 0.0, "volume_total": 0.0, "linha_excel": 114}]
    r = lote.salvar(PER, [_item("TAG", 1000.0, "1")], faltantes=faltantes, decisao="incluir",
                    motivo="Reincluída ao regravar", manter_digitadas=True)
    assert r["qtd_itens"] == 2
    [linha] = [h for h in lote.historico() if h["periodo"] == PER]
    assert linha["qtd_digitadas"] == 1


def test_manter_digitadas_preserva_a_pendencia_registrada(banco):
    lote.salvar(PER, [_item("TAG", 1000.0, "1")])
    faltantes = [{"empresa": "TAG", "numero": "Estorno ND 550499", "cgr_liquido": -481319.89, "linha_excel": 114}]
    lote.salvar(PER, [_item("TAG", 1000.0, "1")], faltantes=faltantes, decisao="incluir", motivo="Estorno de Jul/26")
    lote.salvar(PER, [_item("TAG", 1000.0, "1")], manter_digitadas=True)
    [linha] = [h for h in lote.historico() if h["periodo"] == PER]
    assert [(p["numero"], p["decisao"]) for p in linha["pendencias"]] == [("Estorno ND 550499", "incluida")]


def test_rota_salvar_aceita_manter_digitadas(client):
    gravado = _mes_com_estorno()
    item = {"empresa": "TAG", "tipo": "CT-e", "numero": "1", "valor_total": 1000.0, "icms": 0.0, "icms_taxa": 0.0,
            "pis": 0.0, "cofins": 0.0, "volume": 0, "status": "OK", "volume_total": 0.0, "caminho": "TAG/1.xml"}
    r = client.post("/api/auditoria/salvar", json={"periodo": PER, "itens": [item], "manter_digitadas": True})
    assert r.status_code == 200, r.text
    assert r.json()["cgr_liquido"] == pytest.approx(gravado)


# ── Comparar com o gravado ───────────────────────────────────────────────────

def test_diferencas_nao_acusam_a_nota_digitada(banco):
    _mes_com_estorno()
    itens, cgr = _gravados()
    r = comparar_com_gravado([_item("TAG", 1000.0, "1")], itens, cgr)
    assert r["notas"] == [] and r["por_empresa"] == []
    assert r["diferenca"] == pytest.approx(0.0)
    assert r["qtd_digitadas"] == 1
    assert r["cgr_digitadas"] == pytest.approx(-481319.89)
    assert not any("regra antiga" in linha for linha in r["resumo"])
    assert any("incluída à mão" in linha and "mantida ao gravar" in linha for linha in r["resumo"])


def test_diferencas_ainda_acusam_nota_real_diferente(banco):
    _mes_com_estorno()
    itens, cgr = _gravados()
    r = comparar_com_gravado([_item("TAG", 1000.0, "1"), _item("TAG", 2000.0, "2")], itens, cgr)
    [n] = r["notas"]
    assert (n["numero"], n["situacao"]) == ("2", "so_no_processado")


def test_rota_diferencas_sem_a_digitada(client):
    _mes_com_estorno()
    item = {"empresa": "TAG", "tipo": "CT-e", "numero": "1", "valor_total": 1000.0, "icms": 0.0, "icms_taxa": 0.0,
            "pis": 0.0, "cofins": 0.0, "volume": 0, "status": "OK", "volume_total": 0.0, "caminho": "TAG/1.xml"}
    r = client.post("/api/auditoria/diferencas", json={"periodo": PER, "itens": [item]})
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["notas"] == [] and corpo["qtd_digitadas"] == 1
    assert corpo["cgr_digitadas"] == pytest.approx(-481319.89)


# ── Casos genéricos (qualquer alteração manual, nada fixo em número, valor ou mês) ──

VARIAS = [
    dict(empresa="TAG", numero="Estorno ND 550499", cgr_liquido=-481319.89, motivo="Estorno de nota de Jul/26", tipo="CT-e"),
    dict(empresa="PETROBRAS", numero="123456", cgr_liquido=25000.10, motivo="Complemento de preço", tipo="NF-e"),
    dict(empresa="SHELL", numero="777", cgr_liquido=-1500.55, motivo="Devolução lançada à mão", tipo="NF-e"),
]


def _mes_com_varias() -> float:
    lote.salvar(PER, [_item("TAG", 1000.0, "1"), _item("PETROBRAS", 5000.0, "10", "NF-e")])
    for v in VARIAS:
        lote.incluir_nota(PER, **v)
    return _gravados()[1]


def test_varias_digitadas_com_sinais_mistos_sao_todas_mantidas(banco):
    gravado = _mes_com_varias()
    pasta = [_item("TAG", 1000.0, "1"), _item("PETROBRAS", 5000.0, "10", "NF-e")]
    r = lote.salvar(PER, pasta, manter_digitadas=True)
    assert r["qtd_digitadas_mantidas"] == 3 and r["digitadas_trocadas"] == []
    assert r["cgr_liquido"] == pytest.approx(gravado)
    itens, _ = _gravados()
    digs = {(g["empresa"], g["numero"]): float(g["cgr_liquido"]) for g in itens if g.get("origem") == lote.ORIGEM_DIGITADA}
    assert digs == {(v["empresa"], v["numero"]): pytest.approx(v["cgr_liquido"]) for v in VARIAS}
    assert lote.prova_real(PER)["confere"] is True


def test_varias_digitadas_nao_viram_divergencia(banco):
    _mes_com_varias()
    itens, cgr = _gravados()
    r = comparar_com_gravado([_item("TAG", 1000.0, "1"), _item("PETROBRAS", 5000.0, "10", "NF-e")], itens, cgr)
    assert r["notas"] == [] and r["qtd_digitadas"] == 3
    assert r["cgr_digitadas"] == pytest.approx(sum(v["cgr_liquido"] for v in VARIAS))
    assert any("3 notas incluídas à mão" in linha for linha in r["resumo"])


def test_sem_a_nota_continua_fora_ao_regravar_pelo_processar(banco):
    faltante = [{"empresa": "PETROBRAS", "numero": "888", "cgr_liquido": 900.0, "linha_excel": 50}]
    lote.salvar(PER, [_item("TAG", 1000.0, "1")], faltantes=faltante, decisao="seguir_sem")
    antes = _gravados()[1]
    itens, cgr = _gravados()
    d = comparar_com_gravado([_item("TAG", 1000.0, "1")], itens, cgr)
    assert d["notas"] == [] and d["qtd_digitadas"] == 0
    r = lote.salvar(PER, [_item("TAG", 1000.0, "1")], manter_digitadas=True)
    assert r["cgr_liquido"] == pytest.approx(antes)  # a nota deixada de fora não volta
    [linha] = [h for h in lote.historico() if h["periodo"] == PER]
    assert [(p["numero"], p["decisao"]) for p in linha["pendencias"]] == [("888", "sem_a_nota")]


def test_digitada_que_aparece_na_pasta_nao_conta_duas_vezes_e_avisa(banco):
    lote.salvar(PER, [_item("TAG", 1000.0, "1")])
    faltante = [{"empresa": "PETROBRAS", "numero": "000123", "cgr_liquido": 900.0, "linha_excel": 50, "tipo": "NF-e"}]
    lote.salvar(PER, [_item("TAG", 1000.0, "1")], faltantes=faltante, decisao="incluir", motivo="Fornecedor não mandou")
    pasta = [_item("TAG", 1000.0, "1"), _item("PETROBRAS", 1000.0, "123", "NF-e")]  # agora o XML veio
    itens, cgr = _gravados()
    d = comparar_com_gravado(pasta, itens, cgr)
    [dig] = d["digitadas"]
    assert dig["chegou_na_pasta"] is True and d["qtd_digitadas"] == 0
    assert any("agora veio na pasta" in linha for linha in d["resumo"])
    r = lote.salvar(PER, pasta, manter_digitadas=True)
    assert r["digitadas_trocadas"] == ["PETROBRAS · NF-e 000123"] and r["qtd_digitadas_mantidas"] == 0
    assert r["cgr_liquido"] == pytest.approx(lote.calcular_totais(pasta)["cgr_liquido"])  # só a real
    [linha] = [h for h in lote.historico() if h["periodo"] == PER]
    assert linha["qtd_digitadas"] == 0 and linha["pendencias"] == []


def test_mes_sem_digitadas_nao_muda_nada(banco):
    pasta = [_item("TAG", 1000.0, "1")]
    lote.salvar(PER, pasta)
    r = lote.salvar(PER, pasta + [_item("TAG", 500.0, "2")], manter_digitadas=True)
    assert r["qtd_digitadas_mantidas"] == 0 and r["qtd_itens"] == 2
    assert r["cgr_liquido"] == pytest.approx(lote.calcular_totais(pasta + [_item("TAG", 500.0, "2")])["cgr_liquido"])
    itens, cgr = _gravados()
    d = comparar_com_gravado(pasta, itens, cgr)
    assert d["digitadas"] == [] and d["qtd_digitadas"] == 0
    assert [n["numero"] for n in d["notas"]] == ["2"]
