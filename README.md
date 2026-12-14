# Research Knowledge Database (RKD)

Private second-layer knowledge database for CLRD, RRL and Mechanism Library. The first-layer bibliographic catalogs remain in `yyy24601/awesome-continual-learning`, branch `clrd-automation`, and are read-only inputs to this repository.

## Browse and search
- [Knowledge index](KNOWLEDGE_INDEX.md)
- [Source-reviewed seed cards](data/seed/abstract-reviewed.jsonl)
- Automatic candidate cards: `data/automatic/` (created by successful extraction)
- [Extraction workflow](../../actions/workflows/extract.yml)
- Run `python rkd/search_cards.py "prototype"` or `python rkd/search_cards.py "prototype" --field research_gap` locally.

## Evidence and quality
Every knowledge card carries paper identity, source URL, scope, extraction method and review status. The initial seed cards are abstract-grounded summaries, not full-text verification. Automatic cards are **unreviewed machine candidates**, not validated literature claims. Unavailable fields are omitted. Raw abstracts and paper full texts are not persisted. Source metadata is re-imported from the latest public catalog snapshot at each run; the source revision is recorded for automated cards.

The current pilot uses a local CPU FLAN-T5 model, no paid model API, up to 20 previously unprocessed arXiv identifiers per run. It checks titles and preserves an abstract fingerprint. Rate limits, model downloads, runner availability and private-repository Actions quotas can affect throughput. Do not infer novelty from missing or machine-generated fields. Full-text section extraction, stable cross-identifier reconciliation, semantic search, extraction validation and large-scale scheduling remain future milestones.

## Data layout
- `rkd/rkd.py`: unified bibliographic import and evidence-aware SQLite schema.
- `rkd/extract.py`: bounded automatic abstract-level candidate extraction.
- `rkd/search_cards.py`: search persisted knowledge cards and regenerate browse index.
- `data/seed/`: source-reviewed abstract summaries.
- `data/automatic/`: unreviewed automatic cards.
- `data/pilot-status.json`: latest extraction report, when generated.
- `data/import-summary.json`: latest bibliographic import count, when generated.

Keep unpublished ideas and research assessments private; obtain lawful access and observe source licenses before storing full text or verbatim abstracts.
