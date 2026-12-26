"""pilot2p_hil.py -- a self-contained disaggregation control loop over real sockets, with its traffic captured
(assumption A1, Section 5.3 of the paper).

Every four seconds a controller splits an aggregate AGC value into one setpoint per DER, weighted by state of charge, and
sends each setpoint as its own TLS 1.3 record over that DER's own loopback connection. The connections pass through a
small logging relay. The ciphertext it forwards is written to results/control_loop_capture.pcap; read_capture() reads
that file back and counts the command records of every connection per window.

  A1a  one controller computes the setpoint of every DER
  A1b  each setpoint is its own message, once per tick
  A1c  a setpoint that has not changed is sent again
  A1d  every DER has its own connection in the capture

The script sets the pools and their award windows, so the capture is not used to recover membership (Section 5.3).
write_pcap() writes the IP and TCP headers; the TLS bytes are those that crossed the sockets.
Loopback only, with our own endpoints.

usage: python pilot2p_hil.py [TICK_SECONDS]
The default tick is 4 (about four minutes). With any other tick the files go to a temporary folder.
"""
from __future__ import annotations
import json, os, socket, ssl, statistics, struct, sys, tempfile, threading, time
from collections import defaultdict
import numpy as np
import real_tls_measure as R
from real_socket_capture import CERT, KEY, _ip_checksum, _tcp_checksum, ensure_cert

HERE = os.path.dirname(os.path.abspath(__file__))
M = 8                      # DERs, each with its own TLS connection
K = 2                      # pools
W = 6                      # award windows
TICKS_PER_WINDOW = 10
TICK = 4.0                 # seconds between setpoints
SETPOINT = R.PAYLOADS["setpoint (Modbus write)"]   # 12 bytes, 34 on the wire
RECORD = len(SETPOINT) + 22


def soc_equalizing_setpoints(agc_value, soc):
    """Split one aggregate AGC value across a pool's DERs, weighted by state of charge."""
    return agc_value * soc / (soc.sum() + 1e-9)


def modbus_write(transaction, value):
    """The 12-byte Modbus/TCP register write of real_tls_measure.py, with this DER's setpoint in the register."""
    adu = struct.pack(">HHHBBHH", transaction & 0xFFFF, 0, 6, 1, 6, 10, int(round(100 * value)))
    assert len(adu) == len(SETPOINT)
    return adu


def controller_sink(listener, stop):
    """TLS server that accepts every DER connection and reads until it closes."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(CERT, KEY)
    listener.settimeout(0.5)

    def drain(raw):
        try:
            with ctx.wrap_socket(raw, server_side=True) as tls:
                while tls.recv(4096):
                    pass
        except OSError:
            pass

    while not stop.is_set():
        try:
            raw, _ = listener.accept()
        except socket.timeout:
            continue
        except OSError:
            break
        raw.settimeout(None)
        threading.Thread(target=drain, args=(raw,), daemon=True).start()


class Relay:
    """Forwards every connection to the server and logs each chunk: (time, client port, direction, bytes)."""

    def __init__(self, server_port):
        self.server_port, self.log, self.lock = server_port, [], threading.Lock()
        self.listener = socket.create_server(("127.0.0.1", 0)); self.port = self.listener.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                client, address = self.listener.accept()
            except OSError:
                return
            server = socket.create_connection(("127.0.0.1", self.server_port))
            for s in (client, server):
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            for src, dst, direction in ((client, server, "c2s"), (server, client, "s2c")):
                threading.Thread(target=self._pump, args=(src, dst, direction, address[1]), daemon=True).start()

    def _pump(self, src, dst, direction, client_port):
        try:
            while True:
                data = src.recv(65535)
                if not data:
                    break
                with self.lock:
                    self.log.append((time.time(), client_port, direction, data))
                dst.sendall(data)
        except OSError:
            pass
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass


def write_pcap(path, log, server_port):
    """One IPv4/TCP packet per logged chunk (link type RAW)."""
    ip = socket.inet_aton("127.0.0.1"); seq = defaultdict(lambda: 1000)
    with open(path, "wb") as f:
        f.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 101))
        for t, port, direction, data in sorted(log, key=lambda x: x[0]):
            up = direction == "c2s"; src, dst = (port, server_port) if up else (server_port, port)
            mine, other = (port, direction), (port, "s2c" if up else "c2s")
            tcp = struct.pack("!HHIIBBHHH", src, dst, seq[mine], seq[other], 0x50, 0x18, 65535, 0, 0) + data
            tcp = tcp[:16] + struct.pack("!H", _tcp_checksum(ip, ip, tcp)) + tcp[18:]
            head = struct.pack("!BBHHHBBH", 0x45, 0, 20 + len(tcp), 0, 0x4000, 64, 6, 0) + ip + ip
            head = head[:10] + struct.pack("!H", _ip_checksum(head)) + head[12:]
            seq[mine] += len(data); packet = head + tcp
            f.write(struct.pack("<IIII", int(t), int(t % 1 * 1e6), len(packet), len(packet)) + packet)


def read_capture(path, server_port):
    """Client-side TLS records of every connection in the file: {client port: [(time, content type, bytes)]}."""
    raw = open(path, "rb").read(); at = 24; chunks = defaultdict(list)
    while at < len(raw):
        sec, usec, size, _ = struct.unpack("<IIII", raw[at:at + 16]); packet = raw[at + 16:at + 16 + size]; at += 16 + size
        src, dst = struct.unpack("!HH", packet[20:24])
        if dst == server_port:
            chunks[src].append((sec + usec / 1e6, packet[40:]))
    records = {}
    for port, parts in chunks.items():
        buf, out = b"", []
        for t, data in parts:
            buf += data
            while len(buf) >= 5 and len(buf) >= 5 + int.from_bytes(buf[3:5], "big"):
                n = 5 + int.from_bytes(buf[3:5], "big"); out.append((t, buf[0], n)); buf = buf[n:]
        records[port] = out
    return records


def run(tick):
    ensure_cert(); stop = threading.Event()
    listener = socket.create_server(("127.0.0.1", 0)); server_port = listener.getsockname()[1]
    threading.Thread(target=controller_sink, args=(listener, stop), daemon=True).start()
    relay = Relay(server_port)

    rng = np.random.default_rng(0)
    pools = np.array([i % K for i in range(M)]); rng.shuffle(pools)
    awarded = {k: [(w % K) == k for w in range(W)] for k in range(K)}
    soc = rng.uniform(0.4, 1.0, M)

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
    conns = [ctx.wrap_socket(socket.create_connection(("127.0.0.1", relay.port))) for _ in range(M)]
    for c in conns:
        c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    ports = [c.getsockname()[1] for c in conns]; tls = (conns[0].version(), conns[0].cipher()[0])
    time.sleep(0.5)

    sent, start = [], time.time()                       # (time, DER, window, setpoint)
    for w in range(W):
        agc = 100.0 * (0.6 + 0.4 * np.sin(w))
        for n in range(TICKS_PER_WINDOW):
            time.sleep(max(0.0, start + (w * TICKS_PER_WINDOW + n) * tick - time.time()))
            for i in range(M):
                if not awarded[pools[i]][w]:
                    continue
                members = np.flatnonzero(pools == pools[i])
                setpoint = float(soc_equalizing_setpoints(agc, soc[members])[list(members).index(i)])
                conns[i].sendall(modbus_write(len(sent) + 1, setpoint)); sent.append((time.time(), i, w, round(setpoint, 2)))
    time.sleep(1.0)
    for c in conns:
        c.close()
    time.sleep(0.5); stop.set(); relay.listener.close(); listener.close()
    return tls, relay, ports, pools.tolist(), sent, start


def summarize(tls, ports, pools, sent, start, records, tick):
    commands = {i: [r for r in records[p] if r[1] == 23 and r[2] == RECORD] for i, p in enumerate(ports)}
    def window(t):
        return int((t - start + 0.4 * tick) // (TICKS_PER_WINDOW * tick))
    captured = {i: [sum(window(r[0]) == w for r in commands[i]) for w in range(W)] for i in range(M)}
    logged = {i: [sum(s[1] == i and s[2] == w for s in sent) for w in range(W)] for i in range(M)}
    gaps = [b[0] - a[0] for i in range(M) for a, b in zip(commands[i], commands[i][1:]) if b[0] - a[0] < 1.5 * tick]
    return {
        "tls_version": tls[0], "cipher": tls[1], "tick_s": tick, "windows": W, "ticks_per_window": TICKS_PER_WINDOW,
        "DERs": M, "pools": pools, "connections_in_capture": len(records), "client_ports": ports,
        "commands_sent": len(sent), "command_records_captured": sum(map(len, commands.values())),
        "bytes_per_command_record": RECORD, "different_setpoints": len({s[3] for s in sent}),
        "gap_between_commands_s": {"median": round(statistics.median(gaps), 4), "min": round(min(gaps), 4), "max": round(max(gaps), 4)},
        "captured_commands_per_window": captured, "captured_equals_sent_in_every_window": captured == logged,
    }


def main():
    tick = float(sys.argv[1]) if len(sys.argv) > 1 else TICK
    out = os.path.join(HERE, "results") if tick == TICK else tempfile.mkdtemp(prefix="control_loop_")
    tls, relay, ports, pools, sent, start = run(tick)
    pcap = os.path.join(out, "control_loop_capture.pcap"); write_pcap(pcap, relay.log, relay.port)
    summary = summarize(tls, ports, pools, sent, start, read_capture(pcap, relay.port), tick)
    json.dump(summary, open(os.path.join(out, "pilot2p_hil.json"), "w"), indent=2)
    print(f"control loop, {tick:g} s tick, {tls[0]} {tls[1]}")
    print(f"  connections in the capture {summary['connections_in_capture']}, command records {summary['command_records_captured']} "
          f"of {summary['commands_sent']} sent, {RECORD} bytes each, gap {summary['gap_between_commands_s']}")
    for i in range(M):
        print(f"  DER {i} (pool {pools[i]}): commands per window {summary['captured_commands_per_window'][i]}")
    print(f"  captured counts equal the sent counts in every window: {summary['captured_equals_sent_in_every_window']}\n  -> {pcap}")
    if not summary["captured_equals_sent_in_every_window"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
