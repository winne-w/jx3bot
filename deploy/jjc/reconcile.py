"""Run as root from the application directory. Keep generated files outside the checkout."""
import json
import os
from pathlib import Path
import re
import runpy
import socket
import subprocess
import sys

ROOT = Path("/var/lib/jjc-pools")
APP = Path.cwd()
IMAGE = "jx3bot"
LOCAL = "http://127.0.0.1:7890"


def allocate(keys, nodes, previous, healthy=None):
    free = list(dict.fromkeys(nodes))
    out = {}
    for key in keys:
        pair = previous.get(key, [])
        if len(set(pair)) == 2 and len(pair) == 2 and all(n in free for n in pair):
            out[key] = pair
            for name in pair:
                free.remove(name)
    if healthy is not None:
        free = [name for name in free if name in healthy]
    for key in keys:
        if key not in out and len(free) >= 2:
            out[key], free = free[:2], free[2:]
    return out


def service(key):
    if not re.fullmatch("[0-9]{2,32}", key):
        raise ValueError("invalid account")
    return dict(image=IMAGE, pull_policy="never", container_name="jjc-account-"+key,
                restart="unless-stopped", working_dir="/app", read_only=True,
                cap_drop=["ALL"], security_opt=["no-new-privileges:true"],
                networks=["default"], extra_hosts=["host.docker.internal:host-gateway"],
                tmpfs=["/tmp:size=96m"], init=True, stop_grace_period="40s",
                environment={"TZ":"Asia/Shanghai", "http_proxy":LOCAL, "https_proxy":LOCAL,
                             "no_proxy":"localhost,127.0.0.1", "PYTHONDONTWRITEBYTECODE":"1",
                             "SAFE_PATHS":"/etc/pool"},
                volumes=[f"{APP}/{item}:/app/{item}:ro" for item in
                         ("scripts", "src", "config.py", "runtime_config.json", ".jjc-private",
                          "deploy/jjc")] + [
                    f"{ROOT}/packages:/usr/local/lib/python3.9/site-packages:ro",
                    "/usr/local/bin/clash:/usr/local/bin/mihomo:ro",
                    f"{ROOT}/account-{key}:/etc/pool:ro"],
                logging={"driver":"json-file","options":{"max-size":"8m","max-file":"2"}},
                entrypoint=["python","-B","deploy/jjc/start.py",key])


def atomic(path, data):
    tmp = path.with_suffix(".next")
    tmp.write_text(json.dumps(data, ensure_ascii=False))
    tmp.replace(path)


def bot(code, stdin=None):
    return json.loads(subprocess.check_output(
        ["docker","exec","-i","-w","/app","jx3bot","python","-B","-c",code], stdin=stdin))


def resolve(host):
    # The subscription resolver listens on the host loopback only.
    codec = runpy.run_path("/usr/local/sbin/clash-node-dns.py")
    ident = int.from_bytes(os.urandom(2), "big")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(5)
        s.connect(("127.0.0.1", 1053))
        s.send(codec["question"](host, ident))
        return codec["addresses"](s.recv(4096), ident)


def reconcile():
    os.umask(0o077)
    ROOT.mkdir(exist_ok=True)
    enabled, keys = bot("""import config,json,pymongo,re
d=pymongo.MongoClient(config.MONGO_URI,serverSelectionTimeoutMS=3000).get_default_database().tuilan_rosters.find_one({"_id":"main"})
assert d and d.get("independent")
keys=[a["id"] for a in d["accounts"] if a["id"] in d.get("sealed",{}) and re.fullmatch("[0-9]{2,32}",a["id"])]
print(json.dumps([int(config.JJC_SYNC_WORKER_COUNT)>0, keys]))""")
    compose = ROOT/"compose.json"
    cmd = ["docker","compose","-p","jjc-pools","-f",str(compose)]
    if not enabled:
        if compose.exists():
            subprocess.run(cmd+["down","--remove-orphans"],check=True,stdin=subprocess.DEVNULL)
        return
    with open("/etc/clash/config.yaml") as f:
        nodes, dns, secret = bot("""import yaml,json,sys
x=yaml.safe_load(sys.stdin)
print(json.dumps([{p["name"]:p for p in x["proxies"] if p.get("type")=="ss"},x["dns"],x.get("secret","")]))""", f)
    state = ROOT/"bindings.json"
    old = json.loads(state.read_text()) if state.exists() else {}
    preference = ["日本 03 深港","日本 04 深港","台湾 04 深港","台湾 06 深港"]
    order = [n for n in preference if n in nodes]+list(nodes)
    pairs = allocate(keys, order, old, set())
    if len(pairs) < len(keys):
        from urllib.request import Request, ProxyHandler, build_opener
        req = Request("http://127.0.0.1:9090/proxies", headers={"Authorization":"Bearer "+str(secret)})
        with build_opener(ProxyHandler({})).open(req,timeout=4) as response:
            live = json.load(response)["proxies"]
        healthy = {n for n,v in live.items() if v.get("alive") and v.get("history")
                   and v["history"][-1]["delay"] > 0}
        pairs = allocate(keys, order, old, healthy)
    services = {}
    resolved = {}
    for key,pair in pairs.items():
        services["account-"+key] = service(key)
        folder = ROOT/("account-"+key)
        folder.mkdir(exist_ok=True)
        selected = [nodes[n].copy() for n in pair]
        for node in selected:
            host = node["server"]
            if dns.get("proxy-server-nameserver-policy", {}).get(host) == ["udp://127.0.0.1:1053"]:
                if host not in resolved:
                    resolved[host] = resolve(host)
                if not resolved[host]:
                    raise RuntimeError("subscription resolution unavailable")
                node["server"] = resolved[host][0]
        config = {"mixed-port":7890, "allow-lan":False, "mode":"rule", "log-level":"error",
                  "external-controller":"127.0.0.1:9090", "dns":dns, "ipv6":False,
                  "proxies":selected,
                  "proxy-groups":[{"name":"pool","type":"fallback","proxies":pair,
                     "url":"https://www.gstatic.com/generate_204","interval":120,"lazy":False}],
                  "rules":["MATCH,pool"]}
        path = folder/"config.yaml"
        if not path.exists() or json.loads(path.read_text()) != config:
            atomic(path,config)
    atomic(state,pairs)
    atomic(compose, {"services":services,"networks":{"default":{"external":True,"name":"jx3bot_default"}}})
    if services:
        subprocess.run(cmd+["up","-d","--remove-orphans","--pull","never"],check=True,stdin=subprocess.DEVNULL)
    else:
        subprocess.run(cmd+["down","--remove-orphans"],check=True,stdin=subprocess.DEVNULL)
    if len(pairs) < len(keys):
        sys.exit("Insufficient independent nodes")


if __name__ == "__main__":
    reconcile()
