
from dataclasses import dataclass, field
from enum import StrEnum

import numpy as np
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_absolute_percentage_error
from sklearn.tree import DecisionTreeRegressor

from app.services.prediction import Record, split_sizes
from app.services.simulation import BASE_TIME_S, Scenario, simulate_series


class ModelKind(StrEnum):
    LINEAR = "linear"
    TREE = "tree"
    FOREST = "forest"
    XGBOOST = "xgboost"


MODEL_LABELS = {
    ModelKind.LINEAR: "Regressão Linear",
    ModelKind.TREE: "Árvore de Decisão",
    ModelKind.FOREST: "Random Forest",
    ModelKind.XGBOOST: "XGBoost",
}

ALL_MODELS: tuple[ModelKind, ...] = tuple(ModelKind)


def make_regressor(kind: ModelKind, seed: int):
    """Cria o modelo com os parâmetros padrão da biblioteca e semente fixa."""
    if kind == ModelKind.LINEAR:
        return LinearRegression()
    if kind == ModelKind.TREE:
        return DecisionTreeRegressor(random_state=seed)
    if kind == ModelKind.FOREST:
        return RandomForestRegressor(random_state=seed)
    if kind == ModelKind.XGBOOST:
        from xgboost import XGBRegressor  # só no requirements-dev.txt

        return XGBRegressor(random_state=seed, n_jobs=1, verbosity=0)
    raise ValueError(f"Técnica desconhecida: {kind}")


def _uses_competition(records: list[Record]) -> bool:
    """Mesma regra do sistema: a variável competição só entra com os dois tipos."""
    return len({r.is_competition for r in records}) == 2


def _features(orders: list[int], flags: list[bool], use_competition: bool) -> np.ndarray:
    columns = [orders]
    if use_competition:
        columns.append([1.0 if f else 0.0 for f in flags])
    return np.array(columns, dtype=float).T


def fit_predict(
    kind: ModelKind,
    train: list[Record],
    first_order: int,
    predict_orders: list[int],
    predict_flags: list[bool],
    seed: int,
) -> list[float]:
    """Ajusta a técnica nos registros de `train` e prevê nas ordens pedidas."""
    use_competition = _uses_competition(train)
    train_orders = list(range(first_order, first_order + len(train)))
    x_train = _features(train_orders, [r.is_competition for r in train], use_competition)
    y_train = np.array([r.value for r in train], dtype=float)
    model = make_regressor(kind, seed).fit(x_train, y_train)
    x_new = _features(predict_orders, predict_flags, use_competition)
    return [float(v) for v in model.predict(x_new)]


@dataclass(frozen=True)
class SeriesEvaluation:
    mae_s: float  # erro absoluto médio no conjunto de teste
    mape_pct: float  # erro percentual absoluto médio no conjunto de teste
    next_error_s: float  # previsto − verdadeiro, registro seguinte como treino


def evaluate_series(
    kind: ModelKind, records: list[Record], true_next_training_s: float, seed: int
) -> SeriesEvaluation:
    """Avalia uma técnica em uma série, do mesmo modo que o sistema avalia a RL."""
    n_train, _ = split_sizes(len(records))
    train, test = records[:n_train], records[n_train:]
    test_orders = list(range(n_train + 1, len(records) + 1))
    predicted = fit_predict(
        kind, train, 1, test_orders, [r.is_competition for r in test], seed
    )
    actual = [r.value for r in test]

    next_order = len(records) + 1
    (next_training,) = fit_predict(kind, records, 1, [next_order], [False], seed)
    return SeriesEvaluation(
        mae_s=float(mean_absolute_error(actual, predicted)),
        mape_pct=float(mean_absolute_percentage_error(actual, predicted) * 100),
        next_error_s=next_training - true_next_training_s,
    )


@dataclass
class ModelResult:
    kind: ModelKind
    mae_s: list[float] = field(default_factory=list)
    mape_pct: list[float] = field(default_factory=list)
    next_error_s: list[float] = field(default_factory=list)

    @property
    def label(self) -> str:
        return MODEL_LABELS[self.kind]

    @staticmethod
    def _mean(values: list[float]) -> float | None:
        return float(np.mean(values)) if values else None

    @property
    def mean_mae_s(self) -> float | None:
        return self._mean(self.mae_s)

    @property
    def mean_mape_pct(self) -> float | None:
        return self._mean(self.mape_pct)

    @property
    def next_bias_s(self) -> float | None:
        """Média de (previsto − verdadeiro): negativo = previsão otimista."""
        return self._mean(self.next_error_s)

    @property
    def next_mae_s(self) -> float | None:
        """Erro absoluto médio da previsão do registro seguinte."""
        return self._mean([abs(e) for e in self.next_error_s])


@dataclass
class ComparisonResult:
    scenario: Scenario
    n_series: int
    models: dict[ModelKind, ModelResult]

    def share_linear_better(self, kind: ModelKind) -> float | None:
        """Fração das séries em que a RL teve MAE de teste menor que a técnica `kind`."""
        linear = self.models.get(ModelKind.LINEAR)
        other = self.models.get(kind)
        if linear is None or other is None or kind == ModelKind.LINEAR or not linear.mae_s:
            return None
        wins = sum(lin < oth for lin, oth in zip(linear.mae_s, other.mae_s, strict=True))
        return wins / len(linear.mae_s)


def run_comparison(
    scenario: Scenario,
    n_series: int,
    seed: int,
    kinds: tuple[ModelKind, ...] = ALL_MODELS,
    base_s: float = BASE_TIME_S,
    noise: bool = True,
) -> ComparisonResult:
    """Gera `n_series` séries do cenário e avalia as técnicas em cada uma (pareado)."""
    rng = np.random.default_rng(seed)
    result = ComparisonResult(
        scenario=scenario,
        n_series=n_series,
        models={kind: ModelResult(kind=kind) for kind in kinds},
    )
    for _ in range(n_series):
        series = simulate_series(scenario, rng, base_s, noise)
        for kind in kinds:
            evaluation = evaluate_series(
                kind, series.records, series.true_next_training_s, seed
            )
            model_result = result.models[kind]
            model_result.mae_s.append(evaluation.mae_s)
            model_result.mape_pct.append(evaluation.mape_pct)
            model_result.next_error_s.append(evaluation.next_error_s)
    return result