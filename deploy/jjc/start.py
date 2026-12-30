"""Supervise the local network process and a single account process together."""
import hashlib
import json
from pathlib import Path
import signal
import subprocess
import sys
import time
from urllib.request import Request, urlopen

path = Path("/etc/pool/config.yaml")
stopping = False


def stop(*args):
    global stopping
    stopping = True


def main():
    signal.signal(signal.SIGTERM, stop)
    digest = hashlib.sha256(path.read_bytes()).digest()
    network = subprocess.Popen(["mihomo","-d","/tmp","-f",str(path)])
    children = [network]
    try:
        for _ in range(60):
            try:
                with urlopen("http://127.0.0.1:9090/proxies/pool",timeout=1) as r:
                    assert json.load(r)["type"] == "Fallback"
                break
            except OSError:
                time.sleep(.25)
        else:
            raise RuntimeError("network not ready")
        children.append(subprocess.Popen(["python","-B","-m","scripts.jjc_pool",sys.argv[1]]))
        while not stopping and all(p.poll() is None for p in children):
            time.sleep(2)
            latest = hashlib.sha256(path.read_bytes()).digest()
            if latest != digest:
                req = Request("http://127.0.0.1:9090/configs",method="PUT",
                              data=json.dumps({"path":str(path)}).encode(),
                              headers={"Content-Type":"application/json"})
                with urlopen(req,timeout=5):
                    digest = latest
    finally:
        for p in reversed(children):
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    p.kill()


if __name__ == "__main__":
    main()
