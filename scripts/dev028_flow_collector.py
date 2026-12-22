"""DEV-028 (N4): forward collector of Binance USD-M liquidations and taker-trade hourly aggregates.

Read-only public market data. No API key, no orders, nothing touches the scanner. One long-running process:

* one combined websocket to wss://fstream.binance.com/market/stream with `!forceOrder@arr` plus `<sym>@aggTrade`
  for the frozen universe in research/dev028/universe.json (73 streams + 1; the limit is 1024 per connection);
* per UTC hour and symbol it appends one row to <out>/flow_YYYY-MM-DD.csv: liquidation count/notional by side,
  taker buy/sell count/notional, log-spaced notional buckets by taker side (4 per decade from 1,000 USDT, plus
  one '< 1,000' bucket), seconds connected, message counts and aggregate-trade-id gaps;
* per UTC hour one row in <out>/hours_YYYY-MM-DD.csv (connection-level counters) and every outage in <out>/gaps.csv;
* closed hours are never rewritten (append-only; an hour at or before the last written hour is refused);
* reconnects with exponential backoff, and proactively after 23 h (Binance drops connections at 24 h);
* disk guard: below 5 GB free on the output drive it stops writing, disconnects, logs an error and resumes
  only when free space is back above the threshold + 0.5 GB.

Standard library only (a minimal RFC 6455 client: text/ping/pong/close frames, no extensions).

    python scripts/dev028_flow_collector.py [--out C:/crypto-radar-data/dev028] [--duration-s 600]
"""
import argparse
import base64
import bisect
import calendar
import csv
import json
import logging
import logging.handlers
import os
import random
import shutil
import socket
import ssl
import struct
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE = ROOT / 'research' / 'dev028' / 'universe.json'
DEFAULT_OUT = 'C:/crypto-radar-data/dev028'
WS_HOST = 'fstream.binance.com'
WS_PATH = '/market/stream'
HOUR = 3600
CLOSE_GRACE_S = 15            # an hour is closed this many seconds after it ends (late messages are counted)
MAX_CONN_AGE_S = 23 * HOUR    # reconnect before Binance's 24 h disconnect
READ_IDLE_TIMEOUT_S = 90      # no frame at all for this long (server pings every 3 min, trades far more often)
MIN_FREE_BYTES = 5 * 1024 ** 3
RESUME_EXTRA_BYTES = 512 * 1024 ** 2
DISK_CHECK_EVERY_S = 60
BACKOFF = (1, 2, 5, 10, 30, 60, 120, 300)

# ---------------------------------------------------------------- buckets

BUCKET_START = 1000.0
PER_DECADE = 4
N_LOG_BUCKETS = 25           # 1e3 .. 1e9 (last bucket is open-ended: >= 1e9)
EDGES = [BUCKET_START * 10 ** (k / PER_DECADE) for k in range(N_LOG_BUCKETS)]
BUCKET_LABELS = ['lt1000'] + ['ge%d' % round(e) for e in EDGES]


def bucket_index(notional):
    """0 = below 1,000 USDT; k >= 1 = [EDGES[k-1], EDGES[k]) with the last bucket open-ended."""
    return bisect.bisect_right(EDGES, notional)


# ---------------------------------------------------------------- schema

BASE_COLS = ['hour_utc', 'symbol', 'seconds_connected', 'msgs_agg', 'msgs_liq', 'agg_id_gap',
             'liq_long_count', 'liq_long_notional', 'liq_short_count', 'liq_short_notional',
             'buy_count', 'buy_notional', 'sell_count', 'sell_notional']
BUCKET_COLS = ['%s_%s_%s' % (side, kind, lab) for side in ('buy', 'sell') for kind in ('n', 'v')
               for lab in BUCKET_LABELS]
FLOW_COLS = BASE_COLS + BUCKET_COLS
HOUR_COLS = ['hour_utc', 'seconds_connected', 'messages_total', 'messages_unparsed', 'late_messages',
             'connects', 'disconnects', 'disk_guard_active', 'disk_free_gb']
GAP_COLS = ['start_utc', 'end_utc', 'seconds', 'reason']


def iso(t):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(t))


def parse_iso(s):
    return calendar.timegm(time.strptime(s, '%Y-%m-%dT%H:%M:%SZ'))


def hour_of(t):
    return int(t // HOUR) * HOUR


def fmt(x):
    if isinstance(x, float):
        return '0' if x == 0 else ('%.2f' % x)
    return str(x)


# ---------------------------------------------------------------- aggregation (pure, no I/O)

class SymbolHour:
    __slots__ = ('msgs_agg', 'msgs_liq', 'agg_id_gap', 'liq', 'taker', 'bn', 'bv')

    def __init__(self):
        self.msgs_agg = self.msgs_liq = self.agg_id_gap = 0
        self.liq = {'long': [0, 0.0], 'short': [0, 0.0]}
        self.taker = {'buy': [0, 0.0], 'sell': [0, 0.0]}
        nb = len(BUCKET_LABELS)
        self.bn = {'buy': [0] * nb, 'sell': [0] * nb}
        self.bv = {'buy': [0.0] * nb, 'sell': [0.0] * nb}


class HourState:
    def __init__(self, symbols):
        self.sym = {s: SymbolHour() for s in symbols}
        self.seconds = 0.0
        self.messages = self.unparsed = self.late = self.connects = self.disconnects = 0
        self.guard = 0
        self.free_gb = None


class Aggregator:
    """Accumulates messages into UTC hours; `close(now)` returns finished hours as CSV rows.

    Connected seconds are accrued per hour from connect/disconnect marks, split at hour boundaries."""

    def __init__(self, symbols, start_t, last_written_hour=None):
        self.symbols = sorted(symbols)
        self.symset = set(self.symbols)
        self.hours = {}
        self.last_written = last_written_hour
        self.last_agg_id = {}
        self.connected_since = None
        self.alive_from = start_t
        self._ensure(hour_of(start_t))

    def _ensure(self, h):
        st = self.hours.get(h)
        if st is None:
            st = self.hours[h] = HourState(self.symbols)
        return st

    def _open_hour(self, h, now):
        """State for hour h, or None if h is already closed/written (late message)."""
        if (self.last_written is not None and h <= self.last_written) or h < hour_of(self.alive_from):
            self._ensure(hour_of(now)).late += 1
            return None
        return self._ensure(h)

    # -- connection accounting
    def _accrue(self, a, b):
        while a < b:
            h = hour_of(a)
            e = min(b, h + HOUR)
            if self.last_written is None or h > self.last_written:
                self._ensure(h).seconds += e - a
            a = e

    def on_connect(self, t):
        if self.connected_since is None:
            self.connected_since = t
            self._ensure(hour_of(t)).connects += 1

    def on_disconnect(self, t):
        if self.connected_since is not None:
            self._accrue(self.connected_since, t)
            self.connected_since = None
            self._ensure(hour_of(t)).disconnects += 1

    def accrue(self, t):
        if self.connected_since is not None and t > self.connected_since:
            self._accrue(self.connected_since, t)
            self.connected_since = t

    # -- messages
    def on_raw(self, now, ok=True):
        st = self._ensure(hour_of(now))
        st.messages += 1
        if not ok:
            st.unparsed += 1

    def on_agg(self, d, now):
        s = d.get('s')
        if s not in self.symset:
            return
        st = self._open_hour(hour_of(int(d['T']) / 1000.0), now)
        a = int(d['a'])
        prev = self.last_agg_id.get(s)
        self.last_agg_id[s] = a if prev is None else max(prev, a)
        if st is None:
            return
        sh = st.sym[s]
        sh.msgs_agg += 1
        if prev is not None and a > prev + 1:
            sh.agg_id_gap += a - prev - 1
        notional = float(d['p']) * float(d['q'])
        side = 'sell' if d.get('m') else 'buy'      # m = buyer is maker -> the taker sold
        t = sh.taker[side]
        t[0] += 1
        t[1] += notional
        k = bucket_index(notional)
        sh.bn[side][k] += 1
        sh.bv[side][k] += notional

    def on_liq(self, d, now):
        o = d.get('o') or {}
        s = o.get('s')
        if s not in self.symset:
            return
        st = self._open_hour(hour_of(int(o.get('T') or d.get('E')) / 1000.0), now)
        if st is None:
            return
        sh = st.sym[s]
        sh.msgs_liq += 1
        z, ap = float(o.get('z') or 0), float(o.get('ap') or 0)
        notional = z * ap if z > 0 and ap > 0 else float(o.get('q') or 0) * float(o.get('p') or 0)
        side = 'long' if o.get('S') == 'SELL' else 'short'   # a SELL liquidation order closes a long
        sh.liq[side][0] += 1
        sh.liq[side][1] += notional

    def mark_guard(self, now, free_bytes, active):
        st = self._ensure(hour_of(now))
        st.free_gb = round(free_bytes / 1024 ** 3, 2)
        st.guard = max(st.guard, int(active))

    def close(self, now, grace=CLOSE_GRACE_S):
        """Close every hour that ended at least `grace` seconds ago; return [(hour, flow_rows, hour_row)]."""
        self.accrue(now)
        out = []
        for h in sorted(self.hours):
            if h + HOUR + grace > now:
                continue
            st = self.hours.pop(h)
            if self.last_written is not None and h <= self.last_written:
                continue
            out.append((h, self.rows(h, st), self.hour_row(h, st)))
            self.last_written = h
        self._ensure(hour_of(now))
        return out

    def rows(self, h, st):
        rows = []
        sec = round(st.seconds, 1)
        for s in self.symbols:
            x = st.sym[s]
            r = [iso(h), s, sec, x.msgs_agg, x.msgs_liq, x.agg_id_gap,
                 x.liq['long'][0], x.liq['long'][1], x.liq['short'][0], x.liq['short'][1],
                 x.taker['buy'][0], x.taker['buy'][1], x.taker['sell'][0], x.taker['sell'][1]]
            for side in ('buy', 'sell'):
                r.extend(x.bn[side])
                r.extend(x.bv[side])
            rows.append([fmt(v) for v in r])
        return rows

    def hour_row(self, h, st):
        return [fmt(v) for v in (iso(h), round(st.seconds, 1), st.messages, st.unparsed, st.late, st.connects,
                                 st.disconnects, st.guard, '' if st.free_gb is None else st.free_gb)]


# ---------------------------------------------------------------- output (append-only)

class Writer:
    def __init__(self, out):
        self.out = Path(out)
        self.out.mkdir(parents=True, exist_ok=True)

    def _append(self, path, header, rows):
        new = not path.exists() or path.stat().st_size == 0
        with open(path, 'a', encoding='utf-8', newline='') as f:
            w = csv.writer(f)
            if new:
                w.writerow(header)
            w.writerows(rows)
            f.flush()
            os.fsync(f.fileno())

    def write_hour(self, h, flow_rows, hour_row):
        day = time.strftime('%Y-%m-%d', time.gmtime(h))
        self._append(self.out / ('flow_%s.csv' % day), FLOW_COLS, flow_rows)
        self._append(self.out / ('hours_%s.csv' % day), HOUR_COLS, [hour_row])

    def write_gap(self, a, b, reason):
        self._append(self.out / 'gaps.csv', GAP_COLS, [[iso(a), iso(b), round(b - a, 1), reason]])

    def last_written_hour(self):
        """Latest hour already in hours_*.csv (the hour file is written after the flow file)."""
        files = sorted(self.out.glob('hours_*.csv'))
        for p in reversed(files):
            with open(p, encoding='utf-8', newline='') as f:
                rows = list(csv.DictReader(f))
            if rows:
                return max(parse_iso(r['hour_utc']) for r in rows)
        return None


class DiskGuard:
    """Blocks writing while free space on the output drive is below `min_free`; resumes with hysteresis."""

    def __init__(self, path, min_free=MIN_FREE_BYTES, resume_extra=RESUME_EXTRA_BYTES, usage=shutil.disk_usage):
        self.path, self.min_free, self.resume_extra, self.usage = str(path), min_free, resume_extra, usage
        self.active = False
        self.free = None

    def check(self):
        """Return True when writing is allowed."""
        self.free = self.usage(self.path).free
        if self.active:
            if self.free >= self.min_free + self.resume_extra:
                self.active = False
                logging.warning('disk guard released: %.2f GB free', self.free / 1024 ** 3)
        elif self.free < self.min_free:
            self.active = True
            logging.error('DISK GUARD: only %.2f GB free on the output drive (< %.1f GB); writing stopped',
                          self.free / 1024 ** 3, self.min_free / 1024 ** 3)
        return not self.active


# ---------------------------------------------------------------- minimal websocket client (RFC 6455)

class WSClosed(Exception):
    pass


class WebSocket:
    def __init__(self, host, path, port=443, timeout=10):
        raw = socket.create_connection((host, port), timeout=timeout)
        self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
        key = base64.b64encode(os.urandom(16)).decode()
        req = ('GET %s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
               'Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\nUser-Agent: dev028-flow-collector\r\n\r\n'
               % (path, host, key))
        self.sock.sendall(req.encode())
        self.buf = b''
        while b'\r\n\r\n' not in self.buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise WSClosed('handshake: connection closed')
            self.buf += chunk
        head, rest = self.buf.split(b'\r\n\r\n', 1)
        status = head.split(b'\r\n', 1)[0]
        if b' 101 ' not in status + b' ':
            raise WSClosed('handshake failed: %r' % status[:100])
        self.buf, self.pos = bytearray(rest), 0
        self.frag = []

    def _more(self):
        chunk = self.sock.recv(65536)
        if not chunk:
            raise WSClosed('connection closed by peer')
        if self.pos:
            del self.buf[:self.pos]
            self.pos = 0
        self.buf += chunk

    def _frame(self):
        """Parse one complete frame from the buffer without consuming partial frames; None if incomplete."""
        b, p = self.buf, self.pos
        avail = len(b) - p
        if avail < 2:
            return None
        b0, b1 = b[p], b[p + 1]
        n, off = b1 & 0x7F, 2
        if n == 126:
            if avail < 4:
                return None
            n, off = struct.unpack_from('>H', b, p + 2)[0], 4
        elif n == 127:
            if avail < 10:
                return None
            n, off = struct.unpack_from('>Q', b, p + 2)[0], 10
        masked = b1 & 0x80
        if masked:
            off += 4
        if avail < off + n:
            return None
        data = bytes(b[p + off:p + off + n])
        if masked:
            mask = b[p + off - 4:p + off]
            data = bytes(x ^ mask[i % 4] for i, x in enumerate(data))
        self.pos = p + off + n
        return b0 & 0x0F, b0 & 0x80, data

    def send(self, opcode, payload=b''):
        mask = os.urandom(4)
        n = len(payload)
        hdr = bytes([0x80 | opcode])
        if n < 126:
            hdr += bytes([0x80 | n])
        elif n < 65536:
            hdr += bytes([0x80 | 126]) + struct.pack('>H', n)
        else:
            hdr += bytes([0x80 | 127]) + struct.pack('>Q', n)
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(hdr + mask + body)

    def recv(self, timeout):
        """Next text message (str), or None on timeout. Answers pings; raises WSClosed on close."""
        self.sock.settimeout(timeout)
        try:
            while True:
                fr = self._frame()
                if fr is None:
                    self._more()
                    continue
                op, fin, data = fr
                if op == 0x9:
                    self.send(0xA, data)
                elif op == 0xA:
                    continue
                elif op == 0x8:
                    raise WSClosed('close frame %r' % data[:2])
                elif op in (0x1, 0x2, 0x0):
                    self.frag.append(data)
                    if fin:
                        msg, self.frag = b''.join(self.frag), []
                        return msg.decode('utf-8')
        except (socket.timeout, TimeoutError):
            return None

    def close(self):
        try:
            self.send(0x8, struct.pack('>H', 1000))
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


def stream_path(symbols):
    return WS_PATH + '?streams=' + '/'.join(['!forceOrder@arr'] + ['%s@aggTrade' % s.lower() for s in symbols])


# ---------------------------------------------------------------- process

def dispatch(agg, text, now):
    try:
        m = json.loads(text)
        d = m.get('data', m)
        items = d if isinstance(d, list) else [d]
        for it in items:
            e = it.get('e')
            if e == 'aggTrade':
                agg.on_agg(it, now)
            elif e == 'forceOrder':
                agg.on_liq(it, now)
        agg.on_raw(now, True)
    except (ValueError, KeyError, TypeError, AttributeError):
        agg.on_raw(now, False)


class Collector:
    def __init__(self, symbols, out, clock=time.time, guard=None, connect=None):
        self.clock = clock
        self.writer = Writer(out)
        self.guard = guard or DiskGuard(out)
        self.connect = connect or (lambda: WebSocket(WS_HOST, stream_path(symbols)))
        now = clock()
        last = self.writer.last_written_hour()
        self.agg = Aggregator(symbols, now, last)
        # the first gap runs from the end of the last written hour (process was down) or from start-up
        if last is not None and last + HOUR < now:
            self.gap_start, self.gap_reason = last + HOUR, 'process_down'
        else:
            self.gap_start, self.gap_reason = now, 'start'
        self.last_disk_check = 0
        self.rows_written = 0
        self.hours_written = 0

    def tick(self):
        now = self.clock()
        if now - self.last_disk_check >= DISK_CHECK_EVERY_S:
            self.last_disk_check = now
            self.guard.check()
            self.agg.mark_guard(now, self.guard.free, self.guard.active)
        for h, rows, hrow in self.agg.close(now):
            if self.guard.active or not self.guard.check():
                logging.error('disk guard active: hour %s not written', iso(h))
                continue
            self.writer.write_hour(h, rows, hrow)
            self.rows_written += len(rows)
            self.hours_written += 1
            logging.info('hour %s written: %d rows, %.0f s connected, %s msgs', iso(h), len(rows),
                         float(hrow[1]), hrow[2])

    def _end_gap(self, now):
        if self.gap_start is not None:
            if not self.guard.active:
                self.writer.write_gap(self.gap_start, now, self.gap_reason)
            logging.info('connected; gap %.1f s (%s)', now - self.gap_start, self.gap_reason)
            self.gap_start = None

    def _start_gap(self, now, reason):
        self.agg.on_disconnect(now)
        if self.gap_start is None:
            self.gap_start, self.gap_reason = now, reason

    def sleep(self, seconds, stop_at):
        end = min(self.clock() + seconds, stop_at)
        while self.clock() < end:
            time.sleep(min(1.0, max(0.0, end - self.clock())))
            self.tick()

    def run(self, stop_at=float('inf')):
        attempt = 0
        while self.clock() < stop_at:
            self.tick()
            if self.guard.active:
                self._start_gap(self.clock(), 'disk_guard')
                self.sleep(300, stop_at)
                continue
            try:
                ws = self.connect()
            except (OSError, WSClosed) as exc:
                delay = BACKOFF[min(attempt, len(BACKOFF) - 1)] * (1 + random.random() * 0.2)
                attempt += 1
                logging.warning('connect failed (%s); retry in %.0f s', exc, delay)
                self._start_gap(self.clock(), 'connect_failed')
                self.sleep(delay, stop_at)
                continue
            t0 = self.clock()
            self.agg.on_connect(t0)
            self._end_gap(t0)
            reason = 'stopped'
            last_frame = t0
            try:
                while True:
                    now = self.clock()
                    if now >= stop_at:
                        break
                    if now - t0 >= MAX_CONN_AGE_S:
                        reason = 'scheduled_reconnect'
                        break
                    if self.guard.active:
                        reason = 'disk_guard'
                        break
                    msg = ws.recv(timeout=1.0)
                    now = self.clock()
                    if msg is not None:
                        last_frame = now
                        attempt = 0
                        dispatch(self.agg, msg, now)
                    elif now - last_frame > READ_IDLE_TIMEOUT_S:
                        reason = 'idle_timeout'
                        break
                    self.tick()
            except (OSError, WSClosed, UnicodeDecodeError) as exc:
                reason = 'error: %s' % str(exc)[:120]
                logging.warning('connection lost: %s', exc)
            finally:
                ws.close()
                self._start_gap(self.clock(), reason)
            if reason not in ('stopped', 'scheduled_reconnect', 'disk_guard'):
                delay = BACKOFF[min(attempt, len(BACKOFF) - 1)]
                attempt += 1
                self.sleep(delay, stop_at)
        self.agg.on_disconnect(self.clock())


def load_symbols(path=UNIVERSE):
    return json.loads(Path(path).read_text(encoding='utf-8'))['symbols']


def setup_logging(out, verbose=False):
    logdir = Path(out) / 'logs'
    logdir.mkdir(parents=True, exist_ok=True)
    fh = logging.handlers.RotatingFileHandler(logdir / 'collector.log', maxBytes=1_000_000, backupCount=5,
                                              encoding='utf-8')
    handlers = [fh] + ([logging.StreamHandler(sys.stderr)] if sys.stderr else [])  # none under pythonw
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, handlers=handlers,
                        format='%(asctime)s %(levelname)s %(message)s')
    logging.Formatter.converter = time.gmtime


class SingleInstance:
    """Exclusive lock file in the output folder, so two collectors never append to the same files."""

    def __init__(self, out):
        self.path = Path(out) / 'collector.lock'
        self.f = open(self.path, 'a+')
        try:
            if os.name == 'nt':
                import msvcrt
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.f.close()
            raise SystemExit('another collector already writes to %s' % out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--out', default=os.environ.get('DEV028_OUT', DEFAULT_OUT))
    ap.add_argument('--universe', default=str(UNIVERSE))
    ap.add_argument('--duration-s', type=float, default=None, help='stop after this many seconds (test runs)')
    ap.add_argument('--min-free-gb', type=float, default=MIN_FREE_BYTES / 1024 ** 3)
    ap.add_argument('--verbose', action='store_true')
    a = ap.parse_args(argv)
    Path(a.out).mkdir(parents=True, exist_ok=True)
    lock = SingleInstance(a.out)  # noqa: F841  (held for the process lifetime)
    setup_logging(a.out, a.verbose)
    symbols = load_symbols(a.universe)
    guard = DiskGuard(a.out, min_free=int(a.min_free_gb * 1024 ** 3))
    c = Collector(symbols, a.out, guard=guard)
    stop_at = time.time() + a.duration_s if a.duration_s else float('inf')
    logging.info('DEV-028 collector start: %d symbols, out=%s, stop_at=%s', len(symbols), a.out,
                 'never' if stop_at == float('inf') else iso(stop_at))
    try:
        c.run(stop_at)
    except KeyboardInterrupt:
        logging.info('interrupted')
    if a.duration_s:
        # test runs: also flush the open (partial) hour so the run leaves rows to inspect
        for h, rows, hrow in c.agg.close(time.time() + HOUR + CLOSE_GRACE_S):
            if c.guard.check():
                c.writer.write_hour(h, rows, hrow)
                c.rows_written += len(rows)
                c.hours_written += 1
    logging.info('stop: %d rows / %d hours written', c.rows_written, c.hours_written)
    return 0


if __name__ == '__main__':
    sys.exit(main())
