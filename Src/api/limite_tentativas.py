"""Limite de tentativas de login e cadastro (SPEC_SEGURANCA S5).

Em memória: o servidor roda uma instância só (Railway). Se um dia rodar mais de uma, isto precisa ir para o
banco ou para um Redis. Conta por e-mail e por IP, porque o IP sozinho pode ser forjado pelo cabeçalho
X-Forwarded-For e o e-mail sozinho deixaria um robô testar muitos e-mails.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException

JANELA_LOGIN = 15 * 60
ERROS_POR_EMAIL = 5
ERROS_POR_IP = 30
JANELA_CADASTRO = 60 * 60
CADASTROS_POR_IP = 3

_MENSAGEM = "Muitas tentativas seguidas. Por segurança, espere alguns minutos e tente de novo."

_trava = threading.Lock()
_registros: dict[str, deque[float]] = defaultdict(deque)


def _recentes(chave: str, janela: int, agora: float) -> deque[float]:
    fila = _registros[chave]
    while fila and agora - fila[0] > janela:
        fila.popleft()
    return fila


def _bloquear_se_passou(chaves_limites: list[tuple[str, int, int]]) -> None:
    agora = time.monotonic()
    with _trava:
        if any(len(_recentes(chave, janela, agora)) >= limite for chave, janela, limite in chaves_limites):
            raise HTTPException(429, _MENSAGEM)


def conferir_login(email: str, ip: str) -> None:
    """Antes de conferir a senha: recusa (429) quem já errou demais na janela."""
    _bloquear_se_passou([(f"login:email:{email.strip().lower()}", JANELA_LOGIN, ERROS_POR_EMAIL),
                         (f"login:ip:{ip}", JANELA_LOGIN, ERROS_POR_IP)])


def registrar_erro_de_login(email: str, ip: str) -> None:
    agora = time.monotonic()
    with _trava:
        _registros[f"login:email:{email.strip().lower()}"].append(agora)
        _registros[f"login:ip:{ip}"].append(agora)


def registrar_acerto_de_login(email: str) -> None:
    """Acertar a senha zera os erros do e-mail (os do IP continuam contando)."""
    with _trava:
        _registros.pop(f"login:email:{email.strip().lower()}", None)


def conferir_e_registrar_cadastro(ip: str) -> None:
    chave = f"cadastro:ip:{ip}"
    _bloquear_se_passou([(chave, JANELA_CADASTRO, CADASTROS_POR_IP)])
    with _trava:
        _registros[chave].append(time.monotonic())


def zerar() -> None:
    """Só para os testes."""
    with _trava:
        _registros.clear()
