# Purpose

- Build and submit the Formula 1 Mini Data Warehouse and Dashboard group assignment.
- Keep assignment source, generated deliverables, and supporting documentation together in this project repository.

# Ownership

- This repository owns `01_Raw_Data`, `02_ETL`, `03_Data_Warehouse`, `04_Dashboard`, `05_AI_Usage_Log`, the assignment PDF, and project-level documentation.
- The surrounding Data Mining course folder remains owned by its parent repository; do not edit or reorganize it from this repository.

# Local Contracts

- Preserve imported filenames, raw-source structure, assignment requirements, and course grouping.
- Treat `01_Raw_Data` as source evidence. Do not overwrite or mass-edit raw inputs; write cleaned and integrated outputs through the ETL flow.
- Keep ETL repeatable in this order: extract, profile, transform/load, then validate.
- Store ETL code and staging artifacts in `02_ETL`, warehouse schema and outputs in `03_Data_Warehouse`, dashboard work in `04_Dashboard`, and AI prompt records in `05_AI_Usage_Log`.
- Preserve the `.agents/skills` junction to `D:\Workspace\KU\.agents\skills`. It is shared workspace configuration, not project source.
- Do not commit secrets, credentials, Python caches, virtual environments, DuckDB working files, or the shared skill contents.
- This is a nested Git repository. Do not modify the parent Data Mining or KU repository configuration while working here.

# Work Guidance

- Prefer targeted changes within the named project stage; avoid reorganizing imported or generated classroom material without explicit instruction.
- Keep the three-source lineage visible: Kaggle/Ergast CSV, Ergast API JSON, and OpenF1 API JSON.
- Maintain dimensional-model requirements: at least one fact table, five dimensions including Date, three measures, documented grain, and valid PK/FK relationships.
- Dashboard work must remain traceable to the assignment's business questions and validated warehouse measures.
- Record material AI assistance and verification in `05_AI_Usage_Log`.

# Verification

- From the repository root, install dependencies with `python -m pip install -r requirements.txt` when needed.
- Run the pipeline with:
  1. `python 02_ETL/01_fetch_api_data.py`
  2. `python 02_ETL/02_profile_data.py`
  3. `python 02_ETL/03_transform_load.py`
  4. `python 02_ETL/04_validate_dw.py`
- Review `03_Data_Warehouse/validation_report.md` and require all validation checks to pass before using warehouse data downstream.

# Child DOX Index

- No child `AGENTS.md` files yet.
