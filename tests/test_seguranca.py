"""Fase 1 da SPEC_SEGURANCA (docs/specs/SPEC_SEGURANCA.md): cadastro fechado por padrão (S1), limite de
tentativas (S5), limites do upload (S6), /docs escondido (S8), pasta temporária apagada no erro (BG1) e
segredo do login sem corrida (S7). Banco temporário, login de verdade, nada grava no banco real."""
from __future__ import annotations

import io
import zipfile

import pytest
from fastapi.testclient import TestClient
from starlette.datastructures import UploadFile

from Src.api import auth, uploads
from Src.Database.database import DatabasePMPV

SENHA = {"senha": "senha-de-teste", "confirmar_senha": "senha-de-teste"}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    caminho = str(tmp_path / "seguranca.db")
    with DatabasePMPV(db_path=caminho):
        pass
    monkeypatch.setenv("PLATAFORMA_DB", caminho)
    for var in ("PERMITIR_CADASTRO", "PERFIS_ATIVOS", "JWT_SECRET"):
        monkeypatch.delenv(var, raising=False)
    from Src.api.auth import usuario_atual
    from Src.api.main import app
    app.dependency_overrides.pop(usuario_atual, None)  # aqui o login é de verdade
    with TestClient(app) as c:
        yield c


def _cadastrar(client, nome: str):
    return client.post("/api/auth/cadastro", json={"nome": nome, "email": f"{nome}@teste.local", **SENHA})


def _login(client, nome: str, senha: str = "senha-de-teste"):
    return client.post("/api/auth/login", json={"email": f"{nome}@teste.local", "senha": senha})


# ── S1: cadastro fechado por padrão ─────────────────────────────────────────

def test_sem_variavel_so_o_primeiro_usuario_se_cadastra(client):
    assert _cadastrar(client, "primeiro").status_code == 201
    r = _cadastrar(client, "segundo")
    assert r.status_code == 403 and "desativado" in r.json()["detail"]


def test_permitir_cadastro_zero_fecha_ate_com_banco_vazio(client, monkeypatch):
    monkeypatch.setenv("PERMITIR_CADASTRO", "0")
    assert _cadastrar(client, "alguem").status_code == 403


def test_rota_publica_diz_se_o_cadastro_esta_aberto(client, monkeypatch):
    assert client.get("/api/auth/cadastro-aberto").json() == {"aberto": True}   # banco vazio
    _cadastrar(client, "primeiro")
    assert client.get("/api/auth/cadastro-aberto").json() == {"aberto": False}
    monkeypatch.setenv("PERMITIR_CADASTRO", "1")
    assert client.get("/api/auth/cadastro-aberto").json() == {"aberto": True}


def test_permitir_cadastro_um_abre(client, monkeypatch):
    monkeypatch.setenv("PERMITIR_CADASTRO", "1")
    assert _cadastrar(client, "ana").status_code == 201
    assert _cadastrar(client, "bia").status_code == 201


# ── Só ARPE: @arpe.pe.gov.br e teste@gmail.com (pedido do Leandro, 26/11) ───

def test_lista_padrao_de_emails_permitidos(monkeypatch):
    monkeypatch.delenv("DOMINIOS_PERMITIDOS", raising=False)
    monkeypatch.delenv("EMAILS_PERMITIDOS", raising=False)
    assert auth.email_permitido("Fulano@ARPE.pe.gov.br ")
    assert auth.email_permitido("teste@gmail.com")
    for fora in ("outro@gmail.com", "x@arpe.pe.gov.br.com", "x@sub.arpe.pe.gov.br", "x@falsoarpe.pe.gov.br",
                 "arpe.pe.gov.br@gmail.com", ""):
        assert not auth.email_permitido(fora), fora


def test_cadastro_de_fora_da_arpe_e_recusado(client, monkeypatch):
    monkeypatch.setenv("PERMITIR_CADASTRO", "1")
    r = client.post("/api/auth/cadastro", json={"nome": "Estranho", "email": "estranho@gmail.com", **SENHA})
    assert r.status_code == 422 and "arpe.pe.gov.br" in r.json()["detail"]
    assert client.post("/api/auth/cadastro", json={"nome": "Teste", "email": "teste@gmail.com", **SENHA}).status_code == 201


def test_conta_antiga_de_fora_perde_login_e_token(client, monkeypatch):
    monkeypatch.setenv("EMAILS_PERMITIDOS", "teste@gmail.com,antigo@gmail.com")  # como se fosse antes da regra
    auth.criar_usuario("Antigo", "antigo@gmail.com", "senha-de-teste", "senha-de-teste")
    token = client.post("/api/auth/login", json={"email": "antigo@gmail.com", "senha": "senha-de-teste"}).json()["access_token"]
    monkeypatch.setenv("EMAILS_PERMITIDOS", "teste@gmail.com")  # a regra passa a valer
    assert client.post("/api/auth/login", json={"email": "antigo@gmail.com", "senha": "senha-de-teste"}).status_code == 401
    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401 and "arpe.pe.gov.br" in r.json()["detail"]
    assert client.get("/api/pr", headers={"Authorization": f"Bearer {token}"}).status_code == 401


# ── S5: limite de tentativas ────────────────────────────────────────────────

def test_sexto_login_errado_seguido_da_429_mesmo_com_a_senha_certa(client):
    assert _cadastrar(client, "ana").status_code == 201
    for _ in range(5):
        assert _login(client, "ana", "errada-123").status_code == 401
    r = _login(client, "ana")
    assert r.status_code == 429 and "Muitas tentativas" in r.json()["detail"]


def test_acertar_a_senha_zera_os_erros_do_email(client):
    _cadastrar(client, "bia")
    for _ in range(4):
        _login(client, "bia", "errada-123")
    assert _login(client, "bia").status_code == 200
    for _ in range(5):
        assert _login(client, "bia", "errada-123").status_code == 401


def test_cadastro_limitado_por_ip(client, monkeypatch):
    monkeypatch.setenv("PERMITIR_CADASTRO", "1")
    for nome in ("c1", "c2", "c3"):
        assert _cadastrar(client, nome).status_code == 201
    assert _cadastrar(client, "c4").status_code == 429


# ── S8: /docs escondido ─────────────────────────────────────────────────────

def test_docs_e_openapi_escondidos_por_padrao(client):
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/api/health").status_code == 200


# ── S7 / BG3: segredo e conexões ───────────────────────────────────────────

def test_segredo_sem_variavel_e_estavel_e_o_token_vale(client):
    assert auth._segredo() == auth._segredo()
    _cadastrar(client, "duda")
    token = _login(client, "duda").json()["access_token"]
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200


# ── S6: limites do upload ───────────────────────────────────────────────────

class _Form:
    def __init__(self, *arquivos: tuple[str, bytes]):
        self._itens = [("arquivos", UploadFile(io.BytesIO(b), size=len(b), filename=n)) for n, b in arquivos]

    def multi_items(self):
        return self._itens


def _zip(*entradas: tuple[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, dados in entradas:
            z.writestr(nome, dados)
    return buf.getvalue()


def test_zip_normal_continua_sendo_aberto(tmp_path):
    form = _Form(("mes.zip", _zip(("TAG/n1.xml", b"<nfe/>"), ("TAG/n1.pdf", b"%PDF"), ("TAG/x.exe", b"MZ"))))
    assert uploads.gravar_envio(form, tmp_path, {".xml", ".pdf"}) == 2
    assert (tmp_path / "TAG" / "n1.xml").is_file() and not (tmp_path / "__envio.zip").exists()


def test_zip_bomba_e_recusado_sem_gravar_nada(tmp_path):
    form = _Form(("mes.zip", _zip(("TAG/bomba.xml", b"0" * (20 * 1024**2)))))  # 20 MB de zeros viram ~20 KB
    with pytest.raises(ValueError, match="cresce demais"):
        uploads.gravar_envio(form, tmp_path, {".xml"})
    assert list(tmp_path.rglob("*.xml")) == [] and not (tmp_path / "__envio.zip").exists()


def test_arquivo_do_zip_grande_demais(tmp_path, monkeypatch):
    monkeypatch.setattr(uploads, "MAX_BYTES_POR_ARQUIVO", 100)
    with pytest.raises(ValueError, match="mais de"):
        uploads.gravar_envio(_Form(("mes.zip", _zip(("TAG/a.xml", b"x" * 200)))), tmp_path, {".xml"})


def test_envio_que_passa_do_total(tmp_path, monkeypatch):
    monkeypatch.setattr(uploads, "MAX_BYTES_ENVIO", 150)
    form = _Form(("TAG/a.xml", b"x" * 100), ("TAG/b.xml", b"x" * 100))
    with pytest.raises(ValueError, match="passa de"):
        uploads.gravar_envio(form, tmp_path, {".xml"})


def test_zip_corrompido_vira_mensagem_clara(tmp_path):
    with pytest.raises(ValueError, match="não é um .zip válido"):
        uploads.gravar_envio(_Form(("mes.zip", b"isto nao e zip")), tmp_path, {".xml"})
    assert not (tmp_path / "__envio.zip").exists()


# ── BG1: pasta temporária do download ───────────────────────────────────────

def test_pasta_de_download_some_no_erro_e_fica_no_sucesso():
    with pytest.raises(RuntimeError):
        with uploads.pasta_de_download("teste_bg1_") as tmp:
            (tmp / "meio.xlsx").write_bytes(b"x")
            raise RuntimeError("falhou ao gerar")
    assert not tmp.exists()
    with uploads.pasta_de_download("teste_bg1_") as ok:
        pass
    assert ok.exists()
    ok.rmdir()
