import sqlite3


def run_query(term):
    conn = sqlite3.connect("app.db")
    cur = conn.cursor()
    cur.execute(f"SELECT * FROM t WHERE a = '{term}'")
    return cur.fetchall()


def application(environ, start_response):
    start_response("200 OK", [])
    return [b""]
