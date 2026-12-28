import base64, json, os, re, threading
import requests

DB_FILE = "firmware_db.json"
_LOCK = threading.Lock()

def _remote_cfg():
    repo, token = os.environ.get("GITHUB_REPO"), os.environ.get("GITHUB_TOKEN")
    if not (repo and token):
        return None
    return (f"https://api.github.com/repos/{repo}/contents/{DB_FILE}",
            {"Authorization": f"Bearer {token}"})

def _local():
    if not os.path.exists(DB_FILE):
        return {}
    with open(DB_FILE, encoding="utf-8") as f:
        return json.load(f)

def _write_local(db):
    with open(DB_FILE + ".tmp", "w", encoding="utf-8") as f:
        json.dump(db, f, indent=2, ensure_ascii=False)
    os.replace(DB_FILE + ".tmp", DB_FILE)

def _remote(url, head):
    r = requests.get(url, headers=head, params={"ref": "data"}, timeout=20)
    if r.status_code == 404:
        return _local(), None
    r.raise_for_status()
    j = r.json()
    return json.loads(base64.b64decode(j["content"])), j["sha"]

def sync():
    cfg = _remote_cfg()
    if not cfg:
        return
    try:
        _write_local(_remote(*cfg)[0])
    except Exception as e:
        print("GitHub sync failed:", type(e).__name__)

def _as_list(entry):
    if not entry:
        return []
    if isinstance(entry, list):
        return entry
    return [{"ver": entry.get("ver", "Official OTA"), "url": entry.get("url", "")}]

def get_versions(model):
    return _as_list(_local().get(model))

def save_version(model, ver, url):
    with _LOCK:
        cfg = _remote_cfg()
        db, sha = _remote(*cfg) if cfg else (_local(), None)
        cur = [x for x in _as_list(db.get(model)) if x["ver"] != ver and x["url"] != url]
        cur.insert(0, {"ver": ver, "url": url})
        db[model] = cur
        if cfg:
            body = {"message": f"db: {model}", "branch": "data", "content": base64.b64encode(
                json.dumps(db, indent=2, ensure_ascii=False).encode()).decode()}
            if sha:
                body["sha"] = sha
            requests.put(cfg[0], headers=cfg[1], json=body, timeout=20).raise_for_status()
        _write_local(db)
        return len(cur)

def ver_tuple(v_str):
    nums = [int(n) for n in re.findall(r"\d+", v_str)]
    return tuple(nums[:4]) if nums else (0,)
