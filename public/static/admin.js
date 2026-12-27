// Tambahan dashboard: tema, login admin, pengaturan batas, menu titik tiga.
// Dimuat SETELAH skrip utama di index.html (memakai pengaturan, pasangGauge, grafik).
(function () {
  var html = document.documentElement;

  // ---------- Tema gelap / terang ----------
  function setTema(t) {
    html.dataset.tema = t;
    try { localStorage.setItem("tema", t); } catch (e) {}
    var tombol = document.getElementById("tombolTema");
    if (tombol) { tombol.textContent = (t === "gelap") ? "Ganti ke tema terang" : "Ganti ke tema gelap"; }
    if (typeof grafik !== "undefined") {
      var teks = (t === "gelap") ? "#A3AFC4" : "#475569";
      var garis = (t === "gelap") ? "rgba(255,255,255,0.08)" : "rgba(15,23,42,0.10)";
      grafik.options.scales.x.ticks = { color: teks };
      grafik.options.scales.y.ticks = { color: teks };
      grafik.options.scales.y.grid.color = garis;
      grafik.options.plugins.legend.labels.color = teks;
      grafik.update();
    }
  }

  // ---------- Bagian di menu samping ----------
  var sisi = document.querySelector(".sisi");
  var blok = document.createElement("div");
  blok.innerHTML =
    '<h2>Tampilan</h2><button type="button" class="tombol-notif" id="tombolTema"></button>' +
    '<h2 style="margin-top:18px">Akun</h2><div id="areaAdmin"></div>';
  sisi.appendChild(blok);

  var tema = "gelap";
  try { tema = localStorage.getItem("tema") || "gelap"; } catch (e) {}
  setTema(tema);
  document.getElementById("tombolTema").addEventListener("click", function () {
    setTema(html.dataset.tema === "gelap" ? "terang" : "gelap");
  });

  // ---------- Terapkan batas dari server ----------
  var ST = {};
  function terapkan(s) {
    ST = s;
    pengaturan.suhu.batas = s.suhu_batas;
    pengaturan.suhu.bahaya = s.suhu_bahaya;
    pengaturan.lembab.batas = s.lembab_batas;
    pengaturan.lembab.bahaya = s.lembab_bahaya;
    pasangGauge();
  }
  fetch("/api/pengaturan").then(function (r) { return r.json(); }).then(terapkan);

  // ---------- Jendela pengaturan (hanya admin) ----------
  function baris(label, nama) {
    return '<label>' + label + '<input type="number" step="0.1" name="' + nama + '" required></label>';
  }
  var dlg = document.createElement("dialog");
  dlg.innerHTML =
    '<form id="formSetelan"><h2>Batas alarm</h2>' +
    '<p class="petunjuk">Peringatan muncul di atas batas, bahaya di atas nilai bahaya. Nilai bahaya harus lebih besar dari batas.</p>' +
    baris("Suhu: batas peringatan (°C)", "suhu_batas") + baris("Suhu: batas bahaya (°C)", "suhu_bahaya") +
    baris("Kelembapan: batas peringatan (%)", "lembab_batas") + baris("Kelembapan: batas bahaya (%)", "lembab_bahaya") +
    '<label class="centang"><input type="checkbox" name="wa_aktif"> Kirim peringatan ke WhatsApp</label>' +
    '<label>Nomor WhatsApp tujuan<input type="tel" name="wa_nomor" placeholder="6281234567890"></label>' +
    '<p class="galat" role="alert" id="galatSetelan"></p>' +
    '<div class="aksi"><button type="button" id="ujiWa">Tes WhatsApp</button><button type="button" id="batalSetelan">Batal</button><button type="submit">Simpan</button></div></form>';
  document.body.appendChild(dlg);

  var form = document.getElementById("formSetelan");
  var galat = document.getElementById("galatSetelan");
  document.getElementById("batalSetelan").addEventListener("click", function () { dlg.close(); });
  document.getElementById("ujiWa").addEventListener("click", function () {
    galat.textContent = "Mengirim pesan uji (simpan dulu kalau baru mengisi nomor)...";
    fetch("/api/wa-uji", { method: "POST" })
      .then(function (r) { return r.json(); })
      .then(function (h) { galat.textContent = h.pesan || "Selesai."; })
      .catch(function () { galat.textContent = "Server tidak terjangkau."; });
  });

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var data = {};
    ["suhu_batas", "suhu_bahaya", "lembab_batas", "lembab_bahaya"].forEach(function (k) {
      data[k] = form.elements[k].value;
    });
    data.wa_aktif = form.elements.wa_aktif.checked;
    data.wa_nomor = form.elements.wa_nomor.value;
    fetch("/api/pengaturan", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data)
    })
    .then(function (r) { return r.json().then(function (j) { return { ok: r.ok, j: j }; }); })
    .then(function (h) {
      if (h.ok) { terapkan(h.j); dlg.close(); }
      else { galat.textContent = h.j.pesan || "Gagal menyimpan."; }
    })
    .catch(function () { galat.textContent = "Server tidak terjangkau."; });
  });

  function bukaSetelan() {
    form.elements.suhu_batas.value = pengaturan.suhu.batas;
    form.elements.suhu_bahaya.value = pengaturan.suhu.bahaya;
    form.elements.lembab_batas.value = pengaturan.lembab.batas;
    form.elements.lembab_bahaya.value = pengaturan.lembab.bahaya;
    form.elements.wa_aktif.checked = !!ST.wa_aktif;
    form.elements.wa_nomor.value = ST.wa_nomor || "";
    galat.textContent = "";
    dlg.showModal();
  }

  // ---------- Tombol masuk / keluar ----------
  fetch("/api/saya").then(function (r) { return r.json(); }).then(function (s) {
    var area = document.getElementById("areaAdmin");
    if (s.admin) {
      area.innerHTML = '<button type="button" class="tombol-notif" id="tombolSetelan">Pengaturan batas alarm</button>' +
                       '<a class="tautan-admin" href="/logout"></a>';
      area.querySelector("a").textContent = "Keluar (" + s.user + ")";
      document.getElementById("tombolSetelan").addEventListener("click", bukaSetelan);
    } else {
      area.innerHTML = '<a class="tautan-admin" href="/logout"></a>';
      area.querySelector("a").textContent = "Keluar (" + s.user + ")";
    }
  });

  // ---------- Menu titik tiga di tiap kartu ----------
  document.querySelectorAll(".kartu[data-kartu]").forEach(function (kartu) {
    var nama = kartu.dataset.kartu;
    var tombol = document.createElement("button");
    tombol.type = "button"; tombol.className = "titik3";
    tombol.setAttribute("aria-label", "Menu kartu"); tombol.textContent = "⋯";

    var menu = document.createElement("div");
    menu.className = "menu-kartu"; menu.hidden = true;
    var sembunyi = document.createElement("button");
    sembunyi.type = "button"; sembunyi.textContent = "Sembunyikan kartu";
    menu.appendChild(sembunyi);

    tombol.addEventListener("click", function (e) {
      e.stopPropagation();
      var buka = menu.hidden;
      document.querySelectorAll(".menu-kartu").forEach(function (m) { m.hidden = true; });
      menu.hidden = !buka;
    });
    sembunyi.addEventListener("click", function () {
      menu.hidden = true;
      var kotak = document.querySelector('[data-sakelar="' + nama + '"]');   // sakelar di menu samping
      if (kotak) { kotak.checked = false; kotak.dispatchEvent(new Event("change")); }
    });
    kartu.appendChild(tombol); kartu.appendChild(menu);
  });
  document.addEventListener("click", function () {
    document.querySelectorAll(".menu-kartu").forEach(function (m) { m.hidden = true; });
  });
})();
