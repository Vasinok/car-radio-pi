import math
import os
import socket
import struct
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import concurrent.futures
import http.server
import socketserver
import json
import dbus

try:
    import numpy as _np
except ImportError:
    _np = None

# НАСТРОЙКИ
# Порт сервера: 8080. Радио по http://<ip-планшета>:8080 или http://127.0.0.1:8080.
# Автозапуск последней станции при включении/перезапуске сервиса.
# True — продолжать ту же волну; False — запускаться в тишине.
RESUME_LAST_STATION = True
PORT = 8080

# Стартовая громкость: 0.80 (80 %). Лимит 1.0 режет всё выше 100 %, нет клиппинга и хрипа на Bluetooth и 3,5 мм.
START_VOLUME = 0.80

# Громкость mpv: 85. Не зависит от wpctl.
MPV_VOLUME = 85

# Лимит станций: 100. Список не разрастается, mpv не проверяет лишнее.
MAX_STATIONS = 100

# Интервал синхронизации контактов: 300 сек. Пока только вручную через «Обновить контакты». На будущее — автозапуск.
CONTACTS_SYNC_INTERVAL_SEC = 300

# Координаты Киева: 49.07, 33.41, Europe/Kiev. Погода и восход/закат через Open-Meteo.
WEATHER_LATITUDE = 49.07
WEATHER_LONGITUDE = 33.41
WEATHER_TIMEZONE = "Europe/Kiev"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HOST = "127.0.0.1"
MPV_SOCKET = "/tmp/mpvsocket"

ST_PATH = os.path.join(BASE_DIR, "stations.json")
CALL_LOG_PATH = os.path.join(BASE_DIR, "call_log.json")
CONTACTS_PATH = os.path.join(BASE_DIR, "contacts.json")
FAV_PATH = os.path.join(BASE_DIR, "favorites.json")
PREFS_FILE = os.path.join(BASE_DIR, "prefs.json")

# CORS: киоск-страница и YouTube-оверлей со звонком. Оверлей делает запросы с другого источника, нужен оба заголовка, чтобы читать ответ.
ALLOWED_ORIGINS = {
    f"http://127.0.0.1:{PORT}",
    f"http://localhost:{PORT}",
    "https://www.youtube.com",
    "https://youtube.com",
}


def atomic_write_json(path, data):
    """Запись JSON во временный файл и os.replace. Обрыв питания или сбой не оставят битый/усечённый файл (SD-карта)."""
    d = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(prefix=".tmp_", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        try: os.remove(tmp)
        except OSError: pass


CONTACTS = []
_contacts_mtime = 0.0

def _load_contacts_from_disk():
    try:
        with open(CONTACTS_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []

def refresh_contacts_cache():
    # Перезагрузка контактов с диска в кэш CONTACTS и время изменения файла.
    global CONTACTS, _contacts_mtime
    CONTACTS = _load_contacts_from_disk()
    try:
        _contacts_mtime = os.path.getmtime(CONTACTS_PATH)
    except OSError:
        _contacts_mtime = 0.0

def _load_contacts_if_changed():
    global _contacts_mtime
    try:
        m = os.path.getmtime(CONTACTS_PATH)
    except OSError:
        return
    if m != _contacts_mtime:
        refresh_contacts_cache()

refresh_contacts_cache()

def load_favs():
    try:
        with open(FAV_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception: return []

def find_contact_name(num):
    # Имя контакта по последним 9 цифрам номера телефона.
    clean = "".join(c for c in num if c.isdigit())[-9:]
    if len(clean) >= 7:
        for x in CONTACTS:
            if clean in "".join(c for c in x.get("num", "") if c.isdigit()):
                return x.get("name", "")
    return ""

def load_stations_from_disk():
    with open(ST_PATH, encoding="utf-8") as f:
        return json.load(f)

STATIONS = load_stations_from_disk()
current_idx, mpv_proc, lock = -1, None, threading.Lock()
paused_by_call = False
want_playing = False  # Флаг удержания активной станции и автоперезапуска потока при обрыве связи

def load_prefs():
    # Настройки из prefs.json (пустой словарь, если файла нет).
    try:
        with open(PREFS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception: pass
    return {}

def save_prefs_update(updates):
    # Сохранение настроек в prefs.json атомарно и возврат.
    d = load_prefs()
    d.update(updates)
    atomic_write_json(PREFS_FILE, d)
    return d

def save_prefs_from_query(qs):
    try:
        pairs = urllib.parse.parse_qsl(qs)
    except Exception:
        pairs = []
    return save_prefs_update(dict(pairs))

yt_paused = False
popup_proc = None

def handle_yt_call(active):
    # Звонок YouTube: глушит системный звук, показывает/скрывает popup. Конец звонка — восстанавливает звук.
    global yt_paused, popup_proc
    env = dict(os.environ, DISPLAY=":0", WAYLAND_DISPLAY="wayland-0", XDG_RUNTIME_DIR="/run/user/1000")
    with lock:
        mpv_is_playing = want_playing or (mpv_proc is not None and mpv_proc.poll() is None)
    if active and not mpv_is_playing:
        if not yt_paused:
            subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1"], env=env, stderr=subprocess.DEVNULL)
            yt_paused = True
        if popup_proc is None or popup_proc.poll() is not None:
            pass
    elif not active:
        if popup_proc and popup_proc.poll() is None:
            popup_proc.terminate()
            popup_proc = None
        if yt_paused:
            subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"], env=env, stderr=subprocess.DEVNULL)
            yt_paused = False

weather_data = {"temp": "", "code": 0, "is_day": 1, "sunrise": "", "sunset": ""}

def weather_worker():
    # Фоновый поток: погода и восход/закат каждые 20 мин через Open-Meteo.
    global weather_data
    host = "https://api.open-meteo.com"
    path = ("/v1/forecast?"
            f"latitude={WEATHER_LATITUDE}&longitude={WEATHER_LONGITUDE}&"
            "current=temperature_2m,weather_code,is_day&daily=sunrise,sunset&"
            f"timezone={urllib.parse.quote(WEATHER_TIMEZONE)}&forecast_days=1")
    while True:
        try:
            req = urllib.request.Request(host + path, headers={"User-Agent": "CarRadio/1.0"})
            d = json.loads(urllib.request.urlopen(req, timeout=8).read().decode())
            cur, dly = d.get("current", {}), d.get("daily", {})
            sr = (dly.get("sunrise") or [""])[0][-5:]
            ss = (dly.get("sunset") or [""])[0][-5:]
            t = cur.get("temperature_2m")
            weather_data = {"temp": f"{round(t):+d}°" if t is not None else "", "code": int(cur.get("weather_code", 0)), "is_day": int(cur.get("is_day", 1)), "sunrise": sr, "sunset": ss}
            time.sleep(1200)
        except Exception:
            time.sleep(30)

threading.Thread(target=weather_worker, daemon=True).start()

VU_FREQS = [45, 70, 100, 140, 190, 250, 330, 430, 550, 700, 900, 1150, 1450, 1800, 2200, 2700, 3200, 3800, 4500, 5200, 6000, 6800, 7500, 7900]
VU_BANDS = len(VU_FREQS)
vu_levels = [0.0] * VU_BANDS

def _is_playing():
    with lock:
        return mpv_proc is not None and mpv_proc.poll() is None

def _vu_mags_fft(buf):
    samples = _np.frombuffer(buf, dtype="<i2").astype(_np.float64)
    spec = _np.abs(_np.fft.rfft(samples * _np.hanning(len(samples))))
    bin_hz = 16000.0 / len(samples)
    return [float(spec[min(int(round(f / bin_hz)), len(spec) - 1)]) for f in VU_FREQS]

def _vu_mags_goertzel(vals):
    out = []
    for f in VU_FREQS:
        w = 2.0 * math.pi * f / 16000.0
        coeff = 2.0 * math.cos(w)
        q1 = q2 = 0.0
        for x in vals[::2]:
            q0 = coeff * q1 - q2 + x
            q2, q1 = q1, q0
        out.append(math.sqrt(max(0.0, q1*q1 + q2*q2 - q1*q2*coeff)))
    return out

def vu_worker():
    # Захват выходного звука и 24-полосный спектр для /api/vu. pw-record только при воспроизведении, завершается после остановки, не жрёт CPU в простое.
    global vu_levels
    subprocess.run(["pkill", "-9", "pw-record"], stderr=subprocess.DEVNULL)
    peaks = [400.0] * VU_BANDS
    while True:
        if not _is_playing():
            vu_levels = [0.0] * VU_BANDS
            time.sleep(0.5)
            continue
        pr = None
        try:
            pr = subprocess.Popen(["pw-record", "--rate=16000", "--channels=1", "--format=s16", "-P", "{ stream.capture.sink=true }", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            while _is_playing():
                buf = pr.stdout.read(1024)
                if not buf: break
                n = len(buf) // 2
                if n < 256: continue
                raw = _vu_mags_fft(buf) if _np is not None else _vu_mags_goertzel(struct.unpack(f"<{n}h", buf))
                out = []
                for i, mag in enumerate(raw):
                    mag = mag / (n * 0.25)
                    peaks[i] = max(350.0, peaks[i] * 0.94, mag)
                    out.append(round(min(1.0, (mag / peaks[i]) ** 1.35), 2))
                vu_levels = out
        except Exception:
            vu_levels = [0.0] * VU_BANDS
        finally:
            if pr is not None:
                try:
                    pr.terminate()
                    pr.wait(timeout=1)
                except Exception:
                    try: pr.kill()
                    except Exception: pass
                try:
                    if pr.stdout: pr.stdout.close()
                except Exception: pass
        time.sleep(0.2)

threading.Thread(target=vu_worker, daemon=True).start()

EQ_FREQS = [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
current_af = ""

def mpv_cmd(command, timeout=0.3):
    # JSON IPC-команда mpv через UNIX-сокет. Ответ или None, если mpv недоступен. Для EQ, битрейта, названия трека.
    try:
        sk = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sk.settimeout(timeout)
        sk.connect(MPV_SOCKET)
        sk.sendall((json.dumps({"command": command}) + "\n").encode())
        raw = sk.recv(4096).decode(errors="ignore")
        sk.close()
        line = raw.splitlines()[0] if raw else ""
        return json.loads(line) if line else None
    except Exception:
        return None

def set_eq10(gains, persist=True):
    # 10-полосный эквалайзер в mpv: фильтр equalizer, преамп и лимитер от клиппинга. persist=True — сохранить в prefs.json.
    global current_af
    parts = [f"equalizer=f={f}:width_type=o:width=1.2:g={g}" for f, g in zip(EQ_FREQS, gains) if abs(float(g)) >= 0.5]
    if parts:
        max_boost = max([0.0] + [float(g) for g in gains])
        chain = []
        if max_boost > 0:
            # Преамп: чем выше самая громкая полоса EQ, тем сильнее приглушаем сигнал до эквалайзера.
            chain.append(f"volume={-0.5 * max_boost:.2f}dB")
        chain.extend(parts)
        # Лимитер в конце цепочки, чтобы сигнал не клиппил при неточном преампе.
        chain.append("alimiter=limit=0.95")
        current_af = f"lavfi=[{','.join(chain)}]"
    else:
        current_af = ""
    mpv_cmd(["set_property", "af", current_af])
    if persist:
        save_prefs_update({"eq10": ",".join(str(g) for g in gains)})

updating = False

def stop_mpv():
    # Остановка mpv: terminate, при необходимости kill.
    global mpv_proc
    if mpv_proc and mpv_proc.poll() is None:
        mpv_proc.terminate()
        try: mpv_proc.wait(timeout=1)
        except Exception: mpv_proc.kill()
    mpv_proc = None

def play_station(idx):
    # Остановка текущего и запуск станции idx в mpv через UNIX-сокет.
    global current_idx, mpv_proc, want_playing
    with lock:
        stop_mpv()
        current_idx = idx
        want_playing = True
        save_prefs_update({"last_idx": idx})
        mpv_proc = subprocess.Popen(["mpv", "--no-video", "--quiet", "--ytdl=no", "--cache=yes", "--demuxer-max-bytes=4MiB", "--demuxer-readahead-secs=15", "--network-timeout=15", "--stream-lavf-o=reconnect=1,reconnect_streamed=1,reconnect_at_eof=1,reconnect_delay_max=5", "--tls-verify=no", "--user-agent=Mozilla/5.0", f"--volume={MPV_VOLUME}", "--script=/usr/lib/aarch64-linux-gnu/mpv/mpris.so", f"--input-ipc-server={MPV_SOCKET}", *( [f"--af={current_af}"] if current_af else [] ), STATIONS[idx]["url"]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def get_br():
    res = mpv_cmd(["get_property", "audio-bitrate"])
    if res:
        try:
            val = int(res.get("data") or 0) // 1000
            if val > 0: return f"{val} kbps"
        except (TypeError, ValueError): pass
    return ""

def get_icy():
    res = mpv_cmd(["get_property", "media-title"])
    if res:
        t = (res.get("data") or "").strip()
        if t and not t.startswith("http"): return t
    return ""

def load_calls():
    try:
        with open(CALL_LOG_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception: return [{"name": "Тест / Баланс", "num": "*111#"}]

def save_call(num, name=""):
    if not num or num == "Невідомий номер": return
    items = [x for x in load_calls() if x.get("num") != num]
    items.insert(0, {"name": name or num, "num": num})
    atomic_write_json(CALL_LOG_PATH, items[:12])

_last_active_call_path = None

def get_call():
    # Возвращает текущее состояние звонка Ofono через D-Bus. Пишет в
    # call_log.json только один раз за звонок — при его первом появлении,
    # а не при каждом опросе /api/state.
    global _last_active_call_path
    try:
        bus = dbus.SystemBus()
        mgr = dbus.Interface(bus.get_object("org.ofono", "/"), "org.ofono.Manager")
        for m_path, _ in mgr.GetModems():
            vcm = dbus.Interface(bus.get_object("org.ofono", m_path), "org.ofono.VoiceCallManager")
            for c_path, props in vcm.GetCalls():
                st = str(props.get("State", ""))
                num = str(props.get("LineIdentification", "Невідомий номер"))
                name = str(props.get("Name", "")) or find_contact_name(num)
                if st in ("incoming", "dialing", "alerting", "active", "held"):
                    path_str = str(c_path)
                    if path_str != _last_active_call_path:
                        save_call(num, name)
                        _last_active_call_path = path_str
                    return {"active": True, "path": path_str, "state": st, "number": num, "name": name}
    except Exception: pass
    _last_active_call_path = None
    return {"active": False}

def dial_number(num):
    # Инициирует исходящий вызов на номер num через Ofono D-Bus.
    num = num.strip()
    if not num: return
    save_call(num, find_contact_name(num))
    try:
        bus = dbus.SystemBus()
        mgr = dbus.Interface(bus.get_object("org.ofono", "/"), "org.ofono.Manager")
        for m_path, _ in mgr.GetModems():
            vcm = dbus.Interface(bus.get_object("org.ofono", m_path), "org.ofono.VoiceCallManager")
            vcm.Dial(dbus.String(num), dbus.String("default"))
            break
    except Exception: pass

_CALL_DIAL_CHARS = set("0123456789+*#")

def valid_call_action(act):
    if act in ("answer", "hangup"):
        return True
    if act.startswith("dial:"):
        num = act[len("dial:"):]
        return 0 < len(num) <= 24 and all(ch in _CALL_DIAL_CHARS for ch in num)
    return False

def call_action(act):
    if act.startswith("dial:"):
        dial_number(act.split("dial:", 1)[1])
        return
    c = get_call()
    if not c.get("active"): return
    try:
        bus = dbus.SystemBus()
        vc = dbus.Interface(bus.get_object("org.ofono", c["path"]), "org.ofono.VoiceCall")
        if act == "answer": vc.Answer()
        elif act == "hangup": vc.Hangup()
    except Exception: pass
def refresh_stations():
    # Обновление каталога станций с radio-browser.info (Украина). Проверка через mpv, сохранение в stations.json.
    global STATIONS, updating
    if updating: return
    updating = True
    try:
        # Закреплённые ("pin": true) и избранные (favorites.json, поиск по url в "num") не удаляются и не перезаписываются. Переносятся в новый список первыми как есть (name/url/logo).
        fav_urls = {f.get("num") for f in load_favs() if f.get("num")}
        protected, protected_urls = [], set()
        for s in STATIONS:
            if (s.get("pin") or s.get("url") in fav_urls) and s.get("url") not in protected_urls:
                protected.append(s)
                protected_urls.add(s["url"])
        u = "https://" + "de1.api.radio-browser.info" + f"/json/stations/bycountrycodeexact/UA?limit=200&order=clickcount&reverse=true&hidebroken=true"
        raw = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "CarRadio/1.0"}), timeout=8).read().decode())
        seen, cands = set(protected_urls), []
        for s in raw:
            n = s.get("name", "").strip()
            st = s.get("url_resolved") or s.get("url")
            if not n or not st or n.lower() in seen or st in seen: continue
            n = n[:34]
            g = (s.get("tags") or "").split(",")[0].strip().capitalize() or "FM"
            logo = (s.get("favicon") or "").strip()
            seen.add(n.lower()); seen.add(st)
            cands.append((n, g[:56], st, logo))
            if len(cands) >= MAX_STATIONS: break
        def test_mpv(item):
            n, g, st, logo = item
            r = subprocess.run(["mpv", "--no-video", "--quiet", "--ytdl=no", "--tls-verify=no", "--user-agent=Mozilla/5.0", "--ao=null", "--end=1", st], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
            return {"name": n, "genre": g, "url": st, "logo": logo} if r.returncode == 0 else None
        alive = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            for f in concurrent.futures.as_completed([ex.submit(test_mpv, c) for c in cands]):
                try:
                    res = f.result()
                    if res: alive.append(res)
                except Exception: pass
        if alive or protected:
            merged, merged_urls = list(protected), set(protected_urls)
            for st in alive:
                if len(merged) >= MAX_STATIONS: break
                if st["url"] not in merged_urls:
                    merged.append(st); merged_urls.add(st["url"])
            STATIONS = merged
            atomic_write_json(ST_PATH, STATIONS)
            subprocess.run(["python3", os.path.join(BASE_DIR, "fix_logos.py")])
            STATIONS = load_stations_from_disk()
            subprocess.run(["python3", os.path.join(BASE_DIR, "fix_logos.py")])
    finally:
        updating = False

# Фоновый сторож потока: если радио включено (want_playing=True), не идёт звонок и mpv упал — перезапускает волну через 2 сек
def stream_watchdog():
    while True:
        time.sleep(2.0)
        with lock:
            need_restart = (
                want_playing
                and not paused_by_call
                and current_idx >= 0
                and (mpv_proc is None or mpv_proc.poll() is not None)
            )
            idx_to_play = current_idx
        if need_restart:
            play_station(idx_to_play)

threading.Thread(target=stream_watchdog, daemon=True).start()

def state_payload():
    # Стейт для /api/state: станции, индекс, название, битрейт, звонок, история, избранное, погода, настройки. Входящий звонок — остановка воспроизведения.
    global paused_by_call
    call = get_call()
    try: handle_yt_call(bool(call.get("active")))
    except Exception: pass
    with lock:
        is_playing = mpv_proc is not None and mpv_proc.poll() is None
        idx = current_idx
    if call.get("active"):
        if is_playing:
            with lock: stop_mpv()
            paused_by_call = True
            is_playing = False
    elif paused_by_call and idx >= 0:
        paused_by_call = False
        play_station(idx)
        with lock:
            is_playing = mpv_proc is not None and mpv_proc.poll() is None
            idx = current_idx
    if is_playing and idx >= 0:
        icy, st_name = get_icy(), STATIONS[idx]["genre"]
        return {"stations": STATIONS, "idx": idx, "title": STATIONS[idx]["name"], "sub": icy if icy else st_name, "br": get_br(), "call": call, "history": load_calls(), "favs": load_favs(), "weather": weather_data, "prefs": load_prefs()}
    return {"stations": STATIONS, "idx": -1, "title": "Оберіть радіостанцію", "sub": "", "call": call, "history": load_calls(), "favs": load_favs(), "weather": weather_data, "prefs": load_prefs()}

def run_cmd(c):
    # Команда управления: stop, yt, toggle, next, prev, volup, voldown. Для "yt" — маркер-файл /tmp/in_yt.
    if c == "yt":
        try:
            with open("/tmp/in_yt", "w"): pass
        except OSError: pass
    if c in ("stop", "yt"):
        with lock: stop_mpv()
    elif c == "toggle":
        with lock:
            playing = mpv_proc is not None and mpv_proc.poll() is None
            idx = current_idx
            if playing: stop_mpv()
        if not playing:
            if idx >= 0: play_station(idx)
            else: subprocess.run(["playerctl", "play-pause"], stderr=subprocess.DEVNULL)
    elif c == "next":
        with lock:
            playing = mpv_proc is not None and mpv_proc.poll() is None
            idx = current_idx
        if playing: play_station((idx + 1) % len(STATIONS))
        else: subprocess.run(["playerctl", "next"], stderr=subprocess.DEVNULL)
    elif c == "prev":
        with lock:
            playing = mpv_proc is not None and mpv_proc.poll() is None
            idx = current_idx
        if playing: play_station((idx - 1) % len(STATIONS))
        else: subprocess.run(["playerctl", "previous"], stderr=subprocess.DEVNULL)
    elif c == "volup": subprocess.run(["wpctl", "set-volume", "--limit", "1.0", "@DEFAULT_AUDIO_SINK@", "5%+"], stderr=subprocess.DEVNULL)
    elif c == "voldown": subprocess.run(["wpctl", "set-volume", "--limit", "1.0", "@DEFAULT_AUDIO_SINK@", "5%-"], stderr=subprocess.DEVNULL)

# Системная громкость при старте: 80%, потолок 100%. Ползунок не уходит в программное усиление (120-150 %), нет хрипа/клиппинга на Bluetooth и 3.5 мм.
subprocess.run(["wpctl", "set-volume", "--limit", "1.0", "@DEFAULT_AUDIO_SINK@", f"{START_VOLUME:.2f}"], stderr=subprocess.DEVNULL)

# Восстановление сохранённого 10-полосного EQ. Новый mpv сразу с нужным --af-фильтром, без ожидания интерфейса.
_prefs_at_start = load_prefs()
if _prefs_at_start.get("eq10"):
    try:
        _restored_gains = [max(-12.0, min(12.0, float(x))) for x in _prefs_at_start["eq10"].split(",")[:10]]
        if len(_restored_gains) == 10:
            set_eq10(_restored_gains, persist=False)
    except Exception: pass

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _query(self):
        return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))

    def _cors_headers(self):
        origin = self.headers.get("Origin")
        if origin in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Private-Network", "true")

    def send_json(self, o, code=200):
        b = json.dumps(o).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self._cors_headers()
        self.end_headers()
        self.wfile.write(b)

    def send_bad_request(self, msg="bad request"):
        self.send_json({"error": msg}, code=400)

    def _serve_file(self, path, content_type):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self._cors_headers()
        self.end_headers()
        with open(path, "rb") as f:
            self.wfile.write(f.read())

    def _serve_safe(self, rel_dir, raw_name, content_type):
        """Serves a file from BASE_DIR/rel_dir, rejecting any name that
        (after unquoting and resolving .. / symlinks) escapes that directory."""
        base = os.path.realpath(os.path.join(BASE_DIR, rel_dir))
        target = os.path.realpath(os.path.join(base, urllib.parse.unquote(raw_name)))
        if (target != base and not target.startswith(base + os.sep)) or not os.path.isfile(target):
            self.send_response(404); self._cors_headers(); self.end_headers(); return
        self._serve_file(target, content_type)

    def do_GET(self):
        # Обработка HTTP GET: статика (index.html, viz.js, иконки, логотипы) и API (/api/state, /api/vu, /api/play, /api/call и т.д.).
        path = urllib.parse.urlsplit(self.path).path
        q = self._query()

        if path == "/viz.js":
            self._serve_file(os.path.join(BASE_DIR, "viz.js"), "application/javascript"); return
        if path.startswith("/icons/"):
            self._serve_safe("icons", path[len("/icons/"):], "application/javascript"); return
        if path.startswith("/logos/"):
            self._serve_safe("logos", path[len("/logos/"):], "image/svg+xml"); return
        if path == "/":
            if os.path.exists("/tmp/in_yt"):
                try: os.remove("/tmp/in_yt")
                except OSError: pass
            self._serve_file(os.path.join(BASE_DIR, "index.html"), "text/html; charset=utf-8"); return
        if path == "/api/vu":
            self.send_json({"v": vu_levels}); return
        if path == "/api/prefs":
            self.send_json(save_prefs_from_query(urllib.parse.urlsplit(self.path).query)); return
        if path == "/api/state":
            self.send_json(state_payload()); return
        if path == "/api/contacts":
            _load_contacts_if_changed()
            self.send_json({"contacts": CONTACTS}); return
        if path == "/api/play":
            try: idx = int(q.get("idx", ""))
            except ValueError: self.send_bad_request("idx must be an integer"); return
            if not (0 <= idx < len(STATIONS)): self.send_bad_request("idx out of range"); return
            play_station(idx)
            self.send_json(state_payload()); return
        if path == "/api/call":
            act = q.get("a", "")
            if not valid_call_action(act): self.send_bad_request("invalid call action"); return
            call_action(act)
            self.send_json(state_payload()); return
        if path == "/api/sync_contacts":
            subprocess.run(["python3", os.path.join(BASE_DIR, "sync_pbap.py")])
            refresh_contacts_cache()
            self.send_json(state_payload()); return
        if path == "/api/fav":
            name, num = q.get("name", "").strip(), q.get("num", "").strip()
            if not num: self.send_bad_request("num is required"); return
            favs = load_favs()
            if any(x["num"] == num for x in favs):
                favs = [x for x in favs if x["num"] != num]
            else:
                favs.append({"name": name or num, "num": num})
            atomic_write_json(FAV_PATH, favs)
            self.send_json(state_payload()); return
        if path == "/api/eq10":
            parts = q.get("g", "").split(",") if q.get("g") else []
            if len(parts) != 10: self.send_bad_request("g must contain exactly 10 comma-separated values"); return
            try: gains = [max(-12.0, min(12.0, float(x))) for x in parts]
            except ValueError: self.send_bad_request("g must contain only numbers"); return
            set_eq10(gains)
            self.send_json({"ok": True}); return
        if path == "/api/vol":
            try: v = float(q.get("v", ""))
            except ValueError: self.send_bad_request("v must be a number between 0.0 and 1.0"); return
            if not (0.0 <= v <= 1.0): self.send_bad_request("v must be between 0.0 and 1.0"); return
            # --limit 1.0 — жёсткий потолок громкости. Нет программного усиления выше 100 %, нет клиппинга/хрипа.
            subprocess.run(["wpctl", "set-volume", "--limit", "1.0", "@DEFAULT_AUDIO_SINK@", f"{v:.2f}"], stderr=subprocess.DEVNULL)
            self.send_json({"ok": True, "vol": v}); return
        if path == "/api/refresh":
            refresh_stations()
            self.send_json(state_payload()); return
        if path == "/api/sys":
            a = q.get("a", "")
            if a == "reboot": subprocess.Popen(["sudo", "/usr/bin/systemctl", "reboot", "-i"])
            elif a == "desktop": subprocess.Popen(["killall", "chromium"])
            else: self.send_bad_request("unknown sys action"); return
            self.send_json({"ok": True}); return
        if path == "/api/cmd":
            c = q.get("c", "")
            if c not in ("stop", "yt", "toggle", "next", "prev", "volup", "voldown"):
                self.send_bad_request("unknown command"); return
            run_cmd(c)
            self.send_json(state_payload()); return
        self.send_response(404); self._cors_headers(); self.end_headers()

socketserver.TCPServer.allow_reuse_address = True
with socketserver.ThreadingTCPServer((HOST, PORT), Handler) as h: h.serve_forever()
