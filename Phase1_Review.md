# Multi-Agent Bug Triage System — Phase 1 Review Report

**Version:** 1.0  
**Status:** Phase 1 complete; final audit status REVIEW  
**Scope:** Phase 1A through Phase 1E  

---

# Multi-Agent Bug Triage System

## Phase 1: Data Collection, Validation, and Leakage-Safe Dataset Preparation

**Repository:** `microsoft/vscode`
**Primary source:** GitHub Issues, Pull Requests, changed-file metadata, and repository labels
**Phase status:** Complete — final audit has review items but no blocking failures

### 1.1 Purpose
- The project aims to automate parts of software bug triage.
- A submitted issue should be understood, investigated, matched with historical issues, and routed to a likely component.
- The system is designed as a multi-agent workflow rather than one large classifier.
- Phase 1 builds and validates the historical data required by later retrieval and agent phases.
- The data must preserve evidence and avoid exposing future fix information during evaluation.

### 1.2 Planned agent workflow
- Bug Intake Agent: normalize issue text and extract useful issue attributes.
- Code Investigation Agent: inspect repository evidence and identify relevant code locations.
- History Retrieval Agent: retrieve similar historical bugs and fixes.
- Ownership Agent: recommend a component or routing destination from available evidence.
- Report Generation Agent: produce a structured triage report with evidence and uncertainty.

### 1.3 Important scope boundary
- The initial dataset uses public GitHub data from VS Code.
- Repository labels are used as component or issue-category proxies where appropriate.
- GitHub labels do not prove the identity of Microsoft's internal engineering teams.
- The dataset supports an experimental routing system, not a claim of production-grade ownership.
- No model-performance result is claimed in Phase 1.

## 2. Phase 1A — GitHub API Client

### 2.1 Objective
- Build a reusable, read-only client for collecting issue and pull-request data.
- Keep API access separate from sampling and dataset-processing scripts.
- Centralize authentication, request handling, pagination, and error handling.

### 2.2 Implementation
- Main module: `src/ingestion/github_client.py`.
- Main class: `GitHubClient`.
- Custom exception: `GitHubAPIError`.
- Credentials and repository settings are read from environment variables.
- `GITHUB_TOKEN` stores the personal access token.
- `GITHUB_OWNER` identifies the repository owner.
- `GITHUB_REPO` identifies the repository name.
- The `.env` file is excluded from version control through `.gitignore`.
- The token is never included in source code or reports.
- HTTP requests use a reusable `requests.Session`.
- Request headers identify the API version and provide authentication.
- REST calls use GET requests for read-only collection.
- GraphQL is used with query operations only.
- The client supports bounded retries for transient failures.
- Rate-limit handling checks GitHub response headers and retry timing.
- Pagination follows GitHub's API pagination links.

### 2.3 REST operations
- Retrieve repository metadata.
- Retrieve an issue by issue number.
- Retrieve issue comments.
- Retrieve issue timeline events.
- Retrieve pull-request metadata.
- Retrieve pull-request changed files.
- Retrieve pull-request commits.
- Support an explicit owner and repository when a PR belongs elsewhere.

### 2.4 GraphQL operation
- `get_issue_closing_prs(issue_number)` queries closing issue references.
- It identifies pull requests linked to an issue through GitHub's closing relationship.
- The returned PR reference includes repository information.
- The PR is then checked through REST before it is accepted.
- Timeline events are supplementary evidence, not the only verification method.

### 2.5 Cross-repository correction
- Some linked PRs belong to repositories other than `microsoft/vscode`.
- An early implementation queried every PR against the main repository.
- This caused errors when a linked PR belonged to another repository.
- The client was updated to accept `owner` and `repo` arguments.
- The collector parses the repository from the PR URL.
- PR cache keys include owner, repository, and PR number.
- This prevents collisions between identical PR numbers in different repositories.
- The accepted record preserves the PR's actual repository identity.

### 2.6 Validation
- Unit tests cover client initialization.
- Tests cover missing-token behavior.
- Tests cover successful REST requests.
- Tests cover successful GraphQL responses.
- Tests cover GraphQL errors.
- Tests cover pagination.
- Tests cover issue endpoint construction.
- Tests cover invalid API responses.
- Test command: `python -m pytest tests/test_github_client.py -v`.
- Result: **8 tests passed**.
- Connectivity was checked against `api.github.com`.
- REST and GraphQL connectivity were both verified.

## 3. Phase 1B — Pilot and Label Analysis

### 3.1 Purpose
- Inspect the repository's real issue schema before collecting thousands of records.
- Understand how labels are used in practice.
- Verify that issue-to-PR relationships and changed-file data can be collected.
- Avoid designing a taxonomy from assumptions alone.

### 3.2 Repository label audit
- Script: `scripts/audit_repository_labels.py`.
- The audit collected labels used by the target repository.
- The label `bug` is treated as an issue-type label.
- Component labels can indicate a product area.
- Platform labels describe environments such as Linux.
- Workflow labels describe process state or required action.
- Symptom and quality labels describe behavior or quality concerns.
- Labels such as `~spam` are not treated as components.
- Labels such as `~verification-steps-needed` are workflow metadata.
- Labels such as `~version-info-needed` are workflow metadata.
- Platform labels are retained as context, not component ownership.
- Prefix patterns are not assumed to be universal classification rules.

### 3.3 Pilot issue sampling
- Script: `scripts/issue_sampler.py`.
- The pilot collected 100 recent matching issues.
- The pilot was intended for schema and label inspection.
- It was not a random or representative sample of the full repository.
- Bug label verified: 100.
- Exact `~spam` labels found: 0.
- Exact `duplicate` labels found: 0.
- Duplicate issue numbers found: 0.
- Missing core metadata records: 0.
- GitHub reported `incomplete_results: false`.
- The audit found one `*duplicate` label.
- The sampler was corrected to recognize both `duplicate` and `*duplicate`.
- A duplicate label is an indicator, not proof that an issue is a duplicate.

### 3.4 Linked merged-PR verification pilot
- Script: `scripts/verify_linked_prs.py`.
- The script uses GraphQL to find closing PR references.
- It checks PR metadata through REST.
- It verifies that the PR is closed and merged.
- It retrieves changed-file metadata for accepted PRs.
- Pilot issues examined: 100.
- Accepted issues: 78.
- Rejected issues: 22.
- All 22 rejected pilot issues lacked a verified closing PR.
- Verified merged PRs: 78.
- Changed files retrieved: 433.
- Each accepted pilot issue had one verified PR.
- A verified closing PR is evidence of a relationship, not absolute proof of semantic causation.

### 3.5 Pilot file-coverage audit
- Script: `scripts/audit_sample_coverage.py`.
- Accepted issues: 78.
- Verified PRs: 78.
- Changed files: 433.
- Missing changed-file paths: 0.
- Most changed files were under `src/vs/workbench`.
- Other observed prefixes included `src/vs/platform` and `src/vs/sessions`.
- Smaller groups included `src/vs/editor` and `src/vs/base`.
- Most changed files used the `.ts` extension.
- File statuses included modified, added, and removed.
- The audit confirmed that usable changed-file paths were available for the pilot.

### 3.6 Label-to-path correlation
- Script: `scripts/audit_label_path_correlation.py`.
- The audit compared issue labels with changed-file path prefixes.
- It used the 78 accepted pilot issues.
- It considered 433 changed files.
- It observed 41 distinct labels.
- Some labels were associated with more than one path group.
- An issue may touch multiple path groups.
- Therefore, path percentages can sum to more than 100 percent.
- The percentages describe observed support in this small pilot.
- They are not proof of component ownership.
- Small sample sizes make the correlations provisional.

## 4. Taxonomy and Component Mapping

### 4.1 Configuration files
- Taxonomy: `config/label_taxonomy.json`.
- Component mapping: `config/component_mapping.json`.
- Validator: `scripts/validate_component_config.py`.

### 4.2 Taxonomy categories
- `component`: labels that can identify a product or code area.
- `issue_type`: labels that describe the kind of issue.
- `workflow_status`: labels that describe triage or release workflow.
- `platform_environment`: labels that describe operating environments.
- `symptom_or_quality`: labels describing symptoms or quality attributes.
- `packaging_or_release`: labels associated with packaging or release.
- `review_required`: labels requiring manual classification or additional evidence.

### 4.3 Classification principles
- The `bug` label is classified as `issue_type`.
- Workflow labels are not treated as component labels.
- Platform labels are contextual evidence, not ownership evidence.
- Unknown labels are retained rather than silently discarded.
- Ambiguous labels are assigned for review.
- A label's name alone is not enough to infer a responsible team.
- Component mapping is based on observed issue labels and changed paths.
- The mapping records evidence and support counts.
- Low-support mappings are not eligible for automatic routing.

### 4.4 Mapping configuration
- The initial mapping contained six component entries.
- A later audit found that `accessibility` conflicted with its taxonomy category.
- `accessibility` was classified as a symptom or quality label.
- It was removed from the component mapping.
- The mapping therefore contains five component entries after correction.
- The correction was made by `scripts/fix_phase1e_component_mapping.py`.
- A backup was retained as `config/component_mapping.pre_phase1e_fix.json`.
- The minimum support threshold for automatic routing is 10.
- The current mappings have low support and should not be used for confident automatic routing.
- Fallback paths are retained as broad repository context.
- If evidence is insufficient, the system should return unknown or request review.

### 4.5 Configuration validation
- The validator checks taxonomy categories.
- It checks duplicate labels.
- It checks component mapping references.
- It checks invalid mappings.
- Final taxonomy categories: 7.
- Classified labels in the configuration: 52.
- Mapped components after correction: 5.
- Duplicate labels: 0.
- Invalid mappings: 0.
- Result: configuration validation successful.

## 5. Phase 1C — Historical Collection Planning

### 5.1 Why date windows were needed
- GitHub Search API limits a single search query to at most 1,000 results.
- A broad repository-wide query cannot safely return all matching issues.
- The collection was partitioned into created-date windows.
- Each window received a candidate quota.
- The allocation was based on the number of matching issues in each window.

### 5.2 Planning script
- Script: `scripts/plan_historical_collection.py`.
- Repository: `microsoft/vscode`.
- Repository creation date: 2015-09-03.
- Collection planning end date: 2026-12-19.
- Search query: `repo:microsoft/vscode is:issue is:closed label:bug`.
- Matching issues reported: 42,808.
- Date windows planned: 69.
- Planned search requests: 137.
- Candidate target: 4,000.
- Unresolved date windows: 0.
- Total allocated quota: 4,000.
- Report: `data/reports/phase1c_collection_window_plan.json`.

### 5.3 Deterministic candidate collection
- Collector: `src/ingestion/historical_candidate_collector.py`.
- The collector processes the planned date windows.
- It uses a fixed SHA-256 sampling seed.
- Seed: `vscode-bug-triage-phase1c-v1`.
- Deterministic sampling makes the candidate selection reproducible.
- The collector writes raw candidate records separately from processed data.
- It records per-window progress and completion state.
- Checkpoint data supports recovery after interruption.
- The collector does not silently treat incomplete windows as complete.

### 5.4 Collection outputs
- `data/raw/historical_issue_candidates.jsonl` stores candidate issue records.
- `data/reports/historical_candidate_collection_report.json` stores collection statistics.
- `data/reports/historical_collection_checkpoint.json` stores progress information.
- Total candidates collected: 4,000.
- All 69 date windows completed.
- Incomplete windows: 0.
- Quota shortfall: 0.

### 5.5 Candidate validation
- Validator: `scripts/validate_historical_candidates.py`.
- Candidate records checked: 4,000.
- Unique issue IDs: 4,000.
- Duplicate issue IDs: 0.
- Malformed JSONL lines: 0.
- Missing required fields: 0.
- Invalid records: 0.
- Invalid hashes: 0.
- Invalid date-window assignments: 0.
- Quota mismatches: 0.
- Missing completed windows: 0.
- All 10 validation checks passed.
- Report: `data/reports/historical_candidate_validation_report.json`.

## 6. Phase 1C.2 — Verified Linked Merged-PR Collection

### 6.1 Acceptance criteria
- The candidate must be a GitHub issue, not a pull request.
- The issue must be closed.
- The issue must have the `bug` label.
- The issue must have at least one reviewed component label.
- The issue must have at least one verified linked closing PR.
- The linked PR must be merged.
- Changed-file information for the PR must be retrievable.

### 6.2 Verification workflow
- Script: `scripts/verify_historical_linked_prs.py`.
- Load the 4,000 candidate issues.
- Query GraphQL for closing PR references.
- Read the repository owner and name from each PR reference.
- Retrieve the PR using the correct repository identity.
- Confirm the PR is closed and merged.
- Retrieve the PR's changed files.
- Retain accepted records with verified PR evidence.
- Retain rejected records with a reason.
- Record API failures separately from acceptance rejections.
- Use checkpoint files to resume incomplete work.

### 6.3 Cross-repository handling
- A closing PR can belong to a repository other than the issue's repository.
- Example: an issue in VS Code can be closed by a PR in `microsoft/vscode-copilot-chat`.
- The PR URL is parsed to identify its actual owner and repository.
- PR metadata is fetched from that repository.
- Changed paths remain associated with their source repository.
- External repository paths must not be interpreted as paths inside `microsoft/vscode`.
- The dataset preserves repository identity for every verified PR.

### 6.4 Collection outputs
- `data/processed/historical_issues_with_verified_prs.jsonl` stores accepted issues.
- `data/reports/historical_pr_verification_rejections.jsonl` stores rejected issues.
- `data/reports/historical_pr_verification_errors.jsonl` stores API error events.
- `data/reports/historical_pr_verification_checkpoint.json` stores progress.
- `data/reports/historical_pr_verification_report.json` stores final statistics.

### 6.5 Final collection results
- Candidate issues: 4,000.
- Accepted issues: 1,088.
- Rejected issues: 2,912.
- Verified merged PRs: 1,131.
- Changed files: 3,700.
- Acceptance rate: 27.20 percent.
- Unprocessed issues: 0.
- All collection windows and candidates were processed.
- The collection completed successfully.

### 6.6 Error-log interpretation
- The historical error log contains 404 error events.
- These events include earlier failures that were later resolved.
- They are cumulative audit history, not 404 unresolved issues.
- The final checkpoint reports zero unprocessed issues.
- The final dataset validator passed all required checks.

## 7. Phase 1C.3 — Historical Dataset Validation

### 7.1 Validation script
- Script: `scripts/validate_historical_dataset.py`.
- It compares candidates, accepted records, rejections, PR evidence, and changed files.
- It checks that the collection accounts for the full candidate set.
- It checks issue and PR identifiers.
- It checks repository identity and evidence completeness.

### 7.2 Validation totals
- Candidates: 4,000.
- Accepted issues: 1,088.
- Rejected issues: 2,912.
- Verified PRs: 1,131.
- Changed files: 3,700.
- Historical error events: 404.
- Unprocessed issues: 0.
- Validation checks passed: 19 of 19.
- Failed checks: 0.
- Overall result: PASS.

### 7.3 PR repository distribution
- `microsoft/vscode`: 1,100 PR references.
- `microsoft/vscode-copilot-chat`: 17.
- `microsoft/vscode-js-debug`: 5.
- `microsoft/vscode-livepreview`: 2.
- `DefinitelyTyped/DefinitelyTyped`: 1.
- `VSCodeVim/Vim`: 1.
- `microsoft/typescript-styled-plugin`: 1.
- `microsoft/vscode-css-languageservice`: 1.
- `microsoft/vscode-markdown-languageservice`: 1.
- `microsoft/vscode-docs`: 1.
- `microsoft/vscode-pull-request-github`: 1.
- The distribution confirms that repository identity must be retained.
- Counts refer to verified PR references, not unique issue counts.

### 7.4 Interpretation
- The 1,088 accepted issues satisfy the project's data acceptance criteria.
- Rejected candidates remain available for audit.
- A rejected issue is not necessarily a bad GitHub issue.
- It may simply lack a verifiable merged closing PR or changed-file evidence.
- The accepted set is suitable for building historical retrieval memory.
- The dataset is not a complete representation of every VS Code bug.

## 8. Phase 1D — Chronological Split and Leakage Prevention

### 8.1 Purpose
- Separate historical memory from held-out evaluation issues.
- Prevent later fixes from being available when the system triages an evaluation issue.
- Make evaluation closer to a future-issue prediction scenario.
- Preserve ground-truth labels separately for scoring.

### 8.2 Split method
- Script: `scripts/create_chronological_split.py`.
- Sort accepted issues by issue creation time.
- Assign the oldest 85 percent to historical memory.
- Assign the newest 15 percent to evaluation.
- Use a deterministic split based on the sorted issue records.
- The split is chronological, not random.

### 8.3 Split results
- Total accepted issues: 1,088.
- Historical memory: 925 issues.
- Held-out evaluation: 163 issues.
- Last training issue: `2026-05-12T16:21:26Z`.
- First evaluation issue: `2026-05-14T16:17:46Z`.
- The evaluation period begins after the historical-memory cutoff.

### 8.4 Output files
- `data/processed/historical_bugs.jsonl` contains the older 85 percent.
- Historical records retain verified PR and changed-file evidence.
- `data/evaluation/heldout_bugs.jsonl` contains sanitized evaluation inputs.
- `data/evaluation/heldout_ground_truth.jsonl` contains evaluation targets and fix evidence.
- `data/reports/phase1d_split_report.json` records split statistics and checks.

### 8.5 Evaluation input sanitization
- Evaluation input fields are allowlisted.
- The input retains issue number, repository, title, body, creation time, and source URL.
- Target labels are removed from the agent-facing evaluation input.
- Verified PR metadata is removed from the agent-facing evaluation input.
- Pull-request URLs are scrubbed from issue bodies.
- Ground-truth labels are stored in a separate file.
- Ground-truth PR data must never be indexed into historical memory.
- Ground-truth data must not be supplied to agents during inference.

### 8.6 Leakage checks
- Historical and evaluation issue IDs do not overlap.
- Chronological ordering is valid.
- All evaluation fields match the allowlist.
- Target and PR fields are absent from evaluation inputs.
- PR URLs are absent from evaluation bodies.
- Every accepted record is accounted for in one split.
- All seven split validation checks passed.

### 8.7 Remaining caution
- Removing PR URLs does not prove that every textual hint about a fix is removed.
- Issue descriptions may contain indirect references to later implementation details.
- Semantic review of evaluation text is still advisable.
- The evaluation set contains accepted issues only, not all 4,000 candidates.

## 9. Phase 1E — Final Dataset Quality and Leakage Audit

### 9.1 Purpose
- Perform a final read-only review of the Phase 1 outputs.
- Check structural consistency across all datasets and configuration files.
- Verify that historical and evaluation data remain separated.
- Identify limitations that must be documented before model development.

### 9.2 Audit scripts
- `scripts/inspect_phase1e_inputs.py` inspected the JSON structures.
- `scripts/phase1e_final_dataset_audit.py` performed the final checks.
- The audit reads the data and reports findings.
- It does not modify the source datasets.

### 9.3 Input structure observations
- Historical dataset size: 925 issues.
- Historical records include labels and verified PR metadata.
- Historical verified PR count: 965.
- Evaluation inputs contain only allowlisted issue fields.
- Ground truth stores labels and verified PR details separately.
- Component mapping and taxonomy are loaded for consistency checks.

### 9.4 External PR observations
- Historical records include 965 verified PR references.
- 936 PR references belong to `microsoft/vscode`.
- 29 PR references belong to external repositories.
- External changed paths are not valid evidence of VS Code internal file ownership.
- The source repository must accompany every changed-file path.
- Retrieval and routing logic must respect that repository boundary.

### 9.5 Taxonomy coverage review
- The final audit observed 226 labels not covered by the current taxonomy.
- These labels were not automatically assigned to a category.
- Some may be workflow labels or repository-specific metadata.
- Some may be component-like labels that need manual review.
- Unknown labels should remain visible in metadata.
- Taxonomy coverage can be expanded through a documented review process.
- Do not guess categories solely from label names.

### 9.6 Evaluation category support
- Ground-truth evaluation labels include nine observed categories.
- `agent-host`: 22 examples.
- `agents-window`: 18 examples.
- `chat`: 4 examples.
- `webview`: 2 examples.
- `automations`: 1 example.
- `keybindings`: 1 example.
- `agent-sandbox`: 1 example.
- `chat-input`: 1 example.
- `file-watcher`: 1 example.
- Seven of the nine categories have fewer than ten examples.
- Per-category metrics for those small groups will be unstable.
- Aggregate results must be accompanied by class-support information.

### 9.7 Component mapping evidence
- The mapping contains five components after correction.
- All current mappings have low observed support.
- Most mappings are based on only one to five issues.
- The automatic-routing minimum support threshold is ten.
- No current low-support mapping should trigger confident automatic assignment.
- The system should return unknown or request human review when evidence is weak.
- Additional labeled data is required before reliable component-level claims.

### 9.8 Final audit results
- PASS checks: 20.
- REVIEW checks: 3.
- FAIL checks: 0.
- Overall status: REVIEW.
- The review status reflects known data limitations.
- It does not indicate a broken or unusable dataset.
- The audit did not weaken thresholds to force a PASS result.

## 10. Meaning of the Three REVIEW Findings

### 10.1 Historical label taxonomy coverage
- Finding: 226 observed labels are not mapped in the current taxonomy.
- Why it matters: some metadata cannot yet be interpreted consistently.
- Risk: downstream agents may misread an unknown label as a component.
- Handling: retain the labels under `unknown` or `review_required`.
- Improvement: manually inspect frequent labels and add reviewed classifications.
- Do not classify every unknown label automatically.

### 10.2 Component mapping evidence strength
- Finding: all configured component mappings have low support.
- Why it matters: a small number of examples cannot establish reliable routing.
- Risk: a component prediction may appear more certain than the evidence supports.
- Handling: enforce the minimum support threshold of ten.
- Improvement: collect more verified examples and measure mapping quality.
- Until then, use the mapping as weak evidence, not a definitive ownership rule.

### 10.3 Evaluation component support
- Finding: seven of nine evaluation labels have fewer than ten examples.
- Why it matters: class-specific evaluation metrics will have high variance.
- Risk: one or two predictions can strongly change a category's measured score.
- Handling: report support alongside each metric.
- Improvement: collect more future issues or use broader, justified categories.
- Do not merge categories only to improve reported performance.

### 10.4 Why the audit remains REVIEW
- The dataset passed its structural and leakage checks.
- The three review findings are limitations requiring transparent treatment.
- No critical validation failure was detected.
- A truthful REVIEW result is more useful than an artificial PASS.

## 11. Phase 1 Data Flow

### 11.1 End-to-end flow
- Connect to GitHub using the read-only API client.
- Audit repository labels and issue metadata.
- Sample a small pilot to inspect actual records.
- Verify linked closing PRs and retrieve changed files.
- Build and validate a reviewed label taxonomy.
- Plan collection windows to respect search limits.
- Collect 4,000 candidate issues reproducibly.
- Validate candidate records and collection completeness.
- Verify merged PR evidence for each candidate.
- Keep accepted and rejected records separate.
- Validate the accepted historical dataset.
- Split the accepted records chronologically.
- Sanitize evaluation inputs and isolate ground truth.
- Run the final dataset quality and leakage audit.

### 11.2 Key source files
- `src/ingestion/github_client.py`: GitHub API access.
- `src/ingestion/historical_candidate_collector.py`: candidate collection.
- `scripts/audit_repository_labels.py`: repository label audit.
- `scripts/issue_sampler.py`: pilot sampling.
- `scripts/verify_linked_prs.py`: pilot PR verification.
- `scripts/audit_sample_coverage.py`: pilot changed-file audit.
- `scripts/audit_label_path_correlation.py`: label/path analysis.
- `scripts/validate_component_config.py`: taxonomy and mapping validation.
- `scripts/plan_historical_collection.py`: date-window planning.
- `scripts/validate_historical_candidates.py`: candidate validation.
- `scripts/verify_historical_linked_prs.py`: full PR verification.
- `scripts/validate_historical_dataset.py`: historical dataset validation.
- `scripts/create_chronological_split.py`: chronological split.
- `scripts/phase1e_final_dataset_audit.py`: final audit.

### 11.3 Key data outputs
- `data/raw/historical_issue_candidates.jsonl`: raw candidate issues.
- `data/processed/historical_issues_with_verified_prs.jsonl`: accepted verified issues.
- `data/processed/historical_bugs.jsonl`: historical memory split.
- `data/evaluation/heldout_bugs.jsonl`: sanitized evaluation inputs.
- `data/evaluation/heldout_ground_truth.jsonl`: evaluation targets.
- `config/label_taxonomy.json`: label taxonomy.
- `config/component_mapping.json`: provisional component/path mapping.

### 11.4 Key reports
- `data/reports/phase1c_collection_window_plan.json`.
- `data/reports/historical_candidate_collection_report.json`.
- `data/reports/historical_candidate_validation_report.json`.
- `data/reports/historical_pr_verification_report.json`.
- `data/reports/historical_pr_verification_rejections.jsonl`.
- `data/reports/historical_pr_verification_errors.jsonl`.
- `data/reports/phase1d_split_report.json`.
- `data/reports/phase1e_final_dataset_audit.json`.

## 12. Technical Decisions and Rationale

### 12.1 Why GitHub REST and GraphQL
- REST provides detailed issue, PR, comment, commit, and changed-file records.
- GraphQL provides a direct way to inspect closing issue references.
- Using both APIs gives stronger relationship evidence than relying on issue text alone.
- API access is centralized in one client for maintainability.

### 12.2 Why deterministic sampling
- Repeated runs should select the same candidate set when source data is unchanged.
- A fixed seed makes collection reproducible.
- Date windows reduce the risk of GitHub's 1,000-result search limit.
- Checkpoints reduce the cost of recovering from interruptions.

### 12.3 Why require merged PR evidence
- A merged PR provides a traceable implementation artifact.
- Changed files provide code-location evidence for later investigation.
- PR metadata can support historical retrieval and routing features.
- This criterion excludes issues without retrievable fix evidence.
- It also creates selection bias toward issues that were fixed through linked PRs.

### 12.4 Why split chronologically
- Future issues should not influence historical memory.
- A chronological split simulates triaging issues that arrive after the training period.
- Random splitting could place later fixes in the retrieval corpus.
- Separate ground truth allows evaluation without exposing targets to agents.

### 12.5 Why preserve external repository identity
- A linked PR can be stored outside the issue's repository.
- File paths are meaningful only in the context of their repository.
- Combining paths from unrelated repositories would create incorrect code-location evidence.
- Repository identity is therefore part of the PR metadata.

### 12.6 Why retain unknown labels
- Dropping unknown labels would lose source information.
- Guessing their meaning could create false component labels.
- Retaining them allows later manual review and taxonomy improvement.

### 12.7 Why enforce review thresholds
- Small support counts are weak evidence for automatic routing.
- A minimum support threshold reduces unsupported confident predictions.
- Unknown/review-required is a valid system outcome.
- Human review is preferable to fabricated certainty.


## 13. Limitations and Risks

### 13.1 Dataset selection bias
- Only 1,088 of 4,000 candidates met the acceptance criteria.
- The accepted set favors issues with verifiable merged closing PRs.
- Issues fixed without linked PRs are not represented in the accepted set.
- Open issues and issues without merged fixes are outside this dataset.
- Results should not be generalized to every issue in the repository.

### 13.2 Label limitations
- GitHub labels are maintained for repository workflows.
- Labels may be missing, inconsistent, broad, or ambiguous.
- A label is not necessarily an engineering-team assignment.
- Component-like labels are used as proxies, not authoritative ownership data.
- Some labels need manual review.

### 13.3 PR relationship limitations
- A verified closing PR reference is strong traceability evidence.
- It does not prove that every changed file directly fixes the reported symptom.
- A PR can contain refactoring, tests, documentation, or unrelated changes.
- Multiple PRs can contribute to one issue.
- The project preserves the evidence but does not claim perfect causality.

### 13.4 Repository path limitations
- Changed-file paths are repository-specific.
- External PR paths must not be mapped to VS Code components.
- Broad path prefixes can contain multiple functional areas.
- A path association is not equivalent to code ownership.

### 13.5 Evaluation limitations
- The held-out evaluation set contains 163 issues.
- Several target categories have very low support.
- Aggregate metrics may hide poor performance on rare categories.
- Per-category results must show sample counts.
- The evaluation split is chronological but still limited to accepted issues.
- Textual hints about fixes may remain even after PR URLs are removed.

### 13.6 Claims that must not be made
- Do not claim that the system has achieved a particular routing accuracy yet.
- Do not claim that the labels identify actual internal Microsoft teams.
- Do not claim that every accepted PR is the sole cause of the issue fix.
- Do not claim that the dataset represents all VS Code bugs.
- Do not claim that the final audit was a complete PASS.
- Do not hide the three REVIEW findings.

### 13.7 Claims that are supported
- The collector gathered 4,000 candidate issues.
- The acceptance pipeline retained 1,088 issues with verified merged-PR evidence.
- The accepted set contains 1,131 verified PR references and 3,700 changed files.
- The historical/evaluation split contains 925 and 163 issues respectively.
- The final audit produced 20 PASS, 3 REVIEW, and 0 FAIL checks.

## 14. Phase 1 Completion

### 14.1 Completion summary
- GitHub API client implemented and tested.
- Repository labels audited.
- Pilot sampling and linked-PR verification completed.
- Taxonomy and component mapping created and validated.
- Collection windows planned and fully processed.
- 4,000 candidate issues collected.
- 1,088 issues accepted with verified merged-PR evidence.
- Historical dataset validation passed 19 of 19 checks.
- Chronological split created with leakage controls.
- Final audit completed with 20 PASS, 3 REVIEW, and 0 FAIL.

### 14.2 Final dataset counts
- Raw candidate issues: 4,000.
- Accepted issues: 1,088.
- Rejected candidates: 2,912.
- Historical memory: 925.
- Held-out evaluation: 163.
- Verified PR references in accepted collection: 1,131.
- Verified PR references in historical memory: 965.
- Changed files in accepted collection: 3,700.
- Final audit status: REVIEW.

### 14.3 Files to protect
- Do not index `heldout_bugs.jsonl` into the historical retrieval index.
- Do not index `heldout_ground_truth.jsonl` under any circumstances.
- Do not pass ground-truth labels to the agents during evaluation.
- Keep the raw candidate dataset unchanged for traceability.
- Keep rejected records and audit reports for reproducibility.
- Keep the component mapping conservative until more evidence is collected.

### 14.4 Phase 2 handoff
- Phase 2A prepares a retrieval corpus from historical memory only.
- The retrieval corpus uses the 925 historical issues.
- Phase 2B generates embeddings for the historical corpus.
- Phase 2C builds a FAISS index from those embeddings.
- Phase 2D implements semantic similarity retrieval.
- Phase 2E evaluates retrieval quality using appropriate test queries.
- Phase 2F integrates retrieval with the agent architecture.
- Evaluation inputs and ground truth remain isolated from the index.

### 14.5 Current Phase 2A and 2B status
- Phase 2A corpus preparation is complete.
- Output: `data/processed/retrieval_corpus.jsonl`.
- It contains 925 historical documents.
- Each document uses issue title and description text.
- PR evidence is preserved as metadata, not included in embedding text.
- Phase 2A completed all nine validation checks.
- Phase 2B embedding generation is complete.
- Model: `BAAI/bge-small-en-v1.5`.
- Embedding dimension: 384.
- Embedding matrix shape: `(925, 384)`.
- Generation time: approximately 349.33 seconds.
- Embeddings are normalized and stored as float32.
- Phase 2B completed all six validation checks.
- Phase 2C is the next planned step.

### 14.6 Phase 2C design direction
- Use `faiss-cpu` for local vector indexing.
- Use `faiss.IndexFlatIP` for exact inner-product search.
- Embeddings are L2-normalized.
- Inner product over normalized vectors is equivalent to cosine similarity.
- The corpus has only 925 vectors, so exact search is practical.
- Store the index under `data/processed/embeddings/`.
- Keep an accompanying metadata file to map vector positions to document IDs.
- Validate index dimension, vector count, and metadata alignment.

### 14.7 Final conclusion
- Phase 1 establishes a reproducible historical bug dataset with traceable fix evidence.
- The chronological split separates historical memory from future evaluation examples.
- The final audit confirms structural integrity while documenting remaining evidence limitations.
- The dataset is ready for retrieval-system development under the stated safeguards.
- Routing confidence must remain conservative until more component evidence is collected.
