"""ble/spo2.py — SpO2 history"""
import asyncio, time as _time
from bleak import BleakClient

CMD   = 0x44
WRITE = "0000fff6-0000-1000-8000-00805f9b34fb"
NOTIFY= "0000fff7-0000-1000-8000-00805f9b34fb"

def _crc(p): p[-1]=sum(p[:-1])&0xFF; return p
def _cmd(mode=0): p=bytearray(16); p[0]=CMD; p[1]=mode; return bytes(_crc(p))
def _dt(d,o):
    try: return f"20{d[o]:02X}.{d[o+1]:02X}.{d[o+2]:02X} {d[o+3]:02X}:{d[o+4]:02X}:{d[o+5]:02X}"
    except: return ""

def _parse(data):
    rows=[]
    for i in range(len(data)//10):
        c=data[i*10:(i+1)*10]
        if len(c)<10 or c[0]!=CMD: continue
        if all(b==0 for b in c[3:9]): continue
        v=c[9]
        if v==0: continue
        rows.append({"date_device":_dt(c,3),"spo2_pct":v})
    return rows

async def download_spo2(address: str) -> list[dict]:
    all_rows=[]; done=False; pkt=[0]; last_t=[_time.monotonic()]

    def on_notify(s,r):
        nonlocal done
        d=bytes(r)
        if len(d)<2 or d[0]!=CMD: return
        pkt[0]+=1; last_t[0]=_time.monotonic()
        if d[-1]==0xFF: done=True; return
        all_rows.extend(_parse(d))

    async with BleakClient(address, timeout=30.0) as client:
        await client.start_notify(NOTIFY, on_notify)
        await client.write_gatt_char(WRITE, _cmd(0), response=False)
        for _ in range(15):
            await asyncio.sleep(1)
            if pkt[0]>0: break
        while not done:
            await asyncio.sleep(0.5)
            if _time.monotonic()-last_t[0]>=5: break
        await client.stop_notify(NOTIFY)
    return all_rows
