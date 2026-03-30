
import os
from datetime import datetime, timezone

INFLUX_URL    = os.getenv("INFLUX_URL",    "http://localhost:8086")
INFLUX_TOKEN  = os.getenv("INFLUX_TOKEN",  "")
INFLUX_ORG    = os.getenv("INFLUX_ORG",    "research")
INFLUX_BUCKET = os.getenv("INFLUX_BUCKET", "v8_biometrics")


def init_influx():
    if not INFLUX_TOKEN:
        print("  [InfluxDB] No token — skipping DB write (CSV only)")
        return None
    try:
        from influxdb_client import InfluxDBClient
        from influxdb_client.client.write_api import SYNCHRONOUS
        client = InfluxDBClient(url=INFLUX_URL, token=INFLUX_TOKEN, org=INFLUX_ORG)
        client.ping()
        print(f"  [InfluxDB] Connected → {INFLUX_URL}/{INFLUX_BUCKET}")
        return client
    except Exception as e:
        print(f"  [InfluxDB] Unavailable: {e} — CSV only")
        return None


def write_to_influx(client, measurement: str, rows: list[dict],
                     time_field: str, numeric_fields: dict):
    
    if not client or not rows:
        return

    try:
        from influxdb_client import InfluxDBClient, Point, WritePrecision
        from influxdb_client.client.write_api import SYNCHRONOUS

        write_api = client.write_api(write_options=SYNCHRONOUS)
        points    = []

        for r in rows:
            ts_str = r.get(time_field, "")
            if not ts_str:
                continue

            # Parse timestamp — band uses "YYYY.MM.DD HH:MM:SS" or ISO
            try:
                ts_str_clean = ts_str.replace(".", "-", 2)
                ts = datetime.fromisoformat(ts_str_clean).replace(tzinfo=timezone.utc)
            except Exception:
                try:
                    ts = datetime.fromisoformat(ts_str).replace(tzinfo=timezone.utc)
                except Exception:
                    continue

            p = Point(measurement).time(ts, WritePrecision.SECONDS)

            for field, converter in numeric_fields.items():
                val = r.get(field)
                if val is not None and val != "":
                    try:
                        p = p.field(field, converter(val))
                    except (ValueError, TypeError):
                        pass

            points.append(p)

        if points:
            write_api.write(bucket=INFLUX_BUCKET, org=INFLUX_ORG, record=points)
            print(f"  [InfluxDB] Wrote {len(points)} points → {measurement}")

    except Exception as e:
        print(f"  [InfluxDB] Write error: {e}")
