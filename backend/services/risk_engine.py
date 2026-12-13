
"""
THREATPLATFORM - Risk Assessment Engine

Analyses model prediction results and calculates
investigation risk levels and summaries.
"""


class RiskEngine:
    """Calculate investigation risk and threat summaries."""

    RISK_LEVELS = {
        "Critical": (80, 100),
        "High": (60, 80),
        "Medium": (35, 60),
        "Low": (0.000001, 35),
        "No Risk": (0, 0),
    }

    def calculate_risk_score(self, malicious_count, total_flows):
        """Calculate malicious traffic as a percentage."""

        if total_flows < 0 or malicious_count < 0:
            raise ValueError("Flow counts cannot be negative.")

        if malicious_count > total_flows:
            raise ValueError(
                "Malicious count cannot exceed total flows."
            )

        if total_flows == 0:
            return 0.0

        return round(
            malicious_count / total_flows * 100,
            2,
        )

    def get_risk_level(self, risk_score):
        """Convert a risk percentage into a severity category."""

        if not 0 <= risk_score <= 100:
            raise ValueError("Risk score must be between 0 and 100.")

        if risk_score >= 80:
            return "Critical"

        if risk_score >= 60:
            return "High"

        if risk_score >= 35:
            return "Medium"

        if risk_score > 0:
            return "Low"

        return "No Risk"

    def analyse_breakdown(self, breakdown, total_flows):
        """Calculate category counts and percentages."""

        if not isinstance(breakdown, dict):
            raise TypeError("Breakdown must be a dictionary.")

        if total_flows < 0:
            raise ValueError("Total flows cannot be negative.")

        results = []

        for category, count in breakdown.items():
            count = int(count)

            if count < 0:
                raise ValueError("Category counts cannot be negative.")

            percentage = (
                count / total_flows * 100
                if total_flows
                else 0
            )

            results.append({
                "category": str(category),
                "count": count,
                "percentage": round(percentage, 2),
            })

        results.sort(
            key=lambda item: item["count"],
            reverse=True,
        )

        return results

    def generate_summary(
        self,
        total_flows,
        malicious_count,
        risk_score,
        breakdown,
    ):
        """Generate a structured investigation risk summary."""

        if total_flows < 0 or malicious_count < 0:
            raise ValueError("Flow counts cannot be negative.")

        if malicious_count > total_flows:
            raise ValueError(
                "Malicious count cannot exceed total flows."
            )

        expected_score = self.calculate_risk_score(
            malicious_count,
            total_flows,
        )

        if round(float(risk_score), 2) != expected_score:
            raise ValueError(
                "Risk score does not match the supplied flow counts."
            )

        benign_count = total_flows - malicious_count
        level = self.get_risk_level(expected_score)

        categories = self.analyse_breakdown(
            breakdown,
            total_flows,
        )

        top_category = (
            categories[0]["category"]
            if categories
            else None
        )

        return {
            "total_flows": total_flows,
            "malicious_count": malicious_count,
            "benign_count": benign_count,
            "risk_score": expected_score,
            "risk_level": level,
            "top_prediction_category": top_category,
            "category_breakdown": categories,
            "summary": (
                f"The model classified {malicious_count} of "
                f"{total_flows} network flows as malicious. "
                f"The calculated risk score is {expected_score}%, "
                f"with a {level} severity classification."
            ),
        }

    def analyse_predictions(self, labels, benign_label="Normal Traffic"):
        """Calculate risk information directly from model labels."""

        labels = list(labels)

        total = len(labels)

        malicious = sum(
            label != benign_label
            for label in labels
        )

        breakdown = {}

        for label in labels:
            category = str(label)
            breakdown[category] = breakdown.get(category, 0) + 1

        score = self.calculate_risk_score(
            malicious,
            total,
        )

        return self.generate_summary(
            total_flows=total,
            malicious_count=malicious,
            risk_score=score,
            breakdown=breakdown,
        )


risk_engine = RiskEngine()
