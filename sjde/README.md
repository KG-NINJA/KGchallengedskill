# Semantic Job Discovery Engine

[SJDE in Japanese](README.ja.md)

SJDE compares the work in public job postings with evidence from KG-NINJA’s public GitHub projects. ATS discovery uses configured employer boards and scans titles and descriptions without a required title or technology keyword. Optional embeddings shortlist by description before a language model decomposes the work and maps each responsibility to evidence.

## Run locally

Use Python 3.12, Git, and a running local Ollama instance. The example uses Qwen 2.5 7B and BGE-M3. Both can be changed in the configuration.

```sh
python -m pip install -r sjde/requirements.txt
ollama pull qwen2.5:7b
ollama pull bge-m3
cp sjde/config.example.json sjde/config.local.json
python -m sjde --config sjde/config.local.json --collect-only
python -m sjde --config sjde/config.local.json
python -m sjde --config sjde/config.local.json --serve
```

Run from the repository root. Open `http://127.0.0.1:8766` for filters, refresh, and single-URL evaluation. Manual evaluation accepts active official URLs already found on configured boards. Use the board’s slug and employer name in `boards` to add employers. Supported adapters cover public Greenhouse, Lever (including EU), and Ashby APIs. Japan and international listings use the same pipeline. Add authorized boards as needed. Arbitrary career-page scraping is outside the current implementation.

The default report is `~/.local/share/sjde/report.json`. The browser can load a report by file. On Pages it can also read a public `sjde/report.json` if a maintainer explicitly publishes one. Static hosting has no model-backed refresh or URL evaluation. Reports older than seven days past the listing verification time are hidden from dashboard rankings. Run `python -m pytest tests/test_sjde.py` for mocked pipeline tests.

## Evidence and interpretation

- Reviewed capabilities declare exact file excerpts, provenance, and limitations in the configuration. Each run reads current public Git blobs and records their commit. Changed or missing anchors drop out of matching. The run can also inspect a bounded selection of the owner’s recent public repositories via the GitHub API. Model-proposed capabilities remain visible as unverified, and can be promoted to the reviewed configuration after checking the implementation. Source inspection is distinct from executing tests or verifying production adoption.
- The model receives JSON data and has no tools. Listing quotes must occur in the normalized official description, and positive mappings require known evidence IDs. AI-assisted feasibility also requires evidence marked AI-assisted. Exact excerpts establish that text exists. Human review remains important for attribution and whether the quoted text actually supports the interpretation.
- Ranking weights responsibility fit 35%, evidence 25%, reported working practices 20%, transfer 10%, and preferences 10%. Scores are heuristic and are not hiring probabilities. A suggested opportunity can still have unknown eligibility. AI marketing and conventional AI products receive no operational-practice bonus.
- Missing details remain unknown. Known mandatory failures suppress recommendations. Provide an exact quote override in the local configuration as `"reviewed_requirements": {"greenhouse:board:id": {"Exact listing requirement": "UNMET"}}`. `MET` also works. Exact-quote review is the current general-purpose qualification check. Code evidence alone cannot satisfy professional experience, licensure, work authorization, or fluency. ATS remote metadata alone does not establish the ability to work from Japan. Compensation conversions require manual review.
- A successful collection treats currently listed roles as active at the source timestamp. Closed/unlisted records are excluded. Source failures are surfaced and old listings are never filled in from the score cache. Board requests are spaced out and HTTP 429 is recorded without retrying. Budgets bound board count, candidates, job evaluations, and model calls. Rate limits do not guarantee a monetary budget.
- Files under `sjde/schemas/` describe model evaluations, capability proposals, profiles and exported reports.

## Optional external provider and automation

Change `model.provider` to `openai-compatible`, set an authorized HTTPS API base and model names, and supply `SJDE_API_KEY` in the environment. Use `--allow-external` only after API usage is authorized. The key is sent in the configured provider’s request header and is absent from browser code, prompts, and reports. The local configuration and reports should stay private. Use `--public` for intentionally shared reports. That mode omits candidate preference weighting and private requirement decisions, and excludes listings with known mandatory failures.

The GitHub Actions workflow can run manually on `main`. Its collection-only mode uses no model. Full hosted runs need an authorized external provider and `SJDE_ALLOW_EXTERNAL=true`, plus `SJDE_MODEL_PROVIDER=openai-compatible`, `SJDE_MODEL_URL`, `SJDE_MODEL_NAME`, optional `SJDE_EMBEDDING_MODEL`, and the `SJDE_API_KEY` secret. Scheduled runs are gated by `SJDE_SCHEDULE_ENABLED=true`. The workflow generates a public-safe JSON artifact for review and optional publication, with newly high-fit IDs compared with the restored prior report. It does not publish, submit applications, or contact employers.
