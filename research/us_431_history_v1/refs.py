from pathlib import Path
import urllib.request as u
import os


def grab(kv):
    k, v = kv
    agent = os.environ["RESEARCH_USER_AGENT"]
    try:
        if Path(k).exists():
            return
        req = u.Request(v, headers={"User-Agent": agent})
        with u.urlopen(req, timeout=60) as r:
            b = r.read()
            Path(k).write_bytes(b)
            print(k, len(b), flush=True)
    except Exception as e:
        print(k, e, flush=True)
