from flask import Flask, render_template
import sqlite3

app = Flask(__name__)

def init_db():
    conn = sqlite3.connect('data.db')
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS routes
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  route_number TEXT,
                  route_name TEXT,
                  passengers_day INTEGER,
                  load_percent INTEGER,
                  status TEXT)''')
    if c.execute("SELECT COUNT(*) FROM routes").fetchone()[0] == 0:
        data = [
            ("А-1", "Центр - Вокзал", 12500, 85, "warning"),
            ("А-2", "Спальный район - Центр", 9800, 65, "good"),
            ("А-3", "Кольцевой маршрут", 15000, 95, "critical"),
            ("А-4", "Пригород - Метро", 7200, 45, "good"),
            ("А-5", "Аэропорт - Центр", 11000, 75, "warning"),
            ("А-6", "Вокзал - Аэропорт", 8500, 55, "good")
        ]
        c.executemany("INSERT INTO routes VALUES (NULL, ?, ?, ?, ?, ?)", data)
    conn.commit()
    conn.close()

init_db()

# --- Интеграция модуля 11 ---
from modules.stats import stats_bp, init_stats_db

init_stats_db()
app.register_blueprint(stats_bp, url_prefix='/stats')

# --- Интеграция модуля 12 ---
from modules.forecast import forecast_bp
app.register_blueprint(forecast_bp, url_prefix='/forecast')

# --- Интеграция модуля 15 ---
from modules.auth import init_auth
init_auth(app)


@app.route('/')
def index():
    conn = sqlite3.connect('data.db')
    c = conn.cursor()
    c.execute("SELECT route_number, route_name, passengers_day, load_percent, status FROM routes")
    rows = c.fetchall()
    conn.close()
    
    total_passengers = sum(r[2] for r in rows)
    avg_load = sum(r[3] for r in rows) // len(rows) if rows else 0
    critical_count = sum(1 for r in rows if r[4] == 'critical')
    warning_count = sum(1 for r in rows if r[4] == 'warning')
    good_count = sum(1 for r in rows if r[4] == 'good')

    return render_template('index.html',
                           routes=rows,
                           total_passengers=total_passengers,
                           avg_load=avg_load,
                           critical_count=critical_count,
                           warning_count=warning_count,
                           good_count=good_count)

if __name__ == '__main__':
    app.run(debug=True)
