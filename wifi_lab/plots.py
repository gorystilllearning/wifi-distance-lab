"""Optional offline Matplotlib PNGs from session CSVs; never changes measurements."""
import argparse
import csv
import math
import os
import tempfile
from pathlib import Path

DEVICES = ('macbook',)
DUAL_METRICS = {
    'rssi': ('rssi_mean_dbm', 'ble_rssi_dbm', 'RSSI (dBm)'),
    'throughput': ('throughput_mbps', 'ble_throughput_mbps', 'Throughput (Mbps)'),
    'rtt': ('rtt_mean_ms', 'ble_rtt_ms', 'Delay RTT (ms)'),
    'packet_loss': ('wifi_packet_loss_pct', 'ble_packet_loss_pct', 'Packet loss (%)'),
}
WIFI_METRICS = {'rssi_mean_dbm', 'throughput_mbps', 'rtt_mean_ms'}


def metric_number(value, metric):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    if metric in ('rssi_mean_dbm', 'ble_rssi_dbm'):
        return number if -127 <= number < 0 else None
    if metric.endswith("packet_loss_pct"):
        return number if 0 <= number <= 100 else None
    return number if number >= 0 else None


def load_rows(directory):
    directory = Path(directory)
    if not directory.is_dir():
        raise ValueError('Folder sesi tidak ditemukan')
    rows = []
    found = False
    required = {'test_id', 'device', 'distance_m', 'status', 'report_status', *WIFI_METRICS}
    for device in DEVICES:
        path = directory / f'{device}_pengujian.csv'
        if not path.exists():
            continue
        found = True
        with path.open(encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            if not required.issubset(reader.fieldnames or []):
                raise ValueError(f'{path.name}: kolom CSV tidak lengkap')
            for line, row in enumerate(reader, 2):
                try:
                    distance = int(row.get('distance_m', ''))
                except (ValueError, TypeError):
                    raise ValueError(f'{path.name}, baris {line}: jarak tidak valid') from None
                if distance < 1 or row.get('device') != device:
                    raise ValueError(f'{path.name}, baris {line}: jarak/perangkat tidak valid')
                row['distance_m'] = distance
                for metric in {key for wifi, ble, _ in DUAL_METRICS.values() for key in (wifi, ble)}:
                    row[metric] = metric_number(row.get(metric), metric)
                rows.append(row)
    distances = [row['distance_m'] for row in rows]
    if len(set(distances)) != len(distances):
        raise ValueError('CSV memiliki beberapa pengujian pada jarak yang sama; pisahkan sesi sebelum membuat grafik')
    if not found:
        raise ValueError('Folder ini tidak memiliki CSV pengujian MacBook')
    return rows


def plot_dual_session(directory, rows):
    """One measurement per distance for each link; never average across trials."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from matplotlib.ticker import MaxNLocator
    rows = sorted((r for r in rows if r['device'] == 'macbook' and r.get('status') != 'pending'),
                  key=lambda r: r['distance_m'])
    if not rows:
        return []
    output = Path(directory) / 'grafik'
    output.mkdir(exist_ok=True)
    images = []
    for name, (wifi_key, ble_key, label) in DUAL_METRICS.items():
        fig = Figure(figsize=(11, 6.5), layout='constrained', facecolor='white')
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        for key, color, marker in [(wifi_key, '#2563eb', 'o'), (ble_key, '#c2410c', 's')]:
            x = [r['distance_m'] for r in rows]
            values = [metric_number(r.get(key), key) for r in rows]
            y = [v if v is not None else math.nan for v in values]
            ax.plot(x, y, marker=marker, color=color, linewidth=1.5)
            missing = [d for d, v in zip(x, values) if v is None]
            if missing:
                ax.scatter(missing, [1.02]*len(missing), color=color, marker='x',
                           transform=ax.get_xaxis_transform(), clip_on=False)
        ax.set_title('Jarak vs ' + label, pad=24)
        ax.set_xlabel('Jarak (m)'); ax.set_ylabel(label)
        ax.xaxis.set_major_locator(MaxNLocator(integer=True)); ax.grid(alpha=.22)
        if name == 'packet_loss': ax.set_ylim(0, 100)
        elif name != 'rssi': ax.set_ylim(bottom=0)
        fig.supxlabel('Biru (lingkaran) = Wi-Fi; jingga (kotak) = Bluetooth BLE. X di tepi = nilai tidak tersedia.\n'
                      'Satu sesi per jarak; nilai parsial tetap ditampilkan. RSSI BLE = iklan Mac (arah terbalik).\n'
                      'Loss: Wi-Fi ICMP / BLE GATT; RTT: Wi-Fi echo aplikasi / BLE write response. Metode berbeda.', fontsize=9)
        filename = f'jarak_{name}.png'
        destination = output / filename
        fd, temporary = tempfile.mkstemp(prefix=filename+'-', suffix='.tmp', dir=output); os.close(fd)
        try:
            fig.savefig(temporary, format='png', dpi=160)
            os.replace(temporary, destination); images.append(destination)
        finally:
            fig.clear(); Path(temporary).unlink(missing_ok=True)
    return images


def plot_session(directory):
    directory = Path(directory)
    rows = load_rows(directory)
    if not any(r.get('status') != 'pending' for r in rows):
        return []
    return plot_dual_session(directory, rows)


def main():
    parser = argparse.ArgumentParser(description='Buat ulang grafik PNG dari CSV sesi tanpa mengulang eksperimen.')
    parser.add_argument('session', type=Path, help='Folder hasil sesi yang berisi CSV pengujian')
    args = parser.parse_args()
    try:
        images = plot_session(args.session)
    except ImportError:
        parser.exit(1, 'Matplotlib belum tersedia. Jalankan setup_grafik.bat dahulu.\n')
    except (OSError, ValueError) as exc:
        parser.exit(1, f'Grafik gagal: {exc}\n')
    if not images:
        print('Belum ada hasil uji selesai/gagal; tidak membuat grafik data buatan.')
    for image in images:
        print(image.resolve())


if __name__ == '__main__':
    main()
