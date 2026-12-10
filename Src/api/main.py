"""Backend FastAPI sobre Src/Services — ver docs/SPEC_BACKEND_FASTAPI.md.

Rodar localmente (a partir da raiz do repo `plataforma-conta-grafica`):
    uvicorn Src.api.main:app --reload --port 8080

O front (Front_end/) espera VITE_API_URL apontando para esta base + "/api"
(default hoje: http://localhost:8080/api).
"""
from __future__ import annotations

import logging
import os

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

import Src.composicao  # noqa: F401  (liga o banco ao repositório do ciclo)
from Src.api.auth import jwt_secret_definido
from Src.api.perfis import controle_de_acesso
from Src.api.errors import instalar_captura_de_erro_inesperado, registrar_exception_handlers
from Src.api.routers import auth as auth_router, auditoria, cgf, conciliacao, config, cascata, ciclo, dashboard, excel_final, nota_tecnica, periodos, pmpv, pr, projetos, pv, relatorio_trimestral, ret, rpv, scg, sr, tarifa, trilha, usuarios

# /docs e /openapi.json mostram o mapa de todas as rotas: só ligados com API_DOCS=1 (no local, ver README).
_docs = os.environ.get("API_DOCS", "0").strip() == "1"

app = FastAPI(
    title="Plataforma Conta Gráfica — API",
    description="Backend FastAPI sobre Src/Services (fonte única dos cálculos).",
    version="0.1.0",
    docs_url="/docs" if _docs else None,
    redoc_url="/redoc" if _docs else None,
    openapi_url="/openapi.json" if _docs else None,
)

if os.environ.get("PLATAFORMA_DB") and not jwt_secret_definido():
    logging.getLogger(__name__).warning(
        "JWT_SECRET não definido: o segredo do login fica guardado no banco, e quem tiver um backup do banco "
        "consegue forjar acessos. Defina JWT_SECRET nas variáveis do servidor (docs/specs/SPEC_SEGURANCA.md, S7).")

_origins = os.environ.get(
    "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
).split(",")

instalar_captura_de_erro_inesperado(app)  # antes do CORS: fica por dentro dele
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

registrar_exception_handlers(app)

# Tudo exige login, exceto /api/auth/* e /api/health.
# `controle_de_acesso` depende de `usuario_atual` (exige login) e confere o perfil quando PERFIS_ATIVOS=1.
_protegido = [Depends(controle_de_acesso)]
app.include_router(auth_router.router, prefix="/api")

app.include_router(pmpv.router, prefix="/api", dependencies=_protegido)
app.include_router(scg.router, prefix="/api", dependencies=_protegido)
app.include_router(pr.router, prefix="/api", dependencies=_protegido)
app.include_router(pv.router, prefix="/api", dependencies=_protegido)
app.include_router(cascata.router, prefix="/api", dependencies=_protegido)
app.include_router(ciclo.router, prefix="/api", dependencies=_protegido)
app.include_router(rpv.router, prefix="/api", dependencies=_protegido)
app.include_router(sr.router, prefix="/api", dependencies=_protegido)
app.include_router(dashboard.router, prefix="/api", dependencies=_protegido)
app.include_router(config.router, prefix="/api", dependencies=_protegido)
app.include_router(cgf.router, prefix="/api", dependencies=_protegido)
app.include_router(auditoria.router, prefix="/api", dependencies=_protegido)
app.include_router(ret.router, prefix="/api", dependencies=_protegido)
app.include_router(conciliacao.router, prefix="/api", dependencies=_protegido)
app.include_router(excel_final.router, prefix="/api", dependencies=_protegido)
app.include_router(nota_tecnica.router, prefix="/api", dependencies=_protegido)
app.include_router(relatorio_trimestral.router, prefix="/api", dependencies=_protegido)
app.include_router(periodos.router, prefix="/api", dependencies=_protegido)
app.include_router(trilha.router, prefix="/api", dependencies=_protegido)
app.include_router(tarifa.router, prefix="/api", dependencies=_protegido)
app.include_router(usuarios.router, prefix="/api", dependencies=_protegido)
app.include_router(projetos.router, prefix="/api", dependencies=_protegido)

@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}
