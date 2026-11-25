from __future__ import annotations

from Src.Database.database import DatabasePMPV
from Src.domain.ports.repositories import (
    ConsolidacaoRepository,
    PMPVRepository,
    PRRepository,
    SRRepository,
)


class SqliteConsolidacaoRepository(ConsolidacaoRepository):
    def __init__(self, db: DatabasePMPV | None = None):
        self.db = db or DatabasePMPV()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.db.__exit__(exc_type, exc_val, exc_tb)
        return False

    def listar_periodos(self):
        return self.db.listar_periodos()

    def criar_periodo_consolidacao(self, periodo: str, obs: str = "") -> int:
        return self.db.criar_periodo_consolidacao(periodo, obs)

    def apagar_periodo(self, periodo: str):
        self.db.apagar_periodo(periodo)

    def buscar_consolidacao(self, periodo: str):
        return self.db.buscar_consolidacao(periodo)

    def buscar_consolidacao_bruta(self, periodo: str):
        """Linha como está gravada, sem recalcular RPV/SCG (só o reparo do histórico usa)."""
        return self.db.buscar_consolidacao_bruta(periodo)

    def atualizar_cgr(self, periodo: str, valor: float):
        self.db.atualizar_cgr(periodo, valor)

    def atualizar_cgf(self, periodo: str, valor: float):
        self.db.atualizar_cgf(periodo, valor)

    def atualizar_ret(self, periodo: str, valor: float):
        self.db.atualizar_ret(periodo, valor)

    def atualizar_rp(self, periodo: str, valor: float):
        self.db.atualizar_rp(periodo, valor)

    def atualizar_campos_consolidacao(self, periodo: str, **campos: float):
        self.db.atualizar_campos_consolidacao(periodo, **campos)

    def salvar_rpv(self, periodo: str, rpv: float):
        self.db.salvar_rpv(periodo, rpv)

    def salvar_scg(self, periodo: str, scg: float):
        self.db.salvar_scg(periodo, scg)

    def fechar(self):
        self.db.fechar()


class SqlitePMPVRepository(PMPVRepository):
    def __init__(self, db: DatabasePMPV | None = None):
        self.db = db or DatabasePMPV()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.db.__exit__(exc_type, exc_val, exc_tb)
        return False

    def criar_sessao(self, nome: str, observacoes: str = "") -> int:
        return self.db.criar_sessao(nome, observacoes)

    def salvar_dados_mes(self, sessao_id: int, mes: int, dados):
        return self.db.salvar_dados_mes(sessao_id, mes, dados)

    def salvar_resultado(self, sessao_id: int, vol_tot: float, vp_tot: float, vf_tot: float, custo_tot: float, pmpv: float, cg: float, final: float):
        return self.db.salvar_resultado(sessao_id, vol_tot, vp_tot, vf_tot, custo_tot, pmpv, cg, final)

    def salvar_pmpv_mensal(self, periodo: str, pmpv: float):
        self.db.salvar_pmpv_mensal(periodo, pmpv)

    def salvar_vp_periodo(self, periodo: str, vp: float, sessao_id: int | None = None):
        self.db.salvar_vp_periodo(periodo, vp, sessao_id)

    def listar_periodos(self):
        return self.db.listar_periodos()

    def listar_pmpv_mensal(self):
        return self.db.listar_pmpv_mensal()

    def listar_historico(self):
        return self.db.listar_historico_pmpv()

    def buscar_pmpv_mensal(self, periodo: str):
        return self.db.buscar_pmpv_mensal(periodo)

    def buscar_trimestre_ativo(self):
        return self.db.buscar_trimestre_ativo()

    def salvar_trimestre_ativo(self, meses):
        self.db.salvar_trimestre_ativo(meses)

    def listar_sessoes_id_nome(self):
        return self.db.listar_sessoes_id_nome()

    def carregar_dados_mes(self, sessao_id: int, mes: int):
        return self.db.carregar_dados_mes(sessao_id, mes)

    def fechar(self):
        self.db.fechar()


class SqliteSRRepository(SRRepository):
    def __init__(self, db: DatabasePMPV | None = None):
        self.db = db or DatabasePMPV()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.db.__exit__(exc_type, exc_val, exc_tb)
        return False

    def listar_sessoes_com_volumes(self):
        return self.db.listar_sessoes_com_volumes()

    def carregar_dados_mes(self, sessao_id: int, mes: int):
        return self.db.carregar_dados_mes(sessao_id, mes)

    def buscar_vp_periodo(self, periodo: str):
        return self.db.buscar_vp_periodo(periodo)

    def listar_sessoes_id_nome(self):
        return self.db.listar_sessoes_id_nome()

    def buscar_cgf_resumo(self, periodo: str):
        return self.db.buscar_cgf_resumo(periodo)

    def salvar_sr(self, periodo: str, vp: float, vf: float, pr: float, sr: float):
        self.db.salvar_sr(periodo, vp, vf, pr, sr)

    def buscar_sr(self, periodo: str):
        return self.db.buscar_sr(periodo)

    def buscar_pr(self, periodo: str):
        return self.db.buscar_pr(periodo)

    def salvar_sr_trimestre(self, trimestre: str, meses):
        self.db.salvar_sr_trimestre(trimestre, meses)

    def buscar_sr_trimestre(self, trimestre: str):
        return self.db.buscar_sr_trimestre(trimestre)

    def listar_sr_trimestres(self):
        return self.db.listar_sr_trimestres()

    def fechar(self):
        self.db.fechar()


class SqlitePRRepository(PRRepository):
    def __init__(self, db: DatabasePMPV | None = None):
        self.db = db or DatabasePMPV()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.db.__exit__(exc_type, exc_val, exc_tb)
        return False

    # PR
    def listar_sr(self):
        return self.db.listar_sr()

    def buscar_sr(self, periodo: str):
        return self.db.buscar_sr(periodo)

    def buscar_pr(self, periodo: str):
        return self.db.buscar_pr(periodo)

    def salvar_pr(self, periodo: str, scg: float, sr: float, vp: float, pr: float):
        return self.db.salvar_pr(periodo, scg, sr, vp, pr)

    def salvar_pr_manual(self, periodo: str, pr: float, motivo: str) -> None:
        return self.db.salvar_pr_manual(periodo, pr, motivo)

    def contar_pr(self, periodo: str) -> int:
        return self.db.contar_pr(periodo)

    def apagar_pr(self, periodo: str) -> int:
        return self.db.apagar_pr(periodo)

    def listar_pr(self):
        return self.db.listar_pr()

    # PV
    def buscar_pmpv_mensal(self, periodo: str):
        return self.db.buscar_pmpv_mensal(periodo)

    def buscar_pv(self, periodo: str):
        return self.db.buscar_pv(periodo)

    def salvar_pv(self, periodo: str, pmpv: float, pr: float, pv: float):
        return self.db.salvar_pv(periodo, pmpv, pr, pv)

    def salvar_pv_lote(self, periodos, pmpv: float, pr: float, pv: float):
        return self.db.salvar_pv_lote(periodos, pmpv, pr, pv)

    def listar_pv(self):
        return self.db.listar_pv()

    def listar_pv_trimestres(self):
        return self.db.listar_pv_trimestres()

    def fechar(self):
        self.db.fechar()

