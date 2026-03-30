"""ble/hr.py — Heart Rate history download"""
import asyncio
import time as _time
from bleak import BleakClient

CMD = 0x54

def _crc(p):
    p[-1] = sum(p[:-1]) & 0xFF
    return p

def _cmd(mode=0):
    p = bytearray(16); p[0]=CMD; p[1]=mode
    return bytes(_crc(p))

def _dt(d, o):
    try: return f"20{d[o]:02X}.{d[o+1]:02X}.{d[o+2]:02X} {d[o+3]:02X}:{d[o+4]:02X}:{d[o+5]:02X}"
    except: return ""

def _parse(data):
    rows=[]
    for i in range(len(data)//24):
        c=data[i*24:(i+1)*24]
        if len(c)<24 or c[0]!=CMD: continue
        hrs=[c[9+j] for j in range(15) if c[9+j]!=0]
        rows.append({"date_device":_dt(c,3),
                     "hr_mean":round(sum(hrs)/len(hrs),1) if hrs else "",
                     "hr_min":min(hrs) if hrs else "",
                     "hr_max":max(hrs) if hrs else "",
                     "n_samples":len(hrs),
                     "hr_values_5s":" ".join(map(str,hrs))})
    done = bool(data) and data[-1]==0xFF
    return rows, done

async def download_hr(address: str) -> list[dict]:
    all_rows=[]; done=False; page=0
    buf=bytearray(); last_t=[_time.monotonic()]

    def on_notify(s, r):
        nonlocal done
        d=bytes(r)
        if len(d)>=2 and d[0]==CMD:
            buf.extend(d); last_t[0]=_time.monotonic()
            if d[-1]==0xFF: done=True

    async with BleakClient(address, timeout=30.0) as client:
        await client.start_notify("0000fff7-0000-1000-8000-00805f9b34fb", on_notify)
        while not done and page<10:
            mode=0 if page==0 else 2
            await client.write_gatt_char("0000fff6-0000-1000-8000-00805f9b34fb",
                                          _cmd(mode), response=False)
            for _ in range(15):
                await asyncio.sleep(1)
                if done: break
            chunk=bytes(buf); buf.clear()
            rows,bdone=_parse(chunk); all_rows.extend(rows)
            page+=1
            if bdone or not rows: break
        await client.stop_notify("0000fff7-0000-1000-8000-00805f9b34fb")
    return all_rows
