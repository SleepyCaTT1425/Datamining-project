# Formula 1 Streamlit Dashboard

Interactive dashboard backed directly by `03_Data_Warehouse/f1_dw.duckdb`.

## Install

From the project root:

```powershell
python -m pip install -r requirements.txt
```

## Run

Disconnect DBeaver or any other process that currently has the DuckDB file open, then run:

```powershell
python -m streamlit run 04_Dashboard/app.py
```

Streamlit will open the app at `http://localhost:8501`.

For deployment or testing, `F1_DW_PATH` may point the app to another DuckDB file.

## Deploy on Streamlit Community Cloud

Use these GitHub coordinates in the Deploy form:

- Repository: `SleepyCaTT1425/Datamining-project`
- Branch: `main`
- Main file path: `04_Dashboard/app.py`

The tracked `03_Data_Warehouse/f1_dw.duckdb` snapshot and root-level
`requirements.txt` provide the data and Python dependencies required by the app.

## Dashboard coverage

- 3 headline KPIs: Total Points, DNF Rate, Average Valid Pit Stop
- 6 charts mapped to Business Questions BQ1–BQ6
- 4 global controls: season range, constructor, driver, circuit
- Filter-aware insights and recommendations
- CSV download for the filtered constructor-points summary

Race results cover 2000–2024, pit-stop data begins in 2011, and detailed tyre/weather enrichment from OpenF1 covers 2023–2024.
