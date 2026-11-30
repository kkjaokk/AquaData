import importlib.util

import pytest

from app.services.model_comparison import (
    ALL_MODELS,
    MODEL_LABELS,
    ModelKind,
    run_comparison,
)
from app.services.simulation import SCENARIOS_BY_KEY, run_study, true_slope_s

SEED = 2026
N_SERIES = 30  # séries por cenário nos testes (o estudo completo usa 1.000)
HAS_XGBOOST = importlib.util.find_spec("xgboost") is not None
KINDS = ALL_MODELS if HAS_XGBOOST else tuple(k for k in ALL_MODELS if k != ModelKind.XGBOOST)
needs_xgboost = pytest.mark.skipif(not HAS_XGBOOST, reason="xgboost não instalado")


def test_quatro_tecnicas_com_rotulos():
    assert set(ALL_MODELS) == {
        ModelKind.LINEAR,
        ModelKind.TREE,
        ModelKind.FOREST,
        ModelKind.XGBOOST,
    }
    assert MODEL_LABELS[ModelKind.LINEAR] == "Regressão Linear"
    assert MODEL_LABELS[ModelKind.XGBOOST] == "XGBoost"


def test_regressao_linear_reproduz_o_estudo_do_aq21():
    """Mesmas séries e mesmo modelo: os números da RL batem com os do AQ-21."""
    cenario = SCENARIOS_BY_KEY["competicao"]
    comparacao = run_comparison(cenario, N_SERIES, SEED, kinds=(ModelKind.LINEAR,))
    estudo = run_study(cenario, N_SERIES, SEED)
    linear = comparacao.models[ModelKind.LINEAR]
    assert linear.mae_s == pytest.approx(estudo.mae_s)
    assert linear.mape_pct == pytest.approx(estudo.mape_pct)
    assert linear.next_error_s == pytest.approx(estudo.next_error_s)


def test_sem_ruido_a_rl_e_exata_na_tendencia_linear():
    cenario = SCENARIOS_BY_KEY["melhora"]
    resultado = run_comparison(cenario, 3, SEED, kinds=(ModelKind.LINEAR,), noise=False)
    linear = resultado.models[ModelKind.LINEAR]
    assert linear.mean_mae_s == pytest.approx(0, abs=0.01)
    assert linear.next_bias_s == pytest.approx(0, abs=0.01)


def test_sem_ruido_a_arvore_nao_extrapola_a_tendencia():
    """Para a ordem seguinte, a árvore repete o último tempo visto e fica um passo atrás."""
    cenario = SCENARIOS_BY_KEY["melhora"]
    resultado = run_comparison(cenario, 3, SEED, kinds=(ModelKind.TREE,), noise=False)
    arvore = resultado.models[ModelKind.TREE]
    passo = abs(true_slope_s(cenario))  # 0,18 s por registro
    assert arvore.next_bias_s == pytest.approx(passo, abs=0.02)  # previsão mais lenta
    assert arvore.mean_mae_s > 0.1  # no teste também fica atrás da tendência


def test_sem_ruido_e_sem_tendencia_todas_acertam():
    cenario = SCENARIOS_BY_KEY["estavel"]
    resultado = run_comparison(cenario, 2, SEED, kinds=KINDS, noise=False)
    for modelo in resultado.models.values():
        assert modelo.mean_mae_s == pytest.approx(0, abs=0.01), modelo.label
        assert modelo.next_bias_s == pytest.approx(0, abs=0.01), modelo.label


@pytest.fixture(scope="module")
def melhora():
    return run_comparison(SCENARIOS_BY_KEY["melhora"], N_SERIES, SEED, kinds=KINDS)


def test_todas_as_tecnicas_avaliam_todas_as_series(melhora):
    for modelo in melhora.models.values():
        assert len(modelo.mae_s) == N_SERIES, modelo.label
        assert len(modelo.next_error_s) == N_SERIES, modelo.label
        assert modelo.mean_mae_s > 0, modelo.label
        assert modelo.mean_mape_pct > 0, modelo.label


def test_na_tendencia_linear_a_rl_erra_menos_que_a_arvore(melhora):
    linear = melhora.models[ModelKind.LINEAR]
    arvore = melhora.models[ModelKind.TREE]
    assert linear.mean_mae_s < arvore.mean_mae_s
    assert linear.next_mae_s < arvore.next_mae_s
    assert melhora.share_linear_better(ModelKind.TREE) > 0.5


def test_arvores_preveem_mais_lento_na_melhora(melhora):
    """Sem extrapolar, as técnicas baseadas em árvores ficam atrás de quem melhora."""
    for kind in KINDS:
        if kind == ModelKind.LINEAR:
            continue
        assert melhora.models[kind].next_bias_s > 0.05, MODEL_LABELS[kind]
    assert abs(melhora.models[ModelKind.LINEAR].next_bias_s) < 0.15


def test_fracao_rl_melhor_so_existe_contra_outra_tecnica(melhora):
    assert melhora.share_linear_better(ModelKind.LINEAR) is None
    share = melhora.share_linear_better(ModelKind.FOREST)
    assert 0 <= share <= 1


def test_mesma_semente_mesmo_resultado():
    cenario = SCENARIOS_BY_KEY["piora"]
    kinds = (ModelKind.LINEAR, ModelKind.FOREST)
    a = run_comparison(cenario, 5, SEED, kinds=kinds)
    b = run_comparison(cenario, 5, SEED, kinds=kinds)
    for kind in kinds:
        assert a.models[kind].mae_s == b.models[kind].mae_s
        assert a.models[kind].next_error_s == b.models[kind].next_error_s


@needs_xgboost
def test_xgboost_avalia_com_poucos_registros():
    resultado = run_comparison(
        SCENARIOS_BY_KEY["poucos"], 5, SEED, kinds=(ModelKind.XGBOOST,)
    )
    xgb = resultado.models[ModelKind.XGBOOST]
    assert len(xgb.mae_s) == 5
    assert xgb.mean_mae_s > 0