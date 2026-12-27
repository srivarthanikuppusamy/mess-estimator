from datetime import date, timedelta
import pytest

import app as flask_app
import estimator


def test_idempotent_toggle_and_estimate(tmp_path):
    db_path = tmp_path / "test.db"
    meal_date = (date.today() + timedelta(days=1)).isoformat()
    estimator.init_db(db_path=db_path, seed_demo=False)

    estimator.upsert_toggle("stu101", meal_date, "lunch", "IN", db_path=db_path)
    estimator.upsert_toggle("STU101", meal_date, "lunch", "OUT", db_path=db_path)

    with estimator.get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT student_id, status FROM meal_logs WHERE meal_date = ? AND meal_type = 'lunch'",
            (meal_date,),
        ).fetchall()

    assert len(rows) == 1
    assert rows[0]["student_id"] == "STU101"
    assert rows[0]["status"] == "OUT"

    est = estimator.compute_estimate(
        total_hostel_students=100,
        meal_date=meal_date,
        meal_type="lunch",
        buffer_pct=5.0,
        db_path=db_path,
    )
    assert est["in_count"] == 0
    assert est["out_count"] == 1
    assert est["unresponded"] == 99
    assert est["fallback_assumed"] == round(99 * 0.7)


def test_holiday_mode_zero_fallback(tmp_path):
    db_path = tmp_path / "holiday.db"
    meal_date = (date.today() + timedelta(days=2)).isoformat()
    estimator.init_db(db_path=db_path, seed_demo=False)

    estimator.upsert_toggle("STU201", meal_date, "lunch", "IN", db_path=db_path)
    estimator.set_day_settings(meal_date, multiplier=1.0, is_holiday=True, db_path=db_path)

    est = estimator.compute_estimate(
        total_hostel_students=200,
        meal_date=meal_date,
        meal_type="lunch",
        buffer_pct=0.0,
        db_path=db_path,
    )
    assert est["is_holiday"] is True
    assert est["fallback_assumed"] == 0
    assert est["recommended_plates"] == 1


def test_validation_errors(tmp_path):
    db_path = tmp_path / "valid.db"
    meal_date = (date.today() + timedelta(days=1)).isoformat()
    estimator.init_db(db_path=db_path, seed_demo=False)

    with pytest.raises(ValueError):
        estimator.upsert_toggle("   ", meal_date, "lunch", "IN", db_path=db_path)

    with pytest.raises(ValueError):
        estimator.compute_estimate(0, meal_date, "lunch", db_path=db_path)


def test_flask_api_and_csv(tmp_path, monkeypatch):
    db_path = tmp_path / "web.db"
    estimator.init_db(db_path=db_path, seed_demo=True)

    monkeypatch.setattr(estimator, "DEFAULT_DB_PATH", db_path)
    client = flask_app.app.test_client()

    res_json = client.get("/api/estimate?total_students=200&meal_type=lunch")
    assert res_json.status_code == 200
    payload = res_json.get_json()
    assert payload["estimate"]["recommended_plates"] > 0

    res_csv = client.get("/api/export.csv?total_students=200&meal_type=lunch")
    assert res_csv.status_code == 200
    assert "text/csv" in res_csv.content_type
    assert "recommended_plates" in res_csv.get_data(as_text=True)