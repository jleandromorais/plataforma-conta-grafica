import logging
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Dict, List

from Src.common.app_paths import caminho_banco, em_pasta_de_rede
from Src.common.periodos import (
    normalizar_periodo, variantes_periodo, periodo_sort_key, is_periodo_valido,
    MESES_ABREVS as _MESES_ABREVS, abrev_para_numero,
)

logger = logging.getLogger(__name__)

# De onde veio a gravação, para a trilha de alterações (`historico_alteracoes.origem`).
# "salvar" é o padrão; o /cascata/aplicar troca para "cascata" enquanto grava.
_ORIGEM_ALTERACAO: ContextVar[str] = ContextVar("origem_alteracao", default="salvar")
_TOLERANCIA_ALTERACAO = 1e-9

# Quem está gravando, para a trilha (`historico_alteracoes.usuario_*`, `perfil`, `acao`, `motivo`).
# A API define isto a cada requisição (Src/api/perfis.py); o app desktop e os scripts não definem
# (None) e a trilha fica sem nome, como sempre foi. É um dicionário: id, nome, email, perfil, acao, motivo.
_ATOR_ALTERACAO: ContextVar[dict | None] = ContextVar("ator_alteracao", default=None)

# Campos que a trilha acompanha em cada tabela (para anotar o que um apagamento levou embora).
_CAMPOS_DA_TRILHA = {
    "consolidacao": ("cgr", "cgf", "rpv", "ret", "rp", "scg"),
    "pmpv_mensal": ("pmpv",),
    "sr_resultados": ("vp", "vf", "pr", "sr"),
    "pr_resultados": ("scg", "sr", "vp", "pr"),
    "pv_resultados": ("pmpv", "pr", "pv"),
}


def definir_ator_da_alteracao(ator: dict | None) -> None:
    """Diz à trilha quem está gravando nesta requisição (None = ninguém identificado)."""
    _ATOR_ALTERACAO.set(ator)


def ator_da_alteracao() -> dict | None:
    return _ATOR_ALTERACAO.get()


@contextmanager
def origem_da_alteracao(origem: str):
    """Dentro do `with`, as alterações gravadas na trilha levam esta `origem` (ex.: "cascata")."""
    token = _ORIGEM_ALTERACAO.set(origem)
    try:
        yield
    finally:
        _ORIGEM_ALTERACAO.reset(token)


class DatabasePMPV:
    # Allow-list de tabelas: nomes de tabela/coluna NÃO podem ser parametrizados
    # com "?", então são interpolados na string. Para evitar SQL injection,
    # validamos contra esta lista antes de montar qualquer SQL.
    _TABELAS_VALIDAS = frozenset({
        "sessoes", "dados_mes", "resultados", "consolidacao", "pmpv_mensal", "vp_mensal",
        "auditoria_itens", "ret_itens", "concilia_itens", "sr_resultados",
        "sr_trimestre", "cgf_resumo", "pr_resultados", "pv_resultados",
        "excel_final_sessoes", "excel_final_execucoes", "config", "historico_alteracoes",
    })

    # Tabelas e campos que a trilha de alterações acompanha (GET /trilha).
    TABELAS_DA_TRILHA = ("consolidacao", "sr_resultados", "pr_resultados", "pv_resultados", "pmpv_mensal")

    @classmethod
    def _validar_tabela(cls, tabela: str) -> str:
        """Garante que `tabela` é um nome conhecido antes de interpolar em SQL."""
        if tabela not in cls._TABELAS_VALIDAS:
            raise ValueError(f"Nome de tabela inválido: {tabela!r}")
        return tabela

    @staticmethod
    def _validar_identificador(nome: str) -> str:
        """Valida um nome de coluna/order-by: só letras, números, '_' e espaços/vírgulas/DESC/ASC."""
        import re
        if not re.fullmatch(r"[A-Za-z0-9_ ,]+(?:\s+(?:ASC|DESC|asc|desc))?", nome.strip()):
            raise ValueError(f"Identificador SQL inválido: {nome!r}")
        return nome

    def __init__(self, db_path: str | None = None):
        if db_path is None:
            db_path = str(caminho_banco())
        self.db_path = db_path
        self.conn = None
        self.cursor = None
        self._conectar()
        self._criar_tabelas()

    def _conectar(self):
        # Na API, cada request tem sua conexão, mas o FastAPI abre a dependência numa
        # thread do pool e roda o endpoint em outra: sem check_same_thread=False o
        # SQLite recusa ("objects created in a thread...") quando há várias
        # requisições ao mesmo tempo (ex.: Painel do Ciclo). A conexão nunca é usada
        # por duas requisições em paralelo.
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        # WAL melhora concorrência e reduz risco de corrupção/"database is locked"
        # em disco local — mas não funciona em pasta de rede (Z:, \\servidor),
        # onde pode corromper o banco; lá usa o journal tradicional.
        modo = "DELETE" if em_pasta_de_rede(self.db_path) else "WAL"
        try:
            self.conn.execute(f"PRAGMA journal_mode={modo}")
            self.conn.execute("PRAGMA foreign_keys=ON")
        except sqlite3.Error:
            logger.exception("Falha ao aplicar PRAGMAs de inicialização")
        self.cursor = self.conn.cursor()

    # ── Suporte a "with DatabasePMPV() as db:" ────────────────────────────
    # Garante que a conexão SEMPRE feche, mesmo se ocorrer exceção no meio,
    # evitando o lock do arquivo SQLite no Windows.
    def __enter__(self) -> "DatabasePMPV":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        # Se houve erro, faz rollback; se não, confirma a transação pendente.
        try:
            if self.conn is not None:
                if exc_type is None:
                    self.conn.commit()
                else:
                    self.conn.rollback()
        finally:
            self.fechar()
        return False  # não suprime exceções
    
    def _criar_tabelas(self):
        # Tabela de SESSÕES
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS sessoes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL,
                data_criacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                data_modificacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                observacoes TEXT
            )
        """)
        
        # Tabela de DADOS DOS MESES (Inputs)
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS dados_mes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sessao_id INTEGER NOT NULL,
                mes INTEGER NOT NULL,
                empresa TEXT NOT NULL,
                molecula REAL,
                transporte REAL,
                logistica REAL,
                volume REAL,
                FOREIGN KEY (sessao_id) REFERENCES sessoes (id) ON DELETE CASCADE
            )
        """)
        
        # Tabela de RESULTADOS (Outputs) - ATUALIZADA
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS resultados (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sessao_id INTEGER NOT NULL,
                volume_total REAL,
                vp_total REAL,
                vf_total REAL,
                custo_total REAL,
                pmpv_trimestral REAL,
                conta_grafica REAL,    -- Novo Campo
                preco_final REAL,      -- Novo Campo
                data_calculo TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (sessao_id) REFERENCES sessoes (id) ON DELETE CASCADE
            )
        """)
        self._garantir_coluna("resultados", "vp_total", "REAL")
        self._garantir_coluna("resultados", "vf_total", "REAL")
        
        # Tabela de PMPV MENSAL — valor R$/m³ por período
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS pmpv_mensal (
                periodo           TEXT PRIMARY KEY,
                pmpv              REAL NOT NULL,
                data_atualizacao  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # VP MENSAL — Volume Prospectivo (m³) por mês do calendário, gravado ao
        # salvar o PMPV. O SR busca aqui pelo mês; as sessões só guardam mês 1/2/3.
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS vp_mensal (
                periodo           TEXT PRIMARY KEY,
                vp                REAL NOT NULL,
                sessao_id         INTEGER,
                data_atualizacao  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS auditoria_itens (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                periodo        TEXT NOT NULL,
                empresa        TEXT,
                tipo           TEXT,
                numero         TEXT,
                valor_total    REAL DEFAULT 0,
                icms           REAL DEFAULT 0,
                pis            REAL DEFAULT 0,
                cofins         REAL DEFAULT 0,
                volume_total   REAL DEFAULT 0,
                cgr_liquido    REAL DEFAULT 0,
                data_registro  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # Nota incluída à mão (ex.: só está na planilha porque o fornecedor não mandou): origem "digitada" + motivo.
        self._garantir_coluna("auditoria_itens", "origem", "TEXT DEFAULT ''")
        self._garantir_coluna("auditoria_itens", "motivo", "TEXT DEFAULT ''")

        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS ret_itens (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                periodo          TEXT NOT NULL,
                arquivo          TEXT,
                tipo_encargo     TEXT,
                empresa          TEXT,
                nota_tipo        TEXT,
                numero_nd        TEXT,
                data_vencimento  TEXT,
                valor_total      REAL DEFAULT 0,
                moeda            TEXT DEFAULT 'BRL',
                contrib_ec       TEXT,
                data_registro    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS concilia_itens (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                periodo       TEXT NOT NULL,
                arquivo       TEXT,
                categoria     TEXT,
                valor         REAL DEFAULT 0,
                status        TEXT,
                metodo        TEXT,
                data_registro TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS sr_resultados (
                periodo          TEXT PRIMARY KEY,
                vp               REAL DEFAULT 0,
                vf               REAL DEFAULT 0,
                pr               REAL DEFAULT 0,
                sr               REAL DEFAULT 0,
                data_atualizacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS sr_trimestre (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                trimestre        TEXT NOT NULL,
                mes              TEXT NOT NULL,
                vp               REAL DEFAULT 0,
                vf               REAL DEFAULT 0,
                pr               REAL DEFAULT 0,
                selic_mensal     REAL DEFAULT 0,
                diferenca        REAL DEFAULT 0,
                sr_parcela       REAL DEFAULT 0,
                sr_selic         REAL DEFAULT 0,
                sr_anterior      REAL DEFAULT 0,
                total            REAL DEFAULT 0,
                data_atualizacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(trimestre, mes)
            )
        """)

        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS cgf_resumo (
                periodo                 TEXT PRIMARY KEY,
                volume_faturado         REAL DEFAULT 0,
                volume_canceladas       REAL DEFAULT 0,
                volume_devolucoes       REAL DEFAULT 0,
                volume_consumo_proprio  REAL DEFAULT 0,
                volume_final            REAL DEFAULT 0,
                data_atualizacao        TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS pr_resultados (
                periodo          TEXT PRIMARY KEY,
                scg              REAL DEFAULT 0,
                sr               REAL DEFAULT 0,
                vp               REAL DEFAULT 0,
                pr               REAL DEFAULT 0,
                data_atualizacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # PR digitado à mão (POST /pr/manual): origem "manual", motivo e quem gravou. PR automático deixa em branco.
        self._garantir_coluna("pr_resultados", "origem", "TEXT DEFAULT ''")
        self._garantir_coluna("pr_resultados", "motivo", "TEXT DEFAULT ''")
        self._garantir_coluna("pr_resultados", "usuario_nome", "TEXT DEFAULT ''")

        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS pv_resultados (
                periodo          TEXT PRIMARY KEY,
                pmpv             REAL DEFAULT 0,
                pr               REAL DEFAULT 0,
                pv               REAL DEFAULT 0,
                data_atualizacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS excel_final_sessoes (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                nome             TEXT NOT NULL,
                caminho_arquivo  TEXT NOT NULL,
                ativo            INTEGER DEFAULT 1,
                data_atualizacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)

        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS excel_final_execucoes (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                nome_sessao      TEXT NOT NULL,
                periodo          TEXT NOT NULL,
                etapa            TEXT NOT NULL,
                execucao         INTEGER NOT NULL DEFAULT 1,
                caminho_arquivo  TEXT NOT NULL,
                data_atualizacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(nome_sessao, periodo, etapa)
            )
        """)

        self.cursor.execute("""
                            
                            CREATE TABLE IF NOT EXISTS  consolidacao(
                                id INTEGER PRIMARY KEY  AUTOINCREMENT,
                                periodo TEXT NOT NULL,
                                
                                
                                --TOATIS DE  CADA MODULO
                                
                                cgr REAL DEFAULT 0,
                                ret REAL DEFAULT 0,
                                rp REAL DEFAULT 0,
                                
                                
                                --VALORES PARA FORMULA FINAL
                                rpv REAL DEFAULT 0,
                                cgf REAL DEFAULT 0,
                                
                                --RESULTADO FINAL
                                scg REAL DEFAULT 0,
                                
                                
                                data_criacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                                data_atualizacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                                observacoes TEXT
                            )
                        """)
        # Tabela de configuração geral (chave-valor)
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS config (
                chave TEXT PRIMARY KEY,
                valor TEXT NOT NULL,
                data_atualizacao TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # Trilha de alterações: o que mudou, de quanto para quanto e quando. As colunas usuario_*, perfil,
        # acao e motivo dizem quem mudou e por quê; ficam vazias quando a gravação não veio da API com login
        # (app desktop, scripts) e nas linhas antigas.
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS historico_alteracoes (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                tabela        TEXT NOT NULL,
                periodo       TEXT NOT NULL,
                campo         TEXT NOT NULL,
                valor_antigo  REAL,
                valor_novo    REAL,
                origem        TEXT NOT NULL DEFAULT 'salvar',
                data_hora     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                usuario_id    INTEGER,
                usuario_nome  TEXT,
                usuario_email TEXT,
                perfil        TEXT,
                acao          TEXT,
                motivo        TEXT
            )
        """)
        # Bancos criados antes dos perfis ganham as colunas novas (todas opcionais).
        for coluna, tipo in (("usuario_id", "INTEGER"), ("usuario_nome", "TEXT"), ("usuario_email", "TEXT"),
                             ("perfil", "TEXT"), ("acao", "TEXT"), ("motivo", "TEXT")):
            self._garantir_coluna("historico_alteracoes", coluna, tipo)
        # Notas que só estavam na planilha na hora de gravar a Auditoria CGR e a decisão do analista:
        # "incluida" (entrou no CGR, chega depois do período) ou "sem_a_nota" (gravado sem ela).
        self.cursor.execute("""
            CREATE TABLE IF NOT EXISTS auditoria_pendencias (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                periodo       TEXT NOT NULL,
                empresa       TEXT NOT NULL,
                numero        TEXT NOT NULL,
                cgr_liquido   REAL DEFAULT 0,
                decisao       TEXT NOT NULL,
                motivo        TEXT DEFAULT '',
                usuario_nome  TEXT,
                data_hora     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        # Índices para consultas frequentes por período e empresa
        _indexes = [
            ("idx_historico_periodo",    "historico_alteracoes", "periodo"),
            ("idx_dados_mes_sessao",     "dados_mes",        "sessao_id"),
            ("idx_auditoria_periodo",    "auditoria_itens",  "periodo"),
            ("idx_auditoria_empresa",    "auditoria_itens",  "empresa"),
            ("idx_ret_periodo",          "ret_itens",        "periodo"),
            ("idx_ret_empresa",          "ret_itens",        "empresa"),
            ("idx_concilia_periodo",     "concilia_itens",   "periodo"),
            ("idx_consolidacao_periodo", "consolidacao",     "periodo"),
            ("idx_sr_trimestre_tri",     "sr_trimestre",     "trimestre"),
            ("idx_excel_exec_sessao",    "excel_final_execucoes", "nome_sessao"),
        ]
        for idx_name, tabela, coluna in _indexes:
            self.cursor.execute(
                f"CREATE INDEX IF NOT EXISTS {idx_name} ON {tabela}({coluna})"
            )
        self.conn.commit()

    def salvar_trimestre_ativo(self, meses: list[str]) -> None:
        """Salva os 3 meses do trimestre activo (ex: ['Fev/26','Mar/26','Abr/26'])."""
        valor = ",".join(m.strip() for m in meses if m.strip())
        self.cursor.execute("""
            INSERT INTO config (chave, valor, data_atualizacao)
            VALUES ('trimestre_ativo', ?, CURRENT_TIMESTAMP)
            ON CONFLICT(chave) DO UPDATE SET
                valor = excluded.valor,
                data_atualizacao = CURRENT_TIMESTAMP
        """, (valor,))
        self.conn.commit()

    def salvar_config_numero(self, chave: str, valor: float) -> None:
        """Guarda um número na tabela `config` (chave/valor), como `trimestre_ativo` guarda o texto."""
        self.cursor.execute("""
            INSERT INTO config (chave, valor, data_atualizacao)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(chave) DO UPDATE SET
                valor = excluded.valor,
                data_atualizacao = CURRENT_TIMESTAMP
        """, (chave, repr(float(valor))))
        self.conn.commit()

    def buscar_config_numero(self, chave: str) -> float | None:
        """Número guardado na `config`, ou None se não há (ou não é número)."""
        self.cursor.execute("SELECT valor FROM config WHERE chave = ?", (chave,))
        row = self.cursor.fetchone()
        try:
            return float(row[0]) if row and row[0] not in (None, "") else None
        except (TypeError, ValueError):
            return None

    def buscar_trimestre_ativo(self) -> list[str]:
        """Retorna os meses do trimestre activo ou lista vazia se não definido."""
        self.cursor.execute("SELECT valor FROM config WHERE chave = 'trimestre_ativo'")
        row = self.cursor.fetchone()
        if row and row[0]:
            return [m.strip() for m in row[0].split(",") if m.strip()]
        return []

    def buscar_periodos_ret_para_trimestre(self, periodo_alvo: str) -> list[str]:
        """
        Busca em ret_itens os até 3 períodos mensais mais recentes que sejam
        cronologicamente <= periodo_alvo.

        Ordena cronologicamente (ano × 12 + mes) para evitar ordem alfabética
        errada (Fev < Jan na ordem de letras).
        """
        _ABREVS = set(_MESES_ABREVS)

        def _para_int(p: str) -> int:
            try:
                abrev, ano = p.strip().split("/")
                return int(ano) * 12 + abrev_para_numero(abrev.strip().capitalize()[:3])
            except Exception:
                return 0

        def _valido(p: str) -> bool:
            parts = (p or "").strip().split("/")
            if len(parts) != 2:
                return False
            ab, an = parts[0].strip().capitalize()[:3], parts[1].strip()
            return ab in _ABREVS and len(an) == 4 and an.isdigit()

        self.cursor.execute("SELECT DISTINCT periodo FROM ret_itens")
        todos = [row[0] for row in self.cursor.fetchall() if row[0] and _valido(row[0])]
        if not todos:
            return []

        alvo_int = _para_int(periodo_alvo)
        anteriores = sorted(
            [p for p in todos if _para_int(p) <= alvo_int],
            key=_para_int
        )
        return anteriores[-3:]

    def _garantir_coluna(self, tabela: str, coluna: str, definicao_sql: str):
        tabela = self._validar_tabela(tabela)
        coluna = self._validar_identificador(coluna)
        self.cursor.execute(f"PRAGMA table_info({tabela})")
        colunas = {row[1] for row in self.cursor.fetchall()}
        if coluna not in colunas:
            try:
                self.cursor.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {definicao_sql}")
            except sqlite3.OperationalError as erro:
                # Várias requisições abrem o banco ao mesmo tempo (o Dashboard faz 5 de uma vez): todas veem a
                # coluna faltando e só a primeira consegue criá-la. Quem perde a corrida não tem o que fazer.
                if "duplicate column name" not in str(erro).lower():
                    raise

    @staticmethod
    def _normalizar_periodo(periodo: str | None) -> str:
        return normalizar_periodo(periodo)

    @staticmethod
    def _variantes_periodo(periodo: str | None) -> tuple[str, ...]:
        return variantes_periodo(periodo)

    def _buscar_por_periodo(self, tabela: str, periodo: str | None, order_by: str = "data_atualizacao DESC, rowid DESC") -> List[Dict]:
        variantes = self._variantes_periodo(periodo)
        if not variantes:
            return []
        tabela = self._validar_tabela(tabela)
        order_by = self._validar_identificador(order_by)
        placeholders = ", ".join("?" for _ in variantes)
        self.cursor.execute(
            f"SELECT * FROM {tabela} WHERE periodo IN ({placeholders}) ORDER BY {order_by}",
            variantes,
        )
        return [dict(row) for row in self.cursor.fetchall()]

    def _primeiro_por_periodo(self, tabela: str, periodo: str | None, order_by: str = "data_atualizacao DESC, rowid DESC") -> Dict | None:
        linhas = self._buscar_por_periodo(tabela, periodo, order_by=order_by)
        return linhas[0] if linhas else None

    def _merge_registros_periodo(self, registros: List[Dict], periodo: str | None, campos_numericos: tuple[str, ...]) -> Dict | None:
        if not registros:
            return None

        base = dict(registros[0])
        periodo_normalizado = self._normalizar_periodo(periodo or base.get("periodo"))
        if periodo_normalizado:
            base["periodo"] = periodo_normalizado

        for registro in registros[1:]:
            for campo in campos_numericos:
                atual = base.get(campo)
                novo = registro.get(campo)
                if atual in (None, 0, 0.0) and novo not in (None, 0, 0.0):
                    base[campo] = novo
            if (registro.get("data_atualizacao") or "") > (base.get("data_atualizacao") or ""):
                base["data_atualizacao"] = registro.get("data_atualizacao")
        return base

    def _deduplicar_periodos(self, registros: List[Dict], campos_numericos: tuple[str, ...] = ()) -> List[Dict]:
        agrupados: dict[str, List[Dict]] = {}
        ordem: list[str] = []
        for registro in registros:
            chave = self._normalizar_periodo(registro.get("periodo")) or str(registro.get("periodo") or "").strip()
            if chave not in agrupados:
                agrupados[chave] = []
                ordem.append(chave)
            agrupados[chave].append(registro)

        resultado: list[Dict] = []
        for chave in ordem:
            if campos_numericos:
                mesclado = self._merge_registros_periodo(agrupados[chave], chave, campos_numericos)
            else:
                mesclado = dict(agrupados[chave][0])
                mesclado["periodo"] = chave
            if mesclado:
                resultado.append(mesclado)
        return resultado
    
    def criar_sessao(self, nome: str, observacoes: str = "") -> int:
        self.cursor.execute("INSERT INTO sessoes (nome, observacoes) VALUES (?, ?)", (nome, observacoes))
        self.conn.commit()
        return self.cursor.lastrowid
    
    def salvar_dados_mes(self, sessao_id: int, mes: int, dados: List[Dict]) -> bool:
        try:
            self.cursor.execute("DELETE FROM dados_mes WHERE sessao_id = ? AND mes = ?", (sessao_id, mes))
            
            for linha in dados:
                self.cursor.execute("""
                    INSERT INTO dados_mes (sessao_id, mes, empresa, molecula, transporte, logistica, volume)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                """, (
                    sessao_id, mes, linha.get('empresa'), 
                    linha.get('molecula', 0), linha.get('transporte', 0), 
                    linha.get('logistica', 0), linha.get('volume', 0)
                ))
            
            self.cursor.execute("UPDATE sessoes SET data_modificacao = CURRENT_TIMESTAMP WHERE id = ?", (sessao_id,))
            self.conn.commit()
            return True
        except Exception:
            logger.exception("Erro ao salvar dados do mês (sessao_id=%s, mes=%s)", sessao_id, mes)
            return False

    def salvar_resultado(self, sessao_id: int, vol_tot: float, vp_tot: float, vf_tot: float, custo_tot: float,
                        pmpv: float, cg: float, final: float) -> bool:
        try:
            self.cursor.execute("""
                INSERT INTO resultados (
                    sessao_id, volume_total, vp_total, vf_total, custo_total,
                    pmpv_trimestral, conta_grafica, preco_final
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (sessao_id, vol_tot, vp_tot, vf_tot, custo_tot, pmpv, cg, final))
            self.conn.commit()
            return True
        except Exception:
            logger.exception("Erro ao salvar resultado (sessao_id=%s)", sessao_id)
            return False

    def carregar_dados_mes(self, sessao_id: int, mes: int) -> List[Dict]:
        self.cursor.execute("SELECT * FROM dados_mes WHERE sessao_id = ? AND mes = ?", (sessao_id, mes))
        return [dict(row) for row in self.cursor.fetchall()]
    
    # ==========================================
    # FUNÇÕES DE CONSOLIDAÇÃO
    # ==========================================
    
    def _garantir_periodo(self, periodo: str):
        """Cria o período na tabela consolidacao se ainda não existir."""
        periodo = self._normalizar_periodo(periodo)
        self.cursor.execute(
            "SELECT id FROM consolidacao WHERE periodo IN ({}) LIMIT 1".format(", ".join("?" for _ in self._variantes_periodo(periodo))),
            self._variantes_periodo(periodo),
        )
        if not self.cursor.fetchone():
            self.criar_periodo_consolidacao(periodo)

    def criar_periodo_consolidacao(self, periodo: str, obs: str = "") -> int:
        """Cria o período na consolidação se ainda não existir (idempotente)."""
        periodo = self._normalizar_periodo(periodo)
        self.cursor.execute(
            "INSERT OR IGNORE INTO consolidacao (periodo, observacoes) VALUES (?, ?)",
            (periodo, obs),
        )
        self.conn.commit()
        self.cursor.execute("SELECT id FROM consolidacao WHERE periodo = ?", (periodo,))
        return self.cursor.fetchone()[0]
    
    def _registrar_alteracoes(self, tabela: str, periodo: str, antigo: Dict | None, novos: Dict[str, float]):
        """Anota na trilha cada campo cujo valor MUDOU (valor antigo lido antes de gravar).
        Sem alteração, nada é anotado. Não faz commit: segue a transação do salvar que a chamou."""
        origem = _ORIGEM_ALTERACAO.get()
        for campo, novo in novos.items():
            if novo is None:
                continue
            ant = (antigo or {}).get(campo)
            ant = None if ant is None else float(ant)
            if ant is not None and abs(ant - float(novo)) <= _TOLERANCIA_ALTERACAO:
                continue
            self._inserir_na_trilha(tabela, periodo, campo, ant, float(novo), origem)

    def _inserir_na_trilha(self, tabela: str, periodo: str, campo: str, antigo: float | None,
                           novo: float | None, origem: str, motivo: str | None = None) -> None:
        """Uma linha da trilha, com quem gravou quando a API identificou o usuário. Sem commit.
        `motivo` (opcional) vale no lugar do motivo do ator: é a frase da própria anotação."""
        ator = {**(_ATOR_ALTERACAO.get() or {})}
        if motivo:
            ator["motivo"] = motivo
        self.cursor.execute(
            "INSERT INTO historico_alteracoes (tabela, periodo, campo, valor_antigo, valor_novo, origem, "
            "usuario_id, usuario_nome, usuario_email, perfil, acao, motivo) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (tabela, periodo, campo, antigo, novo, origem, ator.get("id"), ator.get("nome"), ator.get("email"),
             ator.get("perfil"), ator.get("acao"), ator.get("motivo")),
        )

    def _registrar_apagamento(self, tabela: str, periodo: str, antigo: Dict | None) -> None:
        """Anota na trilha cada valor que um apagamento levou embora (valor_novo vazio, origem "apagar")."""
        for campo in _CAMPOS_DA_TRILHA.get(tabela, ()):
            valor = (antigo or {}).get(campo)
            if valor is not None:
                self._inserir_na_trilha(tabela, periodo, campo, float(valor), None, "apagar")

    def listar_alteracoes(self, periodo: str | None = None, tabela: str | None = None, limite: int = 200) -> List[Dict]:
        """Trilha de alterações, da mais recente para a mais antiga. `periodo` e `tabela` filtram (opcionais)."""
        filtros, valores = [], []
        if periodo:
            variantes = self._variantes_periodo(periodo)
            filtros.append(f"periodo IN ({', '.join('?' for _ in variantes)})")
            valores.extend(variantes)
        if tabela:
            filtros.append("tabela = ?")
            valores.append(tabela)
        where = f"WHERE {' AND '.join(filtros)} " if filtros else ""
        self.cursor.execute(
            f"SELECT id, tabela, periodo, campo, valor_antigo, valor_novo, origem, data_hora, "
            f"usuario_id, usuario_nome, usuario_email, perfil, acao, motivo "
            f"FROM historico_alteracoes {where}ORDER BY data_hora DESC, id DESC LIMIT ?",
            (*valores, int(limite)),
        )
        return [dict(r) for r in self.cursor.fetchall()]

    def _update_consolidacao(self, periodo: str, **campos):
        """
        UPDATE seguro: usa IN (variantes) para encontrar a linha
        independente do formato salvo ("Jan/26" ou "Jan/2026").
        """
        self._registrar_alteracoes("consolidacao", self._normalizar_periodo(periodo),
                                   self.buscar_consolidacao_bruta(periodo), campos)
        atribuicoes = ", ".join(f"{campo} = ?" for campo in campos)
        valores = list(campos.values())
        variantes = self._variantes_periodo(periodo)
        placeholders = ", ".join("?" for _ in variantes)
        self.cursor.execute(
            f"UPDATE consolidacao SET {atribuicoes}, data_atualizacao = CURRENT_TIMESTAMP "
            f"WHERE periodo IN ({placeholders})",
            (*valores, *variantes),
        )
        self.conn.commit()

    def atualizar_cgr(self, periodo: str, valor: float):
        """Atualiza o CGR (Auditoria CGR)."""
        periodo = self._normalizar_periodo(periodo)
        self._garantir_periodo(periodo)
        self._update_consolidacao(periodo, cgr=valor)

    def atualizar_ret(self, periodo: str, valor: float):
        """Atualiza o RET (Módulo RET)."""
        periodo = self._normalizar_periodo(periodo)
        self._garantir_periodo(periodo)
        self._update_consolidacao(periodo, ret=valor)

    def atualizar_rp(self, periodo: str, valor: float):
        """Atualiza o RP (Conciliação)."""
        periodo = self._normalizar_periodo(periodo)
        self._garantir_periodo(periodo)
        self._update_consolidacao(periodo, rp=valor)

    def atualizar_cgf(self, periodo: str, valor: float):
        """Atualiza somente o CGF (Volume Faturado)."""
        periodo = self._normalizar_periodo(periodo)
        self._garantir_periodo(periodo)
        self._update_consolidacao(periodo, cgf=valor)

    def atualizar_campos_consolidacao(self, periodo: str, **campos: float):
        """Atualiza vários campos de consolidação em uma única operação."""
        periodo = self._normalizar_periodo(periodo)
        campos_validos = {
            chave: valor
            for chave, valor in campos.items()
            if chave in {"cgr", "cgf", "ret", "rp", "rpv", "scg"}
        }
        if not campos_validos:
            return
        self._garantir_periodo(periodo)
        self._update_consolidacao(periodo, **campos_validos)

    def salvar_rpv(self, periodo: str, rpv: float):
        self.atualizar_campos_consolidacao(periodo, rpv=rpv)

    def salvar_scg(self, periodo: str, scg: float):
        self.atualizar_campos_consolidacao(periodo, scg=scg)

    def calcular_e_salvar_rpv(self, periodo: str) -> float:
        """Compatibilidade legada: delega o cálculo oficial ao serviço."""
        from Src.Services.apuracao.servicos_consolidacao import ServicosConsolidacao

        periodo = self._normalizar_periodo(periodo)
        dados = self.buscar_consolidacao(periodo) or {}
        rpv = ServicosConsolidacao.calcular_rpv(
            dados.get("cgr") or 0.0,
            dados.get("cgf") or 0.0,
        )
        self.salvar_rpv(periodo, rpv)
        return rpv

    def atualizar_rpv_cgf(self, periodo: str, rpv: float, cgf: float):
        """Atualiza RPV e CGF (valores manuais)."""
        periodo = self._normalizar_periodo(periodo)
        self._garantir_periodo(periodo)
        self._update_consolidacao(periodo, rpv=rpv, cgf=cgf)
        
    def calcular_scg(self, periodo: str) -> float:
        """Compatibilidade legada: delega o cálculo oficial ao serviço."""
        from Src.Services.apuracao.servicos_consolidacao import ServicosConsolidacao

        periodo = self._normalizar_periodo(periodo)
        dados = self.buscar_consolidacao(periodo)
        if not dados:
            return 0.0

        scg = ServicosConsolidacao.calcular_scg(
            dados.get("cgr") or 0.0,
            dados.get("cgf") or 0.0,
            dados.get("ret") or 0.0,
            dados.get("rp") or 0.0,
        )
        self.salvar_scg(periodo, scg)
        return scg
    
    @staticmethod
    def _com_rpv_scg_calculados(registro: Dict | None) -> Dict | None:
        """RPV = CGR − CGF e SCG = RPV + RET + RP, sempre recalculados na leitura.

        As colunas `rpv`/`scg` gravadas podem estar velhas (ex.: Abr/2026 tinha
        scg = 86.918.626 quando o certo é 6.573.449) e iam assim para o
        Dashboard e o Excel Final. A mesma regra já era aplicada pelo
        ServicosConsolidacao; aqui ela vale para todo leitor do banco.
        """
        if not registro:
            return registro
        r = dict(registro)
        rpv = float(r.get("cgr") or 0.0) - float(r.get("cgf") or 0.0)
        r["rpv"] = rpv
        r["scg"] = rpv + float(r.get("ret") or 0.0) + float(r.get("rp") or 0.0)
        return r

    def buscar_consolidacao(self, periodo: str) -> dict:
        """Busca dados de consolidação de um período (RPV/SCG recalculados)."""
        registros = self._buscar_por_periodo("consolidacao", periodo, order_by="data_atualizacao DESC, id DESC")
        return self._com_rpv_scg_calculados(
            self._merge_registros_periodo(registros, periodo, ("cgr", "ret", "rp", "rpv", "cgf", "scg"))
        )
    
    def buscar_consolidacao_bruta(self, periodo: str) -> dict | None:
        """Como `buscar_consolidacao`, mas com `rpv`/`scg` EXATAMENTE como estão gravados
        (sem recalcular). Só a prova real do SCG usa: ela precisa ver a coluna crua."""
        registros = self._buscar_por_periodo("consolidacao", periodo, order_by="data_atualizacao DESC, id DESC")
        return self._merge_registros_periodo(registros, periodo, ("cgr", "ret", "rp", "rpv", "cgf", "scg"))

    def listar_periodos(self) -> List:
        """Lista todos os períodos válidos (Mês/Ano), ordenados do mais recente ao mais antigo."""
        self.cursor.execute("""
            SELECT periodo FROM consolidacao
            UNION
            SELECT DISTINCT periodo FROM auditoria_itens
            UNION
            SELECT DISTINCT periodo FROM ret_itens
            UNION
            SELECT DISTINCT periodo FROM concilia_itens
            UNION
            SELECT periodo FROM cgf_resumo
            UNION
            SELECT periodo FROM pmpv_mensal
            UNION
            SELECT periodo FROM sr_resultados
            UNION
            SELECT periodo FROM pr_resultados
            UNION
            SELECT periodo FROM pv_resultados
        """)
        raw = [
            {"periodo": row[0]}
            for row in self.cursor.fetchall()
            if row[0] and is_periodo_valido(str(row[0]))
        ]
        dedup = self._deduplicar_periodos(raw, ())
        dedup.sort(key=lambda r: periodo_sort_key(r["periodo"]), reverse=True)
        return dedup

    def listar_consolidacao_completa(self, periodo: str | None = None) -> List[Dict]:
        if periodo:
            variantes = self._variantes_periodo(periodo)
            placeholders = ", ".join("?" for _ in variantes)
            self.cursor.execute(
                f"SELECT * FROM consolidacao WHERE periodo IN ({placeholders}) ORDER BY data_criacao DESC",
                variantes,
            )
        else:
            self.cursor.execute("SELECT * FROM consolidacao ORDER BY data_criacao DESC")
        return [
            self._com_rpv_scg_calculados(r)
            for r in self._deduplicar_periodos([dict(row) for row in self.cursor.fetchall()], ("cgr", "ret", "rp", "rpv", "cgf", "scg"))
        ]

    def apagar_periodo(self, periodo: str):
        variantes = self._variantes_periodo(periodo)
        placeholders = ", ".join("?" for _ in variantes)
        # Apagar também fica na trilha: o que estava gravado vai para "sem valor".
        self._registrar_apagamento("consolidacao", self._normalizar_periodo(periodo),
                                   self.buscar_consolidacao_bruta(periodo))
        self.cursor.execute(f"DELETE FROM consolidacao WHERE periodo IN ({placeholders})", variantes)
        self.conn.commit()

    # Tabelas cuja coluna `periodo` guarda o nome do período. Ficam de fora:
    # `sr_trimestre` (coluna `trimestre`+`mes`, guarda trimestres reais) e
    # `vp_mensal` só entra porque também é chaveada por `periodo`.
    TABELAS_COM_PERIODO = (
        "consolidacao",
        "pmpv_mensal",
        "vp_mensal",
        "sr_resultados",
        "pr_resultados",
        "pv_resultados",
        "cgf_resumo",
        "auditoria_itens",
        "ret_itens",
        "concilia_itens",
        "excel_final_execucoes",
    )

    def _filtro_periodo(self, periodo: str, ignorar_caixa: bool) -> tuple[str, tuple[str, ...]]:
        """Trecho WHERE (com `?`) e valores para achar o período e suas variantes."""
        variantes = self._variantes_periodo(periodo)
        placeholders = ", ".join("?" for _ in variantes)
        colate = " COLLATE NOCASE" if ignorar_caixa else ""
        return f"periodo{colate} IN ({placeholders})", variantes

    def contar_periodo_completo(self, periodo: str, ignorar_caixa: bool = False) -> Dict[str, int]:
        """Quantas linhas `apagar_periodo_completo` removeria, por tabela. NÃO apaga nada."""
        filtro, variantes = self._filtro_periodo(periodo, ignorar_caixa)
        if not variantes:
            return {}
        contagem: Dict[str, int] = {}
        for tabela in self.TABELAS_COM_PERIODO:
            self.cursor.execute(f"SELECT COUNT(*) FROM {tabela} WHERE {filtro}", variantes)
            contagem[tabela] = int(self.cursor.fetchone()[0])
        return contagem

    def apagar_periodo_completo(self, periodo: str, ignorar_caixa: bool = False) -> Dict[str, int]:
        """Apaga o período em todas as tabelas de TABELAS_COM_PERIODO, numa transação só."""
        filtro, variantes = self._filtro_periodo(periodo, ignorar_caixa)
        if not variantes:
            return {}

        removidos: Dict[str, int] = {}
        try:
            # Antes de apagar, anota na trilha o que as tabelas acompanhadas tinham (mesma transação).
            for tabela in _CAMPOS_DA_TRILHA:
                self.cursor.execute(f"SELECT * FROM {tabela} WHERE {filtro}", variantes)
                for linha in [dict(r) for r in self.cursor.fetchall()]:
                    self._registrar_apagamento(tabela, str(linha.get("periodo") or periodo), linha)
            for tabela in self.TABELAS_COM_PERIODO:
                self.cursor.execute(f"DELETE FROM {tabela} WHERE {filtro}", variantes)
                removidos[tabela] = int(self.cursor.rowcount or 0)
            self.conn.commit()
        except Exception:
            self.conn.rollback()  # tudo ou nada: não deixa o período meio apagado
            raise
        return removidos
        
        
        
    # ==========================================
    # PMPV MENSAL
    # ==========================================

    def salvar_pmpv_mensal(self, periodo: str, pmpv: float):
        """Grava (ou substitui) o PMPV em R$/m³ para um período mensal."""
        periodo = self._normalizar_periodo(periodo)
        self._registrar_alteracoes("pmpv_mensal", periodo, self._primeiro_por_periodo("pmpv_mensal", periodo),
                                   {"pmpv": pmpv})
        self.cursor.execute("""
            INSERT OR REPLACE INTO pmpv_mensal (periodo, pmpv, data_atualizacao)
            VALUES (?, ?, CURRENT_TIMESTAMP)
        """, (periodo, pmpv))
        self.conn.commit()

    def buscar_pmpv_mensal(self, periodo: str):
        """Retorna o PMPV em R$/m³ para o período, ou None se não encontrado."""
        row = self._primeiro_por_periodo("pmpv_mensal", periodo)
        return float(row["pmpv"]) if row else None

    def listar_pmpv_mensal(self) -> List[Dict]:
        """Lista todos os PMPVs mensais salvos, do mais recente ao mais antigo."""
        self.cursor.execute(
            "SELECT periodo, pmpv, data_atualizacao FROM pmpv_mensal ORDER BY data_atualizacao DESC"
        )
        return self._deduplicar_periodos([dict(r) for r in self.cursor.fetchall()], ("pmpv",))

    def salvar_vp_periodo(self, periodo: str, vp: float, sessao_id: int | None = None):
        """Grava (ou substitui) o VP em m³ de um mês do calendário (tabela vp_mensal)."""
        periodo = self._normalizar_periodo(periodo)
        self.cursor.execute("""
            INSERT OR REPLACE INTO vp_mensal (periodo, vp, sessao_id, data_atualizacao)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        """, (periodo, vp, sessao_id))
        self.conn.commit()

    def buscar_vp_periodo(self, periodo: str):
        """VP em m³ do mês do calendário, ou None se o PMPV desse mês não foi salvo."""
        row = self._primeiro_por_periodo("vp_mensal", periodo)
        return float(row["vp"]) if row else None

    def listar_sessoes_id_nome(self) -> List[Dict]:
        """Sessões PMPV (id, nome), da mais recente para a mais antiga."""
        self.cursor.execute("SELECT id, nome FROM sessoes ORDER BY id DESC")
        return [dict(r) for r in self.cursor.fetchall()]

    def listar_historico_pmpv(self) -> List[Dict]:
        """Sessões PMPV com o último resultado de cada uma, da mais recente para a mais antiga."""
        self.cursor.execute("""
            SELECT
                s.id,
                s.nome,
                strftime('%d/%m/%Y %H:%M', s.data_criacao) AS data_criacao,
                COALESCE(r.pmpv_trimestral, 0.0) AS pmpv,
                COALESCE(r.conta_grafica, 0.0)   AS conta_grafica,
                COALESCE(r.preco_final, 0.0)     AS preco_final,
                COALESCE(r.vp_total, 0.0)        AS vp
            FROM sessoes s
            LEFT JOIN resultados r ON r.id = (
                SELECT MAX(id) FROM resultados WHERE sessao_id = s.id
            )
            ORDER BY s.id DESC
        """)
        return [dict(r) for r in self.cursor.fetchall()]

    def salvar_vp_mensal(self, periodo: str, vp: float):
        """Salva/atualiza apenas o Volume Prospectivo em sr_resultados para um período."""
        periodo = self._normalizar_periodo(periodo)
        self.cursor.execute(
            """INSERT INTO sr_resultados (periodo, vp)
               VALUES (?, ?)
               ON CONFLICT(periodo) DO UPDATE SET vp = excluded.vp,
                   data_atualizacao = CURRENT_TIMESTAMP""",
            (periodo, vp),
        )
        self.conn.commit()

    # ==========================================
    # AUDITORIA XML
    # ==========================================

    def salvar_auditoria_itens(self, periodo: str, itens: List[Dict]):
        """Apaga os itens existentes do período e salva a nova lista."""
        periodo = self._normalizar_periodo(periodo)
        self.cursor.execute("DELETE FROM auditoria_itens WHERE periodo = ?", (periodo,))
        for it in itens:
            self.cursor.execute("""
                INSERT INTO auditoria_itens
                    (periodo, empresa, tipo, numero, valor_total, icms, pis, cofins, volume_total, cgr_liquido)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                periodo,
                it.get("empresa", ""),
                it.get("tipo", ""),
                it.get("numero", ""),
                it.get("valor_total", 0.0),
                it.get("icms", 0.0),
                it.get("pis", 0.0),
                it.get("cofins", 0.0),
                it.get("volume_total", 0.0),
                it.get("cgr_liquido", 0.0),
            ))
        self.conn.commit()

    def incluir_auditoria_item(self, periodo: str, item: Dict) -> int:
        """Acrescenta UMA nota ao mês (sem apagar as outras). Devolve o id da nota nova."""
        periodo = self._normalizar_periodo(periodo)
        self.cursor.execute("""
            INSERT INTO auditoria_itens
                (periodo, empresa, tipo, numero, valor_total, icms, pis, cofins, volume_total, cgr_liquido, origem, motivo)
            VALUES (?, ?, ?, ?, ?, 0, 0, 0, ?, ?, ?, ?)
        """, (
            periodo, item.get("empresa", ""), item.get("tipo", ""), item.get("numero", ""),
            item.get("valor_total", 0.0), item.get("volume_total", 0.0), item.get("cgr_liquido", 0.0),
            item.get("origem", ""), item.get("motivo", ""),
        ))
        self.conn.commit()
        return int(self.cursor.lastrowid)

    def substituir_pendencias_auditoria(self, periodo: str, decisao: str | None, notas: List[Dict], motivo: str = "") -> None:
        """Troca as pendências do mês pelas desta gravação (lista vazia = nenhuma pendência) e anota
        cada uma na trilha (consolidacao, campo "nota_faltante", valor = CGR da nota). Faz o commit."""
        periodo = self._normalizar_periodo(periodo)
        variantes = self._variantes_periodo(periodo)
        marcas = ", ".join("?" for _ in variantes)
        self.cursor.execute(f"DELETE FROM auditoria_pendencias WHERE periodo IN ({marcas})", variantes)
        nome = (_ATOR_ALTERACAO.get() or {}).get("nome")
        for n in notas:
            cgr = float(n.get("cgr_liquido") or 0.0)
            self.cursor.execute(
                "INSERT INTO auditoria_pendencias (periodo, empresa, numero, cgr_liquido, decisao, motivo, usuario_nome) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (periodo, n["empresa"], n["numero"], cgr, decisao, motivo, nome),
            )
            frase = (f"Nota {n['numero']} de {n['empresa']} incluída no CGR; chega depois do período, conferir e regularizar"
                     if decisao == "incluida" else f"Gravado sem a nota {n['numero']} de {n['empresa']}, que está só na planilha")
            self._inserir_na_trilha("consolidacao", periodo, "nota_faltante", None, cgr, "nota_faltante", frase)
        self.conn.commit()

    def remover_pendencias_auditoria(self, periodo: str, ids: List[int]) -> None:
        """Apaga só as pendências indicadas (pelo id) do mês; as demais ficam. Faz o commit."""
        variantes = self._variantes_periodo(self._normalizar_periodo(periodo))
        if not ids or not variantes:
            return
        marcas_p = ", ".join("?" for _ in variantes)
        marcas_i = ", ".join("?" for _ in ids)
        self.cursor.execute(
            f"DELETE FROM auditoria_pendencias WHERE periodo IN ({marcas_p}) AND id IN ({marcas_i})", (*variantes, *ids))
        self.conn.commit()

    def listar_pendencias_auditoria(self, periodo: str | None = None) -> List[Dict]:
        """Pendências de nota faltante gravadas (todas, ou só as do mês)."""
        if periodo:
            variantes = self._variantes_periodo(periodo)
            if not variantes:
                return []
            marcas = ", ".join("?" for _ in variantes)
            self.cursor.execute(f"SELECT * FROM auditoria_pendencias WHERE periodo IN ({marcas}) ORDER BY id", variantes)
        else:
            self.cursor.execute("SELECT * FROM auditoria_pendencias ORDER BY periodo, id")
        return [dict(r) for r in self.cursor.fetchall()]

    def remover_item_do_periodo(self, tabela: str, periodo: str, item_id: int) -> bool:
        """Apaga UMA nota gravada (pelo id) se ela é do período. True = apagou.
        Só as tabelas que guardam notas; o id sozinho não basta: precisa ser do mês pedido."""
        if tabela not in ("concilia_itens", "ret_itens", "auditoria_itens"):
            raise ValueError(f"Tabela não permitida: {tabela}")
        variantes = self._variantes_periodo(periodo)
        if not variantes:
            return False
        marcas = ", ".join("?" for _ in variantes)
        self.cursor.execute(f"DELETE FROM {tabela} WHERE id = ? AND periodo IN ({marcas})", (item_id, *variantes))
        self.conn.commit()
        return self.cursor.rowcount > 0

    def listar_auditoria_itens(self, periodo: str | None = None) -> List[Dict]:
        if periodo:
            registros = self._buscar_por_periodo("auditoria_itens", periodo, order_by="empresa, tipo, id DESC")
            return registros
        else:
            self.cursor.execute(
                "SELECT * FROM auditoria_itens ORDER BY periodo DESC, empresa, tipo"
            )
        return [dict(r) for r in self.cursor.fetchall()]

    def listar_periodos_auditoria(self) -> List[str]:
        self.cursor.execute(
            "SELECT DISTINCT periodo FROM auditoria_itens ORDER BY periodo DESC"
        )
        vistos = []
        for row in self.cursor.fetchall():
            periodo = self._normalizar_periodo(row[0])
            if periodo and periodo not in vistos:
                vistos.append(periodo)
        return vistos

    # ==========================================
    # RET
    # ==========================================

    def salvar_ret_itens(self, periodo: str, itens: List[Dict]):
        """Apaga os itens existentes do período e salva a nova lista."""
        periodo = self._normalizar_periodo(periodo)
        self.cursor.execute("DELETE FROM ret_itens WHERE periodo = ?", (periodo,))
        for it in itens:
            self.cursor.execute("""
                INSERT INTO ret_itens
                    (periodo, arquivo, tipo_encargo, empresa, nota_tipo, numero_nd,
                     data_vencimento, valor_total, moeda, contrib_ec)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                periodo,
                it.get("arquivo", ""),
                it.get("tipo_encargo", ""),
                it.get("empresa", ""),
                it.get("nota_tipo", ""),
                it.get("numero_nd", ""),
                it.get("data_vencimento", ""),
                it.get("valor_total", 0.0),
                it.get("moeda_detectada", "BRL"),
                it.get("contrib_ec", ""),
            ))
        self.conn.commit()

    def listar_ret_itens(self, periodo: str | None = None) -> List[Dict]:
        if periodo:
            registros = self._buscar_por_periodo("ret_itens", periodo, order_by="tipo_encargo, empresa, id DESC")
            return registros
        else:
            self.cursor.execute(
                "SELECT * FROM ret_itens ORDER BY periodo DESC, tipo_encargo, empresa"
            )
        return [dict(r) for r in self.cursor.fetchall()]

    def listar_periodos_ret(self) -> List[str]:
        self.cursor.execute(
            "SELECT DISTINCT periodo FROM ret_itens ORDER BY periodo DESC"
        )
        vistos = []
        for row in self.cursor.fetchall():
            periodo = self._normalizar_periodo(row[0])
            if periodo and periodo not in vistos:
                vistos.append(periodo)
        return vistos

    # ==========================================
    # CONCILIAÇÃO RP
    # ==========================================

    def salvar_concilia_itens(self, periodo: str, itens: List[Dict]):
        """Apaga os itens existentes do período e salva a nova lista."""
        periodo = self._normalizar_periodo(periodo)
        self.cursor.execute("DELETE FROM concilia_itens WHERE periodo = ?", (periodo,))
        for it in itens:
            self.cursor.execute("""
                INSERT INTO concilia_itens (periodo, arquivo, categoria, valor, status, metodo)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                periodo,
                it.get("arquivo", it.get("file_name", "")),
                it.get("categoria", it.get("category", "")),
                it.get("valor", it.get("amount", 0.0)),
                it.get("status", ""),
                it.get("metodo", it.get("method", "")),
            ))
        self.conn.commit()

    def listar_concilia_itens(self, periodo: str | None = None) -> List[Dict]:
        if periodo:
            registros = self._buscar_por_periodo("concilia_itens", periodo, order_by="categoria, arquivo, id DESC")
            return registros
        else:
            self.cursor.execute(
                "SELECT * FROM concilia_itens ORDER BY periodo DESC, categoria, arquivo"
            )
        return [dict(r) for r in self.cursor.fetchall()]

    def listar_periodos_concilia(self) -> List[str]:
        self.cursor.execute(
            "SELECT DISTINCT periodo FROM concilia_itens ORDER BY periodo DESC"
        )
        vistos = []
        for row in self.cursor.fetchall():
            periodo = self._normalizar_periodo(row[0])
            if periodo and periodo not in vistos:
                vistos.append(periodo)
        return vistos

    # ==========================================
    # SR
    # ==========================================

    def salvar_sr(self, periodo: str, vp: float, vf: float, pr: float, sr: float):
        periodo = self._normalizar_periodo(periodo)
        self._registrar_alteracoes("sr_resultados", periodo, self._primeiro_por_periodo("sr_resultados", periodo),
                                   {"vp": vp, "vf": vf, "pr": pr, "sr": sr})
        self.cursor.execute("""
            INSERT OR REPLACE INTO sr_resultados (periodo, vp, vf, pr, sr, data_atualizacao)
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        """, (periodo, vp, vf, pr, sr))
        self.conn.commit()

    def salvar_sr_trimestre(self, trimestre: str, meses: list[dict]):
        """Salva os dados mensais do SR trimestral.
        Cada dict em meses deve ter: mes, vp, vf, pr, selic_mensal,
        diferenca, sr_parcela, sr_selic, sr_anterior, total.
        """
        for m in meses:
            self.cursor.execute("""
                INSERT INTO sr_trimestre
                    (trimestre, mes, vp, vf, pr, selic_mensal,
                     diferenca, sr_parcela, sr_selic, sr_anterior, total,
                     data_atualizacao)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP)
                ON CONFLICT(trimestre, mes) DO UPDATE SET
                    vp=excluded.vp, vf=excluded.vf, pr=excluded.pr,
                    selic_mensal=excluded.selic_mensal,
                    diferenca=excluded.diferenca,
                    sr_parcela=excluded.sr_parcela,
                    sr_selic=excluded.sr_selic,
                    sr_anterior=excluded.sr_anterior,
                    total=excluded.total,
                    data_atualizacao=CURRENT_TIMESTAMP
            """, (
                trimestre, m["mes"],
                m.get("vp", 0), m.get("vf", 0), m.get("pr", 0),
                m.get("selic_mensal", 0), m.get("diferenca", 0),
                m.get("sr_parcela", 0), m.get("sr_selic", 0),
                m.get("sr_anterior", 0), m.get("total", 0),
            ))
        self.conn.commit()

    def buscar_sr_trimestre(self, trimestre: str) -> list[dict]:
        self.cursor.execute(
            "SELECT * FROM sr_trimestre WHERE trimestre=? ORDER BY id",
            (trimestre,)
        )
        return [dict(r) for r in self.cursor.fetchall()]

    def listar_sr_trimestres(self) -> list[str]:
        self.cursor.execute(
            "SELECT DISTINCT trimestre FROM sr_trimestre ORDER BY trimestre DESC"
        )
        return [r[0] for r in self.cursor.fetchall()]

    def buscar_sr(self, periodo: str) -> Dict:
        return self._primeiro_por_periodo("sr_resultados", periodo)

    def listar_sr(self) -> List[Dict]:
        self.cursor.execute("SELECT * FROM sr_resultados ORDER BY data_atualizacao DESC")
        return self._deduplicar_periodos([dict(r) for r in self.cursor.fetchall()], ("vp", "vf", "pr", "sr"))

    # ==========================================
    # PR (PREÇO REGULATÓRIO FINAL)
    # ==========================================

    def salvar_pr(self, periodo: str, scg: float, sr: float, vp: float, pr: float):
        periodo = self._normalizar_periodo(periodo)
        antigo = self._primeiro_por_periodo("pr_resultados", periodo)
        if antigo and (antigo.get("origem") or "") == "manual":
            # O PR calculado substitui um PR digitado à mão: a trilha registra a troca mesmo com o valor igual.
            ant = None if antigo.get("pr") is None else float(antigo["pr"])
            self._inserir_na_trilha("pr_resultados", periodo, "pr", ant, float(pr), "substitui_manual",
                                    f"PR calculado substituiu o PR informado à mão ({antigo.get('motivo') or 'sem motivo'})")
            self._registrar_alteracoes("pr_resultados", periodo, antigo, {"scg": scg, "sr": sr, "vp": vp})
        else:
            self._registrar_alteracoes("pr_resultados", periodo, antigo, {"scg": scg, "sr": sr, "vp": vp, "pr": pr})
        self.cursor.execute("""
            INSERT OR REPLACE INTO pr_resultados (periodo, scg, sr, vp, pr, data_atualizacao)
            VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        """, (periodo, scg, sr, vp, pr))
        self.conn.commit()

    def salvar_pr_manual(self, periodo: str, pr: float, motivo: str) -> None:
        """Grava o PR DIGITADO pelo analista: origem "manual", motivo e quem gravou. SCG, SR e VP ficam em 0
        (não houve apuração). Vai para a trilha com origem "manual" e o motivo. Quem chama já validou a entrada."""
        periodo = self._normalizar_periodo(periodo)
        antigo = self._primeiro_por_periodo("pr_resultados", periodo)
        ant = None if (antigo or {}).get("pr") is None else float(antigo["pr"])
        ator = ator_da_alteracao() or {}
        if ant is None or abs(ant - float(pr)) > _TOLERANCIA_ALTERACAO:
            self._inserir_na_trilha("pr_resultados", periodo, "pr", ant, float(pr), "manual", motivo)
        self.cursor.execute("""
            INSERT OR REPLACE INTO pr_resultados (periodo, scg, sr, vp, pr, data_atualizacao, origem, motivo, usuario_nome)
            VALUES (?, 0, 0, 0, ?, CURRENT_TIMESTAMP, 'manual', ?, ?)
        """, (periodo, pr, motivo, ator.get("nome") or ""))
        self.conn.commit()

    def buscar_pr(self, periodo: str) -> Dict:
        return self._primeiro_por_periodo("pr_resultados", periodo)

    def contar_pr(self, periodo: str) -> int:
        """Quantas linhas de `pr_resultados` têm esta chave (com as variantes do período). NÃO apaga nada."""
        variantes = self._variantes_periodo(periodo)
        if not variantes:
            return 0
        self.cursor.execute(
            f"SELECT COUNT(*) FROM pr_resultados WHERE periodo IN ({', '.join('?' for _ in variantes)})", variantes)
        return int(self.cursor.fetchone()[0])

    def apagar_pr(self, periodo: str) -> int:
        """Apaga o PR desta chave (só `pr_resultados`; o PV não é tocado). Devolve quantas linhas saíram."""
        variantes = self._variantes_periodo(periodo)
        if not variantes:
            return 0
        antigo = self._primeiro_por_periodo("pr_resultados", periodo)
        self.cursor.execute(
            f"DELETE FROM pr_resultados WHERE periodo IN ({', '.join('?' for _ in variantes)})", variantes)
        apagadas = int(self.cursor.rowcount or 0)
        if apagadas and antigo and antigo.get("pr") is not None:
            # Apagar também fica na trilha: o PR foi de X para "sem valor" (valor_novo vazio).
            self._inserir_na_trilha("pr_resultados", self._normalizar_periodo(periodo), "pr",
                                    float(antigo["pr"]), None, "apagar")
        self.conn.commit()
        return apagadas

    def listar_pr(self) -> List[Dict]:
        self.cursor.execute("SELECT * FROM pr_resultados ORDER BY data_atualizacao DESC")
        return self._deduplicar_periodos([dict(r) for r in self.cursor.fetchall()], ("scg", "sr", "vp", "pr"))

    # ==========================================
    # PV (PREÇO FINAL = PMPV + PR)
    # ==========================================

    def salvar_pv(self, periodo: str, pmpv: float, pr: float, pv: float):
        periodo = self._normalizar_periodo(periodo)
        self._registrar_alteracoes("pv_resultados", periodo, self._primeiro_por_periodo("pv_resultados", periodo),
                                   {"pmpv": pmpv, "pr": pr, "pv": pv})
        self.cursor.execute("""
            INSERT OR REPLACE INTO pv_resultados (periodo, pmpv, pr, pv, data_atualizacao)
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
        """, (periodo, pmpv, pr, pv))
        self.conn.commit()

    def buscar_pv(self, periodo: str) -> Dict:
        return self._primeiro_por_periodo("pv_resultados", periodo)

    def salvar_pv_lote(self, periodos: List[str], pmpv: float, pr: float, pv: float):
        """Grava o mesmo PV em vários períodos numa transação só (tudo ou nada).
        A trilha anota só o 1º período (a chave do trimestre): os meses repetem o mesmo valor."""
        try:
            if periodos:
                primeiro = self._normalizar_periodo(periodos[0])
                self._registrar_alteracoes("pv_resultados", primeiro, self._primeiro_por_periodo("pv_resultados", primeiro),
                                           {"pmpv": pmpv, "pr": pr, "pv": pv})
            for periodo in periodos:
                self.cursor.execute("""
                    INSERT OR REPLACE INTO pv_resultados (periodo, pmpv, pr, pv, data_atualizacao)
                    VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                """, (self._normalizar_periodo(periodo), pmpv, pr, pv))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def listar_pv(self) -> List[Dict]:
        """PVs mensais. As chaves de trimestre ("Fev - Abr/2026") ficam de fora:
        o Excel Final e o histórico do desktop leem esta lista como meses."""
        self.cursor.execute(
            "SELECT * FROM pv_resultados WHERE periodo NOT LIKE '% - %' ORDER BY data_atualizacao DESC"
        )
        return self._deduplicar_periodos([dict(r) for r in self.cursor.fetchall()], ("pmpv", "pr", "pv"))

    def listar_pv_trimestres(self) -> List[Dict]:
        """PVs gravados por TRIMESTRE fiscal (chave "Fev - Abr/2026"), do mais recente ao mais antigo.
        São as linhas que `listar_pv` deixa de fora."""
        self.cursor.execute(
            "SELECT * FROM pv_resultados WHERE periodo LIKE '% - %' ORDER BY data_atualizacao DESC"
        )
        return self._deduplicar_periodos([dict(r) for r in self.cursor.fetchall()], ("pmpv", "pr", "pv"))

    # ==========================================
    # CGF RESUMO
    # ==========================================

    def salvar_cgf_resumo(self, periodo: str, volume_faturado: float, volume_canceladas: float,
                           volume_devolucoes: float, volume_consumo_proprio: float, volume_final: float):
        periodo = self._normalizar_periodo(periodo)
        self.cursor.execute("""
            INSERT OR REPLACE INTO cgf_resumo
                (periodo, volume_faturado, volume_canceladas, volume_devolucoes,
                 volume_consumo_proprio, volume_final, data_atualizacao)
            VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        """, (periodo, volume_faturado, volume_canceladas, volume_devolucoes,
              volume_consumo_proprio, volume_final))
        self.conn.commit()

    def buscar_cgf_resumo(self, periodo: str) -> Dict:
        return self._primeiro_por_periodo("cgf_resumo", periodo)

    def listar_cgf_resumos(self) -> List[Dict]:
        self.cursor.execute("SELECT * FROM cgf_resumo ORDER BY data_atualizacao DESC")
        return self._deduplicar_periodos([dict(r) for r in self.cursor.fetchall()], (
            "volume_faturado",
            "volume_canceladas",
            "volume_devolucoes",
            "volume_consumo_proprio",
            "volume_final",
        ))

    def salvar_sessao_excel_final(self, nome: str, caminho_arquivo: str, ativo: bool = True) -> int:
        self.cursor.execute(
            "SELECT id FROM excel_final_sessoes WHERE nome = ? ORDER BY data_atualizacao DESC LIMIT 1",
            (nome,),
        )
        row = self.cursor.fetchone()
        if ativo:
            self.cursor.execute("UPDATE excel_final_sessoes SET ativo = 0")

        if row:
            self.cursor.execute(
                """
                UPDATE excel_final_sessoes
                SET caminho_arquivo = ?, ativo = ?, data_atualizacao = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (caminho_arquivo, 1 if ativo else 0, row[0]),
            )
            sessao_id = row[0]
        else:
            self.cursor.execute(
                """
                INSERT INTO excel_final_sessoes (nome, caminho_arquivo, ativo, data_atualizacao)
                VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                """,
                (nome, caminho_arquivo, 1 if ativo else 0),
            )
            sessao_id = self.cursor.lastrowid
        self.conn.commit()
        return sessao_id

    def buscar_sessao_excel_final_por_nome(self, nome: str) -> Dict | None:
        self.cursor.execute(
            "SELECT * FROM excel_final_sessoes WHERE nome = ? ORDER BY data_atualizacao DESC LIMIT 1",
            (nome,),
        )
        row = self.cursor.fetchone()
        return dict(row) if row else None

    def buscar_sessao_excel_final_ativa(self) -> Dict | None:
        self.cursor.execute(
            "SELECT * FROM excel_final_sessoes WHERE ativo = 1 ORDER BY data_atualizacao DESC LIMIT 1"
        )
        row = self.cursor.fetchone()
        return dict(row) if row else None

    def listar_sessoes_excel_final(self) -> List[Dict]:
        self.cursor.execute(
            """
            SELECT *
            FROM excel_final_sessoes
            ORDER BY ativo DESC, data_atualizacao DESC
            """
        )
        return [dict(r) for r in self.cursor.fetchall()]

    def desativar_sessao_excel_final_ativa(self):
        self.cursor.execute("UPDATE excel_final_sessoes SET ativo = 0 WHERE ativo = 1")
        self.conn.commit()

    def zerar_sessao_excel_final(self, nome_sessao_fixa: str, caminho_fixo: str):
        """Limpa execuções da sessão fixa e a reativa zerada, pronta para novo ciclo."""
        self.cursor.execute("UPDATE excel_final_sessoes SET ativo = 0")
        self.cursor.execute(
            "DELETE FROM excel_final_execucoes WHERE nome_sessao = ?",
            (nome_sessao_fixa,),
        )
        self.cursor.execute(
            "SELECT id FROM excel_final_sessoes WHERE nome = ?",
            (nome_sessao_fixa,),
        )
        row = self.cursor.fetchone()
        if row:
            self.cursor.execute(
                "UPDATE excel_final_sessoes SET caminho_arquivo = ?, ativo = 1, data_atualizacao = CURRENT_TIMESTAMP WHERE id = ?",
                (caminho_fixo, row[0]),
            )
        else:
            self.cursor.execute(
                "INSERT INTO excel_final_sessoes (nome, caminho_arquivo, ativo, data_atualizacao) VALUES (?, ?, 1, CURRENT_TIMESTAMP)",
                (nome_sessao_fixa, caminho_fixo),
            )
        self.conn.commit()

    def registrar_execucao_excel_final(
        self,
        nome_sessao: str,
        periodo: str,
        etapa: str,
        caminho_arquivo: str,
    ) -> int:
        """
        Registra execução por etapa no Excel final cumulativo.

        Chave lógica: nome_sessao + periodo + etapa
        - Se já existir, incrementa o contador `execucao` e atualiza timestamp/caminho.
        - Se não existir, cria com `execucao = 1`.
        """
        periodo = self._normalizar_periodo(periodo)
        self.cursor.execute(
            """
            SELECT id, execucao
            FROM excel_final_execucoes
            WHERE nome_sessao = ? AND periodo = ? AND etapa = ?
            LIMIT 1
            """,
            (nome_sessao, periodo, etapa),
        )
        row = self.cursor.fetchone()

        if row:
            novo_valor = int(row["execucao"] or 0) + 1
            self.cursor.execute(
                """
                UPDATE excel_final_execucoes
                SET execucao = ?, caminho_arquivo = ?, data_atualizacao = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (novo_valor, caminho_arquivo, row["id"]),
            )
            self.conn.commit()
            return novo_valor

        self.cursor.execute(
            """
            INSERT INTO excel_final_execucoes
                (nome_sessao, periodo, etapa, execucao, caminho_arquivo, data_atualizacao)
            VALUES (?, ?, ?, 1, ?, CURRENT_TIMESTAMP)
            """,
            (nome_sessao, periodo, etapa, caminho_arquivo),
        )
        self.conn.commit()
        return 1

    def listar_execucoes_excel_final(self, nome_sessao: str | None = None, periodo: str | None = None) -> List[Dict]:
        if periodo:
            variantes = self._variantes_periodo(periodo)
            placeholders = ", ".join("?" for _ in variantes)
        if nome_sessao and periodo:
            self.cursor.execute(
                """
                SELECT *
                FROM excel_final_execucoes
                WHERE nome_sessao = ? AND periodo IN ({})
                ORDER BY data_atualizacao DESC, etapa
                """.format(placeholders),
                (nome_sessao, *variantes),
            )
        elif nome_sessao:
            self.cursor.execute(
                """
                SELECT *
                FROM excel_final_execucoes
                WHERE nome_sessao = ?
                ORDER BY data_atualizacao DESC, periodo, etapa
                """,
                (nome_sessao,),
            )
        elif periodo:
            self.cursor.execute(
                """
                SELECT *
                FROM excel_final_execucoes
                WHERE periodo IN ({})
                ORDER BY data_atualizacao DESC, nome_sessao, etapa
                """.format(placeholders),
                variantes,
            )
        else:
            self.cursor.execute(
                """
                SELECT *
                FROM excel_final_execucoes
                ORDER BY data_atualizacao DESC, nome_sessao, periodo, etapa
                """
            )
        return [dict(r) for r in self.cursor.fetchall()]

    # ==========================================
    # SESSÕES COM VOLUMES (PMPV)
    # ==========================================

    def listar_sessoes_com_volumes(self, periodo: str | None = None) -> List[Dict]:
        """
        Lista sessões salvas com seus respectivos VP e VF.

        Se `periodo` for fornecido, retorna apenas a sessão mais recente cujo
        nome contenha o período (ex: 'PMPV_Mai_Jul_2025') OU a sessão mais
        recente salva no dia do período — evitando sessões de teste antigas.
        Quando `periodo` é None, retorna todas as sessões.

        - VP = soma de 'volume' informado em dados_mes.
        - VF = volume faturado real do trimestre.
        """
        base_query = """
            SELECT
                s.id,
                s.nome,
                strftime('%d/%m/%Y %H:%M', s.data_criacao) AS data_criacao,
                COALESCE(r.vf_total, (
                    SELECT SUM(dm.volume)
                    FROM dados_mes dm
                    WHERE dm.sessao_id = s.id
                ), 0.0) AS vf,
                COALESCE(r.vp_total, (
                    SELECT SUM(dm2.volume)
                    FROM dados_mes dm2
                    WHERE dm2.sessao_id = s.id
                ), 0.0) AS vp
            FROM sessoes s
            LEFT JOIN (
                SELECT r1.*
                FROM resultados r1
                INNER JOIN (
                    SELECT sessao_id, MAX(id) AS max_id
                    FROM resultados
                    GROUP BY sessao_id
                ) ult ON ult.max_id = r1.id
            ) r ON r.sessao_id = s.id
        """
        if periodo:
            # Retorna apenas a sessão mais recente (a que acabou de ser salva)
            self.cursor.execute(base_query + " ORDER BY s.data_criacao DESC LIMIT 1")
        else:
            self.cursor.execute(base_query + " ORDER BY s.data_criacao DESC")
        return [dict(row) for row in self.cursor.fetchall()]

    def backup(self, pasta_destino: str | None = None) -> str | None:
        """Cria uma cópia de segurança do banco com timestamp no nome.

        Use antes de operações destrutivas. Retorna o caminho do backup ou
        None em caso de falha (sem interromper o fluxo principal).
        """
        import shutil
        from datetime import datetime

        try:
            origem = Path(self.db_path)
            if not origem.exists():
                return None
            destino_dir = Path(pasta_destino) if pasta_destino else origem.parent / "backups"
            destino_dir.mkdir(parents=True, exist_ok=True)
            carimbo = datetime.now().strftime("%Y%m%d_%H%M%S")
            destino = destino_dir / f"{origem.stem}.backup_{carimbo}{origem.suffix}"
            shutil.copy2(origem, destino)
            logger.info("Backup do banco criado em %s", destino)
            return str(destino)
        except OSError:
            logger.exception("Falha ao criar backup do banco")
            return None

    def listar_periodos_distintos(self, tabela: str, col_periodo: str = "periodo") -> list[str]:
        """Retorna todos os valores distintos de uma coluna de período em uma tabela.

        Equivalente a SELECT DISTINCT {col_periodo} FROM {tabela}, mas sem
        expor o cursor publicamente.
        """
        tabela = self._validar_tabela(tabela)
        col_periodo = self._validar_identificador(col_periodo)
        self.cursor.execute(f"SELECT DISTINCT {col_periodo} FROM {tabela} WHERE {col_periodo} IS NOT NULL")
        return [r[0] for r in self.cursor.fetchall() if r[0]]

    def buscar_resultado_sessao(self, sessao_id: int) -> dict | None:
        """Retorna o resultado mais recente (linha com maior id) de uma sessão PMPV."""
        self.cursor.execute(
            "SELECT * FROM resultados WHERE sessao_id = ? ORDER BY id DESC LIMIT 1",
            (sessao_id,)
        )
        row = self.cursor.fetchone()
        return dict(row) if row else None

    def buscar_pmpv_por_periodo(self, periodo: str) -> float:
        """Retorna o valor de PMPV da tabela pmpv_mensal para um período, ou 0.0."""
        try:
            self.cursor.execute(
                "SELECT pmpv FROM pmpv_mensal WHERE periodo = ? LIMIT 1",
                (periodo,)
            )
            row = self.cursor.fetchone()
            return float(row[0]) if row else 0.0
        except Exception:
            return 0.0

    def fechar(self):
        if self.conn:
            self.conn.close()
            self.conn = None
            self.cursor = None