import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).with_name("mess.db")
DEFAULT_CUTOFF_TIME = "20:00 IST"

MEAL_FACTORS = {
    "breakfast": {"rice_kg": 0.04, "dal_kg": 0.02, "veg_kg": 0.06},
    "lunch": {"rice_kg": 0.14, "dal_kg": 0.06, "veg_kg": 0.12},
    "dinner": {"rice_kg": 0.12, "dal_kg": 0.05, "veg_kg": 0.10},
}

VALID_MEALS = tuple(MEAL_FACTORS.keys())


def get_conn(db_path: Path | str = DEFAULT_DB_PATH):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path | str = DEFAULT_DB_PATH, seed_demo: bool = True):
    with get_conn(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS meal_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id TEXT NOT NULL,
                meal_date TEXT NOT NULL,
                meal_type TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('IN', 'OUT')),
                updated_at TEXT NOT NULL,
                UNIQUE(student_id, meal_date, meal_type)
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS day_settings (
                meal_date TEXT PRIMARY KEY,
                multiplier REAL NOT NULL DEFAULT 1.0,
                is_holiday INTEGER NOT NULL DEFAULT 0,
                cutoff_label TEXT NOT NULL DEFAULT '20:00 IST'
            )
            """
        )
        conn.commit()

    if seed_demo:
        seed_demo_data(db_path=db_path, force=False)


def seed_demo_data(db_path: Path | str = DEFAULT_DB_PATH, force: bool = False):
    init_db(db_path=db_path, seed_demo=False)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    holiday_day = (date.today() + timedelta(days=2)).isoformat()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    sample_logs = []
    for i in range(1, 46):
        status = "IN" if i <= 35 else "OUT"
        sample_logs.append((f"STU{100 + i}", tomorrow, "lunch", status, now))
        sample_logs.append(
            (f"STU{100 + i}", tomorrow, "dinner", "IN" if i <= 30 else "OUT", now)
        )
    for i in range(1, 16):
        sample_logs.append((f"STU{100 + i}", holiday_day, "lunch", "IN", now))

    with get_conn(db_path) as conn:
        if force:
            conn.execute("DELETE FROM meal_logs")
            conn.execute("DELETE FROM day_settings")

        existing = conn.execute("SELECT COUNT(*) AS cnt FROM meal_logs").fetchone()["cnt"]
        if existing == 0 or force:
            conn.executemany(
                """
                INSERT INTO meal_logs (student_id, meal_date, meal_type, status, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(student_id, meal_date, meal_type)
                DO UPDATE SET status = excluded.status, updated_at = excluded.updated_at
                """,
                sample_logs,
            )
            conn.execute(
                """
                INSERT INTO day_settings (meal_date, multiplier, is_holiday, cutoff_label)
                VALUES (?, 1.0, 0, ?)
                ON CONFLICT(meal_date) DO NOTHING
                """,
                (tomorrow, DEFAULT_CUTOFF_TIME),
            )
            conn.execute(
                """
                INSERT INTO day_settings (meal_date, multiplier, is_holiday, cutoff_label)
                VALUES (?, 0.85, 1, ?)
                ON CONFLICT(meal_date) DO NOTHING
                """,
                (holiday_day, DEFAULT_CUTOFF_TIME),
            )
            conn.commit()


def upsert_toggle(
    student_id: str,
    meal_date: str,
    meal_type: str,
    status: str,
    db_path: Path | str = DEFAULT_DB_PATH,
):
    cleaned_id = student_id.strip().upper()
    if not cleaned_id:
        raise ValueError("Student / roll ID is required.")
    if meal_type not in VALID_MEALS:
        raise ValueError("Meal type must be breakfast, lunch, or dinner.")
    if status not in ("IN", "OUT"):
        raise ValueError("Status must be IN or OUT.")
    date.fromisoformat(meal_date)

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO meal_logs (student_id, meal_date, meal_type, status, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(student_id, meal_date, meal_type)
            DO UPDATE SET status = excluded.status, updated_at = excluded.updated_at
            """,
            (cleaned_id, meal_date, meal_type, status, now),
        )
        conn.commit()


def set_day_settings(
    meal_date: str,
    multiplier: float,
    is_holiday: bool,
    cutoff_label: str = DEFAULT_CUTOFF_TIME,
    db_path: Path | str = DEFAULT_DB_PATH,
):
    date.fromisoformat(meal_date)
    mult = float(multiplier)
    if mult <= 0.04 or mult > 2.5:
        raise ValueError("Multiplier must be between 0.05 and 2.5.")

    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO day_settings (meal_date, multiplier, is_holiday, cutoff_label)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(meal_date)
            DO UPDATE SET
                multiplier = excluded.multiplier,
                is_holiday = excluded.is_holiday,
                cutoff_label = excluded.cutoff_label
            """,
            (meal_date, mult, 1 if is_holiday else 0, cutoff_label.strip() or DEFAULT_CUTOFF_TIME),
        )
        conn.commit()


def compute_estimate(
    total_hostel_students: int,
    meal_date: str,
    meal_type: str,
    buffer_pct: float = 5.0,
    db_path: Path | str = DEFAULT_DB_PATH,
) -> dict:
    if total_hostel_students < 1:
        raise ValueError("Hostel strength must be at least 1.")
    if buffer_pct < 0 or buffer_pct > 50:
        raise ValueError("Buffer percentage must be between 0 and 50.")

    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT status, COUNT(*) AS cnt
            FROM meal_logs
            WHERE meal_date = ? AND meal_type = ?
            GROUP BY status
            """,
            (meal_date, meal_type),
        ).fetchall()

        setting = conn.execute(
            """
            SELECT multiplier, is_holiday, cutoff_label
            FROM day_settings
            WHERE meal_date = ?
            """,
            (meal_date,),
        ).fetchone()

        recent_logs = conn.execute(
            """
            SELECT student_id, status, updated_at
            FROM meal_logs
            WHERE meal_date = ? AND meal_type = ?
            ORDER BY updated_at DESC, student_id ASC
            LIMIT 8
            """,
            (meal_date, meal_type),
        ).fetchall()

    counts = {"IN": 0, "OUT": 0}
    for row in rows:
        counts[row["status"]] = row["cnt"]

    responded = counts["IN"] + counts["OUT"]
    unresponded = max(total_hostel_students - responded, 0)

    multiplier = float(setting["multiplier"]) if setting else 1.0
    is_holiday = bool(setting["is_holiday"]) if setting else False
    cutoff_label = setting["cutoff_label"] if setting else DEFAULT_CUTOFF_TIME

    if is_holiday:
        fallback_assumed = 0
        fallback_rule = "Holiday mode: 0% fallback (confirmed IN only)"
    else:
        fallback_assumed = round(unresponded * 0.7)
        fallback_rule = "Standard day: 70% fallback for non-responders"

    base_plates = counts["IN"] + fallback_assumed
    adjusted_plates = round(base_plates * multiplier)
    recommended_plates = round(adjusted_plates * (1 + buffer_pct / 100.0))

    baseline_plates = round(total_hostel_students * (0.2 if is_holiday else 1.0))
    plates_saved = max(baseline_plates - recommended_plates, 0)

    factors = MEAL_FACTORS.get(meal_type, MEAL_FACTORS["lunch"])
    savings = {
        "rice_kg": round(plates_saved * factors["rice_kg"], 2),
        "dal_kg": round(plates_saved * factors["dal_kg"], 2),
        "veg_kg": round(plates_saved * factors["veg_kg"], 2),
    }

    return {
        "in_count": counts["IN"],
        "out_count": counts["OUT"],
        "unresponded": unresponded,
        "fallback_assumed": fallback_assumed,
        "fallback_rule": fallback_rule,
        "multiplier": multiplier,
        "is_holiday": is_holiday,
        "cutoff_label": cutoff_label,
        "baseline_plates": baseline_plates,
        "base_plates": base_plates,
        "recommended_plates": recommended_plates,
        "plates_saved": plates_saved,
        "savings": savings,
        "recent_logs": [dict(r) for r in recent_logs],
    }