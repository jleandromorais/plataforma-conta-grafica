from __future__ import annotations

from pydantic import BaseModel

from Src.api.schemas.cascata import Cascata
from Src.api.schemas.pv import PVAutomatico


class PRResultado(BaseModel):
    periodo: str | None = None
    scg: float
    sr: float
    vp: float
    pr: float
    # PR digitado à mão (POST /pr/manual): quem, quando e por quê. No PR automático vêm em branco.
    origem: str = "automatico"
    motivo: str = ""
    usuario_nome: str = ""
    data_atualizacao: str = ""


class PRTrimestralRequest(BaseModel):
    periodos: list[str]


class PRSalvarRequest(BaseModel):
    periodo: str  # chave do trimestre da tarifa, ex.: "Fev - Abr/2026"
    # Ignorados: o servidor refaz a conta. Ficam opcionais só para o site atual não levar 422.
    scg: float | None = None
    sr: float | None = None
    vp: float | None = None


class PRManualRequest(BaseModel):
    """PR digitado pelo analista (POST /pr/manual). O motivo é obrigatório (5 letras ou mais)."""
    periodo: str  # chave do trimestre da tarifa, ex.: "Fev - Abr/2026"
    pr: float     # R$/m³, aceita negativo; gravado em 4 casas
    motivo: str = ""


class PRSalvarResponse(BaseModel):
    pr: float
    pv_automatico: PVAutomatico | None = None  # LEGADO: sempre atualizado=false; use `cascata`
    cascata: Cascata | None = None  # prévia do PV (o PR acabou de ser gravado); aprovar em /cascata/aplicar


class PRSrAnterior(BaseModel):
    periodo: str
    sr: float


class SRAutomatico(BaseModel):
    """SR do trimestre civil recalculado sozinho depois de salvar o SCG ou um módulo."""
    trimestre: str                # ex.: "Jul/2026_Set/2026"
    atualizado: bool              # False = nada gravado; ver `pendencias`
    sr_antes: float | None = None
    sr: float | None = None
    pendencias: list[str] = []


class PRAutomatico(BaseModel):
    """PR e PV regravados ao salvar o SCG ou o SR (servicos_pr_automatico)."""
    meses_pr: list[str]
    atualizado: bool              # False = nada gravado; ver `pendencias`
    pr_antes: float | None
    pr: float | None
    pv_antes: float | None
    pv: float | None
    pendencias: list[str]
    sr_automatico: SRAutomatico | None = None  # None = o SR não foi recalculado nesta chamada
