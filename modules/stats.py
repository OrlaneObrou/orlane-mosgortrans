"""
Модуль сбора статистики пассажиропотока
Веб-сервис для оценки пассажиропотока на городском транспорте (ГУП «Мосгортранс»)
"""
import csv
import io
import random
import sqlite3
from datetime import datetime, timedelta

from flask import (Flask, Response, flash, jsonify, redirect,
                   render_template, request, url_for)

app = Flask(__name__)
app.secret_key = "dev-secret-key-change-me"
DB_PATH = "data.db"

SOURCES = {"manual": "Ручной ввод", "sensor": "Датчик", "api": "API"}

SEED_ROUTES = [
    ("А-1", "Центр - Вокзал", ["Площадь Революции", "Тверская", "Белорусский вокзал", "Новослободская"]),
    ("А-2", "Спальный район - Центр", ["Ясенево", "Каховская", "Серпуховская", "Китай-город"]),
    ("А-3", "Кольцевой маршрут", ["Курская", "Таганская", "Парк культуры", "Октябрьская"]),
    ("А-4", "Пригород - Метро", ["Мытищи", "Медведково", "Бабушкинская", "ВДНХ"]),
    ("А-5", "Аэропорт - Центр", ["Шереметьево", "Речной вокзал", "Динамо", "Лубянка"]),
    ("А-6", "Вокзал - Аэропорт", ["Казанский вокзал", "Комсомольская", "Алексеевская", "Шереметьево"]),
]

# Относительная интенсивность по часам (утренний и вечерний пик)
HOUR_WEIGHT = {5: .2, 6: .5, 7: 1.0, 8: 1.6, 9: 1.3, 10: .8, 11: .7, 12: .8, 13: .8, 14: .8,
               15: .9, 16: 1.1, 17: 1.6, 18: 1.7, 19: 1.2, 20: .8, 21: .5, 22: .3}


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    c = conn.cursor()
    c.executescript("""
        CREATE TABLE IF NOT EXISTS routes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            route_number TEXT NOT NULL UNIQUE,
            route_name TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS stops (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            route_id INTEGER NOT NULL REFERENCES routes(id),
            stop_name TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS passenger_counts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            route_id INTEGER NOT NULL REFERENCES routes(id),
            stop_id INTEGER NOT NULL REFERENCES stops(id),
            vehicle_number TEXT,
            counted_at TEXT NOT NULL,
            boarded INTEGER NOT NULL CHECK (boarded >= 0),
            alighted INTEGER NOT NULL CHECK (alighted >= 0),
            source TEXT NOT NULL DEFAULT 'manual'
        );
        CREATE INDEX IF NOT EXISTS idx_counts_time ON passenger_counts(counted_at);
        CREATE INDEX IF NOT EXISTS idx_counts_route ON passenger_counts(route_id);
    """)
    if c.execute("SELECT COUNT(*) FROM routes").fetchone()[0] == 0:
        for number, name, stops in SEED_ROUTES:
            c.execute("INSERT INTO routes (route_number, route_name) VALUES (?, ?)", (number, name))
            rid = c.lastrowid
            c.executemany("INSERT INTO stops (route_id, stop_name) VALUES (?, ?)",
                          [(rid, s) for s in stops])
        conn.commit()
        generate_records(conn, days=7)
    conn.commit()
    conn.close()


def generate_records(conn, days=1, per_hour=1):
    """Имитация данных с датчиков подсчёта пассажиров."""
    routes = conn.execute("SELECT id, route_number FROM routes").fetchall()
    base = {"А-1": 120, "А-2": 95, "А-3": 150, "А-4": 70, "А-5": 110, "А-6": 85}
    now = datetime.now()
    rows = []
    for d in range(days):
        day = (now - timedelta(days=d)).replace(minute=0, second=0, microsecond=0)
        for r in routes:
            stops = conn.execute("SELECT id FROM stops WHERE route_id=?", (r["id"],)).fetchall()
            for hour, w in HOUR_WEIGHT.items():
                t = day.replace(hour=hour)
                if t > now:
                    continue
                for _ in range(per_hour):
                    stop = random.choice(stops)["id"]
                    boarded = max(0, int(random.gauss(base[r["route_number"]] * w / 4, 6)))
                    alighted = max(0, int(boarded * random.uniform(.7, 1.1)))
                    veh = f"{r['route_number']}-{random.randint(101, 118)}"
                    t2 = t + timedelta(minutes=random.randint(0, 59))
                    rows.append((r["id"], stop, veh, t2.strftime("%Y-%m-%d %H:%M"),
                                 boarded, alighted, "sensor"))
    conn.executemany("""INSERT INTO passenger_counts
        (route_id, stop_id, vehicle_number, counted_at, boarded, alighted, source)
        VALUES (?, ?, ?, ?, ?, ?, ?)""", rows)
    return len(rows)


def parse_filters(args):
    return {
        "route_id": args.get("route_id", "").strip(),
        "date_from": args.get("date_from", "").strip(),
        "date_to": args.get("date_to", "").strip(),
    }


def build_where(f):
    clauses, params = [], []
    if f["route_id"].isdigit():
        clauses.append("pc.route_id = ?")
        params.append(int(f["route_id"]))
    if f["date_from"]:
        clauses.append("date(pc.counted_at) >= ?")
        params.append(f["date_from"])
    if f["date_to"]:
        clauses.append("date(pc.counted_at) <= ?")
        params.append(f["date_to"])
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", params


def validate_count(data, conn):
    """Проверка записи. Возвращает (очищенные данные, ошибка)."""
    try:
        route_id = int(data.get("route_id"))
        stop_id = int(data.get("stop_id"))
        boarded = int(data.get("boarded"))
        alighted = int(data.get("alighted"))
    except (TypeError, ValueError):
        return None, "Маршрут, остановка, число вошедших и вышедших должны быть указаны числами."
    if boarded < 0 or alighted < 0:
        return None, "Число пассажиров не может быть отрицательным."
    if boarded > 500 or alighted > 500:
        return None, "Значение больше 500 за одну остановку — проверьте данные."
    stop = conn.execute("SELECT id FROM stops WHERE id=? AND route_id=?", (stop_id, route_id)).fetchone()
    if not stop:
        return None, "Такой остановки нет на выбранном маршруте."
    raw_time = (data.get("counted_at") or "").strip()
    if raw_time:
        try:
            counted_at = datetime.fromisoformat(raw_time.replace("T", " ")).strftime("%Y-%m-%d %H:%M")
        except ValueError:
            return None, "Неверный формат даты и времени."
    else:
        counted_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    source = data.get("source") if data.get("source") in SOURCES else "manual"
    vehicle = (data.get("vehicle_number") or "").strip()[:20]
    return {"route_id": route_id, "stop_id": stop_id, "vehicle_number": vehicle,
            "counted_at": counted_at, "boarded": boarded, "alighted": alighted,
            "source": source}, None


def insert_count(conn, d):
    cur = conn.execute("""INSERT INTO passenger_counts
        (route_id, stop_id, vehicle_number, counted_at, boarded, alighted, source)
        VALUES (:route_id, :stop_id, :vehicle_number, :counted_at, :boarded, :alighted, :source)""", d)
    return cur.lastrowid


# ---------------------------------------------------------------- страницы
@app.route("/")
def index():
    f = parse_filters(request.args)
    where, params = build_where(f)
    conn = get_db()

    routes = conn.execute("SELECT id, route_number, route_name FROM routes ORDER BY route_number").fetchall()
    stops = conn.execute("SELECT id, route_id, stop_name FROM stops ORDER BY stop_name").fetchall()

    t = conn.execute(f"""SELECT COUNT(*) AS n, COALESCE(SUM(boarded),0) AS b, COALESCE(SUM(alighted),0) AS a
                         FROM passenger_counts pc{where}""", params).fetchone()
    total_records, total_boarded, total_alighted = t["n"], t["b"], t["a"]
    avg_boarded = round(total_boarded / total_records) if total_records else 0

    by_hour = conn.execute(f"""SELECT CAST(strftime('%H', counted_at) AS INTEGER) AS h,
                                      SUM(boarded) AS b, SUM(alighted) AS a
                               FROM passenger_counts pc{where} GROUP BY h ORDER BY h""", params).fetchall()
    peak_hour = max(by_hour, key=lambda r: r["b"])["h"] if by_hour else None

    by_route = conn.execute(f"""SELECT r.route_number, SUM(pc.boarded) AS b
                                FROM passenger_counts pc JOIN routes r ON r.id = pc.route_id
                                {where} GROUP BY r.id ORDER BY r.route_number""", params).fetchall()
    by_day = conn.execute(f"""SELECT date(counted_at) AS d, SUM(boarded) AS b
                              FROM passenger_counts pc{where}
                              GROUP BY d ORDER BY d DESC LIMIT 14""", params).fetchall()
    by_day = list(reversed(by_day))

    records = conn.execute(f"""SELECT pc.id, r.route_number, r.route_name, s.stop_name, pc.vehicle_number,
                                      pc.counted_at, pc.boarded, pc.alighted, pc.source
                               FROM passenger_counts pc
                               JOIN routes r ON r.id = pc.route_id
                               JOIN stops s ON s.id = pc.stop_id
                               {where} ORDER BY pc.counted_at DESC, pc.id DESC LIMIT 30""", params).fetchall()
    conn.close()

    chart = {
        "hours": [f"{r['h']:02d}:00" for r in by_hour],
        "hours_boarded": [r["b"] for r in by_hour],
        "hours_alighted": [r["a"] for r in by_hour],
        "routes": [r["route_number"] for r in by_route],
        "routes_boarded": [r["b"] for r in by_route],
        "days": [r["d"] for r in by_day],
        "days_boarded": [r["b"] for r in by_day],
    }
    stops_json = [{"id": s["id"], "route_id": s["route_id"], "name": s["stop_name"]} for s in stops]

    return render_template("index.html", routes=routes, stops_json=stops_json, records=records,
                           filters=f, sources=SOURCES, chart=chart,
                           total_records=total_records, total_boarded=total_boarded,
                           total_alighted=total_alighted, avg_boarded=avg_boarded,
                           peak_hour=peak_hour, now=datetime.now().strftime("%Y-%m-%dT%H:%M"))


@app.route("/add", methods=["POST"])
def add():
    conn = get_db()
    data, error = validate_count(request.form, conn)
    if error:
        flash(error, "error")
    else:
        insert_count(conn, data)
        conn.commit()
        flash("Запись добавлена.", "ok")
    conn.close()
    return redirect(url_for("index"))


@app.route("/delete/<int:count_id>", methods=["POST"])
def delete(count_id):
    conn = get_db()
    conn.execute("DELETE FROM passenger_counts WHERE id=?", (count_id,))
    conn.commit()
    conn.close()
    flash("Запись удалена.", "ok")
    return redirect(request.referrer or url_for("index"))


@app.route("/generate", methods=["POST"])
def generate():
    conn = get_db()
    n = generate_records(conn, days=1)
    conn.commit()
    conn.close()
    flash(f"Имитация датчиков: добавлено записей — {n}.", "ok")
    return redirect(url_for("index"))


@app.route("/export.csv")
def export_csv():
    f = parse_filters(request.args)
    where, params = build_where(f)
    conn = get_db()
    rows = conn.execute(f"""SELECT pc.id, r.route_number, r.route_name, s.stop_name, pc.vehicle_number,
                                   pc.counted_at, pc.boarded, pc.alighted, pc.source
                            FROM passenger_counts pc
                            JOIN routes r ON r.id = pc.route_id
                            JOIN stops s ON s.id = pc.stop_id
                            {where} ORDER BY pc.counted_at""", params).fetchall()
    conn.close()
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["ID", "Маршрут", "Название", "Остановка", "ТС", "Время", "Вошло", "Вышло", "Источник"])
    for r in rows:
        w.writerow(list(r))
    data = "\ufeff" + buf.getvalue()  # BOM, чтобы Excel открыл кириллицу
    return Response(data, mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=passenger_counts.csv"})


# --------------------------------------------------------------------- API
@app.route("/api/routes")
def api_routes():
    conn = get_db()
    out = []
    for r in conn.execute("SELECT id, route_number, route_name FROM routes ORDER BY route_number"):
        stops = conn.execute("SELECT id, stop_name FROM stops WHERE route_id=?", (r["id"],)).fetchall()
        out.append({**dict(r), "stops": [dict(s) for s in stops]})
    conn.close()
    return jsonify(out)


@app.route("/api/counts", methods=["GET"])
def api_counts_list():
    f = parse_filters(request.args)
    where, params = build_where(f)
    limit = min(int(request.args.get("limit", 100)), 1000) if request.args.get("limit", "100").isdigit() else 100
    conn = get_db()
    rows = conn.execute(f"""SELECT pc.id, r.route_number, s.stop_name, pc.vehicle_number,
                                   pc.counted_at, pc.boarded, pc.alighted, pc.source
                            FROM passenger_counts pc
                            JOIN routes r ON r.id = pc.route_id
                            JOIN stops s ON s.id = pc.stop_id
                            {where} ORDER BY pc.counted_at DESC LIMIT ?""", params + [limit]).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/counts", methods=["POST"])
def api_counts_add():
    """Приём данных от датчиков/бортовых систем. Тело: JSON."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Ожидается JSON-объект."}), 400
    data = dict(data)
    data.setdefault("source", "api")
    conn = get_db()
    clean, error = validate_count(data, conn)
    if error:
        conn.close()
        return jsonify({"error": error}), 400
    new_id = insert_count(conn, clean)
    conn.commit()
    conn.close()
    return jsonify({"id": new_id, **clean}), 201


@app.route("/api/stats")
def api_stats():
    f = parse_filters(request.args)
    where, params = build_where(f)
    conn = get_db()
    t = conn.execute(f"""SELECT COUNT(*) AS records, COALESCE(SUM(boarded),0) AS boarded,
                                COALESCE(SUM(alighted),0) AS alighted
                         FROM passenger_counts pc{where}""", params).fetchone()
    per_route = conn.execute(f"""SELECT r.route_number, SUM(pc.boarded) AS boarded, SUM(pc.alighted) AS alighted
                                 FROM passenger_counts pc JOIN routes r ON r.id = pc.route_id
                                 {where} GROUP BY r.id ORDER BY r.route_number""", params).fetchall()
    conn.close()
    return jsonify({**dict(t), "by_route": [dict(r) for r in per_route]})


init_db()

if __name__ == "__main__":
    app.run(debug=True)
