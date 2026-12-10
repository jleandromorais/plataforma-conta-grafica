"""Raiz de composição: o único lugar que liga as portas do miolo aos adaptadores reais.

Importar este módulo registra o banco SQLite como repositório do ciclo. A API importa na partida
(Src/api/main.py) e os testes em tests/conftest.py.
"""
from __future__ import annotations

from Src.domain.ports.ciclo import registrar_repositorio_do_ciclo
from Src.infrastructure.repositories.sqlite_ciclo_repository import SqliteCicloRepository

registrar_repositorio_do_ciclo(SqliteCicloRepository)
