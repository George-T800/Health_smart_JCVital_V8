# JCVital V8 / V8 Pro Biometrics Dashboard

A Flask-based web dashboard for connecting to JCVital V8 / V8 Pro smart bands over BLE, downloading historical and live biometric data, exporting results to CSV, and optionally storing time-series measurements in InfluxDB for Grafana visualization.

The application supports heart rate, HRV, blood pressure-related metrics, stress, vascular aging, temperature, and SpO2 data through a simple browser interface with progress tracking and per-dataset exports.

This project is intended for personal research, experimentation, and wearable data collection workflows.

## Setup

```bash
pip install -r requirements.txt
```

## InfluxDB (Docker)

```bash
docker run -d -p 8086:8086 \
  -e DOCKER_INFLUXDB_INIT_MODE=setup \
  -e DOCKER_INFLUXDB_INIT_USERNAME=admin \
  -e DOCKER_INFLUXDB_INIT_PASSWORD=password123 \
  -e DOCKER_INFLUXDB_INIT_ORG=research \
  -e DOCKER_INFLUXDB_INIT_BUCKET=v8_biometrics \
  --name influxdb influxdb:2.7
```

Open http://localhost:8086 → get API token → paste in influx.py:
```python
INFLUX_TOKEN = "your-token-here"
```

## Run

```bash
python app.py
```

Open http://localhost:5000

## Grafana

1. Add InfluxDB data source: http://localhost:8086
2. Org: research, Bucket: v8_biometrics
3. Measurements: heart_rate, hrv, temperature, spo2, hrv_current

## CSV Files

Saved automatically in ./exports/
  heart_rate_TIMESTAMP.csv
  hrv_TIMESTAMP.csv
  temperature_TIMESTAMP.csv
  temperature_summary_TIMESTAMP.csv
  spo2_TIMESTAMP.csv
  hrv_current_TIMESTAMP.csv
# Health_smart_JCVital_V8
