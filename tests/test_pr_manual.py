"""PR digitado à mão (POST /pr/manual): só com motivo, registrado como origem "manual", usado pelo SR
no lugar do "estimado" e removível pelo DELETE /pr. O cálculo automático do PR não muda.

Tudo em banco temporário: nada toca o banco real e nenhum mês do ciclo é gravado."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from Src.Database.database import DatabasePMPV
from Src.application.use_cases.sr_use_cases import SRUseCases

CHAVE = "Fev - Abr/2026"
MOTIVO = "Valor oficial da planilha da Nota Técnica"
MESES_SR = ["Abr/2026", "Mai/2026", "Jun/2026"]


@pytest.fixture()
def banco(tmp_path, monkeypatch):
    caminho = tmp_path / "pr_manual.db"
    with DatabasePMPV(db_path=str(caminho)):
        pass
    monkeypatch.setenv("PLATAFORMA_DB", str(caminho))
    return caminho


@pytest.fixture()
def client(banco):
    from Src.api.main import app
    with TestClient(app) as c:
        yield c


def _manual(client, **mudanca):
    return client.post("/api/pr/manual", json={"periodo": CHAVE, "pr": -0.0321, "motivo": MOTIVO, **mudanca})


def _linha_pr():
    with DatabasePMPV() as db:
        return db.buscar_pr(CHAVE)


def test_grava_o_pr_manual_com_origem_motivo_e_quando(client):
    r = _manual(client)
    assert r.status_code == 200, r.text
    assert r.json()["pr"] == pytest.approx(-0.0321)
    d = client.get("/api/pr", params={"periodo": CHAVE}).json()
    assert d["pr"] == pytest.approx(-0.0321)
    assert d["origem"] == "manual" and d["motivo"] == MOTIVO and d["data_atualizacao"]


def test_arredonda_em_4_casas_como_a_planilha(client):
    assert _manual(client, pr=-0.03214).json()["pr"] == pytest.approx(-0.0321)


@pytest.mark.parametrize("mudanca", [{"motivo": ""}, {"motivo": "   "}, {"motivo": "ok"}])
def test_sem_motivo_nao_grava(client, mudanca):
    r = _manual(client, **mudanca)
    assert r.status_code == 422 and "motivo" in r.text.lower()
    assert _linha_pr() is None


@pytest.mark.parametrize("mudanca, trecho", [
    ({"periodo": "Jan/2026"}, "trimestre da tarifa"),
    ({"pr": 50.0}, "PR"),
    ({"pr": 0}, "zero"),
])
def test_recusa_entrada_invalida_sem_gravar(client, mudanca, trecho):
    r = _manual(client, **mudanca)
    assert r.status_code == 422, r.text
    assert trecho.lower() in r.text.lower()
    assert _linha_pr() is None


def test_fica_na_trilha_como_manual_com_o_motivo(client):
    _manual(client)
    with DatabasePMPV() as db:
        trilha = [t for t in db.listar_alteracoes(CHAVE) if t["tabela"] == "pr_resultados" and t["campo"] == "pr"]
    assert len(trilha) == 1
    assert trilha[0]["origem"] == "manual" and trilha[0]["motivo"] == MOTIVO
    assert trilha[0]["valor_novo"] == pytest.approx(-0.0321)


def test_trocar_o_valor_registra_antes_e_depois(client):
    _manual(client)
    _manual(client, pr=-0.0300, motivo="Corrigido: valor revisado")
    with DatabasePMPV() as db:
        trilha = [t for t in db.listar_alteracoes(CHAVE) if t["campo"] == "pr"]
    assert len(trilha) == 2
    mais_nova = trilha[0]
    assert mais_nova["valor_antigo"] == pytest.approx(-0.0321) and mais_nova["valor_novo"] == pytest.approx(-0.0300)


def test_sr_usa_o_pr_manual_no_lugar_do_estimado(client):
    antes = SRUseCases().carregar_vp_vf_pr(0, MESES_SR)
    assert all(l["pr_origem"] == "ausente" for l in antes)  # banco vazio: nada salvo
    _manual(client)
    # Abr/2026 pertence a "Fev - Abr/2026"; Mai e Jun, a "Mai - Jul/2026" (sem PR salvo).
    depois = {l["mes"]: l for l in SRUseCases().carregar_vp_vf_pr(0, MESES_SR)}
    assert depois["Abr/2026"]["pr_origem"] == "manual"
    assert depois["Abr/2026"]["pr"] == pytest.approx(-0.0321)
    assert depois["Abr/2026"]["pr_chave"] == CHAVE
    assert depois["Mai/2026"]["pr_origem"] == "ausente"


def test_proposta_com_pr_digitado_entra_na_conta_mas_ainda_bloqueia_ate_gravar(banco):
    uc = SRUseCases()
    sem = {l["mes"]: l for l in uc.propor_trimestre(MESES_SR, buscar=lambda *a, **k: [])["linhas"]}
    assert sem["Mai/2026"]["pr_origem"] == "ausente" and sem["Mai/2026"]["pr"] == 0
    com = uc.propor_trimestre(MESES_SR, buscar=lambda *a, **k: [], pr_digitado={"Mai/2026": -0.0321, "Jun/2026": -0.0321})
    linhas = {l["mes"]: l for l in com["linhas"]}
    assert linhas["Mai/2026"]["pr_origem"] == "digitado"
    assert linhas["Mai/2026"]["pr"] == pytest.approx(-0.0321)
    assert linhas["Abr/2026"]["pr_origem"] == "ausente"  # o que não foi digitado fica como estava
    assert com["pode_gravar"] is False
    assert any("digitado" in b and "Mai/2026" in b for b in com["bloqueios"])
    assert "pr_digitado" in {a["codigo"] for a in linhas["Mai/2026"]["alertas"]}


def test_rota_da_proposta_aceita_pr_digitado(client):
    r = client.post("/api/sr/trimestre/proposta", json={"labels_meses": MESES_SR, "pr_digitado": {"Mai/2026": -0.0321}})
    assert r.status_code == 200, r.text
    mai = next(l for l in r.json()["linhas"] if l["mes"] == "Mai/2026")
    assert mai["pr_origem"] == "digitado" and mai["pr"] == pytest.approx(-0.0321)


def test_voltar_ao_automatico_apaga_o_manual(client):
    _manual(client)
    sim = client.delete("/api/pr", params={"periodo": CHAVE, "motivo": "voltar"})
    assert sim.status_code == 200 and sim.json()["aplicado"] is False and _linha_pr() is not None  # simulação
    ap = client.delete("/api/pr", params={"periodo": CHAVE, "aplicar": True, "motivo": "voltar ao automático"})
    assert ap.status_code == 200 and _linha_pr() is None
    d = client.get("/api/pr", params={"periodo": CHAVE}).json()   # sem PR salvo a rota calcula (zero, sem apuração)
    assert d["origem"] == "automatico" and d["pr"] == 0


def test_gravar_o_pr_automatico_por_cima_volta_a_origem_para_automatico(banco):
    with DatabasePMPV() as db:
        db.salvar_pr_manual(CHAVE, -0.0321, MOTIVO)
        db.salvar_pr(CHAVE, 1.0, 2.0, 3.0, 0.5)
        linha = db.buscar_pr(CHAVE)
    assert linha["pr"] == 0.5 and (linha.get("origem") or "") == ""


def test_voltar_ao_automatico_pela_rota_do_analista(client):
    _manual(client)
    sim = client.delete("/api/pr/manual", params={"periodo": CHAVE})
    assert sim.status_code == 200 and sim.json()["aplicado"] is False and _linha_pr() is not None  # só simula
    sem_motivo = client.delete("/api/pr/manual", params={"periodo": CHAVE, "aplicar": True})
    assert sem_motivo.status_code == 422 and "motivo" in sem_motivo.text.lower() and _linha_pr() is not None
    ok = client.delete("/api/pr/manual", params={"periodo": CHAVE, "aplicar": True, "motivo": "voltar ao automático"})
    assert ok.status_code == 200 and ok.json()["aplicado"] is True and _linha_pr() is None
    with DatabasePMPV() as db:   # apagar também fica na trilha
        assert any(t["origem"] == "apagar" for t in db.listar_alteracoes(CHAVE))


def test_voltar_ao_automatico_nao_apaga_pr_apurado_pelo_sistema(banco, client):
    with DatabasePMPV() as db:
        db.salvar_pr(CHAVE, 1.0, 2.0, 3.0, 0.5)
    r = client.delete("/api/pr/manual", params={"periodo": CHAVE, "aplicar": True, "motivo": "tentando apagar"})
    assert r.status_code == 404 and "digitado" in r.text
    assert _linha_pr()["pr"] == 0.5


# ── B1 (25/11): a cascata do SR nunca regrava o PR manual ────────────────────

def test_cascata_gravando_mantem_o_pr_manual(banco):
    from Src.Services.tarifa import servicos_pr_automatico as auto
    from Src.infrastructure.repositories.sqlite_repositories import SqlitePRRepository
    with DatabasePMPV() as db:
        db.salvar_pr_manual(CHAVE, -0.0321, MOTIVO)
    repo = SqlitePRRepository()
    try:
        # Out/2025 (civil Out–Dez/2025) alimenta o PR Fev - Abr/2026.
        r = auto.atualizar_do_mes("Out/2025", repo, gravar=True, com_pv=False)
    finally:
        repo.fechar()
    assert r["atualizado"] is True and r["pr_manual"] is True
    assert r["pr"] == pytest.approx(-0.0321) and r["pendencias"] == []
    assert any("informado à mão" in a and MOTIVO in a and "Voltar ao automático" in a for a in r["avisos"])
    linha = _linha_pr()
    assert linha["pr"] == pytest.approx(-0.0321) and linha["origem"] == "manual" and linha["motivo"] == MOTIVO


def test_previa_da_cascata_avisa_que_o_pr_manual_foi_mantido(banco):
    from Src.Services.tarifa.servicos_cascata import ServicosCascata
    with DatabasePMPV() as db:
        db.salvar_pr_manual(CHAVE, -0.0321, MOTIVO)
    with ServicosCascata() as cascata:
        previa = cascata.previa(["Out/2025"], a_partir_de="pr", ate="pr")
    item = previa["trimestres"][0]
    assert item["pr_novo"] == pytest.approx(-0.0321) and not item["desatualizado"]
    assert item["avisos"] and previa["avisos"] == item["avisos"]
    assert _linha_pr()["origem"] == "manual"


def test_pr_calculado_por_cima_do_manual_fica_na_trilha(banco):
    with DatabasePMPV() as db:
        db.salvar_pr_manual(CHAVE, -0.0321, MOTIVO)
        db.salvar_pr(CHAVE, 1.0, 2.0, 3.0, -0.0321)  # mesmo valor: a troca de origem ainda é registrada
        trilha = [t for t in db.listar_alteracoes(CHAVE) if t["campo"] == "pr"]
    assert trilha[0]["origem"] == "substitui_manual" and MOTIVO in trilha[0]["motivo"]


# ── Digitar o PR por cima de um PR calculado já gravado (aba SR) ─────────────

def test_pr_manual_substitui_o_calculado_gravado_e_a_trilha_guarda_o_anterior(client):
    with DatabasePMPV() as db:
        db.salvar_pr(CHAVE, 1.0, 2.0, 3.0, 0.5)
    assert _manual(client).status_code == 200
    linha = _linha_pr()
    assert linha["pr"] == pytest.approx(-0.0321) and linha["origem"] == "manual"
    with DatabasePMPV() as db:
        mais_nova = [t for t in db.listar_alteracoes(CHAVE) if t["campo"] == "pr"][0]
    assert mais_nova["valor_antigo"] == pytest.approx(0.5) and mais_nova["origem"] == "manual"
    sr = {l["mes"]: l for l in SRUseCases().carregar_vp_vf_pr(0, MESES_SR)}
    assert sr["Abr/2026"]["pr_origem"] == "manual" and sr["Abr/2026"]["pr"] == pytest.approx(-0.0321)


def test_voltar_ao_automatico_nao_restaura_o_calculado_substituido(client):
    with DatabasePMPV() as db:
        db.salvar_pr(CHAVE, 1.0, 2.0, 3.0, 0.5)
    _manual(client)
    r = client.delete("/api/pr/manual", params={"periodo": CHAVE, "aplicar": True, "motivo": "voltar ao automático"})
    assert r.status_code == 200
    assert _linha_pr() is None   # fica sem PR gravado até o analista aprovar o calculado de novo


def test_digitar_os_prs_das_duas_chaves_libera_o_sr_do_painel(client, monkeypatch):
    """Caso do Painel em Out–Dez/2025: PR só estimado trava o SR; digitados Ago–Out e Nov–Jan, destrava."""
    from Src.Services.tarifa import servicos_selic
    monkeypatch.setattr(servicos_selic, "selic_do_trimestre", lambda meses, buscar=None: {
        "disponivel": True, "valores": {m: 2.0 for m in meses}, "fecha_em": "2025-12-31", "fonte": "teste"})
    meses = ["Out/2025", "Nov/2025", "Dez/2025"]
    with DatabasePMPV() as db:
        for m in meses:
            db.salvar_vp_periodo(m, 1_000_000.0)
            db.salvar_cgf_resumo(m, 900_000.0, 0.0, 0.0, 0.0, 900_000.0)
    corpo = {"labels_meses": meses}
    assert client.post("/api/sr/trimestre/proposta", json=corpo).json()["pode_gravar"] is False
    for chave in ("Ago - Out/2025", "Nov - Jan/2026"):
        assert _manual(client, periodo=chave).status_code == 200
    p = client.post("/api/sr/trimestre/proposta", json=corpo).json()
    assert p["pode_gravar"] is True, p["bloqueios"]
    assert [l["pr_origem"] for l in p["linhas"]] == ["manual"] * 3
