import os
import json
import dbus, time, os, subprocess

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MAC = os.environ.get("PHONE_MAC", "").strip()
if not MAC:
    prefs_path = os.path.join(BASE_DIR, "prefs.json")
    if os.path.exists(prefs_path):
        with open(prefs_path, encoding='utf-8') as f:
            prefs = json.load(f)
        MAC = prefs.get("phone_mac", "").strip()
if not MAC:
    print("PHONE_MAC not set in environment or prefs.json")
    import sys
    sys.exit(1)
bus = dbus.SessionBus()
cl = dbus.Interface(bus.get_object("org.bluez.obex", "/org/bluez/obex"), "org.bluez.obex.Client1")
sp = cl.CreateSession(MAC, {"Target": dbus.String("pbap")})
pb = dbus.Interface(bus.get_object("org.bluez.obex", sp), "org.bluez.obex.PhonebookAccess1")

for book, dest in [("pb", os.path.join(BASE_DIR, "pb.vcf"), ("cch", os.path.join(BASE_DIR, "cch.vcf")]:
    if os.path.exists(dest): os.remove(dest)
    pb.Select("int", book)
    pb.PullAll(dest, {"Format": dbus.String("vcard30")})
    for _ in range(30):
        if os.path.exists(dest) and os.path.getsize(dest) > 0:
            time.sleep(0.5); break
        time.sleep(0.2)

try: cl.RemoveSession(sp)
except Exception: pass
subprocess.run(["python3", os.path.join(os.path.dirname(os.path.abspath(__file__)), "parse_vcf.py"])
