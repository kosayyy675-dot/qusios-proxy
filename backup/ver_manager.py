import json, os, re

DB_FILE = "firmware_db.json"

def get_versions(model):
    db = json.load(open(DB_FILE, "r", encoding="utf-8")) if os.path.exists(DB_FILE) else {}
    entry = db.get(model)
    if not entry: return []
    if isinstance(entry, list): return entry
    return [{"ver": entry.get("ver", "Official OTA"), "url": entry.get("url", "")}]

def save_version(model, ver, url):
    db = json.load(open(DB_FILE, "r", encoding="utf-8")) if os.path.exists(DB_FILE) else {}
    cur = get_versions(model)
    cur = [x for x in cur if x["ver"] != ver and x["url"] != url]
    cur.insert(0, {"ver": ver, "url": url})
    db[model] = cur
    json.dump(db, open(DB_FILE, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    return len(cur)

def ver_tuple(v_str):
    nums = [int(n) for n in re.findall(r"\d+", v_str)]
    return tuple(nums[:4]) if nums else (0,)
