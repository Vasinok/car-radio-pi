import os
import json, os, urllib.request
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

os.makedirs(os.path.join(BASE_DIR, 'logos'), exist_ok=True)
p = os.path.join(BASE_DIR, 'stations.json')
st = json.load(open(p, encoding='utf-8'))
colors = ['#2563eb', '#dc2626', '#059669', '#d97706', '#7c3aed', '#0891b2', '#e11d48', '#4f46e5']
ns = "ht" + "tp://www.w3.org/2000/svg"

for idx, s in enumerate(st):
    c1, c2 = colors[idx % len(colors)], colors[(idx + 3) % len(colors)]
    words = [w for w in s['name'].replace('FM', '').replace('ФМ', '').split() if len(w) > 1]
    short = (words[0][:4] if words else s['name'][:4]).upper()
    svg = f'<svg xmlns="{ns}" width="120" height="120"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0%" stop-color="{c1}"/><stop offset="100%" stop-color="{c2}"/></linearGradient></defs><rect width="120" height="120" rx="24" fill="url(#g)"/><text x="60" y="68" font-family="sans-serif" font-size="30" font-weight="900" fill="#fff" text-anchor="middle">{short}</text><text x="60" y="96" font-family="sans-serif" font-size="14" font-weight="700" fill="rgba(255,255,255,0.8)" text-anchor="middle">FM</text></svg>'
    open(os.path.join(BASE_DIR, 'logos', f'st_{idx}.svg'), 'w', encoding='utf-8').write(svg)
    ok = False
    u = (s.get('logo') or '').strip()
    if u.startswith('http'):
        try:
            d = urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0'}), timeout=2).read(512)
            if len(d) > 50 and b'<html' not in d.lower(): ok = True
        except Exception: pass
    if not ok:
        s['logo'] = os.path.join(BASE_DIR, 'logos', f'st_{idx}.svg')

json.dump(st, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
