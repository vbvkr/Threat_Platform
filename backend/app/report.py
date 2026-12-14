"""Write docs/PHASE_2_RESULTS.md from the database: python -m app.report (inside backend)

Every number in the file is read from stored evaluations, so the document cannot drift from what
was measured. Run it again after training or evaluating models.
"""

from sqlalchemy import select

from app.core.config import PROJECT_ROOT
from app.core.storage import write_text_atomic
from app.database.base import utcnow
from app.database.session import session_scope
from app.models import DatasetSplit, ModelVersion, TrainingRun
from app.network import compatibility
from app.services import registry

TARGET = PROJECT_ROOT / "docs" / "PHASE_2_RESULTS.md"


def table(headers: list[str], rows: list[list]) -> list[str]:
    def text(value) -> str:
        if value is None:
            return "n/a"
        return f"{value:.4f}" if isinstance(value, float) else str(value).replace("|", "\\|")

    return ["| " + " | ".join(headers) + " |", "|" + " --- |" * len(headers), *("| " + " | ".join(map(text, r)) + " |" for r in rows), ""]


def metrics_of(model: ModelVersion, subset: str) -> dict:
    return next((e.metrics for e in model.evaluations if e.subset == subset), {})


def title(model: ModelVersion) -> str:
    return f"{model.name} v{model.version}"


def classifier_tables(models: list[ModelVersion]) -> list[str]:
    rows, costs = [], []
    for m in sorted(models, key=lambda m: -metrics_of(m, "validation")["macro_f1"]):
        validation, test = metrics_of(m, "validation"), metrics_of(m, "test")
        novel, natural = test.get("novel_rows_only") or {}, test.get("natural_class_balance") or {}
        rows.append([
            title(m), validation["macro_f1"], test.get("macro_f1"), test.get("accuracy"), test.get("weighted_f1"), test.get("macro_pr_auc"),
            test.get("benign_false_positive_rate"), test.get("attack_detection_rate"), novel.get("macro_f1"), natural.get("attack_precision"),
            (test.get("calibration") or {}).get("ece"),
        ])
        latency, fit = (test or validation)["latency"], m.details["fit"]
        costs.append([title(m), fit["seconds"], (m.details.get("total") or {}).get("peak_memory_mb"), latency["single_row_median_ms"],
                      latency["batch_rows_per_second"], round(m.artifact.size_bytes / 1024**2, 3),
                      {True: "limit reached", False: "converged"}.get(fit.get("stopped_at_iteration_limit"), "")])
    return [
        *table(["Model", "Val. macro-F1", "Test macro-F1", "Test accuracy", "Test weighted-F1", "Test PR-AUC", "Benign FPR", "Attack detection",
                "Macro-F1, novel rows", "Attack precision, natural balance", "ECE"], rows),
        *table(["Model", "Fit s", "Peak MB", "One row ms", "Rows/s", "Artifact MB", "Optimiser"], costs),
    ]


def build() -> str:
    with session_scope() as session:
        split = session.get(DatasetSplit, compatibility.primary_split(session))
        models = session.scalars(select(ModelVersion).where(ModelVersion.registered_at.is_not(None)).order_by(ModelVersion.trained_at)).all()
        models = [m for m in models if m.split_id == split.id]
        active = {slot: registry.active_model(session, slot) for slot in registry.SLOTS}
        lines = [
            "# Phase 2 measured results", "",
            f"Generated from the database by `python -m app.report` on {utcnow():%Y-%m-%d %H:%M} UTC. Do not edit by hand.", "",
            f"Split `{split.id}`: {split.train_rows:,} training, {split.validation_rows:,} validation and {split.test_rows:,} test rows. "
            "Choices were made on validation rows. Each model was scored on the test rows once.", "",
            "## Active models", "",
            *table(["Slot", "Model", "Id"], [[s, title(m) if m else "none", m.id if m else ""] for s, m in active.items()]),
        ]
        sections = [
            ("Eight classes, all features", "class", "full"), ("Benign or attack, all features", "binary", "full"),
            ("33 detailed labels, all features", "label", "full"), ("Eight classes, capture-compatible features", "class", "capture"),
        ]
        for heading, target, features in sections:
            group = [m for m in models if m.target == target and m.feature_set == features]
            if group:
                lines += [f"## {heading}", "", *classifier_tables(group)]

        for slot in ("flow-classifier", "capture-classifier"):
            model = active[slot]
            test = metrics_of(model, "test") if model else {}
            if not test:
                continue
            lines += [f"## Test results per class: {title(model)} ({slot})", "", *table(
                ["Class", "Support", "Precision", "Recall", "F1", "FPR"],
                [[c["class"], c["support"], c["precision"], c["recall"], c["f1"], c["fpr"]] for c in test["per_class"]])]
            matrix = test["confusion_matrix"]
            lines += ["Confusion matrix (rows are true classes):", "", *table(
                ["True class", *matrix["classes"]], [[c, *r] for c, r in zip(matrix["classes"], matrix["rows_true_columns_predicted"])])]
            lines += ["Per detailed label:", "", *table(
                ["Label", "Support", "Correct class", "Flagged as attack", "Reliable"],
                [[r["label"], r["support"], r["correct_rate"], r["flagged_as_attack_rate"], "yes" if r["reliable"] else "no (fewer than 30 rows)"]
                 for r in test["per_label"]])]

        detectors = [m for m in models if m.kind == "anomaly"]
        if detectors:
            rows = []
            for m in detectors:
                validation, test = metrics_of(m, "validation"), metrics_of(m, "test")
                rows.append([title(m), m.details["train_rows"], round(m.details["threshold"], 4), validation["roc_auc"], test.get("roc_auc"),
                             test.get("benign_false_positive_rate"), test.get("attack_detection_rate"), (test or validation)["latency"]["batch_rows_per_second"]])
            lines += ["## Anomaly detectors", "", *table(
                ["Detector", "Benign reference rows", "Threshold", "Val. ROC-AUC", "Test ROC-AUC", "Test benign FPR", "Test attack detection", "Rows/s"], rows)]

        ensembles = [m for m in models if m.kind == "ensemble"]
        if ensembles:
            lines += ["## Ensembles against their best member (validation rows)", "", *table(
                ["Ensemble", "Best member", "Macro-F1 difference", "95% interval"],
                [[title(m), m.details["ensemble"]["compared_with"], m.details["ensemble"]["improvement"]["macro_f1_difference"],
                  str(m.details["ensemble"]["improvement"]["confidence_interval_95"])] for m in ensembles])]

        pilots = session.scalars(select(TrainingRun).where(TrainingRun.name.like("pilot-%")).order_by(TrainingRun.created_at)).all()
        pilots = [r for r in pilots if r.result]
        if pilots:
            lines += ["## Pilot settings (validation rows, subset of the training part)", "", *table(
                ["Algorithm", "Rows", "Settings", "Transform", "Weights", "Macro-F1", "Benign FPR"],
                [[r.algorithm, r.result["train_rows"], ", ".join(f"{k}={v}" for k, v in r.config["hyperparameters"].items()), r.config["transform"],
                  r.config["class_weight"], r.result["validation"]["macro_f1"], r.result["validation"]["benign_false_positive_rate"]] for r in pilots])]

        matrix = compatibility.matrix(session)
        rows = []
        for f in matrix["features"]:
            evidence = f["evidence"] or {}
            agreement = evidence.get("agreement")
            rows.append([f["feature"], f["status"], "yes" if f["in_capture_model"] else "no", f["unit"], f["direction"].split(":")[0], f["definition"],
                         evidence.get("identity"), None if agreement is None else f"{agreement:.2%} of {evidence['rows_tested']:,}", f["note"] or ""])
        lines += ["## Packet capture feature compatibility", "", "Agreement is measured on the training rows of the split.", "", *table(
            ["Feature", "Status", "Used", "Unit", "Direction", "Definition", "Identity tested", "Agreement", "Note"], rows)]
        lines += ["Limitations:", "", *[f"- {text}" for text in matrix["limitations"]], ""]
    return "\n".join(lines)


if __name__ == "__main__":
    TARGET.parent.mkdir(exist_ok=True)
    write_text_atomic(TARGET, build())
    print(f"Written {TARGET}")
