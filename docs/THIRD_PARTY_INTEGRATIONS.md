# Third-party integrations

AEGIS keeps its implementations, tests and training inputs in this repository. The project names in the extraction records identify the sources of the work. Running AEGIS does not require those checkouts.

| Source | Attribution | AEGIS integration and extraction record |
| --- | --- | --- |
| Proof of Forest | MIT, © 2026 Aryan Mashalkar | [Satellite analysis and control comparisons](validation/forest-extraction-manifest.json) |
| Tomorrow’s Reserve | MIT, © 2026 Andrea Jane Williams | [Water accounting](validation/water-extraction-manifest.json) and [reference cases](../tests/fixtures/water_accounting/) |
| Ingot | MIT, © 2026 ZNLong2203 | [Calculation provenance and selective disclosure](validation/ingot-extraction-manifest.json) |
| EmbedProof | MIT, © 2026 Bhavya Dhoot | [Screening and review evidence](validation/embedproof-extraction-manifest.json) |
| Eco-Planner | Upstream project licensed under AGPL-3.0 | [Independent implementation of spatial planning](validation/planner-extraction-manifest.json) |

Forest evidence contains modified Copernicus Sentinel-2 data. Reports preserve scene identifiers and acquisition times. Emissions training inputs have separate [dataset credits and checksums](../data/training/emissions/provenance.json).

See the [project notices](../NOTICES.md) and [MIT permission and warranty terms](../backend/app/forest_engine/LICENSE).

## Reproducing the saved models

With the [recorded Python package versions](STANDALONE_MIGRATION_RECORD_2026-12-02.md), set `OMP_NUM_THREADS=4` and `OPENBLAS_NUM_THREADS=1` before running `python scripts/train_conformal_models.py --output-dir runtime/retrained`. Compare the two generated `.joblib` files with the corresponding files in `backend/models/`. Scikit-learn stores the thread count in the models, so other thread counts can change the file hashes.
