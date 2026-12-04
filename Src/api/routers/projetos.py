"""Tela "Projetos": painéis Power BI feitos pela equipe, para baixar e abrir no Power BI Desktop.

Os arquivos levam os DADOS dentro (o modelo importado). Por isso:
- ficam numa pasta do servidor FORA do Git (`PROJETOS_DIR`; padrão `dados_projetos/`, no .gitignore),
  porque o repositório é público;
- só baixa quem está logado (a rota entra com `_protegido` no main.py);
- o download só aceita os ids do catálogo abaixo, nunca um nome de arquivo vindo do navegador.

Para pôr um painel no ar: copie o arquivo para `PROJETOS_DIR` com o nome de `arquivo`.
"""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from Src.api.schemas.projetos import Projeto

router = APIRouter(prefix="/projetos", tags=["PROJETOS"])

_PASTA_PADRAO = Path(__file__).resolve().parents[3] / "dados_projetos"

CATALOGO: list[dict] = [
    {
        "id": "carteira-ciclos",
        "titulo": "Carteira de Ciclos",
        "descricao": "Painel por ciclo tarifário dos projetos: compara o pleito, o aprovado na Nota Técnica "
                     "e o realizado mês a mês, com ranking dos projetos.",
        "tecnologias": ["Power BI", "DAX", "Power Query"],
        "data": "Out/2026",
        "arquivo": "CarteiraCiclos.zip",
    },
    {
        "id": "painel-copergas",
        "titulo": "Painel Copergás: contratos e RTO",
        "descricao": "Contratos da Copergás: quantidade e valor em vigor, o que vence em 180 dias e em 12 meses, "
                     "o orçado × contratado da RTO e a qualidade dos dados.",
        "tecnologias": ["Power BI", "DAX", "Power Query"],
        "data": "Nov/2026",
        "arquivo": "Painel_Copergas.pbix",
    },
    {
        "id": "tarifa-social-pe",
        "titulo": "Tarifa Social em Pernambuco",
        "descricao": "Painel sobre a Tarifa Social de gás em Pernambuco.",
        "tecnologias": ["Power BI"],
        "data": "Fev/2026",
        "arquivo": "Tarifa_Social_PE.pbix",
    },
    {
        "id": "rto",
        "titulo": "RTO",
        "descricao": "Visão geral, detalhamento e gráficos da RTO.",
        "tecnologias": ["Power BI"],
        "data": "Set/2026",
        "arquivo": "RTO.pbix",
    },
]


def pasta_dos_projetos() -> Path:
    return Path(os.environ.get("PROJETOS_DIR") or _PASTA_PADRAO)


def _caminho(projeto: dict) -> Path:
    return pasta_dos_projetos() / projeto["arquivo"]


def _resumo(projeto: dict) -> Projeto:
    caminho = _caminho(projeto)
    existe = caminho.is_file()
    return Projeto(
        id=projeto["id"], titulo=projeto["titulo"], descricao=projeto["descricao"],
        tecnologias=projeto["tecnologias"], data=projeto["data"], nome_arquivo=projeto["arquivo"],
        disponivel=existe, tamanho_bytes=caminho.stat().st_size if existe else None,
    )


@router.get("", response_model=list[Projeto])
def listar() -> list[Projeto]:
    """Os painéis do catálogo, dizendo quais já têm o arquivo no servidor. Não grava nada."""
    return [_resumo(p) for p in CATALOGO]


@router.get("/{projeto_id}/arquivo")
def baixar(projeto_id: str) -> FileResponse:
    """Devolve o arquivo do painel (.pbix ou .zip do projeto .pbip) para abrir no Power BI Desktop."""
    projeto = next((p for p in CATALOGO if p["id"] == projeto_id), None)
    if projeto is None:
        raise HTTPException(404, "Projeto não encontrado.")
    caminho = _caminho(projeto)
    if not caminho.is_file():
        raise HTTPException(404, "O arquivo deste painel ainda não foi colocado no servidor.")
    return FileResponse(caminho, filename=projeto["arquivo"], media_type="application/octet-stream")
