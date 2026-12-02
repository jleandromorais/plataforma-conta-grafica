from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from Src.api import auth, limite_tentativas

router = APIRouter(prefix="/auth", tags=["Autenticação"])


class CadastroIn(BaseModel):
    nome: str
    email: str
    senha: str
    confirmar_senha: str


class LoginIn(BaseModel):
    email: str
    senha: str


class UsuarioOut(BaseModel):
    id: int
    nome: str
    email: str
    perfis: list[str] = []            # consulta, operador, aprovador, analista, administrador
    perfis_ativos: bool = False       # PERFIS_ATIVOS=1: a matriz de perfis está valendo


class SessaoOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    usuario: UsuarioOut


def _ip(request: Request) -> str:
    return request.client.host if request.client else "?"


@router.get("/cadastro-aberto")
def cadastro_esta_aberto() -> dict:
    """Público: a tela de login só mostra "Criar conta" quando o cadastro está aberto."""
    return {"aberto": auth.cadastro_aberto()}


@router.post("/cadastro", response_model=SessaoOut, status_code=201)
def cadastrar(payload: CadastroIn, request: Request) -> SessaoOut:
    if not auth.cadastro_aberto():
        raise HTTPException(403, "O cadastro de novos usuários está desativado. Peça a um administrador para criar sua conta.")
    limite_tentativas.conferir_e_registrar_cadastro(_ip(request))
    usuario = auth.criar_usuario(
        payload.nome, payload.email, payload.senha, payload.confirmar_senha
    )
    return SessaoOut(access_token=auth.criar_token(usuario),
                     usuario=UsuarioOut(**usuario, perfis_ativos=auth.perfis_ativos()))


@router.post("/login", response_model=SessaoOut)
def entrar(payload: LoginIn, request: Request) -> SessaoOut:
    ip = _ip(request)
    limite_tentativas.conferir_login(payload.email, ip)
    usuario = auth.autenticar(payload.email, payload.senha)
    if not usuario:
        limite_tentativas.registrar_erro_de_login(payload.email, ip)
        raise HTTPException(401, "E-mail ou senha incorretos. Confira os dois e tente de novo.")
    limite_tentativas.registrar_acerto_de_login(payload.email)
    return SessaoOut(access_token=auth.criar_token(usuario),
                     usuario=UsuarioOut(**usuario, perfis_ativos=auth.perfis_ativos()))


@router.get("/me", response_model=UsuarioOut)
def eu(usuario: dict = Depends(auth.usuario_atual)) -> UsuarioOut:
    return UsuarioOut(**usuario, perfis_ativos=auth.perfis_ativos())
