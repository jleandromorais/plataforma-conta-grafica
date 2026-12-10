"""A porta do ciclo e o adaptador SQLite precisam andar juntos."""
from __future__ import annotations

import pytest

from Src.Database.database import DatabasePMPV
from Src.domain.ports import ciclo
from Src.infrastructure.repositories.sqlite_ciclo_repository import SqliteCicloRepository


def _metodos_da_porta() -> set[str]:
    return {n for n in vars(ciclo.CicloRepository) if not n.startswith("_")}


def test_adaptador_cobre_todos_os_metodos_da_porta():
    faltando = [m for m in _metodos_da_porta() if m not in vars(SqliteCicloRepository)]
    assert faltando == []


def test_todo_metodo_repassado_existe_no_banco():
    sem_banco = [m for m in _metodos_da_porta() if not hasattr(DatabasePMPV, m)]
    assert sem_banco == []


def test_abrir_ciclo_usa_o_banco_do_ambiente(tmp_path, monkeypatch):
    banco = tmp_path / "ciclo.db"
    with DatabasePMPV(db_path=str(banco)):
        pass
    monkeypatch.setenv("PLATAFORMA_DB", str(banco))
    with ciclo.abrir_ciclo() as repo:
        assert repo.listar_ret_itens("Jan/2026") == []


def test_sem_registro_avisa_com_clareza(monkeypatch):
    monkeypatch.setattr(ciclo, "_fabrica", None)
    with pytest.raises(RuntimeError, match="Src.composicao"):
        ciclo.abrir_ciclo()
