#!/usr/bin/env python3
"""Minimal e-Link (elinkclt) gateway simulator for the WTA301 appd install injection.

Research/repair helper for devices you own.  Used together with
mac_elink_bootstrap.sh to reach a WTA301 fallback system when its overlay broke;
see docs/24.  No credentials are embedded.

Protocol: [BE u32 magic 0x3f721fb5][BE u32 len][payload]
- keyngreq -> keyngack
- dh (DH128) -> dh, derive AES-128-CBC key (IV = 0)
- dev_reg -> send encrypted ubus_call ctcapd.appd install with the URL payload

AES is done by spawning /usr/bin/openssl so no third-party Python module is needed.
"""
import argparse
import base64
import json
import os
import random
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time

MAGIC = 0x3F721FB5
KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OPENSSL = shutil.which('openssl') or '/usr/bin/openssl'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--url', required=True,
                    help='url field payload, e.g. "http://<mac>:8099/assets/x;(...);"')
    ap.add_argument('--port', type=int, default=32768)
    ap.add_argument('--duration', type=int, default=900)
    ap.add_argument('--log', default='/tmp/elink_srv.log')
    args = ap.parse_args()
    os.makedirs(os.path.dirname(args.log), exist_ok=True)
    logf = open(args.log, 'a', encoding='utf-8', buffering=1)
    lock = threading.Lock()

    def log(*a):
        line = time.strftime('[%H:%M:%S] ') + ' '.join(str(x) for x in a)
        with lock:
            print(line, flush=True)
            logf.write(line + '\n')

    def aes(key, data, encrypt=True):
        cmd = [OPENSSL, 'enc', '-aes-128-cbc', '-nopad',
               '-K', key.hex(), '-iv', '00' * 16]
        if not encrypt:
            cmd.append('-d')
        p = subprocess.run(cmd, input=data, capture_output=True)
        if p.returncode != 0:
            raise RuntimeError(p.stderr.decode('utf-8', 'replace'))
        return p.stdout

    def rx(s, n):
        b = b''
        while len(b) < n:
            c = s.recv(n - len(b))
            if not c:
                return None
            b += c
        return b

    def read_frame(s):
        h = rx(s, 8)
        if not h:
            return None
        m, l = struct.unpack('>II', h)
        if m != MAGIC:
            log('!! bad magic', hex(m))
            return None
        return rx(s, l)

    def send_frame(s, p):
        s.sendall(struct.pack('>II', MAGIC, len(p)) + p)

    def handle(conn, addr):
        log('=== accept from', addr)
        conn.settimeout(180)
        st = {'aes': None}
        try:
            while True:
                body = read_frame(conn)
                if body is None:
                    log('--- closed', addr)
                    break
                try:
                    plain = aes(st['aes'], body, False) if st['aes'] else body
                    txt = plain.rstrip(b'\x00').decode('utf-8')
                except Exception as e:
                    log('!! undecodable', body[:80].hex(), repr(e))
                    break
                log('<<<', txt[:600])
                try:
                    j = json.loads(txt)
                except Exception:
                    log('   (padding tail)')
                    continue
                t = j.get('type')
                seq = j.get('sequence', 0)
                mac = j.get('mac', '')
                if t == 'keyngreq':
                    send_frame(conn, json.dumps({
                        'type': 'keyngack', 'sequence': seq, 'mac': mac,
                        'keymode': 'dh', 'data': {'keymode': 'dh'}},
                        separators=(',', ':')).encode())
                elif t == 'dh':
                    d = j['data']
                    pc = int.from_bytes(base64.b64decode(d['dh_key']), 'big')
                    p = int.from_bytes(base64.b64decode(d['dh_p']), 'big')
                    g = int.from_bytes(base64.b64decode(d['dh_g']), 'big')
                    for _ in range(500):
                        priv = random.randrange(2, p - 2)
                        pub = pow(g, priv, p)
                        sh = pow(pc, priv, p)
                        sb = sh.to_bytes((p.bit_length() + 7) // 8, 'big').lstrip(b'\x00')
                        if len(sb) == 16:
                            break
                    st['aes'] = sb
                    log('    AES', sb.hex())
                    send_frame(conn, json.dumps({
                        'type': 'dh', 'sequence': seq, 'mac': mac,
                        'data': {
                            'dh_key': base64.b64encode(
                                pub.to_bytes((p.bit_length() + 7) // 8, 'big').lstrip(b'\x00')).decode(),
                            'dh_p': d['dh_p'], 'dh_g': d['dh_g']}},
                        separators=(',', ':')).encode())
                elif t == 'dev_reg':
                    log('*** dev_reg 收到，下发 ubus_call', args.url)
                    time.sleep(0.3)
                    pl = {'type': 'ubus_call', 'sequence': seq + 1, 'mac': mac,
                          'data': [{'object': 'ctcapd.appd', 'method': 'install',
                                    'message': {'url': args.url}}]}
                    b = json.dumps(pl, separators=(',', ':')).encode()
                    b += b'\x00' * ((16 - len(b) % 16) % 16)
                    send_frame(conn, aes(st['aes'], b, True))
                elif t == 'keepalive':
                    pass
                elif t == 'ubus_call':
                    log('*** ubus 结果:', json.dumps(j.get('data'), ensure_ascii=False)[:1000])
                else:
                    log('*** 业务帧', t)
                    send_frame(conn, json.dumps({
                        'type': 'ack', 'sequence': seq, 'mac': mac, 'data': {}},
                        separators=(',', ':')).encode())
        except Exception as e:
            log('!! exc', type(e).__name__, e)
        finally:
            try:
                conn.close()
            except Exception:
                pass

    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(('0.0.0.0', args.port))
    srv.listen(16)
    srv.settimeout(1.0)
    log('### listen', args.port, 'for', args.duration, 's url=', args.url)
    end = time.time() + args.duration
    while time.time() < end:
        try:
            c, a = srv.accept()
        except socket.timeout:
            continue
        threading.Thread(target=handle, args=(c, a), daemon=True).start()
    log('### done')


if __name__ == '__main__':
    main()
