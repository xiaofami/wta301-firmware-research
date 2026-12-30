#!/usr/bin/env python3
"""Catch the stock WTA301 U-Boot prompt (IPQ5018#) over USB-TTL.

The stock first-level U-Boot prints "input <abort key> to stop autoboot in 500 ms"
and only gives a very short window.  This script starts spamming a single byte
(default 's') every --interval seconds *before* you power-cycle the router, and
stops immediately when it sees the prompt.  Then it stays as a raw serial relay
(stdin -> serial, serial -> stdout).

Usage:
    python3 ttl_catch_prompt.py /dev/ttyUSB0
    # then power-cycle the router while this script is running
    # press Ctrl-] to quit the relay at any time

Requirements: Linux, Python 3 standard library only.
WARNING:
  * Use a 3.3V USB-TTL adapter, common GND only. Do NOT connect 5V/VCC.
  * WTA301scv1 console: ttyMSM0, 115200 8N1, GPIO20=RX / GPIO21=TX (stock DT).
  * Start this script BEFORE power-on; keep spamming only until the prompt is
    seen.  Do not continue flooding bytes after the prompt appears.
"""
import argparse
import os
import select
import sys
import termios
import time
import tty

BAUD_MAP = {
    9600: termios.B9600,
    19200: termios.B19200,
    38400: termios.B38400,
    57600: termios.B57600,
    115200: termios.B115200,
}


def configure_serial(fd, baud):
    attrs = termios.tcgetattr(fd)
    iflag, oflag, cflag, lflag, ispeed, ospeed, cc = attrs
    iflag &= ~(termios.IGNBRK | termios.BRKINT | termios.PARMRK |
               termios.ISTRIP | termios.INLCR | termios.IGNCR |
               termios.ICRNL | termios.IXON)
    oflag &= ~termios.OPOST
    lflag &= ~(termios.ECHO | termios.ECHONL | termios.ICANON |
               termios.ISIG | termios.IEXTEN)
    cflag &= ~(termios.CSIZE | termios.PARENB)
    cflag |= termios.CS8 | termios.CREAD | termios.CLOCAL
    speed = BAUD_MAP.get(baud, termios.B115200)
    cc[termios.VMIN] = 0
    cc[termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW,
                      [iflag, oflag, cflag, lflag, speed, speed, cc])


def main():
    ap = argparse.ArgumentParser(description="Catch WTA301 stock U-Boot prompt (IPQ5018#)")
    ap.add_argument("port", help="serial port, e.g. /dev/ttyUSB0")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--key", default="s", help="single character to spam while waiting (default: s)")
    ap.add_argument("--interval", type=float, default=0.25,
                    help="seconds between spam bytes (default: 0.25)")
    ap.add_argument("--timeout", type=float, default=45.0,
                    help="seconds to wait for prompt after starting (default: 45)")
    ap.add_argument("--prompt", default="IPQ5018#")
    ap.add_argument("--no-interactive", action="store_true",
                    help="exit immediately after prompt is detected")
    args = ap.parse_args()

    key = args.key.encode("ascii")
    if len(key) != 1:
        ap.error("--key must be a single ASCII character")
    prompt = args.prompt.encode("ascii")

    fd = os.open(args.port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    configure_serial(fd, args.baud)

    stdin_fd = sys.stdin.fileno()
    stdin_saved = None
    interactive = (not args.no_interactive) and sys.stdin.isatty()
    if interactive:
        stdin_saved = termios.tcgetattr(stdin_fd)
        tty.setraw(stdin_fd)

    window = bytearray()
    start = time.monotonic()
    next_spam = start
    caught = False
    rc = 0

    print("[ttl] opened %s @ %d 8N1; spamming %r every %.2fs; "
          "power-cycle the router now..." % (args.port, args.baud, args.key, args.interval),
          file=sys.stderr, flush=True)

    try:
        while True:
            now = time.monotonic()
            if not caught:
                if now - start > args.timeout:
                    print("\n[ttl] timeout waiting for %r (check wiring / power cycle / try again)"
                          % args.prompt, file=sys.stderr, flush=True)
                    rc = 2
                    break
                if now >= next_spam:
                    try:
                        os.write(fd, key)
                    except OSError:
                        pass
                    next_spam = now + args.interval

            rlist = [fd]
            if caught and interactive:
                rlist.append(stdin_fd)
            r, _, _ = select.select(rlist, [], [], 0.05)

            if fd in r:
                try:
                    data = os.read(fd, 4096)
                except BlockingIOError:
                    data = b""
                if data:
                    sys.stdout.buffer.write(data)
                    sys.stdout.buffer.flush()
                    if not caught:
                        window.extend(data)
                        if len(window) > 8192:
                            del window[:-4096]
                        if prompt in window:
                            caught = True
                            print("\n\n[ttl] PROMPT DETECTED: %s -- stop spamming; now at U-Boot CLI."
                                  % args.prompt, file=sys.stderr, flush=True)
                            if not interactive:
                                rc = 0
                                break

            if caught and interactive and stdin_fd in r:
                data = os.read(stdin_fd, 1024)
                if not data:
                    break
                if b"\x1d" in data:  # Ctrl-]
                    data = data.replace(b"\x1d", b"")
                    os.write(fd, data)
                    break
                os.write(fd, data)
    finally:
        if stdin_saved is not None:
            termios.tcsetattr(stdin_fd, termios.TCSADRAIN, stdin_saved)
        try:
            os.close(fd)
        except OSError:
            pass
    return rc


if __name__ == "__main__":
    sys.exit(main())
