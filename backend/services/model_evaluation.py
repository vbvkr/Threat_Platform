
"""
THREATPLATFORM - Model Evaluation Service

Evaluates a trained classification model using genuine
ground-truth labels and model predictions.
"""

import numpy as np

from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    precision_score,
    recall_score,
    f1_score,
)


class ModelEvaluator:
    """Calculate and return classification evaluation metrics."""

    def evaluate(self, actual, predicted, class_names=None):
        """
        Evaluate predictions against actual labelled values.

        Parameters:
            actual: Ground-truth labels.
            predicted: Model predictions.
            class_names: Optional class labels for the report.

        Returns:
            Dictionary containing evaluation metrics.
        """

        actual = np.asarray(actual)
        predicted = np.asarray(predicted)

        if actual.size == 0 or predicted.size == 0:
            raise ValueError("Evaluation data cannot be empty.")

        if len(actual) != len(predicted):
            raise ValueError(
                "Actual labels and predictions must have equal lengths."
            )

        if class_names is None:
            class_names = sorted(
                set(actual.tolist()) | set(predicted.tolist()),
                key=str,
            )

        accuracy = accuracy_score(actual, predicted)

        precision = precision_score(
            actual,
            predicted,
            average="weighted",
            zero_division=0,
        )

        recall = recall_score(
            actual,
            predicted,
            average="weighted",
            zero_division=0,
        )

        f1 = f1_score(
            actual,
            predicted,
            average="weighted",
            zero_division=0,
        )

        matrix = confusion_matrix(
            actual,
            predicted,
            labels=class_names,
        )

        report = classification_report(
            actual,
            predicted,
            labels=class_names,
            output_dict=True,
            zero_division=0,
        )

        return {
            "evaluation_available": True,
            "sample_count": int(len(actual)),
            "accuracy": round(float(accuracy), 4),
            "precision_weighted": round(float(precision), 4),
            "recall_weighted": round(float(recall), 4),
            "f1_weighted": round(float(f1), 4),
            "class_names": [str(name) for name in class_names],
            "confusion_matrix": matrix.tolist(),
            "classification_report": report,
        }

    def evaluate_model(self, model, X_test, y_test):
        """Generate predictions and evaluate a fitted model."""

        if model is None:
            raise ValueError("A trained model is required.")

        if X_test is None or y_test is None:
            raise ValueError("Test features and labels are required.")

        predictions = model.predict(X_test)

        return self.evaluate(
            actual=y_test,
            predicted=predictions,
        )


model_evaluator = ModelEvaluator()
