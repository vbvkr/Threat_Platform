"""All ORM models. Importing this package registers every table with Base.metadata."""

from app.models.datasets import Dataset, DatasetProfile, DatasetSplit, DatasetVersion, StoredFile
from app.models.investigations import Flow, Investigation
from app.models.jobs import Job
from app.models.ml import (
    AnomalyResult,
    Explanation,
    InferenceRun,
    ModelDeployment,
    ModelEvaluation,
    ModelVersion,
    Prediction,
    PredictionFeedback,
    TrainingRun,
)
from app.models.network import Capture, MonitoringSession, NetworkFlow
from app.models.schemas import (
    CompatibilityCheck,
    FeatureSchema,
    FeatureSchemaColumn,
    PreprocessingConfigRecord,
)
from app.models.soc import *  # noqa: F403  (the module lists its tables in __all__)
from app.models.soc import __all__ as _soc

__all__ = [
    *_soc,
    "AnomalyResult",
    "Capture",
    "CompatibilityCheck",
    "Dataset",
    "DatasetProfile",
    "DatasetSplit",
    "DatasetVersion",
    "Explanation",
    "FeatureSchema",
    "FeatureSchemaColumn",
    "Flow",
    "InferenceRun",
    "Investigation",
    "Job",
    "ModelDeployment",
    "ModelEvaluation",
    "ModelVersion",
    "MonitoringSession",
    "NetworkFlow",
    "Prediction",
    "PredictionFeedback",
    "PreprocessingConfigRecord",
    "StoredFile",
    "TrainingRun",
]
