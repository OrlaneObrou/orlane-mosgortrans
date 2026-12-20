"""
Модуль прогнозирования загрузки маршрутов (Module 12)

Данные берутся из таблицы passenger_counts модуля 11.
Метод прогноза:
  1. Суточный поток — линейный тренд по полным дням (дни до сегодняшнего).
  2. Распределение по часам — средняя доля каждого часа в суточном потоке.
  3. Прогноз на час = суточный поток × доля этого часа.
"""
from datetime import date, timedelta
from statistics import mean

from flask import Blueprint, jsonify, render_template, request

from modules.stats import get_db

forecast_bp = Blueprint("forecast", __name__, template_folder="../templates")

HOURS = list(range(5, 23))  # часы работы: 05:00–22:00
WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
LEVELS = {"good": "Обычный", "warning": "Повышенный", "critical": "Пик"}
METHOD = ("суточный поток — линейный тренд по полным дням; "
          "распределение по часам — средняя доля часа в суточном потоке")


def load_history(conn, route_id):
    """История посадки маршрута: {дата: {час: сумма вошедших}}."""
    rows = conn.execute("""SELECT date(counted_at) AS d,
                                  CAST(strftime('%H', counted_at) AS INTEGER) AS h,
                                  SUM(boarded) AS b
                           FROM passenger_counts WHERE route_id = ?
                           GROUP BY d, h""", (route_id,)).fetchall()
    history = {}
    for r in rows:
        if r["h"] in HOURS:
            history.setdefault(date.fromisoformat(r["d"]), {})[r["h"]] = r["b"]
    return history


def daily_totals(history, before):
    """Суточные суммы по полным дням до даты before."""
    return [(d, sum(h.values())) for d, h in sorted(history.items()) if d < before]


def hourly_shares(history, before):
    """Средняя доля каждого часа в суточном потоке (сумма долей = 1)."""
    acc = {h: [] for h in HOURS}
    for d, hours in history.items():
        total = sum(hours.values())
        if d < before and total > 0:
            for h in HOURS:
                acc[h].append(hours.get(h, 0) / total)
    profile = {h: (mean(v) if v else 0) for h, v in acc.items()}
    s = sum(profile.values())
    return {h: (v / s if s else 0) for h, v in profile.items()}


def daily_level(totals, target):
    """Ожидаемый суточный поток на дату target (линейный тренд по последним 14 дням)."""
    totals = totals[-14:]
    dates = [d for d, _ in totals]
    values = [t for _, t in totals]
    avg = mean(values)
    if len(values) < 3:
        return avg
    xs = [(d - dates[0]).days for d in dates]
    xm = mean(xs)
    denom = sum((x - xm) ** 2 for x in xs)
    slope = sum((x - xm) * (y - avg) for x, y in zip(xs, values)) / denom if denom else 0
    value = avg + slope * ((target - dates[0]).days - xm)
    return min(max(value, 0.7 * avg), 1.3 * avg)  # не уходим дальше ±30 % от среднего


def forecast_day(history, target, before):
    """Прогноз посадки по часам (05:00–22:00) на день target по данным до before."""
    totals = daily_totals(history, before)
    if not totals:
        return [0] * len(HOURS)
    level = daily_level(totals, target)
    shares = hourly_shares(history, before)
    return [round(level * shares[h]) for h in HOURS]


def accuracy(history, yesterday):
    """Точность = 100 % − ошибка прогноза на вчерашний день (по данным до него)."""
    actual = history.get(yesterday)
    if not actual:
        return None
    predicted = forecast_day(history, yesterday, yesterday)
    error = sum(abs(p - actual.get(h, 0)) for p, h in zip(predicted, HOURS))
    total = sum(actual.values())
    return max(0.0, round(100 - 100 * error / total, 1)) if total else None


def level_for(index):
    """Уровень часа относительно среднего часа дня."""
    if index >= 1.5:
        return "critical"
    if index >= 1.2:
        return "warning"
    return "good"


def week_forecast(history, today):
    out = []
    for i in range(1, 8):
        d = today + timedelta(days=i)
        fc = forecast_day(history, d, today)
        out.append({"date": d, "total": sum(fc),
                    "peak": f"{HOURS[fc.index(max(fc))]:02d}:00" if any(fc) else "—"})
    return out


@forecast_bp.route("/")
def index():
    conn = get_db()
    routes = conn.execute("SELECT id, route_number, route_name FROM stats_routes ORDER BY route_number").fetchall()
    histories = {r["id"]: load_history(conn, r["id"]) for r in routes}
    conn.close()
    if not routes:
        return "Нет маршрутов: сначала откройте модуль сбора статистики."

    chosen = next((r for r in routes if request.args.get("route_id") == str(r["id"])), routes[0])
    hist = histories[chosen["id"]]
    today = date.today()
    yesterday, tomorrow = today - timedelta(days=1), today + timedelta(days=1)

    fc = forecast_day(hist, tomorrow, today)
    y_actual = hist.get(yesterday)
    y_list = [y_actual.get(h) for h in HOURS] if y_actual else [None] * len(HOURS)
    y_total = sum(y_actual.values()) if y_actual else None
    change = round((sum(fc) / y_total - 1) * 100) if y_total else None

    avg_hour = mean(fc) if any(fc) else 0
    hour_rows = []
    for h, v in zip(HOURS, fc):
        idx = v / avg_hour if avg_hour else 0
        hour_rows.append({"hour": f"{h:02d}:00", "value": v, "index": idx, "level": level_for(idx)})
    peak_hour = f"{HOURS[fc.index(max(fc))]:02d}:00" if any(fc) else None
    busy_hours = sum(1 for r in hour_rows if r["level"] != "good")

    week = [{"label": f"{WEEKDAYS[w['date'].weekday()]}, {w['date']:%d.%m}", "total": w["total"], "peak": w["peak"]}
            for w in week_forecast(hist, today)]

    labels, routes_fc, routes_actual = [], [], []
    for r in routes:
        h = histories[r["id"]]
        labels.append(r["route_number"])
        routes_fc.append(sum(forecast_day(h, tomorrow, today)))
        ya = h.get(yesterday)
        routes_actual.append(sum(ya.values()) if ya else 0)

    chart = {"hours": [f"{h:02d}:00" for h in HOURS], "yesterday": y_list, "tomorrow": fc,
             "routes": labels, "routes_tomorrow": routes_fc, "routes_yesterday": routes_actual}
    return render_template("forecast_index.html", routes=routes, chosen=chosen, chart=chart,
                           hour_rows=hour_rows, week=week, levels=LEVELS, method=METHOD,
                           total_tomorrow=sum(fc), peak_hour=peak_hour, change=change,
                           accuracy=accuracy(hist, yesterday), busy_hours=busy_hours,
                           hours_count=len(HOURS), tomorrow_label=f"{WEEKDAYS[tomorrow.weekday()]}, {tomorrow:%d.%m}")


@forecast_bp.route("/api/forecast")
def api_forecast():
    conn = get_db()
    route = conn.execute("SELECT id, route_number FROM stats_routes WHERE id = ?",
                         (request.args.get("route_id", type=int),)).fetchone()
    if route is None:
        conn.close()
        return jsonify({"error": "Укажите route_id существующего маршрута."}), 404
    hist = load_history(conn, route["id"])
    conn.close()
    today = date.today()
    fc = forecast_day(hist, today + timedelta(days=1), today)
    return jsonify(
        route=route["route_number"], method=METHOD,
        accuracy_percent=accuracy(hist, today - timedelta(days=1)),
        tomorrow=[{"hour": f"{h:02d}:00", "boarded": v} for h, v in zip(HOURS, fc)],
        days=[{"date": w["date"].isoformat(), "boarded": w["total"], "peak_hour": w["peak"]}
              for w in week_forecast(hist, today)],
    )
