import asyncio, secrets, struct, time, threading
from types import SimpleNamespace
SERVICE='9e410000-abcd-4567-8123-123456789abc'
CTL=SERVICE.replace('0000-','0001-',1)
DATA=SERVICE.replace('0000-','0002-',1)
RESULT=SERVICE.replace('0000-','0003-',1)

def metrics(sent, received, size, duration):
    return dict(packets_sent=sent, packets_received=received, bytes_received=size,
                duration_s=duration, packet_loss_pct=round(100*(sent-received)/sent,4) if sent else None,
                throughput_mbps=round(size*8/duration/1e6,6) if duration>0 else None)

async def ble(args, wifi_ready, ble_ready, stop):
    row={'rssi_source':'LOQ BLE scan (MacBook advertising; reverse direction)'}; sent=0
    try:
        from bleak import BleakClient, BleakScanner
        devices=await BleakScanner.discover(timeout=5,return_adv=True)
        matches=[(d,a) for d,a in devices.values() if SERVICE in [u.lower() for u in a.service_uuids] or a.local_name=='WirelessLab']
        if args.ble_address: matches=[(d,a) for d,a in devices.values() if d.address.lower()==args.ble_address.lower()]
        if len(matches)!=1: raise RuntimeError(f'Expected one BLE receiver; found {len(matches)}')
        dev, adv=matches[0]; row['rssi_dbm']=adv.rssi
        token=secrets.randbits(32)
        async with BleakClient(dev,timeout=12) as client:
            start=time.perf_counter(); await asyncio.wait_for(client.write_gatt_char(CTL,struct.pack('!BI',1,token),response=True),timeout=10)
            row['rtt_ms']=round((time.perf_counter()-start)*1000,3)
            char=client.services.get_characteristic(DATA); limit=min(char.max_write_without_response_size, 244)-8
            if limit<1: raise RuntimeError('BLE MTU too small')
            remaining=args.ble_bytes
            ble_ready.set()
            while not wifi_ready.is_set() and not stop.is_set():
                await asyncio.sleep(.05)
            if stop.is_set():
                row['status']='cancelled'; return row
            start=time.monotonic(); last_report=start
            print(f"BLE connected: {dev.name or dev.address}, RSSI {adv.rssi} dBm; transfer mulai", flush=True)
            while remaining and not stop.is_set() and time.monotonic()-start<args.timeout:
                size=min(limit,remaining)
                await asyncio.wait_for(client.write_gatt_char(char,struct.pack('!II',token,sent)+bytes(size),response=False),timeout=5)
                sent+=1; remaining-=size
                if time.monotonic()-last_report >= 5:
                    print(f"  BLE: {args.ble_bytes-remaining:,}/{args.ble_bytes:,} byte", flush=True)
                    last_report=time.monotonic()
                await asyncio.sleep(args.ble_interval)
            if stop.is_set():
                row.update(status='cancelled', packets_sent=sent); return row
            await asyncio.sleep(1)
            result=await asyncio.wait_for(client.read_gatt_char(RESULT),timeout=5)
            t,n,b,ms=struct.unpack('!IIII',result)
            if t!=token: raise RuntimeError('Session mismatch')
            if n>sent or b>args.ble_bytes-remaining: raise RuntimeError('Invalid BLE receiver counters')
            row.update(metrics(sent,n,b,ms/1000)); row['status']='success' if b==args.ble_bytes else ('timeout' if remaining else ('no_data' if not n else 'partial'))
    except Exception as exc: row.update(status='measurement_error',error=str(exc),packets_sent=sent)
    finally: ble_ready.set()
    return row


def measure(ready, wifi_ready, payload_bytes=10_000_000, timeout=1800, address=None, stop=None):
    args=SimpleNamespace(ble_address=address, ble_bytes=payload_bytes, timeout=timeout, ble_interval=.005)
    return asyncio.run(ble(args,wifi_ready,ready,stop or threading.Event()))
