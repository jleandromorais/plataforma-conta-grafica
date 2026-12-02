"""Respostas da tela "Projetos" (painéis Power BI feitos pela equipe)."""
from __future__ import annotations

from pydantic import BaseModel


class Projeto(BaseModel):
    id: str
    titulo: str
    descricao: str
    tecnologias: list[str]
    data: str
    """Mês em que o painel foi feito, ex.: "Out/2026"."""
    nome_arquivo: str
    """Nome com que o arquivo chega no download (.pbix ou .zip do projeto .pbip)."""
    disponivel: bool
    """False quando o arquivo ainda não foi colocado na pasta do servidor (PROJETOS_DIR)."""
    tamanho_bytes: int | None = None
