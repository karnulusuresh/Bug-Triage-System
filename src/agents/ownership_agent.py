
import json
from pathlib import Path

from src.models.ownership import OwnershipResult


class OwnershipAgent:
    def __init__(self, config_path=None):
        project_root = Path(__file__).resolve().parents[2]

        if config_path is None:
            config_path = (
                project_root / "config" / "team_ownership.json"
            )

        with open(config_path, "r", encoding="utf-8") as file:
            self.config = json.load(file)

        self.teams = self.config["teams"]
        self.repository = self.config["repository"]
        self.policy = self.config["routing_policy"]

    @staticmethod
    def _get_value(obj, key, default=None):
        if isinstance(obj, dict):
            return obj.get(key, default)

        return getattr(obj, key, default)

    @staticmethod
    def _normalize_path(path):
        return str(path).replace("\\", "/").lstrip("./")

    def _collect_investigation_files(self, investigation):
        files = set()

        suspected_files = self._get_value(
            investigation, "suspected_files", []
        )

        for item in suspected_files:
            path = self._get_value(item, "path")

            if path:
                files.add(self._normalize_path(path))

        return files

    def _collect_historical_files(self, history):
        files = set()

        matches = self._get_value(history, "matches", [])

        for match in matches:
            match_repository = self._get_value(
                match, "repository", ""
            )

            verified_prs = self._get_value(
                match, "verified_prs", []
            )

            for pr in verified_prs:
                pr_repository = self._get_value(
                    pr, "repository", match_repository
                )

                # Never use paths from external repositories.
                if pr_repository != self.repository:
                    continue

                changed_files = self._get_value(
                    pr, "changed_files", []
                )

                for item in changed_files:
                    path = (
                        item
                        if isinstance(item, str)
                        else self._get_value(item, "filename")
                    )

                    if path:
                        files.add(self._normalize_path(path))

        return files

    def _find_matching_team(self, path):
        matches = []

        for team_key, team_data in self.teams.items():
            for prefix in team_data.get("paths", []):
                prefix = self._normalize_path(prefix)

                if path.startswith(prefix):
                    matches.append((len(prefix), team_key))

        if not matches:
            return None

        # Most specific path wins.
        matches.sort(reverse=True)

        longest_length = matches[0][0]

        winning_teams = {
            team_key
            for length, team_key in matches
            if length == longest_length
        }

        if len(winning_teams) != 1:
            return None

        return winning_teams.pop()

    
    def route(self, issue_number, investigation, history):

        # Primary evidence: Code Investigation
        investigation_files = self._collect_investigation_files(
            investigation
        )

        # Secondary evidence: Historical PRs
        historical_files = self._collect_historical_files(history)

        # First, evaluate investigation evidence independently.
        investigation_teams = {}

        for path in investigation_files:
            team_key = self._find_matching_team(path)

            if team_key:
                investigation_teams.setdefault(
                    team_key, set()
                ).add(path)

        # Prefer direct investigation evidence.
        if investigation_teams:

            ranked_teams = sorted(
                (
                    (len(paths), team_key)
                    for team_key, paths in investigation_teams.items()
                ),
                reverse=True
            )

            highest_count, winning_team = ranked_teams[0]

            # Conflicting direct evidence requires review.
            if (
                len(ranked_teams) > 1
                and ranked_teams[1][0] == highest_count
            ):
                return OwnershipResult(
                    issue_number=issue_number,
                    suggested_team="unknown",
                    team_key="unknown",
                    matched_files=sorted(investigation_files),
                    confidence=0.0,
                    review_required=True,
                    review_reason=(
                        "Investigation files provide conflicting "
                        "ownership evidence."
                    )
                )

            total_count = sum(
                count for count, _ in ranked_teams
            )

            confidence = highest_count / total_count

            team_name = self.teams[winning_team]["team_name"]

            return OwnershipResult(
                issue_number=issue_number,
                suggested_team=team_name,
                team_key=winning_team,
                matched_files=sorted(
                    investigation_teams[winning_team]
                ),
                evidence=[
                    "Decision based on direct code investigation.",
                    f"{highest_count} file(s) matched "
                    f"the {team_name} ownership paths.",
                    "Historical PR evidence was not allowed "
                    "to override investigation evidence."
                ],
                confidence=confidence,
                review_required=True,
                review_reason=(
                    "Provisional ownership mapping. "
                    "Human confirmation is required."
                )
            )

        # Fallback: use historical evidence only when
        # investigation provides no matching ownership paths.
        historical_teams = {}

        for path in historical_files:
            team_key = self._find_matching_team(path)

            if team_key:
                historical_teams.setdefault(
                    team_key, set()
                ).add(path)

        if not historical_teams:
            return OwnershipResult(
                issue_number=issue_number,
                suggested_team="unknown",
                team_key="unknown",
                confidence=0.0,
                review_required=True,
                review_reason="No matching ownership evidence found."
            )

        ranked_teams = sorted(
            (
                (len(paths), team_key)
                for team_key, paths in historical_teams.items()
            ),
            reverse=True
        )

        highest_count, winning_team = ranked_teams[0]

        if (
            len(ranked_teams) > 1
            and ranked_teams[1][0] == highest_count
        ):
            return OwnershipResult(
                issue_number=issue_number,
                suggested_team="unknown",
                team_key="unknown",
                matched_files=sorted(historical_files),
                confidence=0.0,
                review_required=True,
                review_reason=(
                "Historical evidence has conflicting team matches."
                )
            )

        total_count = sum(
            count for count, _ in ranked_teams
        )

        confidence = highest_count / total_count

        return OwnershipResult(
            issue_number=issue_number,
            suggested_team=self.teams[winning_team]["team_name"],
            team_key=winning_team,
            matched_files=sorted(
                historical_teams[winning_team]
            ),
            evidence=[
                "Decision based on historical PR evidence only.",
                "No matching direct investigation files were available."
            ],
            confidence=confidence,
            review_required=True,
            review_reason=(
                "Historical-only ownership recommendation. "
                "Human confirmation is required."
            )
        )

    