# Phase 2 — Historical Bug Retrieval System

**Project:** Multi-Agent Bug Triage System  
**Repository:** `microsoft/vscode`  
**Runtime:** Python 3.12  
**Status:** Complete; Phase 2F.9 audit finding remains under REVIEW.

## 1. Project Overview

- Phase 2 builds the historical bug retrieval subsystem for the Multi-Agent Bug Triage System.
- The source repository is microsoft/vscode.
- The subsystem searches previously resolved issues for bugs resembling a new report.
- The retrieval output is intended as supporting evidence for the History Retrieval Agent.
- The retrieval subsystem does not independently determine root cause.
- The retrieval subsystem does not independently assign engineering ownership.
- The retrieval subsystem does not make code changes.
- The implementation uses local files and a local FAISS index.
- The implementation does not require a hosted vector database.
- The final MVP uses dense semantic retrieval.
- The final MVP searches issue title and description together.
- The final MVP returns five historical candidates by default.
- BM25 and hybrid retrieval remain available for experiments.
- CrossEncoder reranking is not enabled in the final configuration.
- Multi-query fusion is not enabled in the final configuration.
- Phase 2 experiments are frozen to avoid unnecessary MVP complexity.
- Phase 2F.9 has a documented REVIEW result.
- The REVIEW result is retained rather than represented as a clean PASS.
- All reported evaluation metrics are proxy metrics based on PR file overlap.
- The metrics are not human-verified semantic relevance or production accuracy.

## 3. Technology Stack

- Python 3.12 is the implementation language.
- Sentence Transformers loads the BGE embedding model.
- BAAI/bge-small-en-v1.5 is the selected embedding model.
- The model produces 384-dimensional embeddings.
- NumPy stores embedding matrices as float32 arrays.
- FAISS provides local vector indexing and similarity search.
- IndexFlatIP performs exact inner-product search.
- L2-normalized vectors make inner product equivalent to cosine similarity.
- rank-bm25 provides the experimental sparse retrieval implementation.
- Reciprocal Rank Fusion combines ranked result lists in the hybrid experiment.
- cross-encoder/ms-marco-MiniLM-L-6-v2 is used in the reranking experiment.
- JSONL stores document collections and aligned metadata.
- JSON stores experiment reports and index metadata.
- NPY stores the dense embedding matrix.
- pytest is used for project tests.
- No separate model-serving service is required for local retrieval.
- No LangChain or LangGraph dependency is required for Phase 2 retrieval.
- Existing project dependencies are reused where possible.

## 4. Phase 1 Dataset Used by Phase 2

- The GitHub source repository is microsoft/vscode.
- The candidate collector gathered 4,000 issues.
- The collection covered 69 query windows.
- The candidate dataset contained 4,000 unique issue identifiers.
- 1,088 issues were accepted after historical validation.
- 2,912 issues were rejected.
- The accepted records had verified links to merged pull requests.
- The accepted records referenced 1,131 verified merged pull requests.
- The verified pull requests contained 3,700 changed files.
- The accepted dataset was sorted chronologically.
- The oldest 925 accepted records became historical memory.
- The newest 163 accepted records became held-out evaluation queries.
- The historical/evaluation split is 925/163.
- The last training timestamp was 2026-05-12T16:21:26Z.
- The first evaluation timestamp was 2026-05-14T16:17:46Z.
- There was no issue-number overlap between historical memory and held-out evaluation.
- Evaluation inputs were separated from ground-truth PR information.
- Evaluation issue bodies did not expose PR URLs in the audited split.
- Only microsoft/vscode file paths were used for VS Code path-overlap evaluation.
- PRs from external repositories were excluded from VS Code file-path relevance.

## 5. Data Separation and Leakage Controls

- The historical corpus is built only from the 925 historical records.
- The 163 held-out issues are used as evaluation queries.
- Held-out issues are not inserted into the historical FAISS index.
- Held-out ground truth is not embedded.
- Verified PR metadata is retained separately from document_text.
- Changed-file paths are used to calculate relevance after retrieval.
- Changed-file paths are not included in the query embedding text.
- Issue titles are included in retrieval text.
- Issue descriptions are included in retrieval text.
- PR descriptions are not used as historical document text.
- PR changed-file lists are not used as historical document text.
- Repository identity is retained for filtering and reporting.
- External repository paths are excluded from microsoft/vscode path comparisons.
- The validation experiment uses a separate 740-document training corpus.
- The 185 validation issues are not included in that training corpus.
- Validation ground truth remains separate from validation query text.
- No validation issue is indexed in the validation-training FAISS index.
- Chronological boundaries are checked during split validation.
- Issue identifiers are checked for overlap.
- These controls reduce direct target leakage but do not establish unbiased human relevance.

## 6. Phase 2A — Corpus Preparation

- Phase 2A converts historical issue records into retrieval documents.
- The implementation script is scripts/prepare_retrieval_corpus.py.
- The input is data/processed/historical_bugs.jsonl.
- The output is data/processed/retrieval_corpus.jsonl.
- The report is data/reports/phase2a_corpus_preparation_report.json.
- The script reads the historical JSONL records.
- The script extracts issue titles.
- The script extracts issue descriptions.
- The script constructs document_text from title and description.
- The script removes HTML comments from retrieval text.
- The script removes URLs from retrieval text.
- The script preserves issue numbers.
- The script preserves repository names.
- The script preserves creation timestamps.
- The script preserves closure timestamps.
- The script categorizes recognized labels.
- The script retains unknown labels rather than silently discarding them.
- The script retains verified PR metadata outside document_text.
- The script generates a stable document identifier for each issue.
- The script validates the generated corpus before writing the report.

## 7. Phase 2A — Corpus Schema and Results

- document_id uniquely identifies a retrieval document.
- document_type identifies the record as a historical bug document.
- repository identifies the source GitHub repository.
- issue_number stores the GitHub issue number.
- title stores the original issue title.
- document_text stores cleaned title and description text.
- created_at stores the issue creation timestamp.
- closed_at stores the issue closure timestamp.
- labels stores categorized issue labels.
- verified_pr_count stores the number of verified linked PRs.
- verified_prs stores linked PR metadata separately.
- source_url stores the original issue URL.
- The prepared corpus contains 925 documents.
- The corpus contains 1,053,338 characters.
- The average document length is 1,138.74 characters.
- The number of missing output records is zero.
- The corpus preparation validation reported 9/9 checks passed.
- The corpus is the shared source for historical embedding generation.
- The validation corpus is prepared separately in Phase 2F.2.

## 8. Phase 2B — Embedding Generation

- Phase 2B converts document_text into dense numerical vectors.
- The implementation script is scripts/generate_embeddings.py.
- The selected model is BAAI/bge-small-en-v1.5.
- The model dimension is 384.
- The configured batch size is 32.
- The output vector type is float32.
- Embeddings are L2-normalized before indexing.
- The model is loaded through Sentence Transformers.
- The script reads the prepared retrieval corpus.
- The script encodes each historical document.
- The script processes documents in batches.
- The script normalizes the generated vectors.
- The script preserves document-to-vector ordering.
- The script writes the embedding matrix to NPY.
- The script writes aligned metadata to JSONL.
- The script validates vector dimensions.
- The script validates embedding count.
- The script checks vector norms.
- The query instruction prefix is used when encoding search queries.
- The unauthenticated Hugging Face warning did not prevent model loading.

## 9. Phase 2B — Embedding Outputs

- historical_embeddings.npy stores the 925 by 384 matrix.
- historical_embedding_metadata.jsonl stores metadata aligned with vectors.
- phase2b_embedding_report.json stores generation statistics and validation results.
- The matrix shape is (925, 384).
- The matrix contains 925 embedding rows.
- Each row represents one historical bug document.
- Each row has 384 floating-point dimensions.
- The average vector norm is 1.0.
- The generation time was approximately 349 seconds.
- The embedding validation reported 6/6 checks passed.
- The model can be reused for new issue queries.
- The query and document encoders must use compatible model settings.
- The same model should be used when loading the saved FAISS index.
- Metadata order must remain aligned with embedding row order.
- Reordering metadata independently would corrupt result-to-document mapping.
- Embedding regeneration should update the matrix and metadata together.
- The saved model name should remain part of reproducibility documentation.
- The vector dimension is validated when the index is loaded.
- The embedding pipeline is independent of the later agent orchestration.

## 10. Phase 2C — FAISS Index Construction

- Phase 2C creates a searchable index from normalized historical embeddings.
- The implementation script is scripts/build_faiss_index.py.
- The index type is faiss.IndexFlatIP.
- The index dimension is 384.
- IndexFlatIP performs exact inner-product search.
- All indexed vectors are L2-normalized.
- Inner product therefore represents cosine similarity.
- The script loads the saved embedding matrix.
- The script loads the aligned embedding metadata.
- The script initializes the FAISS index.
- The script adds all 925 vectors.
- The script writes the index to disk.
- The script reloads the saved index for validation.
- The script checks the indexed vector count.
- The script checks the index dimension.
- The script checks metadata alignment.
- The script performs a self-retrieval check.
- The self-retrieval similarity score is 1.0.
- The index contains 925 vectors.
- Index validation completed successfully.

## 12. Phase 2D — Semantic Retriever

- The retriever implementation is src/retrieval/semantic_retriever.py.
- The qualitative test script is scripts/test_semantic_retrieval.py.
- The retriever loads the Sentence Transformer model.
- The retriever loads the saved FAISS index.
- The retriever loads aligned historical metadata.
- The retriever validates index and metadata consistency.
- The search method accepts a text query.
- The query is encoded using the selected BGE model.
- The query embedding is normalized.
- The normalized query is passed to FAISS.
- FAISS returns ranked inner-product scores and vector positions.
- The vector positions are mapped to historical metadata.
- The caller can request a top-k result count.
- The MVP default result count is five.
- The result includes rank.
- The result includes similarity_score.
- The result includes document_id.
- The result includes title.
- The result includes repository and issue_number.
- The result includes creation date and source URL when available.

## 13. Phase 2D — Retriever Testing

- The qualitative query was Terminal freezes when opening multiple terminal sessions.
- The first reported result included VS Code issue 121282.
- The retrieved title was Terminal tab actions do not always apply to the right instance.
- The reported similarity score was 0.7623.
- The result was associated with PR 122730.
- Other returned documents also had relatively high similarity scores.
- The test demonstrated that related terminology can retrieve related historical issues.
- The result is a qualitative example rather than a benchmark result.
- A high similarity score does not prove a shared root cause.
- A high similarity score is not a calibrated probability.
- The caller should preserve the original issue identifiers in the result.
- The caller should expose source URLs for traceability.
- The caller should not treat the top result as an automatic diagnosis.
- The retriever is designed to supply context to a later reasoning agent.
- The semantic retriever is operational.

## 14. Phase 2E — Held-Out Evaluation Design

- Phase 2E evaluates the retriever on 163 held-out issue queries.
- The retrieval corpus contains the 925 historical documents.
- The query text uses issue title and description.
- The ground truth is derived from verified PR changed files.
- The retriever does not receive ground-truth paths at query time.
- Exact-file relevance requires exact filename overlap.
- Subsystem relevance uses module-level or subsystem path overlap.
- Only microsoft/vscode paths are used for the VS Code comparison.
- External repository paths are excluded from the path comparison.
- Queries without a relevant historical overlap are counted as ineligible for eligible-query metrics.
- All-query Hit@5 additionally reflects the complete query set.
- Hit@5 measures whether at least one relevant result appears in the first five.
- MRR@5 rewards placing the first relevant result near the top.
- Precision@5 measures relevant results among the first five.
- Recall@5 measures retrieved relevant documents against the defined relevance set.
- Eligible coverage measures the share of queries with at least one eligible match.
- The metrics are based on file-overlap proxies.
- The metrics are not manual semantic relevance judgments.

## 15. Phase 2E — Dense Retrieval Results

- Exact-file eligible queries: 79.
- Exact-file queries without a historical match: 84.
- Exact-file Hit@5: 0.1646.
- Exact-file MRR@5: 0.1053.
- Exact-file Precision@5: 0.0405.
- Exact-file Recall@5: 0.0743.
- Exact-file eligible coverage: 0.4847.
- Exact-file Hit@5 across all queries: 0.0798.
- Subsystem eligible queries: 150.
- Subsystem queries without a historical match: 13.
- Subsystem Hit@5: 0.4800.
- Subsystem MRR@5: 0.3136.
- Subsystem Precision@5: 0.2120.
- Subsystem Recall@5: 0.0320.
- Subsystem eligible coverage: 0.9202.
- Subsystem Hit@5 across all queries: 0.4417.
- Subsystem retrieval has higher Hit@5 than exact-file retrieval.
- Exact-file matching is a stricter relevance criterion.
- File overlap is an imperfect proxy for bug similarity.
- The initial dense evaluation established the baseline for later comparisons.

## 16. Phase 2E.1 — BM25 and Hybrid Retrieval

- Phase 2E.1 adds sparse keyword retrieval for comparison.
- The sparse retrieval library is rank-bm25.
- The hybrid implementation is src/retrieval/hybrid_retriever.py.
- The hybrid test script is scripts/test_hybrid_retrieval.py.
- BM25 scores documents using lexical term matching.
- BM25 can reward exact technical terms shared by query and document.
- Dense retrieval ranks documents using embedding similarity.
- The hybrid retriever obtains dense candidates.
- The hybrid retriever obtains BM25 candidates.
- The hybrid retriever combines ranked lists using Reciprocal Rank Fusion.
- The configured RRF constant is 60.
- The configured candidate count is 100.
- The final result list can be limited to top-k.
- The implementation provides dense, sparse, and hybrid search paths.
- BM25 and hybrid retrieval were added as experiments.
- Their implementation alone does not establish a performance improvement.
- A comparative evaluation was run in Phase 2E.2.

## 17. Phase 2E.2 — Comparative Evaluation

- Phase 2E.2 compares dense, BM25, and hybrid retrieval.
- The comparison uses the same held-out evaluation data.
- The exact-file dense Hit@5 is 0.1646.
- The exact-file dense MRR@5 is 0.1053.
- The exact-file dense Precision@5 is 0.0405.
- The exact-file dense Recall@5 is 0.0743.
- Dense retrieval leads the principal exact-file metrics.
- Dense subsystem Hit@5 is 0.4800.
- Dense subsystem MRR@5 is 0.3136.
- Dense subsystem Precision@5 is 0.2120.
- Dense subsystem Recall@5 is 0.0320.
- BM25 has the best subsystem-level recall in the comparison.
- Dense retrieval performs better on the principal subsystem Hit@5 and ranking metrics.
- Hybrid retrieval does not consistently outperform dense retrieval.
- The comparative report is data/reports/phase2e2_comparative_retrieval_report.json.
- The selected default remains dense semantic retrieval.
- BM25 remains available for future experiments.
- Hybrid retrieval is not enabled by default.

## 18. Phase 2F — Validation Dataset

- Phase 2F uses a second chronological validation split.
- The source for this split is the 925-record historical dataset.
- The training portion contains 740 records.
- The validation portion contains 185 records.
- The split is chronological.
- The last training issue is 264367.
- The last training timestamp is 2025-09-01T16:47:36Z.
- The first validation issue is 264521.
- The first validation timestamp is 2025-09-02T10:45:00Z.
- The validation queries are separate from the training corpus.
- The validation ground truth is stored separately.
- The split checks issue overlap.
- The split checks chronological ordering.
- The split checks record counts.
- The split checks ground-truth separation.
- The split checks target and PR metadata leakage.
- The split validation reported 10/10 checks passed.

## 19. Phase 2F.1 — Split Files

- data/processed/validation_training_bugs.jsonl contains the 740 training records.
- data/validation/validation_bugs.jsonl contains the 185 validation queries.
- data/validation/validation_ground_truth.jsonl contains validation relevance information.
- The validation-training file is used to build the validation corpus.
- The validation query file is used only for evaluation queries.
- The validation ground-truth file is used only for metric calculation.
- The three files must not be merged into a single retrieval input.
- The training and validation issue identifiers must remain disjoint.
- The chronological boundary must be preserved when regenerating the split.
- The split is intended to simulate retrieval of later bugs from earlier history.

## 20. Phase 2F.2 — Validation Corpus

- Phase 2F.2 prepares retrieval documents from the 740 training records.
- The input is data/processed/validation_training_bugs.jsonl.
- The output is data/processed/validation_retrieval_corpus.jsonl.
- The corpus contains 740 documents.
- The total corpus text length is 779,993 characters.
- The average document length is 1,054.04 characters.
- The same title-and-description principle is used.
- PR fix metadata remains outside the retrieval text.
- Validation query documents are not added to this corpus.
- The validation corpus checks reported 9/9 passed.

## 21. Phase 2F.3 — Validation Embeddings

- Phase 2F.3 embeds the 740 validation-training documents.
- The model is BAAI/bge-small-en-v1.5.
- The embedding dimension is 384.
- The vectors are stored as normalized float32 values.
- The batch size is 32.
- The validation embeddings are separate from the original 925-document embeddings.
- The output files use validation-training naming under data/processed/embeddings/.
- The metadata order is aligned with the vector order.
- The vector count is checked against the corpus count.
- The embedding checks reported 6/6 passed.

## 22. Phase 2F.4 — Validation FAISS Index

- Phase 2F.4 builds an index from the 740 validation-training vectors.
- The index type is IndexFlatIP.
- The index dimension is 384.
- All indexed vectors are normalized.
- The validation index is separate from the historical 925-vector index.
- The index is saved and reloaded for testing.
- The vector count is validated.
- The index dimension is validated.
- Metadata alignment is validated.
- Self-retrieval is validated.
- The validation index passed its construction checks.
- The 185 validation queries are not indexed.

## 23. Phase 2F.5 — CrossEncoder Experiment

- Phase 2F.5 tests whether a CrossEncoder improves the dense ranking.
- The model is cross-encoder/ms-marco-MiniLM-L-6-v2.
- The candidate pool contains 20 dense-retrieved documents.
- The final reranked result count is five.
- The exact-file eligible query count is 75.
- Exact-file dense Hit@5 is 0.3200.
- Exact-file reranked Hit@5 is 0.2800.
- Exact-file dense MRR@5 is 0.2160.
- Exact-file reranked MRR@5 is 0.1720.
- Exact-file dense Precision@5 is 0.0853.
- Exact-file reranked Precision@5 is 0.0720.
- Exact-file dense Recall@5 is 0.1761.
- Exact-file reranked Recall@5 is 0.1376.
- Exact-file candidate recall is 0.3397.
- The subsystem eligible query count is 158.
- Subsystem dense Hit@5 is 0.6835.
- Subsystem reranked Hit@5 is 0.6456.
- Subsystem dense MRR@5 is 0.4390.
- Subsystem reranked MRR@5 is 0.4207.
- Subsystem dense Precision@5 is 0.2785.
- Subsystem reranked Precision@5 is 0.2519.
- Subsystem dense Recall@5 is 0.0816.
- Subsystem reranked Recall@5 is 0.0694.
- Subsystem candidate recall is 0.1733.
- Reranking reduced the reported metrics in both relevance categories.
- A reranker cannot recover a relevant document absent from its candidate pool.
- CrossEncoder reranking is not enabled in the final MVP.

## 24. Phase 2F.6 — Error Analysis

- Phase 2F.6 reviews retrieval errors and reranking behavior.
- The report is data/reports/phase2f6_retrieval_error_analysis.json.
- The analysis considers relevant documents missed by the retriever.
- The analysis considers candidate-generation limitations.
- The analysis considers ranking changes after reranking.
- The analysis considers exact-file relevance.
- The analysis considers subsystem-level relevance.
- The analysis compares dense and reranked result lists.
- The experiment did not identify a consistent reranking improvement.
- Dense retrieval remains the selected default.
- No further reranker tuning is required for the MVP.

## 25. Phase 2F.7 — Query Formulation

- Phase 2F.7 compares three query formulations.
- The first formulation contains issue title only.
- The second formulation contains issue body only.
- The third formulation contains title and body.
- The exact-file eligible query count is 75.
- Exact title-only Hit@5 is 0.3333.
- Exact body-only Hit@5 is 0.2133.
- Exact title-plus-body Hit@5 is 0.3200.
- Exact title-only MRR@5 is 0.1764.
- Exact body-only MRR@5 is 0.1438.
- Exact title-plus-body MRR@5 is 0.2160.
- Exact title-only Precision@5 is 0.0880.
- Exact body-only Precision@5 is 0.0560.
- Exact title-plus-body Precision@5 is 0.0853.
- Exact title-only Recall@5 is 0.1575.
- Exact body-only Recall@5 is 0.1101.
- Exact title-plus-body Recall@5 is 0.1761.
- The subsystem eligible query count is 158.
- Subsystem title-only Hit@5 is 0.6772.
- Subsystem body-only Hit@5 is 0.5823.
- Subsystem title-plus-body Hit@5 is 0.6835.
- Subsystem title-only MRR@5 is 0.4348.
- Subsystem body-only MRR@5 is 0.3565.
- Subsystem title-plus-body MRR@5 is 0.4390.
- Subsystem title-only Precision@5 is 0.2658.
- Subsystem body-only Precision@5 is 0.2177.
- Subsystem title-plus-body Precision@5 is 0.2785.
- Subsystem title-only Recall@5 is 0.0658.
- Subsystem body-only Recall@5 is 0.0595.
- Subsystem title-plus-body Recall@5 is 0.0816.
- Title-only has the highest exact-file Hit@5.
- Title plus body has the strongest overall metric balance.
- Body-only performs weakest overall.
- Title plus body is selected for the MVP query.

## 26. Phase 2F.8 — Multi-Query Fusion

- Phase 2F.8 evaluates fusion of rankings from multiple query formulations.
- The experiment combines rankings using Reciprocal Rank Fusion.
- The experiment compares title-only retrieval.
- The experiment compares title-plus-body retrieval.
- The experiment compares multi-query fused retrieval.
- Multi-query fusion improves subsystem Hit@5 to 0.7089.
- The improvement is not consistent across precision.
- The improvement is not consistent across recall.
- The improvement is not consistent across exact-file metrics.
- The report is data/reports/phase2f8_multi_query_fusion_report.json.
- Title-plus-body dense retrieval remains the selected default.
- Multi-query fusion is not enabled in the final MVP.

## 27. Phase 2F.9 — Consistency Audit

- Phase 2F.9 audits retrieval consistency across validation experiments.
- The audit uses 185 validation queries.
- The audit uses 185 ground-truth records.
- The audit uses a 740-document training corpus.
- The audit checks deterministic rankings.
- The rankings were deterministic.
- The audit checks ground-truth record consistency.
- The audit identified a title-only subsystem metric discrepancy.
- The discrepancy appears between Phase 2F.7 and Phase 2F.8.
- The discrepancy is associated with differences in path-extraction implementations.
- The audit status is REVIEW.
- The audit is not reported as a clean PASS.
- The discrepancy remains documented.
- No further metric-tuning investigation is planned for the MVP.
- The retrieval experiments are frozen after this audit.

## 28. Final Retrieval Configuration

- The final embedding model is BAAI/bge-small-en-v1.5.
- The final embedding dimension is 384.
- The final vector index is FAISS IndexFlatIP.
- The final similarity measure is cosine similarity over normalized vectors.
- The final historical corpus contains 925 documents.
- The final query uses issue title and description.
- The final retrieval strategy is dense semantic search.
- The default result count is five.
- BM25 is not enabled by default.
- Hybrid RRF is not enabled by default.
- CrossEncoder reranking is not enabled by default.
- Multi-query fusion is not enabled by default.
- The selected design minimizes runtime complexity.
- The selected design reuses the existing corpus and index.
- The selected design is ready for Phase 3 integration.

## 29. Runtime Search Flow

- The caller receives a normalized bug title and description.
- The caller constructs a single title-plus-description query.
- The retriever encodes the query using the BGE model.
- The retriever normalizes the query vector.
- The retriever searches the historical FAISS index.
- FAISS returns the nearest vector positions and similarity scores.
- The retriever maps vector positions to metadata records.
- The retriever orders results by similarity.
- The retriever returns up to five historical issues.
- The result includes issue identifiers for traceability.
- The result includes titles for quick inspection.
- The result includes source URLs when available.
- The result includes similarity scores as ranking signals.
- The History Retrieval Agent can consume these results.
- The agent should summarize similarities and differences.
- The agent should avoid claiming identical root causes without evidence.
- The agent should retain uncertainty when results are weak.
- The final triage report should cite retrieved historical issue numbers.

## 30. Key Implementation Files

- scripts/prepare_retrieval_corpus.py prepares the historical retrieval corpus.
- scripts/generate_embeddings.py generates historical embeddings.
- scripts/build_faiss_index.py builds and validates the historical FAISS index.
- src/retrieval/semantic_retriever.py implements dense retrieval.
- scripts/test_semantic_retrieval.py runs a qualitative semantic search test.
- src/retrieval/hybrid_retriever.py implements dense, BM25, and hybrid retrieval.
- scripts/test_hybrid_retrieval.py tests the hybrid retriever.
- scripts/evaluate_semantic_retrieval.py evaluates dense retrieval.
- scripts/evaluate_comparative_retrieval.py compares dense, BM25, and hybrid retrieval.
- scripts/evaluate_validation_reranking.py evaluates CrossEncoder reranking.
- scripts/evaluate_query_formulations.py compares query construction strategies.
- scripts/audit_retrieval_consistency.py audits validation consistency.
- Phase 2F scripts also prepare validation splits, corpora, embeddings, and indexes.
- Experiment reports are stored under data/reports/.
- Processed corpora and indexes are stored under data/processed/.
- Validation inputs and ground truth are stored under data/validation/.

## 32. Limitations

- The historical corpus contains 925 documents and is relatively small.
- The evaluation ground truth is based on verified PR file overlap.
- File overlap does not prove two issues describe the same defect.
- Issues with different fixes may still be semantically related.
- Issues with the same changed file may have unrelated causes.
- Subsystem-level path overlap is broader and less precise than exact-file overlap.
- Some queries have no historical file-overlap match.
- Similarity scores are not calibrated probabilities.
- The system has not been evaluated against a human relevance-judgment dataset.
- The system has not been validated in a production engineering workflow.
- Ownership labels are not inferred by the Phase 2 retriever.
- Retrieval results require interpretation by downstream agents or engineers.
- The CrossEncoder experiment did not improve the measured metrics.
- Hybrid retrieval did not consistently improve over dense retrieval.
- Multi-query fusion did not justify its additional complexity.
- The Phase 2F.9 title-only subsystem discrepancy remains under REVIEW.

## 34. Phase 3 Integration Contract

- The History Retrieval Agent receives a normalized bug record.
- The minimum query fields are title and description.
- The agent concatenates title and description for retrieval.
- The agent calls the existing SemanticRetriever.
- The agent requests five results unless a different count is required.
- The retriever returns ranked historical issue records.
- The agent preserves issue number and source URL.
- The agent uses historical PR metadata as supporting context only.
- The agent does not treat similarity as proof of a shared root cause.
- The agent can compare symptoms and affected components.
- The agent can report related historical fixes.
- The agent should identify when no useful historical match is found.
- The agent should expose low-confidence or ambiguous matches.
- The downstream report should distinguish evidence from hypotheses.
- The retrieval module remains independent of agent orchestration.
- The existing index should be reused rather than rebuilt at every query.

## Final Architecture

```text
New issue title + description
          |
          v
BGE-small query embedding (384 dimensions)
          |
          v
Normalized query vector
          |
          v
FAISS IndexFlatIP search over 925 historical bugs
          |
          v
Top 5 historical issues with metadata and similarity scores
          |
          v
Phase 3 History Retrieval Agent
```

**Final decision:** Use dense semantic retrieval with `BAAI/bge-small-en-v1.5`, normalized 384-dimensional vectors, `FAISS IndexFlatIP`, title-plus-description queries, and top-five results. Keep BM25, hybrid RRF, CrossEncoder reranking, and multi-query fusion disabled by default.

**Handoff:** Phase 2 retrieval is ready for Phase 3 agent integration. Preserve the documented evaluation limitations and the Phase 2F.9 REVIEW finding.
