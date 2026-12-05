#!/usr/bin/env bash
set -e
rsync -av --delete \
  --exclude='.git' --exclude='sync_from_pi.sh' --exclude='README.md' --exclude='docs' \
  --exclude='contacts.json' --exclude='call_log.json' --exclude='prefs.json' \
  --exclude='favorites.json' --exclude='*.vcf' --exclude='*.bak' \
  --exclude='*.tar.gz' --exclude='__pycache__' \
  --exclude='apply_lucide.py' --exclude='head.html' \
  oleg@192.168.0.103:~/car-radio/ ./
python3 - << 'PY'
import os, re
s = open("sync_pbap.py", encoding="utf-8").read()
s = re.sub(r'MAC\s*=\s*"[^"]+"', 'MAC = os.environ.get("PHONE_MAC", "")', s)
if "import os" not in s: s = "import os\n" + s
s = s.replace('"/home/oleg/car-radio/', 'os.path.join(os.path.dirname(os.path.abspath(__file__)), "')
open("sync_pbap.py", "w", encoding="utf-8").write(s)
for fn in ("parse_vcf.py", "fix_logos.py"):
    if os.path.exists(fn):
        t = open(fn, encoding="utf-8").read()
        if "import os" not in t: t = "import os\n" + t
        t = t.replace("'/home/oleg/car-radio/", "os.path.dirname(os.path.abspath(__file__)) + '/")
        t = t.replace('"/home/oleg/car-radio/', 'os.path.dirname(os.path.abspath(__file__)) + "/')
        open(fn, "w", encoding="utf-8").write(t)
PY
grep -rnE "([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}|/home/oleg" . --exclude-dir=.git --exclude=sync_from_pi.sh || echo "ОК: личных данных нет!"
git status -s
