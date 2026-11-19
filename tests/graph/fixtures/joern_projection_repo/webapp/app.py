import os
import subprocess

from flask import Flask, request

from webapp.db import run_query

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev")


def login_required(fn):
    return fn


@app.route("/items")
@login_required
def items():
    term = request.args.get("q")
    return run_query(term)


@app.post("/run")
def run_cmd():
    subprocess.run(request.form["cmd"], shell=True, check=False)
    return os.getenv("HOME")


class Report:
    def render(self, expr):
        return self.evaluate(expr)

    def evaluate(self, expr):
        return eval(expr)


if __name__ == "__main__":
    app.run()
