from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel

from Src.api.schemas.comum import ProblemaArquivo
from Src.api.schemas.cascata import Cascata
from Src.api.schemas.duplicatas import PossivelDuplicataValor


class ItemAuditoria(BaseModel):
    empresa: str
    tipo: str               # "NF-e" | "CT-e"
    numero: str
    valor_total: float
    icms: float             # R$
    icms_taxa: float        # decimal (0.12 = 12%)
    pis: float
    cofins: float
    volume: int
    status: str             # "OK" (XML) | "OCR" (PDF)
    volume_total: float
    caminho: str            # relativo à pasta enviada — define se é devolução
    # Calculados (somente leitura; ignorados ao salvar)
    cgr_liquido: float = 0.0
    integra_cgr: bool = False
    devolucao: bool = False


class EmpresaTotais(BaseModel):
    empresa: str
    qtd_nfe: int
    qtd_cte: int
    valor_total: float
    cgr_liquido: float
    frete_fora_do_cgr: float


class TotaisAuditoria(BaseModel):
    qtd_nfe: int
    qtd_cte: int
    qtd_devolucoes: int
    qtd_sem_numero: int = 0   # notas de número ilegível (OCR "N/A"): fora do CGR; gravar fica bloqueado
    valor_total_geral: float
    icms_cgr: float
    cgr_liquido: float
    por_empresa: list[EmpresaTotais]


class ComparacaoAuditoria(BaseModel):
    periodo: str
    qtd_em_ambas: int
    notas_apenas_auditoria: list[dict[str, Any]]
    notas_apenas_planilha: list[dict[str, Any]]
    abas_planilha: list[str]
    abas_do_periodo: list[str]
    avisos: list[str]
    # Modelo Alexandre: comparação valor a valor
    modelo: str = "generico"            # "alexandre" | "nt" | "generico"
    modelo_rotulo: str = ""             # "Modelo NT" — para mostrar
    tipo: str = "generico"              # "por_nota" | "por_supridor" | "generico" — define o layout da tela
    fontes_cgr: list[dict[str, Any]] = []   # [{"rotulo", "valor"|None}]: CGR das fontes da planilha, a comparar com o das notas
    notas_mes_na_planilha: bool = True  # False: a aba de NFs não tem o mês; só o total foi comparado
    cgr_auditoria: float | None = None
    cgr_planilha_notas: float | None = None
    cgr_planilha_conta_grafica: float | None = None
    divergencias_valor: list[dict[str, Any]] = []
    por_empresa: list[dict[str, Any]] = []
    # Notas que batem nos dois lados (sem divergência): {empresa, tipo, numero, linha_excel, cgr_liquido, cgr_planilha}.
    # cgr_planilha é None no comparador genérico (só confere presença); vazio no modelo por supridor (NT).
    notas_em_ambas: list[dict[str, Any]] = []


class MesConferido(BaseModel):
    periodo: str                 # "Jul/2026"
    tem: bool                    # o mês está na planilha (dá para comparar)
    abas: list[str]              # abas onde o mês foi achado
    qtd_notas: int | None = None # notas do mês na planilha; None quando o modelo não lista notas (NT, genérico)


class ConferirPlanilhaResponse(BaseModel):
    """POST /auditoria/planilha/conferir: a planilha abriu e tem os meses? Não audita nem grava."""
    ok: bool
    modelo: str | None = None          # "por_nota" | "por_supridor" | "generico"
    modelo_rotulo: str | None = None   # "Modelo Alexandre", "Modelo NT"...
    meses: list[MesConferido] = []
    aviso: str | None = None


class ProcessarAuditoriaResponse(BaseModel):
    periodo_detectado: str
    qtd_xml_lidos: int
    qtd_pdf_lidos: int
    itens: list[ItemAuditoria]
    totais: TotaisAuditoria
    comparacao: ComparacaoAuditoria | None
    aviso_comparacao: str
    problemas: list[ProblemaArquivo] = []
    erros: list[str] = []   # frases de erro para o site (OCR suspeito, CGR x planilha)


class NotaFaltante(BaseModel):
    """Nota que a comparação achou só na planilha (números da planilha)."""
    empresa: str
    numero: str
    cgr_liquido: float
    valor_total: float | None = None
    volume_total: float | None = None
    linha_excel: int | None = None
    tipo: str | None = None


class PendenciaNota(BaseModel):
    """Nota faltante e o que o analista decidiu ao gravar o mês."""
    empresa: str
    numero: str
    cgr_liquido: float
    decisao: Literal["incluida", "sem_a_nota"]
    motivo: str = ""
    usuario_nome: str | None = None
    data_hora: str | None = None


class SalvarAuditoriaRequest(BaseModel):
    periodo: str
    itens: list[ItemAuditoria]
    # Notas que a comparação achou só na planilha. Com `faltantes`, a decisão é obrigatória:
    # "incluir" (entram no CGR, chegam depois do período) ou "seguir_sem" (grava sem elas).
    faltantes: list[NotaFaltante] = []
    decisao_faltantes: Literal["incluir", "seguir_sem"] | None = None
    motivo_faltantes: str | None = None   # obrigatório ao incluir (mesma regra do /incluir-nota)
    # Processar a pasta (Painel): mantém as notas digitadas já gravadas no mês e as decisões delas.
    # A digitada cuja nota real veio agora na pasta (mesma empresa + tipo + número) é trocada pela real.
    manter_digitadas: bool = False


class SalvarAuditoriaResponse(BaseModel):
    cgr_liquido: float
    rpv: float
    qtd_itens: int
    qtd_digitadas_mantidas: int = 0       # notas digitadas que continuaram no mês (manter_digitadas)
    digitadas_trocadas: list[str] = []    # digitadas trocadas pela nota real que veio na pasta
    cascata: Cascata | None = None  # prévia do SR, PR e PV (nada foi regravado); aprovar em /cascata/aplicar


class ProvaRealEmpresa(BaseModel):
    empresa: str
    qtd_nfe: int
    qtd_cte: int
    qtd_devolucoes: int
    compras: float            # CGR das notas de compra (positivo)
    devolucoes: float         # CGR das devoluções (negativo)
    frete_fora_do_cgr: float  # valor dos CT-e de frete comum (não entra)
    cgr: float                # compras + devoluções


class NotaDigitada(BaseModel):
    """Nota incluída à mão no mês (não veio nos arquivos)."""
    id: int
    empresa: str
    tipo: str
    numero: str
    cgr_liquido: float
    motivo: str = ""


class IncluirNotaRequest(BaseModel):
    """Nota que só está na planilha, incluída no CGR do mês com o motivo (POST /auditoria/incluir-nota)."""
    periodo: str
    empresa: str
    numero: str
    cgr_liquido: float
    motivo: str
    valor_total: float | None = None
    volume_total: float | None = None
    linha_excel: int | None = None
    tipo: str | None = None


class ProvaRealAuditoria(BaseModel):
    """A conta do CGR gravado do mês, aberta por empresa (GET /auditoria/prova-real)."""
    periodo: str
    qtd_notas: int
    por_empresa: list[ProvaRealEmpresa]
    compras: float
    devolucoes: float
    frete_fora_do_cgr: float
    cgr_das_notas: float
    cgr_gravado: float | None
    diferenca: float | None
    confere: bool
    possiveis_duplicatas_valor: list[PossivelDuplicataValor] = []
    notas_digitadas: list[NotaDigitada] = []
    data_atualizacao: str
    erros: list[str] = []   # frases de erro para o site; [] = nada errado


class HistoricoAuditoriaLinha(BaseModel):
    periodo: str
    qtd_notas: int
    cgr_gravado: float
    qtd_digitadas: int = 0       # notas incluídas à mão ("Incluir esta nota"): somem se o mês for regravado sem elas
    cgr_digitadas: float = 0.0   # quanto elas somam no CGR
    data_atualizacao: str
    periodo_valido: bool = True  # False: período inválido gravado (ex.: "Teste2")
    pendencias: list[PendenciaNota] = []  # nota que estava só na planilha quando o mês foi gravado


class DiferencaNota(BaseModel):
    empresa: str
    tipo: str
    numero: str
    situacao: str           # "so_no_gravado" | "so_no_processado" | "valor_diferente"
    gravado: float
    processado: float
    diferenca: float
    ocr: bool


class DiferencaEmpresa(BaseModel):
    empresa: str
    gravado: float
    processado: float
    diferenca: float


class DigitadaDoMes(BaseModel):
    empresa: str
    tipo: str
    numero: str
    cgr_liquido: float
    motivo: str = ""
    chegou_na_pasta: bool = False   # a nota real veio agora na pasta: ao gravar, substitui a digitada


class DiferencasAuditoriaResponse(BaseModel):
    tem_notas_gravadas: bool
    cgr_gravado_notas: float
    cgr_processado: float
    diferenca: float
    por_empresa: list[DiferencaEmpresa]
    notas: list[DiferencaNota]
    qtd_notas_diferentes: int
    resumo: list[str]
    # Notas incluídas à mão: fora da comparação (o Processar as mantém ao gravar).
    qtd_digitadas: int = 0
    cgr_digitadas: float = 0.0
    digitadas: list[DigitadaDoMes] = []
    erros: list[str] = []   # frases de erro para o site (processado x gravado além da tolerância)
