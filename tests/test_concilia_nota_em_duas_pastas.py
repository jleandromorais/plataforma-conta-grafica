"""A mesma nota guardada na pasta de receitas e na de despesas conta uma vez só (KLABIN NDTOPNREC03901, fev/26)."""
from __future__ import annotations

import pytest

from Src.Services.rp import servicos_concilia_lote as lote
from Src.Services.rp.servicos_concilia import PdfItem


def _item(nome, valor, categoria="Receita", pasta="TOP"):
    return PdfItem(file_name=nome, file_path=f"{pasta}/{nome}", category=categoria, amount=valor, status="OK", method="TEXTO_DIGITAL")


def test_mesma_nota_em_duas_pastas_entra_uma_vez():
    itens = [_item("2026.04.20 - KLABIN - NDTOPNREC03901 - Atualizada em 20.04.26.pdf", 25243.08, pasta="TOP"),
             _item("2026.04.20 - KLABIN - NDTOPNREC03901 -~7bf95f atualizada.pdf", 25243.08, pasta="(penalidade)")]
    unicos = lote.juntar_mesma_nota(itens)
    assert len(unicos) == 1 and unicos[0].file_path.startswith("TOP/")   # fica a primeira (pasta de receitas)


def test_prefere_a_atualizada_quando_so_uma_tem_atualiz_no_nome():
    itens = [_item("KLABIN - NDPFP03901.pdf", 100.0), _item("KLABIN - NDPFP03901 atualizada.pdf", 120.0)]
    unicos = lote.juntar_mesma_nota(itens)
    assert [i.amount for i in unicos] == [120.0]


def test_notas_diferentes_e_sem_numero_nao_sao_juntadas():
    itens = [_item("A - NDPFP00001.pdf", 10.0), _item("B - NDPFP00002.pdf", 20.0),
             _item("sem numero 1.pdf", 5.0), _item("sem numero 2.pdf", 5.0)]
    assert lote.juntar_mesma_nota(itens) == itens


def test_cancelada_fica_de_fora_da_juncao():
    itens = [_item("C - NDPFP00009 atualizado.pdf", 50.0), _item("C - NDPFP00009 cancelado.pdf", -50.0)]
    assert lote.juntar_mesma_nota(itens) == itens


def test_total_do_rp_nao_conta_a_nota_duas_vezes():
    itens = [_item("K - NDTOPNREC03901 atualizada.pdf", 25243.08), _item("K - NDTOPNREC03901 ~7bf atualizada.pdf", 25243.08)]
    assert lote.totais(lote.juntar_mesma_nota(itens))["total_receitas"] == pytest.approx(25243.08 * 0.9075)


@pytest.mark.parametrize("nome,esperado", [
    ("2026.04.20 - KLABIN - NDTOPNREC03901 -~7bf95f atualizada.pdf", "TOPNREC03901"),   # o 7 do código ~7bf95f não é do número
    ("2026.04.20 - KLABIN - NDTOPNREC03901 - Atualizada em 20.04.26.pdf", "TOPNREC03901"),
    ("AMBEV - NDPFP03882.pdf", "PFP03882"),
    ("ND - TOP NREC 03864.pdf", "TOPNREC03864"),
    ("TOP.NREC - 4430_4313.pdf", "TOPNREC44304313"),
    ("ND Petrolina_Penalidade.pdf", None),
])
def test_numero_da_nota_pelo_nome(nome, esperado):
    from Src.Services.rp.servicos_concilia import _numero_nd
    assert _numero_nd(nome) == esperado
