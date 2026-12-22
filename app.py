from flask import Flask, request, jsonify, render_template
# render_template : menampilkan file HTML dari folder templates

app = Flask(__name__)

# Penyimpanan pembacaan terakhir (di memori, hilang saat server mati)
data_terakhir = {"suhu": None, "lembab": None}


# Halaman utama: menampilkan index.html di browser
@app.route("/")
def beranda():
    return render_template("index.html")


# Menerima data dari ESP32 (POST)
@app.route("/data", methods=["POST"])
def terima_data():
    kiriman = request.get_json()        # ambil data JSON yang dikirim
    if not kiriman:                     # kalau kosong atau rusak, tolak
        return jsonify({"status": "error", "message": "Data tidak valid"}), 400
    data_terakhir.update(kiriman)       # gabungkan ke data lama
    return jsonify({"status": "ok"})    # balasan: data diterima


# Melihat data terakhir (GET), dipakai browser dan JavaScript
@app.route("/data", methods=["GET"])
def lihat_data():
    return jsonify(data_terakhir)


# Menjalankan server (selalu paling bawah)
if __name__ == "__main__":
    # 0.0.0.0 : bisa diakses perangkat lain di WiFi yang sama
    # debug=True : otomatis muat ulang saat file disimpan
    app.run(host="0.0.0.0", debug=True)