#!/usr/bin/env python3
"""Receive an overlay backup tar streamed from the router with `nc`.

Example on the router:
    nc <PC_IP> 19001 < /tmp/overlay_backup_<ts>.tar.gz

Example on the PC:
    python3 tools/recv_overlay_backup.py backup.tar.gz 19001

Keeps the backup off-device before any flash write; prints size and md5.
"""
import hashlib
import socket
import sys


def main():
    if len(sys.argv) < 2:
        raise SystemExit('usage: recv_overlay_backup.py OUT.tar.gz [PORT]')
    out = sys.argv[1]
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 19001
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(('0.0.0.0', port))
    s.listen(1)
    print('listening on 0.0.0.0:%d' % port, flush=True)
    c, addr = s.accept()
    print('accepted', addr, flush=True)
    h = hashlib.md5()
    n = 0
    with open(out, 'wb') as f:
        while True:
            d = c.recv(65536)
            if not d:
                break
            f.write(d)
            h.update(d)
            n += len(d)
    c.close()
    s.close()
    print('received %d bytes, md5 %s' % (n, h.hexdigest()), flush=True)


if __name__ == '__main__':
    main()
