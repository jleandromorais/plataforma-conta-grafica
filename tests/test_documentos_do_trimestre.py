"""Minuta da NT e relatório do trimestre: os meses vêm do calendário (trimestre civil), nunca do
"trimestre ativo" do banco, e um erro inesperado chega ao site por dentro do CORS."""
import pytest
from fastapi.testclient import TestClient

from Src.common.periodos import trimestre_civil_do_periodo
from Src.infrastructure.exporters import nota_tecnica, relatorio_trimestral

ORIGEM = "http://localhost:5173"


@pytest.mark.parametrize("periodo, esperado", [
    ("Jan/2025", ["Jan/2025", "Fev/2025", "Mar/2025"]),
    ("Mar/2025", ["Jan/2025", "Fev/2025", "Mar/2025"]),
    ("mai/26", ["Abr/2026", "Mai/2026", "Jun/2026"]),
    ("Set/2026", ["Jul/2026", "Ago/2026", "Set/2026"]),
    ("Dez/2026", ["Out/2026", "Nov/2026", "Dez/2026"]),
])
def test_trimestre_civil_so_depende_do_calendario(periodo, esperado):
    assert trimestre_civil_do_periodo(periodo) == esperado


def test_minuta_usa_o_trimestre_civil_mesmo_sem_trimestre_ativo(monkeypatch):
    """Antes, Mar/2025 virava só ['Mar/2025'] e a tabela do Quadro 5 estourava (IndexError)."""
    from Src.api.main import app
    recebidos = {}

    def dados(meses):
        recebidos["meses"] = meses
        return {}

    monkeypatch.setattr(nota_tecnica, "dados_do_ciclo", dados)
    monkeypatch.setattr(nota_tecnica, "montar", lambda d: b"docx")
    with TestClient(app) as c:
        r = c.post("/api/nota-tecnica/gerar", params={"periodo": "Mar/2025"})
    assert r.status_code == 200, r.text
    assert recebidos["meses"] == ["Jan/2025", "Fev/2025", "Mar/2025"]


def test_relatorio_usa_o_trimestre_civil_mesmo_sem_trimestre_ativo(monkeypatch):
    from Src.api.main import app
    recebidos = {}

    def dados(meses, planilha):
        recebidos["meses"] = meses
        return {}

    monkeypatch.setattr(relatorio_trimestral, "dados_do_trimestre", dados)
    monkeypatch.setattr(relatorio_trimestral, "montar", lambda d: b"docx")
    with TestClient(app) as c:
        r = c.post("/api/relatorio-trimestral/gerar", params={"periodo": "Mar/2025"})
    assert r.status_code == 200, r.text
    assert recebidos["meses"] == ["Jan/2025", "Fev/2025", "Mar/2025"]


def test_erro_inesperado_volta_com_cors_e_codigo(monkeypatch):
    """Sem o cabeçalho de CORS o navegador descarta a resposta e o site diz "sem conexão com o servidor"."""
    from Src.api.main import app

    def quebra(meses):
        raise IndexError("list index out of range")

    monkeypatch.setattr(nota_tecnica, "dados_do_ciclo", quebra)
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.post("/api/nota-tecnica/gerar", params={"periodo": "Jun/2026"}, headers={"Origin": ORIGEM})
    assert r.status_code == 500
    assert r.headers.get("access-control-allow-origin") == ORIGEM
    corpo = r.json()
    assert "erro inesperado" in corpo["detail"] and len(corpo["codigo"]) == 8


def test_erro_de_regra_continua_422_com_cors(monkeypatch):
    from Src.api.main import app
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.post("/api/nota-tecnica/gerar", params={"periodo": "junho"}, headers={"Origin": ORIGEM})
    assert r.status_code == 422
    assert r.headers.get("access-control-allow-origin") == ORIGEM
