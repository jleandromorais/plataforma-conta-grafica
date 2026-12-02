"""Nota que só está na planilha: o analista escolhe ANTES de gravar a Auditoria CGR (incluir ou seguir sem)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from Src.Database.database import DatabasePMPV


@pytest.fixture()
def client(tmp_path, monkeypatch):
    banco = tmp_path / "faltante_teste.db"
    with DatabasePMPV(db_path=str(banco)):
        pass
    monkeypatch.setenv("PLATAFORMA_DB", str(banco))
    from Src.api.main import app
    with TestClient(app) as c:
        yield c


def _item(numero="10", empresa="PETROBRAS", valor=1000.0):
    return {"empresa": empresa, "tipo": "NF-e", "numero": numero, "valor_total": valor, "icms": 0.0, "icms_taxa": 0.0,
            "pis": 0.0, "cofins": 0.0, "volume": 10, "status": "OK", "volume_total": 100.0, "caminho": f"{empresa}/{numero}.xml"}


BASE = 907.5  # CGR líquido da nota de R$ 1.000,00 (valor menos PIS/COFINS), conta do back
FALTANTE = {"empresa": "PETROBRAS", "numero": "777", "cgr_liquido": 500.0, "valor_total": 600.0, "volume_total": 50.0, "linha_excel": 42}


def _salvar(client, **extra):
    return client.post("/api/auditoria/salvar", json={"periodo": "Jul/2026", "itens": [_item()], **extra})


def _cgr_gravado(client):
    return next(h for h in client.get("/api/auditoria/historico").json() if h["periodo"] == "Jul/2026")


def test_com_nota_faltante_sem_escolha_nao_grava_nada(client):
    r = _salvar(client, faltantes=[FALTANTE])
    assert r.status_code == 422 and "Escolha antes de gravar" in r.text
    assert client.get("/api/auditoria/historico").json() == []


def test_incluir_soma_no_cgr_marca_digitada_e_registra_pendencia(client):
    r = _salvar(client, faltantes=[FALTANTE], decisao_faltantes="incluir", motivo_faltantes="Chega depois do período")
    assert r.status_code == 200, r.text
    assert r.json()["cgr_liquido"] == pytest.approx(BASE + 500.0) and r.json()["qtd_itens"] == 2
    h = _cgr_gravado(client)
    assert h["cgr_gravado"] == pytest.approx(BASE + 500.0)
    [p] = h["pendencias"]
    assert (p["numero"], p["decisao"]) == ("777", "incluida") and "Chega depois do período" in p["motivo"]
    prova = client.get("/api/auditoria/prova-real", params={"periodo": "Jul/2026"}).json()
    assert prova["confere"] is True
    [n] = prova["notas_digitadas"]
    assert n["numero"] == "777" and "linha 42" in n["motivo"]
    trilha = [t for t in client.get("/api/trilha", params={"periodo": "Jul/2026"}).json() if t["campo"] == "nota_faltante"]
    assert len(trilha) == 1 and "incluída" in trilha[0]["motivo"] and trilha[0]["valor_novo"] == pytest.approx(500.0)


def test_seguir_sem_grava_so_as_notas_e_registra_a_pendencia(client):
    r = _salvar(client, faltantes=[FALTANTE], decisao_faltantes="seguir_sem")
    assert r.status_code == 200, r.text
    assert r.json()["cgr_liquido"] == pytest.approx(BASE) and r.json()["qtd_itens"] == 1
    h = _cgr_gravado(client)
    [p] = h["pendencias"]
    assert (p["numero"], p["decisao"]) == ("777", "sem_a_nota")
    assert client.get("/api/auditoria/prova-real", params={"periodo": "Jul/2026"}).json()["notas_digitadas"] == []
    trilha = [t for t in client.get("/api/trilha", params={"periodo": "Jul/2026"}).json() if t["campo"] == "nota_faltante"]
    assert len(trilha) == 1 and "Gravado sem a nota 777" in trilha[0]["motivo"]


def test_incluir_sem_motivo_recusa_e_nao_grava(client):
    r = _salvar(client, faltantes=[FALTANTE], decisao_faltantes="incluir", motivo_faltantes=" ")
    assert r.status_code == 422 and "motivo" in r.text.lower()
    assert client.get("/api/auditoria/historico").json() == []


def test_gravar_de_novo_sem_faltantes_limpa_a_pendencia_do_mes(client):
    _salvar(client, faltantes=[FALTANTE], decisao_faltantes="seguir_sem")
    assert _salvar(client).status_code == 200
    assert _cgr_gravado(client)["pendencias"] == []


@pytest.mark.parametrize("faltante, trecho", [
    ({**FALTANTE, "numero": "10"}, "já está nas notas auditadas"),
    ({**FALTANTE, "cgr_liquido": 0}, "sem CGR"),
])
def test_incluir_recusa_nota_repetida_ou_sem_valor(client, faltante, trecho):
    r = _salvar(client, faltantes=[faltante], decisao_faltantes="incluir", motivo_faltantes="Chega depois do período")
    assert r.status_code == 422 and trecho in r.text
    assert client.get("/api/auditoria/historico").json() == []


def test_salvar_sem_faltantes_continua_igual(client):
    r = _salvar(client)
    assert r.status_code == 200 and r.json()["cgr_liquido"] == pytest.approx(BASE)
    assert _cgr_gravado(client)["pendencias"] == []
