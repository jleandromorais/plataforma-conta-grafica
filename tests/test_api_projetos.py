"""Tela "Projetos": lista os painéis Power BI e entrega o arquivo só para quem está logado."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from Src.api.routers.projetos import CATALOGO


@pytest.fixture()
def client(tmp_path, monkeypatch):
    banco = tmp_path / "proj_teste.db"
    from Src.Database.database import DatabasePMPV
    with DatabasePMPV(db_path=str(banco)):
        pass
    monkeypatch.setenv("PLATAFORMA_DB", str(banco))
    pasta = tmp_path / "projetos"
    pasta.mkdir()
    monkeypatch.setenv("PROJETOS_DIR", str(pasta))
    from Src.api.main import app
    with TestClient(app) as c:
        c.pasta = pasta
        yield c


def test_lista_o_catalogo_e_marca_o_que_falta_no_servidor(client):
    (client.pasta / CATALOGO[0]["arquivo"]).write_bytes(b"PK-teste")
    resp = client.get("/api/projetos")
    assert resp.status_code == 200, resp.text
    dados = {p["id"]: p for p in resp.json()}
    assert set(dados) == {p["id"] for p in CATALOGO}
    assert dados[CATALOGO[0]["id"]]["disponivel"] is True
    assert dados[CATALOGO[0]["id"]]["tamanho_bytes"] == 8
    assert dados[CATALOGO[1]["id"]]["disponivel"] is False
    assert dados[CATALOGO[1]["id"]]["tamanho_bytes"] is None


def test_baixa_o_arquivo_com_o_nome_certo(client):
    projeto = CATALOGO[0]
    (client.pasta / projeto["arquivo"]).write_bytes(b"conteudo do painel")
    resp = client.get(f"/api/projetos/{projeto['id']}/arquivo")
    assert resp.status_code == 200
    assert resp.content == b"conteudo do painel"
    assert projeto["arquivo"] in resp.headers["content-disposition"]


def test_arquivo_ausente_ou_id_desconhecido_da_404(client):
    assert client.get(f"/api/projetos/{CATALOGO[1]['id']}/arquivo").status_code == 404
    assert client.get("/api/projetos/nao-existe/arquivo").status_code == 404
    # o id nunca vira caminho: tentar sair da pasta não acha nada
    assert client.get("/api/projetos/..%2F..%2Fconfig.env/arquivo").status_code == 404


def test_sem_login_nao_lista_nem_baixa(client):
    from Src.api.auth import usuario_atual
    from Src.api.main import app
    salvo = app.dependency_overrides.pop(usuario_atual, None)
    try:
        assert client.get("/api/projetos").status_code == 401
        assert client.get(f"/api/projetos/{CATALOGO[0]['id']}/arquivo").status_code == 401
    finally:
        if salvo is not None:
            app.dependency_overrides[usuario_atual] = salvo
