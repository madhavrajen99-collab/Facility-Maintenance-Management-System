# Facilities Maintenance Operations Demo

A local, synthetic-data CMMS prototype for facility hierarchies, asset reliability, work orders, preventive maintenance, sensor monitoring, compliance, dispatch, inventory, vendor scorecards, and GenAI-assisted drafts.

> **Demo data only.** All facilities, assets, work orders, telemetry, failure labels, and evaluations are generated. Model scores are results on generated held-out data and do not establish performance on real operations. The downtime, cost, and asset-life objectives are planning targets; the sample does not measure realized savings.

## Setup

In PowerShell, from this project folder:

```powershell
.\setup.ps1
```

The setup script downloads the Python 3.13.17 64-bit local runtime from Python.org, creates `.venv`, installs `requirements.txt`, generates the datasets, trains the sample models, initializes SQLite, and writes the initial reports. It keeps Python inside this project rather than modifying the machine-wide Python installation.

Add an OpenAI API key to `.env` if you want live LangChain/OpenAI responses:

```env
OPENAI_API_KEY=your_key_here
OPENAI_MODEL=gpt-4o-mini
```

The key is optional. With no key, work order drafts, 5-Why analyses, monthly reports, and capital recommendations use local templates. LLM failures also fall back to templates and are logged.

Run the dashboard:

```powershell
.\run_app.ps1
```

To regenerate all sample data, models, reports, and tables:

```powershell
.\.venv\Scripts\python.exe scripts\bootstrap.py
```

## Project layout

```text
app.py                     Streamlit multi-tab interface
cmms/                      Hierarchy, modeling, operations, and reporting logic
data/                      Ten generated CSV tables and SQLite database
models/                    XGBoost classifier, RUL model, anomaly model, hierarchy graph
output/                    Evaluation, reliability, dispatch, PM, inventory, and prediction outputs
reports/                   Monthly PDF/Markdown report and capital recommendation sample
logs/                      Prediction/action audit and GenAI output logs
scripts/                   Data generator, bootstrap, and evaluation runner
outputs/                   Final report, dataset bundle, ZIP package, and UI screenshots
```

## Asset taxonomy and registry

Asset types: HVAC, Elevator, Generator, Plumbing, Electrical, Security, IT, and Kitchen. Criticality is Low, Medium, High, or Critical. Asset status is Active, UnderMaintenance, or Retired. Each registry row includes asset and facility IDs, name, type, location, install date, replacement cost, warranty end, expected life, and current status. Retired assets are excluded from new PM recommendations.

The hierarchy is `Region → Site → Building → Floor → Room → Asset`. It is represented as a directed NetworkX graph. Available helpers return direct children, ancestors, assets beneath a node, and an asset's root-to-leaf path. Rollups include depth, fan-out, subtree value, worst criticality, asset count, and recorded downtime from the last twelve months.

## Work order workflow and SLA policy

Types: Preventive, Corrective, Emergency, Inspection, and Calibration. Priorities: P1–P4. Statuses: Open, Assigned, InProgress, OnHold, Completed, and Closed.

Workflow: `Open → Assigned → InProgress → OnHold / Completed → Closed`. P1 targets four hours, P2 eight hours, P3 48 hours, and P4 120 hours from creation. Active items show age and breached/within-SLA state. A closed work order cannot be edited through the demo update helper. New work orders and changes are written to `data/work_orders.csv` and the SQLite table, then recorded in `logs/audit_log.csv`.

## Preventive maintenance and dispatch

The scheduler uses estimated RUL, criticality, and the next OEM due date. High/Critical assets with under 30 days estimated RUL are recommended this week; Medium or higher assets under 60 days are recommended this month; other active assets follow their schedule. High-criticality work in the next week is flagged for an off-hours window. Technician slots use a configurable weekly cap, defaulting to 12. The generated portfolio has approximately 92% of PM schedules on time; that value is a synthetic design choice.

Dispatch ranks available technicians using required skill, same-facility location, active workload, rating, existing assignment continuity, and P1/P2 urgency. When no qualified technician is available, a best-available fallback is identified in the rationale. `output/dispatch_plan.csv` records assignment reasoning.

## Reliability and model evaluation

The bootstrap creates monthly asset snapshots with age, PM, failure-history, parts, sensor trend, and seasonality features. The classifier predicts a synthetic next-30-day failure label; the RUL model predicts days to a synthetic failure. Data splits are chronological (70/15/15); Optuna selects a small XGBoost parameter search, and the final model fits on training plus validation periods. If XGBoost is not available, scikit-learn gradient boosting provides a local fallback.

The anomaly model combines IsolationForest with per-asset univariate z-scores (`|z| ≥ 3`). Its precision is compared to explicit injected synthetic anomaly labels. Global feature importance and sample SHAP drivers are saved when the installed SHAP backend supports the trained model.

Run the evaluation and edge-case checks:

```powershell
.\.venv\Scripts\python.exe scripts\evaluate.py
```

Results are in `output/evaluation_metrics.json`. Thresholds are recorded alongside actual held-out results; no model is altered to force a target score. Averages in the GenAI section are checklist-based structural scores, not independent human quality ratings.

## Sensor streams and edge cases

Sensor columns are temperature (°C), vibration (mm/s), pressure (bar), current (A), runtime hours, timestamp, and asset ID. The live simulator appends readings and logs anomaly, failure probability, and RUL estimates. New assets with no history receive safe baseline features; missing or malformed sensor values are imputed; missing inventory entries produce a requisition/lead-time note; closed work orders reject edits; retired assets are excluded from PM scheduling; missing `.env` or LLM failures use templates.

## Spare parts, vendors, and compliance

Parts policy estimates annual demand, critical-asset share, lead-time safety stock, minimum/maximum stock, and stockout risk. Vendor scorecards include SLA, response, first-fix, cost-vs-category, quality, and contract expiry. The supplied WO data has no vendor response timestamps, so response and first-time-fix fields are synthetic estimates and are labeled as such in the UI.

Compliance rules classify an item as Overdue when its due date has passed, Critical when it is due within seven days, Warning within 30 days, and On Track otherwise. Each item includes its facility, inspection type, regulation label, inspection dates, status, and evidence path. Facility score is the share of currently valid items.

## GenAI, logs, and database

GenAI functions draft diagnostic work orders, structured 5-Why analyses, monthly performance reports, and capital replacement-vs-repair notes. Prompts and outputs go to `logs/genai_log.csv`; predictions, simulation events, work order actions, and scenarios go to `logs/audit_log.csv`. Set `OPENAI_API_KEY` only in the ignored local `.env`; do not put real keys in a shared ZIP.

SQLite database: `data/cmms.db`. The CSVs are the portable source tables; the database is rebuilt during bootstrap. The Streamlit role selector provides demo UI scoping only. Real authorization requires a signed-in identity provider and server-side access checks.

## Data schema

| File | Rows | Main columns |
|---|---:|---|
| `facilities.csv` | 10 | facility_id, name, type, city, region, sqft, is_critical |
| `assets.csv` | 1,000 initially | asset_id, name, type, facility_id, location, criticality, install_date, cost, warranty_end, expected_life_years, current_status |
| `work_orders.csv` | 10,000 initially | wo_id, asset_id, type, priority, status, created_at, assigned_tech_id, started_at, completed_at, cost, downtime_hours, description, resolution_notes |
| `sensor_data.csv` | 30,000 | timestamp, asset_id, temperature_c, vibration_mm_s, pressure_bar, current_a, run_hours; synthetic_anomaly is an evaluation-only label |
| `maintenance_schedules.csv` | 1,000 | schedule_id, asset_id, frequency_days, last_performed, next_due, task_list |
| `spare_parts.csv` | 500 | part_id, name, for_asset_type, unit_cost, current_stock, min_stock, lead_time_days, criticality |
| `vendors.csv` | 100 | vendor_id, name, service_type, sla_hours, hourly_rate, quality_score, contract_id |
| `technicians.csv` | 50 | tech_id, name, skills, certifications, facility_id, availability, avg_rating |
| `contracts.csv` | 100 | contract_id, vendor_id, facility_id, service_type, start_date, end_date, value |
| `compliance_items.csv` | 200 | item_id, facility_id, type, regulation, last_inspection, next_due, status, evidence_link |

Additional generated files (`training_samples.csv`, model predictions, anomaly flags, and evaluation labels) are documented in their column headers and exist for demonstration/evaluation use.

## Report and dataset bundle

The PDF report contains screenshots of the Dashboard, Assets, Work Orders, Sensor Monitoring, Failure Prediction, and GenAI Reports screens. Its final line is a clickable relative link to the generated sample dataset ZIP. The package ZIP includes the project source, CSV datasets, model artifacts, PDF, screenshots, and dataset bundle; it excludes `.env`, `.venv`, and the local Python runtime.

