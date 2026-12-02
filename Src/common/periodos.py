from __future__ import annotations

import re
import unicodedata


_MESES = {
    "jan": "Jan",
    "janeiro": "Jan",
    "fev": "Fev",
    "fevereiro": "Fev",
    "mar": "Mar",
    "marco": "Mar",
    "abril": "Abr",
    "abr": "Abr",
    "mai": "Mai",
    "maio": "Mai",
    "jun": "Jun",
    "junho": "Jun",
    "jul": "Jul",
    "julho": "Jul",
    "ago": "Ago",
    "agosto": "Ago",
    "set": "Set",
    "setembro": "Set",
    "out": "Out",
    "outubro": "Out",
    "nov": "Nov",
    "novembro": "Nov",
    "dez": "Dez",
    "dezembro": "Dez",
}

_MES_NUMERO = {
    1: "Jan",
    2: "Fev",
    3: "Mar",
    4: "Abr",
    5: "Mai",
    6: "Jun",
    7: "Jul",
    8: "Ago",
    9: "Set",
    10: "Out",
    11: "Nov",
    12: "Dez",
}

# Mapeamento abreviação → nome completo normalizado (sem acentos)
_ABREV_TO_FULL = {
    "jan": "janeiro",
    "fev": "fevereiro",
    "mar": "marco",
    "abr": "abril",
    "mai": "maio",
    "jun": "junho",
    "jul": "julho",
    "ago": "agosto",
    "set": "setembro",
    "out": "outubro",
    "nov": "novembro",
    "dez": "dezembro",
}


# Lista ordenada das 12 abreviações (usada em combos, validações, etc.)
MESES_ABREVS: list[str] = [
    "Jan", "Fev", "Mar", "Abr", "Mai", "Jun",
    "Jul", "Ago", "Set", "Out", "Nov", "Dez",
]

# Mapeamento EN abrev → PT abrev (para Excel com cabeçalhos em inglês)
_EN_TO_PT: dict[str, str] = {
    "Jan": "Jan", "Feb": "Fev", "Mar": "Mar", "Apr": "Abr",
    "May": "Mai", "Jun": "Jun", "Jul": "Jul", "Aug": "Ago",
    "Sep": "Set", "Oct": "Out", "Nov": "Nov", "Dec": "Dez",
}

# Nome ou abreviação do mês, em maiúsculas, → número (1–12). Usado para achar o
# mês no nome de pastas e arquivos ("JANEIRO 2026", "EAT fev26", "MARÇO").
MESES_POR_NOME: dict[str, int] = {
    "JANEIRO": 1, "JAN": 1, "FEVEREIRO": 2, "FEV": 2, "MARÇO": 3, "MARCO": 3, "MAR": 3,
    "ABRIL": 4, "ABR": 4, "MAIO": 5, "MAI": 5, "JUNHO": 6, "JUN": 6,
    "JULHO": 7, "JUL": 7, "AGOSTO": 8, "AGO": 8, "SETEMBRO": 9, "SET": 9,
    "OUTUBRO": 10, "OUT": 10, "NOVEMBRO": 11, "NOV": 11, "DEZEMBRO": 12, "DEZ": 12,
}


def sem_acento(texto: str) -> str:
    """Tira os acentos ("Março" → "Marco"), sem mudar maiúsculas e minúsculas."""
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")


def numero_para_abrev(numero: int) -> str:
    """Converte número de mês (1–12) para abreviação PT. Lança ValueError se inválido."""
    abrev = _MES_NUMERO.get(numero)
    if abrev is None:
        raise ValueError(f"O mês {numero} não existe: use um número de 1 a 12.")
    return abrev


def deslocar_periodo(periodo: str, meses: int) -> str:
    """Anda `meses` meses no calendário (negativo = para trás). Jan/2026, -3 → Out/2025."""
    mes, ano = normalizar_periodo(periodo).split("/")
    total = int(ano) * 12 + (abrev_para_numero(mes) - 1) + meses
    return f"{numero_para_abrev(total % 12 + 1)}/{total // 12}"


def trimestre_civil_do_periodo(periodo: str) -> list[str]:
    """Os 3 meses do trimestre CIVIL (Jan–Mar, Abr–Jun, Jul–Set, Out–Dez) que contém `periodo`.
    Mar/2025 → Jan/2025, Fev/2025, Mar/2025. Só depende do calendário, nunca do banco."""
    mes, ano = normalizar_periodo(periodo).split("/")
    primeiro = (abrev_para_numero(mes) - 1) // 3 * 3 + 1
    return [f"{numero_para_abrev(primeiro + i)}/{ano}" for i in range(3)]


def abrev_para_numero(abrev: str) -> int:
    """Converte abreviação PT (ex: 'Jan') para número de mês (1–12). Lança ValueError se inválido."""
    try:
        return MESES_ABREVS.index(abrev.capitalize()[:3]) + 1
    except ValueError:
        raise ValueError(f"O mês “{abrev}” não foi reconhecido. Use Jan, Fev, Mar, Abr, Mai, Jun, Jul, Ago, Set, Out, Nov ou Dez.")


def en_para_pt(abrev_en: str) -> str:
    """Converte abreviação inglesa (ex: 'Feb') para PT (ex: 'Fev'). Retorna original se não encontrado."""
    return _EN_TO_PT.get(abrev_en.capitalize()[:3], abrev_en)


def _limpar_texto(valor: str | None) -> str:
    texto = "" if valor is None else str(valor).strip()
    texto = re.sub(r"\s+", " ", texto)
    return re.sub(r"\s*/\s*", "/", texto)


def _normalizar_token(texto: str) -> str:
    return re.sub(r"[^a-z0-9]", "", sem_acento(texto).lower())


_ANO_MIN = 2000
_ANO_MAX = 2099


def _normalizar_ano(ano: str) -> str:
    ano_limpo = str(ano).strip()
    if len(ano_limpo) == 2 and ano_limpo.isdigit():
        ano_limpo = f"20{ano_limpo}"
    if ano_limpo.isdigit() and not (_ANO_MIN <= int(ano_limpo) <= _ANO_MAX):
        raise ValueError(f"O ano {ano} está fora do intervalo aceito ({_ANO_MIN} a {_ANO_MAX}). Confira o ano digitado.")
    return ano_limpo


_ANO_COMPLETO = re.compile(r"\b(20\d{2})\b")
_MES_E_ANO_CURTO = re.compile(
    r"(?<![a-z])(?:jan|fev|mar|abr|mai|jun|jul|ago|set|out|nov|dez)[a-z]*[\s\-_.]*(\d{2})(?!\d)"
)


def ano_do_caminho(caminho: str) -> int | None:
    """Ano que o nome das pastas indica: o último de 4 dígitos ("out-2025") ou, na falta dele,
    o de 2 dígitos colado ao nome do mês ("10 out-25"). Sem ano no caminho devolve None:
    nunca chuta o ano de hoje (isso lia a pasta de 2025 como 2026)."""
    completos = _ANO_COMPLETO.findall(caminho)
    if completos:
        return int(completos[-1])
    curtos = _MES_E_ANO_CURTO.findall(sem_acento(caminho).lower())
    return 2000 + int(curtos[-1]) if curtos else None


def normalizar_periodo(periodo: str | None) -> str:
    texto = _limpar_texto(periodo)
    if not texto:
        return ""

    # Formato com separador: "jan/26", "jan/2026", "01/2026"
    match_mes = re.fullmatch(r"([A-Za-zÀ-ÿ]+|\d{1,2})/(\d{2}|\d{4})", texto)
    if match_mes:
        mes_bruto, ano_bruto = match_mes.groups()
        ano = _normalizar_ano(ano_bruto)
        if mes_bruto.isdigit():
            mes_nome = _MES_NUMERO.get(int(mes_bruto))
            if mes_nome:
                return f"{mes_nome}/{ano}"
        mes_nome = _MESES.get(_normalizar_token(mes_bruto))
        if mes_nome:
            return f"{mes_nome}/{ano}"

    match_trimestre = re.fullmatch(r"([Qq]\d)/(\d{2}|\d{4})", texto)
    if match_trimestre:
        trimestre, ano_bruto = match_trimestre.groups()
        return f"{trimestre.upper()}/{_normalizar_ano(ano_bruto)}"

    # Formato sem separador: "jan26", "jan2026", "janeiro26", "fev25"
    match_sem_sep = re.fullmatch(r"([A-Za-zÀ-ÿ]+)(\d{2}|\d{4})", texto)
    if match_sem_sep:
        mes_bruto, ano_bruto = match_sem_sep.groups()
        ano = _normalizar_ano(ano_bruto)
        mes_nome = _MESES.get(_normalizar_token(mes_bruto))
        if mes_nome:
            return f"{mes_nome}/{ano}"

    return texto


def variantes_periodo(periodo: str | None) -> tuple[str, ...]:
    texto = _limpar_texto(periodo)
    if not texto:
        return tuple()

    canonico = normalizar_periodo(texto)
    variantes: list[str] = []
    for candidato in (canonico, texto):
        if candidato and candidato not in variantes:
            variantes.append(candidato)

    match_mes = re.fullmatch(r"([A-Za-zÀ-ÿ]+)/(\d{4})", canonico)
    if match_mes:
        mes, ano = match_mes.groups()
        curto = f"{mes}/{ano[-2:]}"
        if curto not in variantes:
            variantes.append(curto)

    match_trimestre = re.fullmatch(r"([Qq]\d)/(\d{4})", canonico)
    if match_trimestre:
        trimestre, ano = match_trimestre.groups()
        curto = f"{trimestre.upper()}/{ano[-2:]}"
        if curto not in variantes:
            variantes.append(curto)

    return tuple(variantes)


_MES_ORDEM = {v.lower(): k for k, v in _MES_NUMERO.items()}


def periodo_sort_key(periodo: str) -> tuple[int, int]:
    """Retorna (ano, mes) para ordenação cronológica. Períodos inválidos vão para o final."""
    canonico = normalizar_periodo(periodo)
    m = re.fullmatch(r"([A-Za-z]+)/(\d{4})", canonico)
    if m:
        mes_str, ano_str = m.groups()
        mes_num = _MES_ORDEM.get(mes_str.lower(), 0)
        return (int(ano_str), mes_num)
    return (0, 0)


def ordenar_historico(linhas: list[dict], campo: str = "periodo") -> list[dict]:
    """Mais recente primeiro; períodos inválidos (ex.: "Teste2") no fim, com
    `periodo_valido=False` para a tela poder destacá-los."""
    for linha in linhas:
        linha["periodo_valido"] = is_periodo_valido(linha[campo])
    validos = sorted((l for l in linhas if l["periodo_valido"]), key=lambda l: periodo_sort_key(l[campo]), reverse=True)
    return validos + [l for l in linhas if not l["periodo_valido"]]


def is_periodo_valido(periodo: str) -> bool:
    """Retorna True se o período é um Mês/Ano válido (ex: Jan/2026)."""
    canonico = normalizar_periodo(periodo)
    return bool(re.fullmatch(r"[A-Za-z]{3}/\d{4}", canonico))


# ── Trimestres fiscais (PR / PV / PMPV) ──────────────────────────────────────
# Fonte única de verdade. Índices 0-based onde 0=Jan … 11=Dez.
# Nov (10) e Dez (11) pertencem ao ano anterior do trimestre fiscal.
TRIMESTRES_FISCAIS: dict[str, tuple[int, int, int]] = {
    "Nov - Jan": (10, 11, 0),
    "Fev - Abr": (1,  2,  3),
    "Mai - Jul": (4,  5,  6),
    "Ago - Out": (7,  8,  9),
}

# Lista ordenada de abreviaturas por trimestre fiscal (para Excel e agrupamentos)
TRIMESTRES_FISCAIS_ABREVS: list[tuple[str, list[str]]] = [
    ("Nov - Jan", ["Nov", "Dez", "Jan"]),
    ("Fev - Abr", ["Fev", "Mar", "Abr"]),
    ("Mai - Jul", ["Mai", "Jun", "Jul"]),
    ("Ago - Out", ["Ago", "Set", "Out"]),
]

# Trimestres civis (SCG / CGR / CGF / RET / RP / SR)
TRIMESTRES_CIVIS: dict[str, list[str]] = {
    "Jan - Mar": ["Jan", "Fev", "Mar"],
    "Abr - Jun": ["Abr", "Mai", "Jun"],
    "Jul - Set": ["Jul", "Ago", "Set"],
    "Out - Dez": ["Out", "Nov", "Dez"],
}


def labels_meses(meses: list[str], ano: int) -> list[str]:
    """['Nov','Dez','Jan'], 2025 → ['Nov/2025','Dez/2025','Jan/2026'].

    O ano avança quando o mês seguinte "volta" no calendário. Mês fora de
    MESES_ABREVS usa a posição na lista (mesmo comportamento do SR)."""
    resultado: list[str] = []
    ano_atual = ano
    for i, mes in enumerate(meses):
        idx = MESES_ABREVS.index(mes) if mes in MESES_ABREVS else i
        if i > 0:
            mes_ant = meses[i - 1]
            idx_ant = MESES_ABREVS.index(mes_ant) if mes_ant in MESES_ABREVS else i - 1
            if idx < idx_ant:
                ano_atual += 1
        resultado.append(f"{mes}/{ano_atual}")
    return resultado


def periodos_do_trimestre(label: str, ano: int) -> list[str]:
    """Meses de um trimestre fiscal ("Nov - Jan", 2025 → Nov/2025, Dez/2025, Jan/2026).
    O ano é o do 1º mês, como no PMPV (o módulo PR usa o do último mês no
    Nov – Jan). Trimestre desconhecido → ValueError."""
    for nome, meses in TRIMESTRES_FISCAIS_ABREVS:
        if nome == label.strip():
            return labels_meses(meses, ano)
    validos = ", ".join(nome for nome, _ in TRIMESTRES_FISCAIS_ABREVS)
    raise ValueError(f"Trimestre fiscal “{label}” não existe. Escolha um destes: {validos}.")
