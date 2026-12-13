import ipaddress, subprocess, json
def measure(target, count=100, timeout_ms=1000, interval_ms=100):
    """Returns raw probes; exceptions are errors, not claimed on-wire losses."""
    target = str(ipaddress.IPv4Address(target))
    script = r'''
$ErrorActionPreference = 'Stop'
$ping = New-Object System.Net.NetworkInformation.Ping
$buffer = New-Object byte[] 32
try {
  for ($i = 1; $i -le COUNT; $i++) {
    try {
      $reply = $ping.Send('TARGET', TIMEOUT, $buffer)
      $ok = $reply.Status -eq [System.Net.NetworkInformation.IPStatus]::Success
      $rtt = $null
      if ($ok) { $rtt = $reply.RoundtripTime }
      @{seq=$i; status=$reply.Status.ToString(); rtt_ms=$rtt; error=''} | ConvertTo-Json -Compress
    } catch {
      @{seq=$i; status='SendError'; rtt_ms=$null; error=$_.Exception.Message} | ConvertTo-Json -Compress
    }
    if ($i -lt COUNT) { Start-Sleep -Milliseconds INTERVAL }
  }
} finally { $ping.Dispose() }
'''
    for key, value in [('TARGET', target), ('COUNT', count),
                       ('TIMEOUT', timeout_ms), ('INTERVAL', interval_ms)]:
        script = script.replace(key, str(value))
    # No shell interpolation; target validated as an IPv4 address above.
    import base64
    encoded = base64.b64encode(script.encode('utf-16le')).decode('ascii')
    proc = subprocess.run(
        ['powershell.exe', '-NoProfile', '-NonInteractive', '-EncodedCommand', encoded],
        capture_output=True, text=True, errors='replace',
        timeout=count * (timeout_ms + interval_ms) / 1000 + 30)
    if proc.returncode:
        raise RuntimeError(proc.stderr.strip() or 'PowerShell gagal')
    probes = [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]
    if len(probes) != count:
        raise RuntimeError('Jumlah hasil probe tidak lengkap')
    return probes


def summarize(probes):
    errors = sum(p['status'] == 'SendError' for p in probes)
    sent = len(probes) - errors
    received = sum(p['status'] == 'Success' for p in probes)
    # With any local/API error, do not report a misleading packet-loss percentage.
    loss = round((sent - received) * 100 / sent, 3) if sent and not errors else ''
    return dict(probes_attempted=len(probes), probes_completed=sent,
                replies_received=received, no_success_reply=sent-received,
                send_errors=errors, packet_loss_pct=loss,
                status='measurement_error' if errors else
                ('no_reply' if not received else ('partial_loss' if received < sent else 'success')))



def probe(target):
    try:
        probes = measure(target, count=20, timeout_ms=1000, interval_ms=100)
        result = {**summarize(probes), 'probes': probes}
        return result
    except Exception as exc:
        return {'packet_loss_pct': None, 'status': 'measurement_error', 'error': str(exc)}
