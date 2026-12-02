"""PR e PV da cascata SR → PR → PV (prévia e gravação).

O PR de um trimestre do ciclo (Quadro 7 da NT) é
    PR = ROUND((Σ SCG × (1 + SELIC acumulada) + Σ SR com SELIC) / Σ VP; 4)
e o PV (Quadro 8) é PMPV + PR. O SCG e o SR são os do trimestre civil que termina 2 meses antes do 1º
mês do PR (PR Nov–Jan/2027 usa Jul–Set/2026); o VP é o dos 3 meses do próprio PR. O SR de cada mês do
trimestre civil usa o PR do trimestre da tarifa do PRÓPRIO mês (não o de 3 meses antes).

Salvar o SCG de um mês ou o SR de um trimestre NÃO grava o PR nem o PV sozinho. A API devolve só a
prévia (o valor de hoje ao lado do novo, com `gravar=False`) e quem grava é o `POST /cascata/aplicar`,
depois da aprovação do analista (aí as funções daqui rodam com `gravar=True`). Se faltar algo (SCG de
algum mês, SR, VP ou PMPV), nada é gravado e o motivo volta em `pendencias`, igual ao que a tela do PR mostra.
"""
from __future__ import annotations

import logging

from Src.common.periodos import is_periodo_valido, normalizar_periodo, periodos_do_trimestre
from Src.application.use_cases.sr_use_cases import SRUseCases
from Src.infrastructure.repositories.sqlite_repositories import SqlitePRRepository
from Src.Services.tarifa import servicos_selic
from Src.Services.tarifa.servicos_pr import ServicosPR
from Src.Services.tarifa.servicos_pv import ServicosPV

logger = logging.getLogger(__name__)

_MESES = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]
# 1º mês do trimestre do ciclo → nome usado nas chaves do PR e do PV.
_FISCAIS = {"Nov": "Nov - Jan", "Fev": "Fev - Abr", "Mai": "Mai - Jul", "Ago": "Ago - Out"}


def meses_do_pr_do_civil(periodo: str) -> list[str]:
    """Os 3 meses do PR que usam o trimestre civil de `periodo`: o PR começa 2 meses
    depois do fim do trimestre civil. Jul/2026 (Jul–Set) → Nov/2026, Dez/2026, Jan/2027.
    Inverso de `servicos_pr.meses_apurados_do_pr`."""
    mes, ano = periodo.strip().split("/")
    indice = _MESES.index(mes.capitalize())
    fim_do_civil = int(ano) * 12 + indice - indice % 3 + 2
    return [f"{_MESES[(fim_do_civil + k) % 12]}/{(fim_do_civil + k) // 12}" for k in (2, 3, 4)]


def _trimestre_do_ciclo(periodo: str) -> tuple[str, int]:
    """Mês → (rótulo do trimestre do ciclo, ano do 1º mês), a chave do PV.
    Jan/2027 → ("Nov - Jan", 2026); Dez/2026 → ("Nov - Jan", 2026); Abr/2026 → ("Fev - Abr", 2026)."""
    mes, ano = periodo.strip().split("/")
    indice = _MESES.index(mes.capitalize())
    # Recua até o 1º mês do trimestre do ciclo (Nov, Fev, Mai ou Ago).
    inicio = int(ano) * 12 + indice - (indice - 1) % 3
    return _FISCAIS[_MESES[inicio % 12]], inicio // 12


def _gravar_pv(repo, label: str, ano_pv: int, pr: float | None = None, gravar: bool = True) -> dict:
    """Regrava o PV (PMPV + PR) de um trimestre do ciclo. `pr` None = usa o PR SALVO.
    Devolve {trimestre, atualizado, pv_antes, pv, pendencias}; com pendência nada é gravado.
    Com `gravar=False` só calcula: `pv` traz o valor novo e `atualizado` fica False (prévia da cascata)."""
    servico_pv = ServicosPV(repo)
    trimestre = servico_pv.buscar_trimestre(label, ano_pv)
    periodos = trimestre["periodos"]
    resultado = {"trimestre": trimestre["chave"], "atualizado": False,
                 "pv_antes": trimestre["salvo"]["pv"] if trimestre["salvo"] else None,
                 "pv": None, "pendencias": []}
    if pr is None:
        # Chave do PR: ano do ÚLTIMO mês ("Nov - Jan/2027"), como a tela PR.
        chave_pr = f"{label}/{periodos[-1].split('/')[1]}"
        linha = repo.buscar_pr(chave_pr)
        if not linha or linha.get("pr") is None:
            resultado["pendencias"].append(
                f"PV não atualizado: falta o PR salvo de {chave_pr} ({periodos[0]} a {periodos[-1]}).")
        else:
            pr = float(linha["pr"])
    if not trimestre["pmpv"]:
        resultado["pendencias"].append(f"PV não atualizado: falta o PMPV de {periodos[0]}.")
    if resultado["pendencias"]:
        return resultado
    if not gravar:
        resultado["pv"] = servico_pv.calcular_pv(trimestre["pmpv"], pr)
        return resultado
    resultado["pv"] = servico_pv.salvar_trimestre(label, ano_pv, trimestre["pmpv"], pr)["pv"]
    resultado["atualizado"] = True
    return resultado


def atualizar_do_mes(periodo: str, repo: SqlitePRRepository | None = None, gravar: bool = True,
                     sr_linhas: list[dict] | None = None, com_pv: bool = True) -> dict:
    """Recalcula e grava o PR e o PV que dependem do trimestre civil de `periodo`.

    Devolve {meses_pr, atualizado, pr_antes, pr, pv_antes, pv, pendencias}.
    `atualizado` False = nada gravado (ver `pendencias`).

    Com `gravar=False` só calcula: `pr` e `pv` trazem os valores novos, nada é escrito.
    `sr_linhas` (só para a prévia) são as linhas do SR novo, ainda não gravado: o PR é calculado com elas.
    `com_pv=False` para no PR (aprovação por etapa): o PV não é calculado nem gravado.
    PR salvo com origem "manual" (digitado pelo analista) NUNCA é regravado: `pr` é o manual,
    `pr_manual` vem True e `avisos` explica; o PV segue com ele. Só o DELETE /pr/manual volta ao automático."""
    meses_pr = meses_do_pr_do_civil(periodo)
    label = _FISCAIS[meses_pr[0].split("/")[0]]
    proprio = repo is None
    repo = repo or SqlitePRRepository()
    try:
        servico_pr = ServicosPR(repo)
        # Mesmas chaves das telas: o PR usa o ano do último mês ("Nov - Jan/2027"),
        # o PV o do 1º mês ("Nov - Jan/2026"), como o PMPV.
        chave_pr = f"{label}/{meses_pr[-1].split('/')[1]}"
        antes = repo.buscar_pr(chave_pr)
        if antes and (antes.get("origem") or "") == "manual" and antes.get("pr") is not None:
            # PR digitado pelo analista: a cascata NUNCA o regrava. O PV segue com ele.
            pr = float(antes["pr"])
            motivo = (antes.get("motivo") or "").strip()
            resultado = {"meses_pr": meses_pr, "atualizado": True, "pr_antes": pr, "pr": pr,
                         "pv_antes": None, "pv": None, "pendencias": [], "pr_manual": True,
                         "avisos": [f"PR de {chave_pr} foi informado à mão ({motivo or 'sem motivo'}) e foi mantido; "
                                    "para voltar ao automático use 'Voltar ao automático' na tela SR."]}
        else:
            apuracao = servico_pr.apurar_trimestre(meses_pr, sr_linhas=sr_linhas) if sr_linhas is not None \
                else servico_pr.apurar_trimestre(meses_pr)
            resultado = {"meses_pr": meses_pr, "atualizado": False, "pr_antes": None, "pr": None,
                         "pv_antes": None, "pv": None, "pendencias": list(apuracao["pendencias"]),
                         "pr_manual": False, "avisos": []}
            if resultado["pendencias"]:
                return resultado
            resultado["pr_antes"] = float(antes["pr"]) if antes and antes.get("pr") is not None else None
            if gravar:
                pr = servico_pr.salvar_valores(chave_pr, apuracao["scg_selic"], apuracao["sr"], apuracao["vp"])
                resultado.update(atualizado=True, pr=pr)
            else:
                pr = apuracao["pr"]  # mesma conta, já arredondada em 4 casas por `apurar_pr_nt`
                resultado.update(pr=pr)

        if not com_pv:
            return resultado
        # PV do mesmo trimestre, com o PR (gravado ou, na prévia, calculado).
        pv = _gravar_pv(repo, label, int(meses_pr[0].split("/")[1]), pr, gravar=gravar)
        resultado.update(pv_antes=pv["pv_antes"], pv=pv["pv"])
        resultado["pendencias"].extend(pv["pendencias"])
        return resultado
    finally:
        if proprio:
            repo.fechar()


def atualizar_sem_falhar(periodo: str) -> dict:
    """Como `atualizar_do_mes`, mas um problema no PR não desfaz o SCG/SR já salvo:
    vira pendência para a tela mostrar."""
    try:
        return atualizar_do_mes(periodo)
    except Exception as exc:  # noqa: BLE001 — o salvamento principal já aconteceu
        logger.exception("PR automático falhou para %s", periodo)
        motivo = str(exc) if isinstance(exc, ValueError) else "erro inesperado (veja o log da API)"
        return {"meses_pr": [], "atualizado": False, "pr_antes": None, "pr": None, "pv_antes": None, "pv": None,
                "pendencias": [f"Não foi possível atualizar o PR e o PV: {motivo}. Salve pela tela do PR."]}


def meses_do_trimestre_civil(periodo: str) -> list[str]:
    """Os 3 meses do trimestre civil de `periodo`: Ago/2026 → Jul/2026, Ago/2026, Set/2026."""
    mes, ano = periodo.strip().split("/")
    inicio = _MESES.index(mes.capitalize())
    inicio -= inicio % 3
    return [f"{_MESES[inicio + k]}/{ano}" for k in range(3)]


# Colunas que o `SRUseCases.salvar_trimestre` grava (a proposta traz mais coisas, só para a tela).
_CAMPOS_SR = ("mes", "vp", "vf", "pr", "selic_mensal", "diferenca", "sr_parcela", "sr_selic", "sr_anterior", "total")


def atualizar_sr_do_mes(periodo: str, gravar: bool = True) -> dict:
    """Recalcula e grava o SR do trimestre civil de `periodo`, pela regra de sempre: a mesma
    proposta da tela SR (VP do PMPV, VF do CGF, PR do trimestre fiscal do próprio mês, SELIC do BC).

    Devolve {trimestre, atualizado, sr_antes, sr, linhas, pendencias}. Se faltar algo (VP, CGF, PR
    do mês ou SELIC), NADA é gravado e o motivo vem em `pendencias`: a falta nunca vira zero.

    Ao gravar, usa `salvar_trimestre_conferido`: a mesma recusa do "Salvar" da tela SR (PR, VP ou SELIC
    zerados). Com `gravar=False` só calcula: `sr` é o valor novo, `atualizado` fica False e `linhas`
    traz {mes, selic_mensal, sr_selic} de cada mês, para a prévia do PR usar o SR novo."""
    labels = meses_do_trimestre_civil(periodo)
    resultado = {"trimestre": f"{labels[0]}_{labels[-1]}", "atualizado": False,
                 "sr_antes": None, "sr": None, "linhas": [], "pendencias": []}
    with SRUseCases() as uc:
        gravados = uc.buscar_trimestre(labels)
        if gravados:
            resultado["sr_antes"] = sum(float(g.get("sr_selic") or 0.0) for g in gravados)
        proposta = uc.propor_trimestre(labels, buscar=servicos_selic.buscar_bcb)
        if not proposta["pode_gravar"]:
            resultado["pendencias"] = [f"SR de {labels[0]} a {labels[-1]} não atualizado: {b}"
                                       for b in proposta["bloqueios"]]
            return resultado
        linhas = [{c: linha[c] for c in _CAMPOS_SR} for linha in proposta["linhas"]]
        resultado["linhas"] = [{"mes": l["mes"], "selic_mensal": l["selic_mensal"], "sr_selic": l["sr_selic"]}
                               for l in linhas]
        if not gravar:
            resultado["sr"] = sum(l["sr_selic"] for l in linhas)
            return resultado
        try:
            # mesma referência da tela SR (último mês do trimestre)
            resultado["sr"] = uc.salvar_trimestre_conferido(labels, labels[-1], linhas)
        except ValueError as exc:  # recusa do conferido (PR, VP ou SELIC zerados): nada foi gravado
            motivos = [l.lstrip("- ") for l in str(exc).splitlines()[1:] if l.strip()] or [str(exc)]
            resultado["pendencias"] = [f"SR de {labels[0]} a {labels[-1]} não atualizado: {m}" for m in motivos]
            return resultado
        resultado["atualizado"] = True
    return resultado


def atualizar_sr_sem_falhar(periodo: str) -> dict:
    """Como `atualizar_sr_do_mes`, mas um problema no SR vira pendência (o SCG já foi salvo)."""
    try:
        return atualizar_sr_do_mes(periodo)
    except Exception as exc:  # noqa: BLE001 — o salvamento principal já aconteceu
        logger.exception("SR automático falhou para %s", periodo)
        motivo = str(exc) if isinstance(exc, ValueError) else "erro inesperado (veja o log da API)"
        try:
            labels = meses_do_trimestre_civil(periodo)
            trimestre = f"{labels[0]}_{labels[-1]}"
        except (ValueError, IndexError):
            trimestre = ""
        return {"trimestre": trimestre, "atualizado": False, "sr_antes": None, "sr": None,
                "pendencias": [f"Não foi possível atualizar o SR: {motivo}. Salve pela tela do SR."]}


def atualizar_sr_e_pr_sem_falhar(periodo: str) -> dict:
    """SR do trimestre civil de `periodo` e, em seguida, o PR e o PV que o usam.

    O SR vem primeiro porque o PR lê o SR salvo. Se o SR não pôde ser recalculado, o motivo
    entra nas `pendencias` e o PR segue com o SR que já estava salvo (se não houver, ele mesmo
    avisa). O resultado é o do PR, com o do SR em `sr_automatico`."""
    sr = atualizar_sr_sem_falhar(periodo)
    resultado = atualizar_sem_falhar(periodo)
    resultado["sr_automatico"] = sr
    resultado["pendencias"] = sr["pendencias"] + list(resultado.get("pendencias", []))
    return resultado


def atualizar_dos_meses(periodos: list[str]) -> list[dict]:
    """SR, PR e PV depois de salvar Auditoria, CGF, RET ou RP de `periodos`.

    Esses módulos mudam o SCG da consolidação, e o SR e o PR saem dele: sem isto, o que está
    gravado fica velho até alguém salvar o SCG ou o SR de novo. Meses do mesmo
    trimestre civil valem uma atualização só; período inválido é ignorado (o próprio
    "salvar" já recusa). Nunca levanta erro: o que não deu vira pendência na resposta."""
    por_trimestre: dict[str, str] = {}
    for periodo in periodos:
        if not periodo or not is_periodo_valido(periodo):
            continue
        canonico = normalizar_periodo(periodo)
        por_trimestre.setdefault(meses_do_pr_do_civil(canonico)[0], canonico)
    return [atualizar_sr_e_pr_sem_falhar(p) for p in por_trimestre.values()]


def atualizar_pv(periodos: list[str], repo: SqlitePRRepository | None = None) -> list[dict]:
    """Regrava o PV de cada trimestre do ciclo que contém algum dos `periodos`,
    usando o PR salvo. Chamado ao salvar o PMPV (ou o PR)."""
    trimestres: list[tuple[str, int]] = []
    for periodo in periodos:
        t = _trimestre_do_ciclo(periodo)
        if t not in trimestres:  # 3 meses do mesmo trimestre → 1 gravação só
            trimestres.append(t)
    proprio = repo is None
    repo = repo or SqlitePRRepository()
    try:
        return [_gravar_pv(repo, label, ano) for label, ano in trimestres]
    finally:
        if proprio:
            repo.fechar()


def atualizar_pv_sem_falhar(periodos: list[str]) -> list[dict]:
    """Como `atualizar_pv`, mas um problema não desfaz o PMPV/PR já salvo: vira pendência."""
    try:
        return atualizar_pv(periodos)
    except Exception as exc:  # noqa: BLE001 — o salvamento principal já aconteceu
        logger.exception("PV automático falhou para %s", periodos)
        motivo = str(exc) if isinstance(exc, ValueError) else "erro inesperado (veja o log da API)"
        return [{"trimestre": "", "atualizado": False, "pv_antes": None, "pv": None,
                 "pendencias": [f"Não foi possível atualizar o PV de {', '.join(periodos)}: {motivo}. "
                                "Salve pela tela do PV."]}]


def atualizar_pv_do_pr(chave_pr: str) -> dict | None:
    """Chave do PR ("Nov - Jan/2027", ano do último mês) → regrava o PV desse trimestre.
    Chave que não é de trimestre do ciclo (ex.: "Jan/2026", formato antigo) → None."""
    label, _, ano = chave_pr.strip().rpartition("/")
    if label not in _FISCAIS.values() or not ano.isdigit():
        return None
    ano_pv = int(ano) - 1 if label == "Nov - Jan" else int(ano)  # o PV usa o ano do 1º mês
    return atualizar_pv_sem_falhar(periodos_do_trimestre(label, ano_pv))[0]
