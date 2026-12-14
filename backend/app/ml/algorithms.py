"""Supported algorithms with typed, bounded hyperparameters.

Hyperparameters are validated by a Pydantic model per algorithm. Unknown names and values
outside the limits are rejected, and nothing from a request is ever evaluated as code.
"""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import get_settings
from app.ml.pipeline import Transform

# (finished iterations, total iterations)
OnIteration = Callable[[int, int], None]
Rate = Annotated[float, Field(gt=0, le=1)]


class Params(BaseModel):
    model_config = ConfigDict(extra="forbid")


class XGBoostParams(Params):
    n_estimators: int = Field(300, ge=10, le=1500)
    max_depth: int = Field(8, ge=1, le=14)
    learning_rate: Rate = 0.1
    subsample: Rate = 0.8
    colsample_bytree: Rate = 0.8
    min_child_weight: float = Field(1.0, ge=0, le=100)
    reg_lambda: float = Field(1.0, ge=0, le=100)
    max_bin: int = Field(256, ge=16, le=512)
    device: Literal["cpu", "cuda"] = "cpu"


class LightGBMParams(Params):
    n_estimators: int = Field(300, ge=10, le=1500)
    num_leaves: int = Field(63, ge=2, le=512)
    learning_rate: Rate = 0.05
    min_child_samples: int = Field(20, ge=1, le=1000)
    subsample: Rate = 0.8
    colsample_bytree: Rate = 0.8
    reg_lambda: float = Field(1.0, ge=0, le=100)


class CatBoostParams(Params):
    iterations: int = Field(400, ge=10, le=2000)
    depth: int = Field(8, ge=1, le=10)
    learning_rate: Rate = 0.15
    l2_leaf_reg: float = Field(3.0, ge=0, le=100)
    device: Literal["cpu", "cuda"] = "cpu"


class ForestParams(Params):
    n_estimators: int = Field(150, ge=10, le=500)
    max_depth: int = Field(25, ge=1, le=40)
    min_samples_leaf: int = Field(3, ge=1, le=1000)
    max_features: Rate = Field(0.2, description="Share of features tried at each split")


class LogisticParams(Params):
    C: float = Field(1.0, gt=0, le=1000)
    max_iter: int = Field(300, ge=10, le=2000)


class MLPParams(Params):
    hidden_layers: list[Annotated[int, Field(ge=4, le=512)]] = Field([128, 64], min_length=1, max_length=4)
    alpha: float = Field(1e-4, ge=0, le=10, description="L2 penalty")
    learning_rate: float = Field(1e-3, gt=0, le=0.1)
    batch_size: int = Field(512, ge=32, le=8192)
    epochs: int = Field(30, ge=1, le=200)


class HistGBParams(Params):
    max_iter: int = Field(300, ge=10, le=1500)
    max_leaf_nodes: int = Field(63, ge=2, le=255)
    learning_rate: Rate = 0.1
    l2_regularization: float = Field(1.0, ge=0, le=100)


def _xgboost(p: XGBoostParams, k: int, seed: int, report: OnIteration):
    from xgboost import XGBClassifier
    from xgboost.callback import TrainingCallback

    class Report(TrainingCallback):
        def after_iteration(self, model, epoch, evals_log):
            report(epoch + 1, p.n_estimators)
            return False

    return XGBClassifier(
        **p.model_dump(), tree_method="hist", objective="multi:softprob" if k > 2 else "binary:logistic",
        random_state=seed, n_jobs=get_settings().training_threads, callbacks=[Report()],
    )


def _lightgbm(p: LightGBMParams, k: int, seed: int, report: OnIteration):
    from lightgbm import LGBMClassifier

    return LGBMClassifier(
        **p.model_dump(), subsample_freq=1, random_state=seed, n_jobs=get_settings().training_threads,
        deterministic=True, force_row_wise=True, verbosity=-1,
    )


def _catboost(p: CatBoostParams, k: int, seed: int, report: OnIteration):
    from catboost import CatBoostClassifier

    return CatBoostClassifier(
        **p.model_dump(exclude={"device"}), task_type="GPU" if p.device == "cuda" else "CPU",
        loss_function="MultiClass" if k > 2 else "Logloss", random_seed=seed, border_count=128,
        thread_count=get_settings().training_threads, verbose=False, allow_writing_files=False,
    )


def _forest(kind: str):
    def build(p: ForestParams, k: int, seed: int, report: OnIteration):
        from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier

        cls = RandomForestClassifier if kind == "random" else ExtraTreesClassifier
        return cls(**p.model_dump(), random_state=seed, n_jobs=get_settings().training_threads)

    return build


def _logistic(p: LogisticParams, k: int, seed: int, report: OnIteration):
    from sklearn.linear_model import LogisticRegression

    return LogisticRegression(**p.model_dump(), random_state=seed)


def _mlp(p: MLPParams, k: int, seed: int, report: OnIteration):
    from sklearn.neural_network import MLPClassifier

    return MLPClassifier(
        hidden_layer_sizes=tuple(p.hidden_layers), alpha=p.alpha, learning_rate_init=p.learning_rate,
        batch_size=p.batch_size, max_iter=p.epochs, random_state=seed, tol=1e-5, n_iter_no_change=5,
    )


def _hist(p: HistGBParams, k: int, seed: int, report: OnIteration):
    from sklearn.ensemble import HistGradientBoostingClassifier

    return HistGradientBoostingClassifier(**p.model_dump(), random_state=seed, early_stopping=False)


@dataclass(frozen=True)
class Algorithm:
    key: str
    title: str
    params: type[Params]
    build: Callable[..., Any]
    default_transform: Transform
    explainer: str
    primary: bool = True


ALGORITHMS: dict[str, Algorithm] = {
    a.key: a
    for a in (
        Algorithm("xgboost", "XGBoost", XGBoostParams, _xgboost, "standard", "tree"),
        Algorithm("lightgbm", "LightGBM", LightGBMParams, _lightgbm, "standard", "tree"),
        Algorithm("catboost", "CatBoost", CatBoostParams, _catboost, "standard", "tree"),
        Algorithm("random_forest", "Random Forest", ForestParams, _forest("random"), "standard", "tree"),
        Algorithm("extra_trees", "Extra Trees", ForestParams, _forest("extra"), "standard", "tree"),
        Algorithm("logistic_regression", "Logistic Regression", LogisticParams, _logistic, "log_standard", "linear"),
        Algorithm("mlp", "Multi-Layer Perceptron", MLPParams, _mlp, "log_standard", "sampled"),
        Algorithm("hist_gradient_boosting", "HistGradientBoosting", HistGBParams, _hist, "standard", "tree", False),
    )
}


def fit_estimator(key: str, params: Params, x: np.ndarray, y: np.ndarray, weights: np.ndarray | None, seed: int,
                  report: OnIteration):
    """Fit one estimator. `y` holds class codes 0..k-1, all present."""
    estimator = ALGORITHMS[key].build(params, int(y.max()) + 1, seed, report)
    if key == "lightgbm":
        estimator.fit(x, y, sample_weight=weights,
                      callbacks=[lambda env: report(env.iteration + 1, env.end_iteration)])
    else:
        estimator.fit(x, y, sample_weight=weights)
    if key == "xgboost":
        estimator.set_params(callbacks=None)  # Callbacks hold the job connection and cannot be saved.
    return estimator


def catalogue() -> list[dict[str, Any]]:
    return [
        {
            "key": a.key, "title": a.title, "primary": a.primary, "default_transform": a.default_transform,
            "defaults": a.params().model_dump(), "parameters": a.params.model_json_schema()["properties"],
            "explanations": ["shap", "lime", "permutation"] + (["interactions"] if a.key == "xgboost" else []),
        }
        for a in ALGORITHMS.values()
    ]
