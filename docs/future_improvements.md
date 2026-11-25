# Future improvements

The prioritised list of what to do next. One line of reasoning per item; the detail lives in
`IMPLEMENTATION_PLAN.md` §11 (original proposals), `decision_log.md` (why things are as they
are) and `notes/presentation_tables.md` T11 (limitations). Update the status here when an
item moves, so this stays the single place to look.

Last reviewed: 2026-11-16.

| # | Improvement | Status | Effort |
|---|---|---|---|
| 1 | Human / expert review of the narratives | tooling built, sheets blank | hours (self) / weeks (experts) |
| 2 | Per-persona retrieval: measure cost and score effect | implemented, not measured | about a day |
| 3 | A different IDS model | not started | hours (tree model) / days (other) |
| 4 | A different XAI technique | not started | days |
| 5 | Give the contextualizer the simulated consequence | not started | days + full re-run |
| 6 | Separate "absent" from "contradicts" in the rubric | not started | re-judge only |
| 7 | Self-host a strong open model and an open judge | not started | days, needs a GPU |
| 8 | Rebuild the knowledge graph with a stronger extractor | not started | full re-run |

## 1. Human / expert review (do this first)

Every score in the project comes from an LLM judge. No human has yet confirmed the judge
agrees with a person, and this is the one unmet exit criterion in the plan (T11 #10).
Until it is done, every result carries the caveat "according to an LLM".

- **Step 1, pairwise sheet (author, about an hour).** 20 blinded pairs in
  `experiments/results/pairwise_sheet.md`; record choices in `pairwise_choices.csv`, then
  `conda run -n xai python scripts/pairwise_eval.py --report`. Tests the ordering claim
  (C over A/B, stronger model over weaker) and needs no power-systems expertise.
- **Step 2, absolute sheet (author).** 20 items on D/C/A/R/H in `human_score_sheet.md` /
  `human_scores.csv` (`scripts/human_score.py`). Harder: the consequence dimension needs
  domain judgement.
- **Step 3, real experts.** Operators, data scientists and compliance staff rate the
  narratives for their own role. This is the definitive test; steps 1 and 2 do not replace it.

Detail: plan §11.5.

## 2. Per-persona retrieval: measure what it costs and what it buys

Each persona now runs its own retrieval query (D43), replacing the proposal's "retrieve
once, reuse for three personas". The fix is in every reported result, but two numbers are
missing:

- **Cost.** Three retrievals per alert instead of one. Latency and tokens have not been timed.
- **Benefit in CPAS.** D43/D44 show the reporting rule reaching the context (0/30 to 30/30).
  There is no shared-vs-per-persona CPAS comparison under the current rubric and judge.
- **If the cost matters:** try the two-part variant (one shared core + a small per-persona
  supplement).

Detail: plan §11.1, D41 to D44.

## 3. A different IDS model

Current detector: a **binary RandomForest** (100 trees, `class_weight="balanced"`,
`src/caie/ids/train.py`). "Model-agnostic" is true by design, because the contextualizer only
sees the `AnomalyEvent` JSON, but it has been tested with exactly one model.

- **Cheap test:** a second tree model (XGBoost / gradient boosting). `shap.TreeExplainer`
  already supports it, so nothing downstream changes.
- **Stronger test:** a non-tree model (neural network, SVM). Needs a different explainer, so
  it also exercises item 4.
- **Multiclass detector:** the binary model cannot say which attack it saw, which caps
  attack-class naming at 4-5 of 25 at every capability level (T11 #2). The schema and knowledge
  base are already multiclass-ready (plan §11.9).

Detail: plan §11.8, §11.9; D9 to D11.

## 4. A different XAI technique

Current method: **SHAP only** (`shap.TreeExplainer`, `src/caie/xai/explain.py`).
"XAI-agnostic" is likewise a design property, not a result.

- Candidates: LIME, KernelSHAP (model-independent SHAP), permutation importance.
- **Check first:** that `AnomalyEvent` field names and the evidence text do not assume SHAP
  (signed additive contributions). LIME weights mean something different and the
  data-scientist prompt may need rewording.
- The interesting question: tier B added almost nothing over tier A for the operator and
  compliance officer (T4). Does any XAI method change that, or is attribution alone never enough?

## 5. Give the contextualizer the simulated physical consequence

The consequence dimension peaks at about 3 of 5 even for the ceiling model, because the
physical consequence is in neither the knowledge base nor the `AnomalyEvent` (T11 #1). The
simulator already computes it for the answer key (`scripts/simulate_consequences.py`).
Passing it in would also make the one-hour reporting clock genuinely decidable (D45, option 2).
Cost: changes tier C, so every model needs regenerating and re-judging.

## 6. Separate "absent" from "contradicts" in the rubric

The consequence anchor scores 1 for "contradicts", but a tier-A alert says nothing at all,
and judges split between 1 and 3. This accounts for most of the 27% judge-dependence in the
effect size (D48). Fix: give "absent" its own anchor on every dimension where the floor
conflates the two. Cost: a re-judge, no regeneration.

## 7. Self-host a strong open model and an open judge

Only `llama3.1:8b` ran locally, and it fails the threshold (CPAS 2.48, 54% pass). The strong
open models (`qwen3.8-27b`, `deepseek-v4.1-flash`) ran through a cloud API, so on-premises
deployment is argued from their licences, not demonstrated. The judge is still a closed
model. Pinned local weights would also fix reproducibility (T11 #6).

Detail: plan §11.2, D34, D50.

## 8. Rebuild the knowledge graph with a stronger extractor

Every run shares a graph built by the 8B model, which under-extracted relations (34
disconnected components; see `figures/README.md`). All reported scores are therefore a lower
bound (T11 #7). Cost: a new graph changes tier C for every model.

## Larger research extensions

Out of scope for the term; proposals are in the plan.

- Real protocol-level features from the PCAPs, so attributions name IEC-104 fields (§11.3)
- Dynamic simulation for true cascading consequences (§11.4)
- Retrieval ablation: graph RAG vs vector RAG vs no RAG (§11.6)
- Larger and multiple grid topologies (§11.7)
- A second dataset, e.g. the IEC 61850 capture (§11.8)
- More personas, and communicating model confidence per role (§11.9)
