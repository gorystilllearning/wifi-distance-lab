import asyncio
import math
import secrets
import statistics
import struct
import time
import threading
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
    row={'rssi_source':'LOQ BLE scan (MacBook advertising; reverse direction)',
         'target_bytes': args.ble_bytes, 'timeout_s': args.timeout,
         'pacing_interval_s': args.ble_interval}
    sent=0
    transfer_start = None
    try:
        from bleak import BleakClient, BleakScanner
        devices=await BleakScanner.discover(timeout=5,return_adv=True)
        matches=[(d,a) for d,a in devices.values() if SERVICE in [u.lower() for u in a.service_uuids] or a.local_name=='WirelessLab']
        if args.ble_address: matches=[(d,a) for d,a in devices.values() if d.address.lower()==args.ble_address.lower()]
        if len(matches)!=1: raise RuntimeError(f'Expected one BLE receiver; found {len(matches)}')
        dev, adv=matches[0]; row['rssi_dbm']=adv.rssi
        token=secrets.randbits(32)
        async with BleakClient(dev,timeout=12) as client:
            char=client.services.get_characteristic(DATA)
            if char is None:
                raise RuntimeError('BLE data characteristic not found')
            write_size=min(char.max_write_without_response_size, 244)
            limit=write_size-8
            if limit<1: raise RuntimeError('BLE MTU too small')
            minimum_pacing_s=max(0, math.ceil(args.ble_bytes/limit)-1)*args.ble_interval
            row.update(write_size=write_size, minimum_pacing_s=minimum_pacing_s)
            if minimum_pacing_s >= args.timeout:
                row.update(status='configuration_error', error=(
                    f'Payload requires at least {minimum_pacing_s:.1f}s of pacing at write size '
                    f'{write_size}, exceeding timeout {args.timeout}s; reduce --ble-bytes '
                    'or increase --ble-timeout before starting the session'))
                return row
            await asyncio.wait_for(client.write_gatt_char(CTL,struct.pack('!BI',1,token),response=True),timeout=10)
            rtts=[]
            for seq in range(20):
                start=time.perf_counter()
                try:
                    await asyncio.wait_for(client.write_gatt_char(CTL,struct.pack('!BI',2,token),response=True),timeout=1)
                    rtts.append({'seq':seq, 'rtt_ms':(time.perf_counter()-start)*1000})
                except TimeoutError:
                    rtts.append({'seq':seq, 'rtt_ms':None})
                if stop.is_set():
                    row['status']='cancelled'
                    return row
            valid=[s['rtt_ms'] for s in rtts if s['rtt_ms'] is not None]
            row.update(rtt_samples=rtts, rtt_attempts=len(rtts), rtt_replies=len(valid),
                       rtt_ms=statistics.fmean(valid) if valid else None,
                       rtt_min_ms=min(valid, default=None), rtt_max_ms=max(valid, default=None))
            remaining=args.ble_bytes
            ble_ready.set()
            while not wifi_ready.is_set() and not stop.is_set():
                await asyncio.sleep(.05)
            if stop.is_set():
                row['status']='cancelled'; return row
            start=time.monotonic(); last_report=start
            transfer_start=start
            row['transfer_start_monotonic_s']=start
            print(f"BLE connected: {dev.name or dev.address}, RSSI {adv.rssi} dBm; transfer mulai", flush=True)
            while remaining and not stop.is_set() and time.monotonic()-start<args.timeout:
                size=min(limit,remaining)
                await asyncio.wait_for(client.write_gatt_char(char,struct.pack('!II',token,sent)+bytes(size),response=False),timeout=5)
                sent+=1; remaining-=size
                if time.monotonic()-last_report >= 5:
                    print(f"  BLE: {args.ble_bytes-remaining:,}/{args.ble_bytes:,} byte", flush=True)
                    last_report=time.monotonic()
                await asyncio.sleep(args.ble_interval)
            row['transfer_end_monotonic_s']=time.monotonic()
            if stop.is_set():
                row.update(status='cancelled', packets_sent=sent); return row
            await asyncio.sleep(1)
            result=await asyncio.wait_for(client.read_gatt_char(RESULT),timeout=5)
            t,n,b,ms=struct.unpack('!IIII',result)
            if t!=token: raise RuntimeError('Session mismatch')
            if n>sent or b>args.ble_bytes-remaining: raise RuntimeError('Invalid BLE receiver counters')
            row.update(metrics(sent,n,b,ms/1000)); row['status']='success' if b==args.ble_bytes else ('timeout' if remaining else ('no_data' if not n else 'partial'))
    except Exception as exc: row.update(status='measurement_error',error=str(exc),packets_sent=sent)
    finally:
        if transfer_start is not None:
            row.setdefault('transfer_end_monotonic_s', time.monotonic())
        ble_ready.set()
    return row


def measure(ready, wifi_ready, payload_bytes=10_000_000, timeout=1800, address=None, stop=None):
    args=SimpleNamespace(ble_address=address, ble_bytes=payload_bytes, timeout=timeout, ble_interval=.005)
    return asyncio.run(ble(args,wifi_ready,ready,stop or threading.Event()))
