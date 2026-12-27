// Gateway WhatsApp pribadi: menerima perintah kirim dari Flask, meneruskannya lewat WhatsApp Web.
// Jalankan:  node gateway.js   (scan QR sekali saja, sesi tersimpan di folder "sesi")
const express = require("express");
const { Client, LocalAuth } = require("whatsapp-web.js");
const qrcode = require("qrcode-terminal");

const KUNCI = process.env.WA_KUNCI || "kunci-lokal";   // harus sama dengan WA_KUNCI di Flask
const PORT = 3001;
let siap = false;

const client = new Client({
  authStrategy: new LocalAuth({ dataPath: "./sesi" }),
  puppeteer: { headless: true }
});

client.on("qr", function (qr) {
  console.log("Scan QR ini: WhatsApp > Perangkat tertaut > Tautkan perangkat");
  qrcode.generate(qr, { small: true });
});
client.on("ready", function () { siap = true; console.log("WhatsApp siap."); });
client.on("disconnected", function (alasan) { siap = false; console.log("Terputus:", alasan); });
client.initialize();

const app = express();
app.use(express.json());

app.get("/status", function (req, res) { res.json({ siap: siap }); });

app.post("/kirim", async function (req, res) {
  if (req.get("X-Kunci") !== KUNCI) { return res.status(401).json({ pesan: "Kunci gateway salah." }); }
  if (!siap) { return res.status(503).json({ pesan: "WhatsApp belum siap. Scan QR di jendela gateway dulu." }); }

  const nomor = String(req.body.nomor || "").replace(/\D/g, "");
  const pesan = String(req.body.pesan || "").slice(0, 1000);
  if (nomor.length < 8 || !pesan) { return res.status(400).json({ pesan: "Nomor atau pesan tidak valid." }); }

  try {
    const id = await client.getNumberId(nomor);
    if (!id) { return res.status(404).json({ pesan: "Nomor tidak terdaftar di WhatsApp." }); }
    await client.sendMessage(id._serialized, pesan);
    res.json({ status: "terkirim" });
  } catch (e) {
    res.status(500).json({ pesan: String(e.message || e) });
  }
});

// Hanya menerima dari komputer ini sendiri (127.0.0.1)
app.listen(PORT, "127.0.0.1", function () { console.log("Gateway aktif di http://127.0.0.1:" + PORT); });
