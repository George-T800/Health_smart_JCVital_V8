"""ble/hrv.py — HRV history + current measurement"""
import asyncio
import time as _time
from datetime import datetime
from bleak import BleakClient

CMD_HRV  = 0x2A
CMD_MEAS = 0x28
WRITE    = "0000fff6-0000-1000-8000-00805f9b34fb"
NOTIFY   = "0000fff7-0000-1000-8000-00805f9b34fb"

def _crc(p): p[-1]=sum(p[:-1])&0xFF; return p
def _cmd(byte, mode=0): p=bytearray(16); p[0]=byte; p[1]=mode; return bytes(_crc(p))
def _dt(d,o):
    try: return f"20{d[o]:02X}.{d[o+1]:02X}.{d[o+2]:02X} {d[o+3]:02X}:{d[o+4]:02X}:{d[o+5]:02X}"
    except: return ""

def _parse_hrv(data):
    rows=[]
    for i in range(len(data)//15):
        c=data[i*15:(i+1)*15]
        if len(c)<15 or c[0]!=CMD_HRV: continue
        if all(b==0 for b in c[3:9]): continue
        rows.append({"date_device":_dt(c,3),"hrv_ms":c[9],
                     "vascular_aging":c[10],"heart_rate_bpm":c[11],
                     "stress":c[12],"bp_systolic":c[13],"bp_diastolic":c[14]})
    done=bool(data) and data[-1]==0xFF
    return rows, done

async def download_hrv(address: str) -> list[dict]:
    all_rows=[]; done=False
    pkt_count=[0]; last_t=[_time.monotonic()]

    def on_notify(s,r):
        nonlocal done
        d=bytes(r)
        if len(d)<2 or d[0]!=CMD_HRV: return
        pkt_count[0]+=1; last_t[0]=_time.monotonic()
        if d[-1]==0xFF: done=True; return
        rows,_=_parse_hrv(d); all_rows.extend(rows)

    async with BleakClient(address, timeout=30.0) as client:
        await client.start_notify(NOTIFY, on_notify)
        await client.write_gatt_char(WRITE, _cmd(CMD_HRV,0), response=False)
        for _ in range(15):
            await asyncio.sleep(1)
            if pkt_count[0]>0: break
        while not done:
            await asyncio.sleep(0.5)
            if _time.monotonic()-last_t[0]>=5: break
        await client.stop_notify(NOTIFY)
    return all_rows

async def measure_hrv_now(address: str, wait=75) -> dict|None:
    result={}; got=asyncio.Event()

    def on_notify(s,r):
        d=bytes(r)
        if len(d)<8 or d[0]!=CMD_MEAS or d[1]!=1: return
        result.update({"measured_at":datetime.now().isoformat(),
                       "heart_rate_bpm":d[2],"spo2_pct":d[3],
                       "hrv_ms":d[4],"stress":d[5],
                       "bp_systolic":d[6],"bp_diastolic":d[7]})
        got.set()

    def _start_cmd(open_):
        p=bytearray(16); p[0]=CMD_MEAS; p[1]=0x04; p[2]=0x01 if open_ else 0x00
        p[4]=60; p[-1]=sum(p[:-1])&0xFF; return bytes(p)

    async with BleakClient(address, timeout=30.0) as client:
        await client.start_notify(NOTIFY, on_notify)
        await client.write_gatt_char(WRITE, _start_cmd(True), response=False)
        for i in range(wait):
            await asyncio.sleep(1)
            if got.is_set(): break
        await client.write_gatt_char(WRITE, _start_cmd(False), response=False)
        await client.stop_notify(NOTIFY)
    return result if result else None
