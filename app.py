import os, json, hmac, secrets, time, threading, urllib.request, urllib.error, urllib.parse
from datetime import datetime, timezone, timedelta
from functools import wraps
from flask import Flask, request, jsonify, render_template, session, redirect

app = Flask(__name__)
# Kunci sesi login. Saat online, isi lewat variabel lingkungan SECRET_KEY agar login stabil.
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(16)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

# Akun admin. Password TIDAK ditulis di kode: isi lewat variabel lingkungan ADMIN_PASSWORD.
# Kalau kosong, login admin dinonaktifkan. ADMIN_USER boleh diganti lewat variabel lingkungan.
ADMIN_USER = os.environ.get("ADMIN_USER", "")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")

# Pengguna biasa (hanya boleh melihat): variabel PENGGUNA berisi "budi:sandi1,siti:sandi2"
# Admin (ADMIN_USER) boleh mengubah pengaturan. Sandi tidak boleh memuat tanda : atau ,
def muat_akun():
    akun = {}
    if ADMIN_PASSWORD:
        akun[ADMIN_USER] = (ADMIN_PASSWORD, True)          # (sandi, admin?)
    for item in os.environ.get("PENGGUNA", "").split(","):
        nama, _, sandi = item.strip().partition(":")
        if nama and sandi and nama not in akun:
            akun[nama] = (sandi, False)
    return akun

AKUN = muat_akun()

# Kunci perangkat: kalau diisi, ESP32 wajib mengirim header X-Kunci saat mengirim data
KUNCI_PERANGKAT = os.environ.get("KUNCI_PERANGKAT", "")

GAGAL = {}                         # catatan percobaan login gagal per alamat IP

WIB = timezone(timedelta(hours=7))
batasRiwayat = 20
FILE_SETELAN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pengaturan.json")
BATAS_MAKS = {"suhu": 50, "lembab": 100}   # ujung kanan gauge

data_terakhir = {"suhu": None, "lembab": None}
riwayat = []
setelan = {"suhu_batas": 30, "suhu_bahaya": 35, "lembab_batas": 60, "lembab_bahaya": 80,
           "wa_aktif": False, "wa_nomor": ""}

# Alamat gateway WhatsApp (gateway.js) dan kunci bersama
WA_URL = os.environ.get("WA_URL", "http://127.0.0.1:3001/kirim")
WA_KUNCI = os.environ.get("WA_KUNCI", "kunci-lokal")
# Fonnte: kalau FONNTE_TOKEN diisi (variabel lingkungan), pesan dikirim lewat Fonnte, bukan gateway.js
FONNTE_TOKEN = os.environ.get("FONNTE_TOKEN", "")
FONNTE_URL = "https://api.fonnte.com/send"
JEDA_WA = 60                       # detik, jarak minimal antar pesan otomatis
kondisi_lalu = {"level": "normal", "kirim": 0}

# Muat pengaturan tersimpan (kalau ada)
try:
    with open(FILE_SETELAN) as f:
        setelan.update(json.load(f))
except (OSError, ValueError):
    pass


def cek_setelan(data):
    """Periksa kiriman pengaturan. Mengembalikan (hasil, pesan_galat)."""
    hasil = {}
    for kunci in ("suhu", "lembab"):
        try:
            batas = float(data[kunci + "_batas"])
            bahaya = float(data[kunci + "_bahaya"])
        except (KeyError, TypeError, ValueError):
            return None, "Isi semua kolom dengan angka."
        if not (0 < batas < bahaya <= BATAS_MAKS[kunci]):
            return None, "Batas " + kunci + " harus lebih kecil dari bahaya, dan bahaya maksimal " + str(BATAS_MAKS[kunci]) + "."
        hasil[kunci + "_batas"] = batas
        hasil[kunci + "_bahaya"] = bahaya

    # WhatsApp: nomor internasional tanpa +, awalan 0 diganti 62
    aktif = data.get("wa_aktif") in (True, "true", "on", 1)
    nomor = "".join(c for c in str(data.get("wa_nomor", "")) if c.isdigit())
    if nomor.startswith("0"):
        nomor = "62" + nomor[1:]
    if aktif and not (8 <= len(nomor) <= 15):
        return None, "Nomor WhatsApp harus 8-15 angka, contoh 6281234567890."
    hasil["wa_aktif"] = aktif
    hasil["wa_nomor"] = nomor
    return hasil, None


def khusus_admin(fungsi):
    @wraps(fungsi)
    def bungkus(*a, **k):
        if not session.get("admin"):
            return jsonify({"pesan": "Perlu masuk sebagai admin."}), 401
        return fungsi(*a, **k)
    return bungkus


# ---------- WhatsApp ----------
def _kirim_fonnte(pesan):
    data = urllib.parse.urlencode({"target": setelan["wa_nomor"], "message": pesan}).encode()
    req = urllib.request.Request(FONNTE_URL, data=data, method="POST",
                                 headers={"Authorization": FONNTE_TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            hasil = json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return False, "Fonnte menolak (kode " + str(e.code) + "). Periksa token."
    except Exception:
        return False, "Fonnte tidak terjangkau. Periksa koneksi internet."
    if hasil.get("status") in (False, "false"):
        return False, str(hasil.get("reason") or "Fonnte menolak pesan.")
    return True, "Pesan dikirim lewat Fonnte."


def _kirim_wa_sekarang(pesan):
    if not setelan["wa_nomor"]:
        return False, "Nomor WhatsApp belum diisi dan disimpan."
    if FONNTE_TOKEN:
        return _kirim_fonnte(pesan)
    body = json.dumps({"nomor": setelan["wa_nomor"], "pesan": pesan}).encode()
    req = urllib.request.Request(WA_URL, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "X-Kunci": WA_KUNCI})
    try:
        with urllib.request.urlopen(req, timeout=8):
            return True, "Pesan terkirim."
    except urllib.error.HTTPError as e:
        try:
            return False, json.loads(e.read()).get("pesan", "Gateway menolak.")
        except Exception:
            return False, "Gateway menolak (kode " + str(e.code) + ")."
    except Exception:
        return False, "Gateway WhatsApp tidak terjangkau. Pastikan gateway.js berjalan."


def level_nilai(nilai, batas, bahaya):
    if nilai is None:
        return "normal"
    if nilai > bahaya:
        return "bahaya"
    if nilai > batas:
        return "waspada"
    return "normal"


def periksa_dan_kabari():
    """Kirim WhatsApp hanya saat kondisi BERUBAH, dengan jeda minimal."""
    ls = level_nilai(data_terakhir["suhu"], setelan["suhu_batas"], setelan["suhu_bahaya"])
    ll = level_nilai(data_terakhir["lembab"], setelan["lembab_batas"], setelan["lembab_bahaya"])
    gab = "bahaya" if "bahaya" in (ls, ll) else ("waspada" if "waspada" in (ls, ll) else "normal")
    lalu = kondisi_lalu["level"]
    if gab == lalu:
        return
    kondisi_lalu["level"] = gab
    if not (setelan["wa_aktif"] and setelan["wa_nomor"]):
        return
    if time.time() - kondisi_lalu["kirim"] < JEDA_WA:
        return
    ringkas = "Suhu " + str(data_terakhir["suhu"]) + " C, kelembapan " + str(data_terakhir["lembab"]) + " %"
    if gab != "normal":
        pesan = ("[BAHAYA] " if gab == "bahaya" else "[PERINGATAN] ") + ringkas
    elif lalu != "normal":
        pesan = "[NORMAL] " + ringkas + ", sudah kembali normal."
    else:
        return
    kondisi_lalu["kirim"] = time.time()
    threading.Thread(target=_kirim_wa_sekarang, args=(pesan,), daemon=True).start()


@app.route("/api/wa-uji", methods=["POST"])
@khusus_admin
def uji_wa():
    ok, info = _kirim_wa_sekarang("Tes dari dashboard ESP32 Monitor: WhatsApp tersambung.")
    return jsonify({"pesan": info}), (200 if ok else 502)


@app.route("/")
def beranda():
    return render_template("index.html")


# ---------- Semua halaman wajib login, kecuali yang terdaftar di sini ----------
TERBUKA = {"login", "logout", "static", "terima_data"}    # terima_data = kiriman ESP32


@app.before_request
def wajib_login():
    if request.endpoint in TERBUKA or session.get("user"):
        return None
    if request.path == "/":
        return redirect("/login")
    return jsonify({"pesan": "Perlu masuk."}), 401


def ip_klien():
    return request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip()


def terlalu_banyak():
    jumlah, mulai = GAGAL.get(ip_klien(), [0, 0])
    return time.time() - mulai <= 300 and jumlah >= 5      # 5 gagal dalam 5 menit


def catat_gagal():
    jumlah, mulai = GAGAL.get(ip_klien(), [0, 0])
    if time.time() - mulai > 300:
        jumlah, mulai = 0, time.time()
    GAGAL[ip_klien()] = [jumlah + 1, mulai]


# ---------- Login ----------
@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user"):
        return redirect("/")
    galat = ""
    kode = 200
    if not AKUN:
        galat = "Login belum diatur: variabel ADMIN_PASSWORD kosong."
    elif request.method == "POST":
        if terlalu_banyak():
            galat, kode = "Terlalu banyak percobaan gagal. Coba lagi beberapa menit lagi.", 429
        else:
            u = request.form.get("username", "")
            p = request.form.get("password", "")
            data = AKUN.get(u)
            sandi = data[0] if data else ""
            cocok = hmac.compare_digest(p.encode(), sandi.encode())
            if data and cocok:
                GAGAL.pop(ip_klien(), None)
                session.clear()
                session["user"] = u
                session["admin"] = data[1]
                return redirect("/")
            catat_gagal()
            galat = "Username atau password salah."
    return render_template("login.html", galat=galat), kode


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


@app.route("/api/saya")
def saya():
    return jsonify({"admin": bool(session.get("admin")), "user": session.get("user", "")})


# ---------- Pengaturan batas ----------
@app.route("/api/pengaturan")
def lihat_setelan():
    publik = {k: v for k, v in setelan.items() if not k.startswith("wa_")}
    if session.get("admin"):
        return jsonify(setelan)        # admin melihat semuanya
    return jsonify(publik)             # pengunjung tidak melihat nomor WhatsApp


@app.route("/api/pengaturan", methods=["POST"])
@khusus_admin                          # hanya admin yang boleh mengubah
def ubah_setelan():
    hasil, galat = cek_setelan(request.get_json(silent=True) or {})
    if galat:
        return jsonify({"pesan": galat}), 400
    setelan.update(hasil)
    try:
        with open(FILE_SETELAN, "w") as f:
            json.dump(setelan, f)
    except OSError:
        pass                           # hosting tanpa penyimpanan file: tetap di memori
    return jsonify(setelan)


# ---------- Data sensor ----------
@app.route("/data", methods=["POST"])
def terima_data():
    if KUNCI_PERANGKAT and not hmac.compare_digest(request.headers.get("X-Kunci", "").encode(), KUNCI_PERANGKAT.encode()):
        return jsonify({"status": "error", "message": "Kunci perangkat salah"}), 401
    kiriman = request.get_json(silent=True)
    if not kiriman:
        return jsonify({"status": "error", "message": "Data tidak valid"}), 400
    data_terakhir.update(kiriman)
    riwayat.append({
        "waktu": datetime.now(WIB).strftime("%H:%M:%S"),
        "suhu": data_terakhir["suhu"],
        "lembab": data_terakhir["lembab"],
    })
    if len(riwayat) > batasRiwayat:
        riwayat.pop(0)
    periksa_dan_kabari()
    return jsonify({"status": "ok"})


@app.route("/data", methods=["GET"])
def lihat_data():
    return jsonify(data_terakhir)


@app.route("/riwayat")
def lihat_riwayat():
    return jsonify(riwayat[::-1])


if __name__ == "__main__":
    app.run(host="0.0.0.0", debug=True)
