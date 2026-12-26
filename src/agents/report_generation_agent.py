
from src.models.report import TriageReport


class ReportGenerationAgent:

    def generate(self, intake, investigation, history, ownership):
        issue_number = intake.issue_number

        review_reasons = []

        # 1. Collect review requirements.
        if intake.review_required:
            review_reasons.append(
                f"Bug Intake: {intake.review_reason}"
            )

        if investigation.review_required:
            review_reasons.append(
                f"Code Investigation: {investigation.review_reason}"
            )

        if history.review_required:
            review_reasons.append(
                f"History Retrieval: {history.review_reason}"
            )

        if ownership.review_required:
            review_reasons.append(
                f"Ownership: {ownership.review_reason}"
            )

        # 2. Calculate conservative overall confidence.
        confidences = [
            intake.confidence,
            investigation.confidence,
            history.confidence,
            ownership.confidence
        ]

        overall_confidence = min(confidences)

        # 3. Generate issue-specific recommendations.
        recommended_next_steps = []

        recommended_next_steps.append(
            "Review the bug summary, symptoms, and severity."
        )

        # Investigation recommendations.
        if investigation.suspected_files:
            recommended_next_steps.append(
                "Inspect the suspected source files and verify "
                "the investigation findings."
            )
        else:
            recommended_next_steps.append(
                "Expand code investigation because no suspected "
                "source files were identified."
            )

        if investigation.confidence < 0.5:
            recommended_next_steps.append(
                "Perform deeper code investigation because "
                "investigation confidence is low."
            )

        # Historical retrieval recommendations.
        if history.matches:
            recommended_next_steps.append(
                "Review retrieved historical issues and their "
                "verified PRs as supporting evidence."
            )
        else:
            recommended_next_steps.append(
                "Search for additional historical issues because "
                "no relevant matches were retrieved."
            )

        # Ownership recommendations.
        if ownership.team_key == "unknown":
            recommended_next_steps.append(
                "Manually identify the responsible engineering team "
                "because ownership could not be determined."
            )
        else:
            recommended_next_steps.append(
                f"Ask the {ownership.suggested_team} to confirm "
                "the suggested ownership."
            )

        # Final approval.
        recommended_next_steps.append(
            "Require human approval before taking any action."
        )

        # 4. Generate final report.
        return TriageReport(
            issue_number=issue_number,
            intake=intake,
            investigation=investigation,
            history=history,
            ownership=ownership,
            overall_confidence=overall_confidence,
            review_required=True,
            review_reasons=review_reasons,
            recommended_next_steps=recommended_next_steps
        )
