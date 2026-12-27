import csv
import io
from datetime import date, timedelta
from flask import Flask, Response, flash, jsonify, redirect, render_template, request, url_for

import estimator

app = Flask(__name__)
app.secret_key = "dev-mess-estimator-key"


def _parse_query_params():
    default_date = (date.today() + timedelta(days=1)).isoformat()
    meal_date = request.values.get("meal_date", default_date).strip() or default_date
    meal_type = request.values.get("meal_type", "lunch").strip().lower()
    if meal_type not in estimator.VALID_MEALS:
        meal_type = "lunch"

    try:
        total_students = int(request.values.get("total_students", "200"))
    except ValueError:
        total_students = 200

    try:
        buffer_pct = float(request.values.get("buffer_pct", "5"))
    except ValueError:
        buffer_pct = 5.0

    try:
        date.fromisoformat(meal_date)
    except ValueError:
        meal_date = default_date

    total_students = max(1, min(total_students, 5000))
    buffer_pct = max(0.0, min(buffer_pct, 50.0))
    return meal_date, meal_type, total_students, buffer_pct


@app.before_request
def ensure_db():
    estimator.init_db(seed_demo=True)


@app.get("/")
def index():
    meal_date, meal_type, total_students, buffer_pct = _parse_query_params()
    estimate = estimator.compute_estimate(
        total_hostel_students=total_students,
        meal_date=meal_date,
        meal_type=meal_type,
        buffer_pct=buffer_pct,
    )
    return render_template(
        "index.html",
        meal_date=meal_date,
        meal_type=meal_type,
        valid_meals=estimator.VALID_MEALS,
        total_students=total_students,
        buffer_pct=buffer_pct,
        estimate=estimate,
    )


@app.post("/toggle")
def toggle():
    meal_date, meal_type, total_students, buffer_pct = _parse_query_params()
    student_id = request.form.get("student_id", "")
    status = request.form.get("status", "IN").strip().upper()

    try:
        estimator.upsert_toggle(student_id, meal_date, meal_type, status)
        flash(f"Updated {student_id.strip().upper()} to {status} for {meal_date} ({meal_type}).", "ok")
    except ValueError as exc:
        flash(str(exc), "error")

    return redirect(
        url_for(
            "index",
            meal_date=meal_date,
            meal_type=meal_type,
            total_students=total_students,
            buffer_pct=buffer_pct,
        )
    )


@app.post("/settings")
def settings():
    meal_date, meal_type, total_students, buffer_pct = _parse_query_params()
    is_holiday = request.form.get("is_holiday") == "on"
    cutoff_label = request.form.get("cutoff_label", estimator.DEFAULT_CUTOFF_TIME)

    try:
        multiplier = float(request.form.get("multiplier", "1.0"))
        estimator.set_day_settings(
            meal_date=meal_date,
            multiplier=multiplier,
            is_holiday=is_holiday,
            cutoff_label=cutoff_label,
        )
        flash(f"Saved day settings for {meal_date} (multiplier {multiplier}x, holiday={is_holiday}).", "ok")
    except ValueError as exc:
        flash(str(exc), "error")

    return redirect(
        url_for(
            "index",
            meal_date=meal_date,
            meal_type=meal_type,
            total_students=total_students,
            buffer_pct=buffer_pct,
        )
    )


@app.post("/seed-demo")
def seed_demo():
    meal_date, meal_type, total_students, buffer_pct = _parse_query_params()
    estimator.seed_demo_data(force=True)
    flash("Reset database to bundled demo dataset.", "ok")
    return redirect(
        url_for(
            "index",
            meal_date=meal_date,
            meal_type=meal_type,
            total_students=total_students,
            buffer_pct=buffer_pct,
        )
    )


@app.get("/api/estimate")
def api_estimate():
    meal_date, meal_type, total_students, buffer_pct = _parse_query_params()
    estimate = estimator.compute_estimate(
        total_hostel_students=total_students,
        meal_date=meal_date,
        meal_type=meal_type,
        buffer_pct=buffer_pct,
    )
    return jsonify(
        {
            "meal_date": meal_date,
            "meal_type": meal_type,
            "total_students": total_students,
            "buffer_pct": buffer_pct,
            "estimate": estimate,
        }
    )


@app.get("/api/export.csv")
def export_csv():
    meal_date, meal_type, total_students, buffer_pct = _parse_query_params()
    estimate = estimator.compute_estimate(
        total_hostel_students=total_students,
        meal_date=meal_date,
        meal_type=meal_type,
        buffer_pct=buffer_pct,
    )

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["metric", "value"])
    writer.writerow(["meal_date", meal_date])
    writer.writerow(["meal_type", meal_type])
    writer.writerow(["total_students", total_students])
    writer.writerow(["in_count", estimate["in_count"]])
    writer.writerow(["out_count", estimate["out_count"]])
    writer.writerow(["unresponded", estimate["unresponded"]])
    writer.writerow(["fallback_assumed", estimate["fallback_assumed"]])
    writer.writerow(["multiplier", estimate["multiplier"]])
    writer.writerow(["is_holiday", int(estimate["is_holiday"])])
    writer.writerow(["buffer_pct", buffer_pct])
    writer.writerow(["baseline_plates", estimate["baseline_plates"]])
    writer.writerow(["recommended_plates", estimate["recommended_plates"]])
    writer.writerow(["plates_saved", estimate["plates_saved"]])
    writer.writerow(["rice_saved_kg", estimate["savings"]["rice_kg"]])
    writer.writerow(["dal_saved_kg", estimate["savings"]["dal_kg"]])
    writer.writerow(["veg_saved_kg", estimate["savings"]["veg_kg"]])

    return Response(
        buf.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="mess_{meal_date}_{meal_type}.csv"'},
    )


if __name__ == "__main__":
    estimator.init_db(seed_demo=True)
    app.run(debug=True, port=5000)