"""Recebimento de PASTAS enviadas pelo navegador (Auditoria, RET, Conciliação).

O navegador manda cada arquivo com o caminho relativo no nome
("EMPRESA/sub/arquivo.xml"); também aceita um .zip com a mesma estrutura.
As regras de vários módulos dependem dos nomes das pastas (empresa, EAT/EC,
devolução, mês), por isso a estrutura é recriada fielmente.
"""
from __future__ import annotations

import shutil
import tempfile
import zipfile
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
from typing import Iterator

from starlette.datastructures import UploadFile

MAX_ARQUIVOS = 20_000  # uma pasta de notas passa fácil do padrão do servidor (1.000)

# Limites contra envio que enche o disco (SPEC_SEGURANCA S6). Uma pasta de notas de um mês tem dezenas de MB.
MAX_BYTES_ENVIO = 2 * 1024**3        # tudo o que um envio grava (arquivos soltos + conteúdo dos .zip)
MAX_BYTES_POR_ARQUIVO = 200 * 1024**2
MAX_TAXA_COMPRESSAO = 100            # arquivo do .zip que cresce mais que 100× ao abrir (zip-bomba)
_TAXA_SO_ACIMA_DE = 10 * 1024**2     # arquivos pequenos podem comprimir muito sem perigo


def _grande_demais(o_que: str) -> ValueError:
    return ValueError(f"{o_que} Envie só a pasta do mês (XML e PDF das notas); se ela for mesmo tão grande, "
                      "divida em partes.")


def _conferir_zip(z: zipfile.ZipFile, ja_gravado: int) -> None:
    """Recusa o .zip ANTES de abrir qualquer arquivo, pelos tamanhos que ele declara (o Python não deixa
    um arquivo do zip passar do tamanho declarado ao ler)."""
    total = ja_gravado
    for info in z.infolist():
        if info.is_dir():
            continue
        if info.file_size > MAX_BYTES_POR_ARQUIVO:
            raise _grande_demais(f"O arquivo “{PurePosixPath(info.filename).name}” do .zip tem mais de "
                                 f"{MAX_BYTES_POR_ARQUIVO // 1024**2} MB.")
        if info.file_size > _TAXA_SO_ACIMA_DE and info.file_size > MAX_TAXA_COMPRESSAO * max(info.compress_size, 1):
            raise ValueError("O .zip enviado tem um arquivo que cresce demais ao abrir e foi recusado por segurança. "
                             "Compacte a pasta de novo ou envie a pasta sem compactar.")
        total += info.file_size
        if total > MAX_BYTES_ENVIO:
            raise _grande_demais(f"O envio passa de {MAX_BYTES_ENVIO // 1024**3} GB depois de abrir o .zip.")


def caminho_seguro(nome: str) -> PurePosixPath | None:
    """Caminho relativo sem '..' nem raiz/unidade (evita escrever fora da pasta)."""
    partes = [p for p in PurePosixPath(nome.replace("\\", "/")).parts if p not in ("", ".", "/")]
    if not partes or any(p == ".." or p.endswith(":") for p in partes):
        return None
    return PurePosixPath(*partes)


def gravar_envio(form, destino: Path, extensoes: set[str], campo: str = "arquivos") -> int:
    """Grava em `destino` os arquivos de `campo` com as extensões aceitas
    (e o conteúdo de .zip), mantendo as subpastas. Retorna quantos gravou.
    Passou dos limites (MAX_BYTES_*): ValueError (422); quem chama apaga a pasta temporária."""
    gravados = 0
    bytes_gravados = 0
    for nome_campo, valor in form.multi_items():
        if nome_campo != campo or not isinstance(valor, UploadFile):
            continue
        rel = caminho_seguro(valor.filename or "")
        if rel is None:
            continue
        tamanho = valor.size or 0
        if rel.suffix.lower() == ".zip":
            if bytes_gravados + tamanho > MAX_BYTES_ENVIO:
                raise _grande_demais(f"O envio passa de {MAX_BYTES_ENVIO // 1024**3} GB.")
            caminho_zip = destino / "__envio.zip"
            with caminho_zip.open("wb") as f:
                shutil.copyfileobj(valor.file, f)
            try:
                with zipfile.ZipFile(caminho_zip) as z:
                    _conferir_zip(z, bytes_gravados)
                    for info in z.infolist():
                        rel_z = caminho_seguro(info.filename)
                        if info.is_dir() or rel_z is None or rel_z.suffix.lower() not in extensoes:
                            continue
                        alvo = destino.joinpath(*rel_z.parts)
                        alvo.parent.mkdir(parents=True, exist_ok=True)
                        with z.open(info) as src, alvo.open("wb") as dst:
                            shutil.copyfileobj(src, dst)
                        bytes_gravados += info.file_size
                        gravados += 1
            except zipfile.BadZipFile:
                raise ValueError(f"O arquivo “{rel.name}” não é um .zip válido (pode estar corrompido). "
                                 "Compacte a pasta de novo ou envie a pasta sem compactar.")
            finally:
                caminho_zip.unlink(missing_ok=True)
            continue
        if rel.suffix.lower() not in extensoes:
            continue
        if tamanho > MAX_BYTES_POR_ARQUIVO:
            raise _grande_demais(f"O arquivo “{rel.name}” tem mais de {MAX_BYTES_POR_ARQUIVO // 1024**2} MB.")
        bytes_gravados += tamanho
        if bytes_gravados > MAX_BYTES_ENVIO:
            raise _grande_demais(f"O envio passa de {MAX_BYTES_ENVIO // 1024**3} GB.")
        alvo = destino.joinpath(*rel.parts)
        alvo.parent.mkdir(parents=True, exist_ok=True)
        with alvo.open("wb") as f:
            shutil.copyfileobj(valor.file, f)
        gravados += 1
    return gravados


@contextmanager
def pasta_de_download(prefixo: str) -> Iterator[Path]:
    """Pasta temporária de um arquivo para baixar. Deu certo: fica, e o FileResponse a apaga depois de enviar
    (BackgroundTask). Deu erro ao gerar: é apagada aqui, para não acumular lixo no disco do servidor."""
    tmp = Path(tempfile.mkdtemp(prefix=prefixo))
    try:
        yield tmp
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise


def descer_pasta_unica(pasta: Path) -> Path:
    """Se tudo veio dentro de uma única pasta (ex.: o zip da pasta pai), desce nela."""
    atual = pasta
    while True:
        filhos = list(atual.iterdir())
        if len(filhos) == 1 and filhos[0].is_dir() and any(c.is_dir() for c in filhos[0].iterdir()):
            atual = filhos[0]
        else:
            return atual


def gravar_arquivo(form, campo: str, pasta: Path, nome_base: str) -> Path | None:
    """Grava um arquivo avulso do formulário (ex.: a planilha de comparação)."""
    up = form.get(campo)
    if not isinstance(up, UploadFile) or not up.filename:
        return None
    if (up.size or 0) > MAX_BYTES_POR_ARQUIVO:
        raise ValueError(f"A planilha “{Path(up.filename).name}” tem mais de {MAX_BYTES_POR_ARQUIVO // 1024**2} MB. "
                         "Confira se escolheu o arquivo certo.")
    destino = pasta / (nome_base + (Path(up.filename).suffix.lower() or ".xlsx"))
    with destino.open("wb") as f:
        shutil.copyfileobj(up.file, f)
    return destino
