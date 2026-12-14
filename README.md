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

The current pilot uses a local CPU FLAN-T5 model, no paid model API, up to 80 prioritized arXiv identifiers per batch, with repeated bounded batches and checkpoints. It checks titles and preserves an abstract fingerprint. Rate limits, model downloads, runner availability and GitHub scheduling and provider availability can affect throughput. Do not infer novelty from missing or machine-generated fields. Full-text section extraction, stable cross-identifier reconciliation, semantic search and extraction validation remain future milestones. The scheduled standard CPU workflow checks live repository visibility: public sessions have no local monthly minute cap; private or unverifiable visibility restores the conservative cap. Sessions are bounded to 235 minutes and scheduled every four hours. No paid model API is used.

## Data layout
- `rkd/rkd.py`: unified bibliographic import and evidence-aware SQLite schema.
- `rkd/extract.py`: bounded automatic abstract-level candidate extraction.
- `rkd/search_cards.py`: search persisted knowledge cards and regenerate browse index.
- `data/seed/`: source-reviewed abstract summaries.
- `data/automatic/`: unreviewed automatic cards.
- `data/pilot-status.json`: latest extraction report, when generated.
- `data/import-summary.json`: latest bibliographic import count, when generated.

This public repository is for independently paraphrased literature knowledge only. Never commit unpublished research ideas, restricted source texts or credentials. Observe source licenses and remove problematic content if identified.
