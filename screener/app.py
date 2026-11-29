# -*- coding: utf-8 -*-
"""蓝筹股策略筛选面板（Flask + 原生前端）。

启动：
    python -m screener.app
默认地址 http://127.0.0.1:8770
"""
import json
import os
import subprocess
import sys
import threading
import webbrowser

import pandas as pd
from flask import Flask, jsonify, request, send_from_directory

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA_DIR = os.path.join(HERE, "data")
CSV_PATH = os.path.join(DATA_DIR, "stocks.csv")
META_PATH = os.path.join(DATA_DIR, "meta.json")
LOG_PATH = os.path.join(DATA_DIR, "refresh.log")

app = Flask(__name__, static_folder=os.path.join(HERE, "static"), static_url_path="/static")
_proc = {"p": None}


def _json_safe(df):
    return json.loads(df.to_json(orient="records", force_ascii=False))


@app.route("/")
def index():
    return send_from_directory(os.path.join(HERE, "static"), "index.html")


@app.route("/api/data")
def api_data():
    if not os.path.exists(CSV_PATH):
        return jsonify({"error": "尚未生成数据，请先运行 python -m screener.build_data"}), 503
    df = pd.read_csv(CSV_PATH, dtype={"code": str})
    df = df.where(pd.notna(df), None)
    meta = {}
    if os.path.exists(META_PATH):
        with open(META_PATH, encoding="utf-8") as f:
            meta = json.load(f)
    return jsonify({"meta": meta, "rows": _json_safe(df)})


@app.route("/api/refresh", methods=["POST"])
def api_refresh():
    p = _proc.get("p")
    if p and p.poll() is None:
        return jsonify({"status": "running"})
    force = request.args.get("force") == "1"
    cmd = [sys.executable, "-m", "screener.build_data"]
    if force:
        cmd.append("--force")
    logf = open(LOG_PATH, "w", encoding="utf-8")
    _proc["p"] = subprocess.Popen(cmd, cwd=ROOT, stdout=logf, stderr=subprocess.STDOUT)
    return jsonify({"status": "started"})


@app.route("/api/status")
def api_status():
    p = _proc.get("p")
    running = bool(p and p.poll() is None)
    tail = ""
    if os.path.exists(LOG_PATH):
        with open(LOG_PATH, encoding="utf-8", errors="ignore") as f:
            tail = "".join(f.readlines()[-12:])
    return jsonify({"running": running, "returncode": p.poll() if p else None, "log": tail})


def main():
    port = int(os.environ.get("PORT", "8770"))
    url = "http://127.0.0.1:%d" % port
    threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    print("蓝筹股筛选面板：%s" % url, flush=True)
    app.run(host="127.0.0.1", port=port, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
