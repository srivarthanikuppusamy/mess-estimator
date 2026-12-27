# Hostel / Mess Food Waste & Headcount Estimator

A local Flask + SQLite web app that estimates meal plates, applies holiday/multiplier rules, tracks idempotent IN/OUT student toggles, and calculates ingredient savings (rice, dal, vegetables) with CSV export.

![Dashboard Standard View](docs/assets/dashboard-standard.png)

## Quickstart

The app auto-seeds sample `meal_logs` and `day_settings` on first run so charts and KPIs render immediately.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
