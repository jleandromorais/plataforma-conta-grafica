"""Incluir nota à mão só vale em mês já gravado; o histórico informa as notas digitadas.

Tudo em banco temporário: nada toca o banco real e nenhum mês do ciclo é gravado."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from Src.Database.database import DatabasePMPV
from Src.Services.auditoria import servicos_auditoria_lote as lote
from Src.Services.auditoria.servicos_auditoria import XMLItem

PER = "Out/2026"


def _item(empresa="TAG", valor=1000.0, numero="1", tipo="CT-e") -> XMLItem:
    return XMLItem(empresa, tipo, numero, valor, 0.0, 0.0, 0.0, 0.0, 0, "OK", 0.0, "")


@pytest.fixture()
def banco(tmp_path, monkeypatch):
    caminho = tmp_path / "incluir_mes_vazio.db"
    with DatabasePMPV(db_path=str(caminho)):
        pass
    monkeypatch.setenv("PLATAFORMA_DB", str(caminho))
    return caminho


@pytest.fixture()
def client(banco):
    from Src.api.main import app
    with TestClient(app) as c:
        yield c


def _cgr() -> float | None:
    with DatabasePMPV() as db:
        c = db.buscar_consolidacao(PER)
    return None if c is None else float(c.get("cgr") or 0.0)


ESTORNO = dict(empresa="TAG", numero="Estorno ND 550499", cgr_liquido=-481319.89,
               motivo="Estorno da nota 550499 de Jul/26", linha_excel=114)


def test_incluir_em_mes_nao_gravado_recusa_com_a_frase_e_nao_grava(banco):
    with pytest.raises(ValueError, match="Este mês ainda não foi gravado. Grave a Auditoria de Out/2026 antes de incluir uma nota."):
        lote.incluir_nota(PER, **ESTORNO)
    with DatabasePMPV() as db:
        assert (db.listar_auditoria_itens(PER) or []) == []
    assert not _cgr()  # nem CGR de −481.319,89 nem nada


def test_incluir_em_mes_gravado_soma_certo_e_conta_as_notas(banco):
    lote.salvar(PER, [_item("TAG", 1000.0, "1")])
    antes = _cgr()
    r = lote.incluir_nota(PER, **ESTORNO)
    assert r["qtd_itens"] == 2
    assert r["valor_gravado"] == pytest.approx(antes - 481319.89)


def test_rota_incluir_nota_em_mes_vazio_e_erro_amigavel_nao_500(client):
    r = client.post("/api/auditoria/incluir-nota", json={"periodo": PER, **ESTORNO})
    assert r.status_code == 422, r.text
    assert "ainda não foi gravado" in r.text


def test_historico_traz_notas_digitadas(banco):
    lote.salvar(PER, [_item("TAG", 1000.0, "1")])
    antes = _cgr()
    lote.incluir_nota(PER, **ESTORNO)
    [linha] = [h for h in lote.historico() if h["periodo"] == PER]
    assert linha["qtd_notas"] == 2
    assert linha["qtd_digitadas"] == 1
    assert linha["cgr_digitadas"] == pytest.approx(-481319.89)
    assert linha["cgr_gravado"] == pytest.approx(antes - 481319.89)


def test_historico_sem_digitadas_vem_zerado(banco):
    lote.salvar(PER, [_item("TAG", 1000.0, "1")])
    [linha] = [h for h in lote.historico() if h["periodo"] == PER]
    assert (linha["qtd_digitadas"], linha["cgr_digitadas"]) == (0, 0.0)


def test_rota_historico_expoe_os_campos_novos(client):
    lote.salvar(PER, [_item("TAG", 1000.0, "1")])
    lote.incluir_nota(PER, **ESTORNO)
    linha = next(h for h in client.get("/api/auditoria/historico").json() if h["periodo"] == PER)
    assert linha["qtd_digitadas"] == 1 and linha["cgr_digitadas"] == pytest.approx(-481319.89)


def test_regravar_pelos_arquivos_apaga_a_digitada_que_nao_foi_reenviada(banco):
    lote.salvar(PER, [_item("TAG", 1000.0, "1")])
    lote.incluir_nota(PER, **ESTORNO)
    lote.salvar(PER, [_item("TAG", 1000.0, "1")])
    [linha] = [h for h in lote.historico() if h["periodo"] == PER]
    assert linha["qtd_digitadas"] == 0


def test_regravar_reincluindo_mantem_a_digitada(banco):
    lote.salvar(PER, [_item("TAG", 1000.0, "1")])
    faltantes = [{"empresa": "TAG", "numero": "Estorno ND 550499", "cgr_liquido": -481319.89,
                  "valor_total": 0.0, "volume_total": 0.0, "linha_excel": 114}]
    r = lote.salvar(PER, [_item("TAG", 1000.0, "1")], faltantes=faltantes, decisao="incluir",
                    motivo="Estorno da nota 550499 de Jul/26")
    assert r["qtd_itens"] == 2
    [linha] = [h for h in lote.historico() if h["periodo"] == PER]
    assert linha["qtd_digitadas"] == 1 and linha["cgr_digitadas"] == pytest.approx(-481319.89)
