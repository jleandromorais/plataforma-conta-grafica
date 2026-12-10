"""Adaptador SQLite da porta `CicloRepository` (Src/domain/ports/ciclo.py)."""
from __future__ import annotations

from Src.Database.database import DatabasePMPV

# Métodos da porta que só repassam para o DatabasePMPV, sem mudar nada.
_METODOS = (
    "buscar_consolidacao", "buscar_pmpv_mensal",
    "salvar_cgf_resumo", "buscar_cgf_resumo", "listar_cgf_resumos",
    "salvar_ret_itens", "listar_ret_itens", "listar_periodos_ret",
    "salvar_concilia_itens", "listar_concilia_itens", "remover_item_do_periodo",
    "salvar_auditoria_itens", "incluir_auditoria_item", "listar_auditoria_itens", "listar_periodos_auditoria",
    "listar_pendencias_auditoria", "remover_pendencias_auditoria", "substituir_pendencias_auditoria",
)


class SqliteCicloRepository:
    def __init__(self, db: DatabasePMPV | None = None):
        self.db = db or DatabasePMPV()

    def __enter__(self) -> "SqliteCicloRepository":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        return self.db.__exit__(exc_type, exc_val, exc_tb)


def _repassa(nome: str):
    def metodo(self, *args, **kwargs):
        return getattr(self.db, nome)(*args, **kwargs)

    metodo.__name__ = nome
    return metodo


for _nome in _METODOS:
    setattr(SqliteCicloRepository, _nome, _repassa(_nome))
