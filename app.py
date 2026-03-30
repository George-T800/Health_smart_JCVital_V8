import asyncio
import csv
import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path

from flask import Flask, jsonify, redirect, render_template, request, send_file, session, url_for

from ble.hr       import download_hr
from ble.hrv      import download_hrv, measure_hrv_now
from ble.temp     import download_temperature
from ble.spo2     import download_spo2

from influx       import write_to_influx, init_influx

app    = Flask(__name__)
app.secret_key = os.urandom(24)

EXPORTS_DIR = Path("exports")
EXPORTS_DIR.mkdir(exist_ok=True)

jobs: dict[str, dict] = {}   


@app.route("/", methods=["GET", "POST"])
def index():
    """Step 1: Enter MAC address."""
    error = None
    if request.method == "POST":
        mac = request.form.get("mac", "").strip().upper()
        if not mac:
            error = "MAC address is required."
        elif not _valid_mac(mac):
            error = "Invalid MAC address format. Example: F8:14:97:8B:09:84"
        else:
            session["mac"] = mac
            return redirect(url_for("select_data"))
    return render_template("index.html", error=error)


@app.route("/select", methods=["GET", "POST"])
def select_data():
    """Step 2: Choose which data to download."""
    if "mac" not in session:
        return redirect(url_for("index"))

    if request.method == "POST":
        selected = request.form.getlist("datasets")
        if not selected:
            return render_template("select.html",
                                   mac=session["mac"],
                                   error="Please select at least one dataset.")
        session["selected"] = selected

        job_id = f"job_{int(time.time()*1000)}"
        jobs[job_id] = {
            "status":   "running",
            "progress": 0,
            "message":  "Connecting to band...",
            "files":    {},
            "error":    None,
        }

        thread = threading.Thread(
            target=_run_download,
            args=(job_id, session["mac"], selected),
            daemon=True,
        )
        thread.start()
        return redirect(url_for("progress_page", job_id=job_id))

    return render_template("select.html", mac=session["mac"])


@app.route("/progress/<job_id>")
def progress_page(job_id):
    if job_id not in jobs:
        return redirect(url_for("index"))
    return render_template("progress.html",
                           job_id=job_id,
                           mac=session.get("mac", ""),
                           selected=session.get("selected", []))


@app.route("/api/status/<job_id>")
def api_status(job_id):
    job = jobs.get(job_id)
    if not job:
        return jsonify({"status": "not_found"}), 404
    return jsonify(job)


@app.route("/download/<job_id>/<dtype>")
def download_file(job_id, dtype):
    job = jobs.get(job_id)
    if not job:
        return "Job not found", 404
    path = job["files"].get(dtype)
    if not path or not Path(path).exists():
        return "File not ready", 404
    return send_file(path, as_attachment=True)


@app.route("/reset")
def reset():
    session.clear()
    return redirect(url_for("index"))



DATASET_LABELS = {
    "hr":          "Heart Rate",
    "hrv":         "HRV + BP + Stress",
    "temperature": "Temperature",
    "spo2":        "SpO2",
    "hrv_current": "Current HRV Measurement",
}

def _run_download(job_id: str, mac: str, selected: list[str]):
    job  = jobs[job_id]
    ts   = datetime.now().strftime("%Y%m%d_%H%M%S")

    try:
        total  = len(selected)
        files  = {}
        influx = init_influx()

        for idx, dtype in enumerate(selected):
            pct = int((idx / total) * 90)
            job["progress"] = pct
            job["message"]  = f"Downloading {DATASET_LABELS.get(dtype, dtype)}..."

            path = _download_one(mac, dtype, ts, influx)
            if path:
                files[dtype] = str(path)

        job["progress"] = 100
        job["status"]   = "done"
        job["message"]  = "All data downloaded successfully."
        job["files"]    = files

    except Exception as e:
        msg = str(e)
        if "not found" in msg.lower() or "connect" in msg.lower():
            msg = ("Cannot connect to band. Make sure: "
                   "(1) Band is not connected to phone, "
                   "(2) Windows Bluetooth is ON, "
                   "(3) MAC address is correct.")
        job["status"]  = "error"
        job["error"]   = msg
        job["message"] = f"Error: {msg}"


def _download_one(mac: str, dtype: str, ts: str, influx) -> Path | None:
    loop = asyncio.new_event_loop()
    try:
        if dtype == "hr":
            rows = loop.run_until_complete(download_hr(mac))
            path = _save_csv(rows, f"heart_rate_{ts}.csv",
                             ["date_device","hr_mean","hr_min","hr_max","n_samples","hr_values_5s"])
            if influx and rows:
                write_to_influx(influx, "heart_rate", rows, "date_device",
                                {"hr_mean": float, "hr_min": float, "hr_max": float})

        elif dtype == "hrv":
            rows = loop.run_until_complete(download_hrv(mac))
            path = _save_csv(rows, f"hrv_{ts}.csv",
                             ["date_device","hrv_ms","heart_rate_bpm",
                              "bp_systolic","bp_diastolic","stress","vascular_aging"])
            if influx and rows:
                write_to_influx(influx, "hrv", rows, "date_device",
                                {"hrv_ms": float, "heart_rate_bpm": float,
                                 "bp_systolic": float, "bp_diastolic": float,
                                 "stress": float, "vascular_aging": float})

        elif dtype == "temperature":
            rows = loop.run_until_complete(download_temperature(mac))
            path = _save_csv(rows, f"temperature_{ts}.csv",
                             ["date_device","temperature_c"])
            _save_temp_summary(rows, f"temperature_summary_{ts}.csv")
            if influx and rows:
                write_to_influx(influx, "temperature", rows, "date_device",
                                {"temperature_c": float})

        elif dtype == "spo2":
            rows = loop.run_until_complete(download_spo2(mac))
            path = _save_csv(rows, f"spo2_{ts}.csv",
                             ["date_device","spo2_pct"])
            if influx and rows:
                write_to_influx(influx, "spo2", rows, "date_device",
                                {"spo2_pct": float})

        elif dtype == "hrv_current":
            result = loop.run_until_complete(measure_hrv_now(mac))
            rows = [result] if result else []
            path = _save_csv(rows, f"hrv_current_{ts}.csv",
                             ["measured_at","hrv_ms","heart_rate_bpm",
                              "spo2_pct","stress","bp_systolic","bp_diastolic"])
            if influx and rows:
                write_to_influx(influx, "hrv_current", rows, "measured_at",
                                {"hrv_ms": float, "heart_rate_bpm": float,
                                 "spo2_pct": float, "stress": float,
                                 "bp_systolic": float, "bp_diastolic": float})
        else:
            return None

        return path

    except Exception as e:
        raise RuntimeError(f"Failed to download {dtype}: {e}") from e
    finally:
        loop.close()


def _save_csv(rows: list[dict], filename: str, cols: list) -> Path:
    path = EXPORTS_DIR / filename
    ts   = datetime.now().isoformat()
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["downloaded_at"] + cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            r["downloaded_at"] = ts
            w.writerow(r)
    return path


def _save_temp_summary(rows: list[dict], filename: str) -> Path:
    from collections import defaultdict
    import statistics
    by_day: dict[str, list] = defaultdict(list)
    for r in rows:
        day = r.get("date_device", "")[:10]
        try: by_day[day].append(float(r["temperature_c"]))
        except: pass
    path = EXPORTS_DIR / filename
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date","n","temp_min","temp_mean","temp_max"])
        for day in sorted(by_day):
            v = by_day[day]
            w.writerow([day, len(v), min(v),
                        round(statistics.mean(v), 2), max(v)])
    return path


def _valid_mac(mac: str) -> bool:
    parts = mac.split(":")
    if len(parts) != 6:
        return False
    for p in parts:
        if len(p) != 2:
            return False
        try: int(p, 16)
        except: return False
    return True


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
