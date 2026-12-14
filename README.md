# Research Knowledge Database (RKD)

Public second-layer literature knowledge database for CLRD, RRL and Mechanism Library. The first-layer bibliographic catalogs remain in `yyy24601/awesome-continual-learning`, branch `clrd-automation`, and are read-only inputs to this repository.

## Browse and search
- [Knowledge index](KNOWLEDGE_INDEX.md)
- [Source-reviewed seed cards](data/seed/abstract-reviewed.jsonl)
- Automatic candidate cards: `data/automatic/` (created by successful extraction)
- [Extraction workflow](../../actions/workflows/extract.yml)
- Run `python rkd/search_cards.py "prototype"` or `python rkd/search_cards.py "prototype" --field research_gap` locally.

## Evidence and quality
Every knowledge card carries paper identity, source URL, scope, extraction method and review status. The initial seed cards are abstract-grounded summaries, not full-text verification. Automatic cards are **unreviewed machine candidates**, not validated literature claims. Unavailable fields are omitted. Raw abstracts and paper full texts are not persisted. Source metadata is re-imported from the latest public catalog snapshot at each run; the source revision is recorded for automated cards.

The current pilot uses a local CPU FLAN-T5 model, no paid model API, up to 80 prioritized arXiv or DOI identifiers per batch, with repeated bounded batches and checkpoints. It checks titles and preserves an abstract fingerprint. Rate limits, model downloads, runner availability and GitHub scheduling and provider availability can affect throughput. Do not infer novelty from missing or machine-generated fields. Full-text section extraction, stable cross-identifier reconciliation, semantic search and extraction validation remain future milestones. The scheduled standard CPU workflow checks live repository visibility: public sessions have no local monthly minute cap; private or unverifiable visibility restores the conservative cap. Sessions are bounded to 235 minutes and scheduled every four hours, with a separate half-hour watchdog that dispatches a recovery run when the extraction workflow is active administratively but no run is active or queued. GitHub may delay or drop scheduled events; this does not guarantee uninterrupted execution. No paid model API is used.

## Recovery and source provenance

- Abstract retrieval prefers arXiv, then Semantic Scholar, then known-DOI Crossref and OpenAlex. Exact identifier and title agreement are required; no title-only guesses. The providers are independent, and missing text is not evidence of missing research.
- Provider cooldowns persist across batches and sessions, honor Retry-After, and grow on repeated errors. OpenAlex keyless requests are additionally bounded to 40 per UTC day; actual service quota may be smaller. No account or paid API is activated. If all sources are unavailable, the session waits and retries within its time budget rather than immediately exiting.
- Each completed batch updates the browse index, progress and provider state. Per-paper records are written atomically; short-lived recovery artifacts preserve outputs if an ordinary job step fails. Repeated program errors end the bounded job safely; the watchdog can recover later. Hard runner termination can still lose work since the last committed checkpoint.
- The source identifier, provider and abstract hash are saved for new candidate cards. Machine summaries are not factual verification or full-text review. DOI-only records are eligible; residual cross-identifier duplicates remain possible.

## Data layout
- `rkd/rkd.py`: unified bibliographic import and evidence-aware SQLite schema.
- `rkd/extract.py`: bounded automatic abstract-level candidate extraction.
- `rkd/search_cards.py`: search persisted knowledge cards and regenerate browse index.
- `data/seed/`: source-reviewed abstract summaries.
- `data/automatic/`: unreviewed automatic cards.
- `data/provider-state.json`: provider cooldowns and request budget.
- `data/extraction-attempts.json`: deferred paper retry state.
- `data/pilot-status.json`: latest extraction report, when generated.
- `data/import-summary.json`: latest bibliographic import count, when generated.

This public repository is for independently paraphrased literature knowledge only. Never commit unpublished research ideas, restricted source texts or credentials. Observe source licenses and remove problematic content if identified.
