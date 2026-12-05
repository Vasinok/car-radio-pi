import os
import dbus, time, os, subprocess

MAC = os.environ.get("PHONE_MAC", "")
bus = dbus.SessionBus()
cl = dbus.Interface(bus.get_object("org.bluez.obex", "/org/bluez/obex"), "org.bluez.obex.Client1")
sp = cl.CreateSession(MAC, {"Target": dbus.String("pbap")})
pb = dbus.Interface(bus.get_object("org.bluez.obex", sp), "org.bluez.obex.PhonebookAccess1")

for book, dest in [("pb", os.path.join(os.path.dirname(os.path.abspath(__file__)), "pb.vcf"), ("cch", os.path.join(os.path.dirname(os.path.abspath(__file__)), "cch.vcf")]:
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
