import os
import json, re, quopri, os

def dec(v):
    if "=" in v:
        try: return quopri.decodestring(v.encode("ascii", "ignore")).decode("utf-8", "ignore")
        except Exception: pass
    return v

def parse(path, limit=0):
    if not os.path.exists(path): return []
    raw = re.sub(r"=\r?\n", "", open(path, encoding="utf-8", errors="ignore").read())
    res = []
    for c in raw.split("BEGIN:VCARD"):
        fn = re.search(r"^FN[^:]*:(.+)$", c, re.M)
        name = dec(fn.group(1).strip()) if fn else ""
        for t in re.findall(r"^TEL[^:]*:(.+)$", c, re.M):
            num = re.sub(r"[^\d+*#]", "", t.strip())
            if len(num) >= 3:
                res.append({"name": name or num, "num": num})
                if limit and len(res) >= limit: return res
    return res

c = sorted(parse(os.path.dirname(os.path.abspath(__file__)) + "/pb.vcf"), key=lambda x: x["name"].lower())
h = parse(os.path.dirname(os.path.abspath(__file__)) + "/cch.vcf", 25)
json.dump(c, open(os.path.dirname(os.path.abspath(__file__)) + "/contacts.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
if h: json.dump(h, open(os.path.dirname(os.path.abspath(__file__)) + "/call_log.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print(f"Готово! Контактов: {len(c)}, последних звонков: {len(h)}")
