import os
import re
import json
import torch
import fitz  # PyMuPDF
from flask import Flask, request, jsonify, render_template
from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024
app.config["UPLOAD_FOLDER"] = "uploads"

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

# ── Config ───────────────────────────────────────────────────────────────────
CONFIG_FILE = "model_config.json"

# Diganti: model tidak lagi disimpan lokal, tapi diambil langsung dari
# Hugging Face Model Hub. MODEL_DIR dihapus, diganti MODEL_NAME.
MODEL_NAME = "fikrialhashif17/edusummary-bart"

# model_config.json tetap dipakai untuk info panjang input/output
# dan info model di halaman web (tidak dipakai lagi untuk fallback model).
with open(CONFIG_FILE) as f:
    model_config = json.load(f)

MAX_INPUT_LENGTH  = model_config.get("max_input_length", 512)
MAX_TARGET_LENGTH = model_config.get("max_target_length", 128)

device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

# ── Load model fine-tuned dari Hugging Face Hub ──────────────────────────────
# Load dilakukan satu kali saat module diimport / app pertama dijalankan
# (Flask hanya mengeksekusi bagian ini sekali di proses utama, bukan per-request).
# Tidak ada mekanisme fallback lagi — jika load gagal, aplikasi akan error saat
# startup (fail-fast), sesuai kebutuhan deployment Render.
print("Loading tokenizer from Hugging Face...")
tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
print("Tokenizer loaded successfully.")

print("Loading model from Hugging Face...")
model = AutoModelForSeq2SeqLM.from_pretrained(MODEL_NAME)
print("Model loaded successfully.")

model.to(device)
model.eval()
print(f"Running on device: {device}")


# ── 1. Ekstraksi PDF (seluruh halaman, tanpa batas karakter) ─────────────────
def ekstrak_teks_pdf(path_pdf):
    dokumen = fitz.open(path_pdf)
    teks = ""
    for halaman in dokumen:
        teks += halaman.get_text()
    dokumen.close()
    teks = teks.strip()
    teks = re.sub(r"\s+", " ", teks)
    teks = re.sub(r"\s+([.,;:!?])", r"\1", teks)
    return teks


# ── 2. Extractive pre-filtering ──────────────────────────────────────────────
# Sebelum masuk ke BART, pilih kalimat-kalimat paling informatif dulu.
# Caranya: hitung skor tiap kalimat berdasarkan frekuensi kata penting
# (TF sederhana, tanpa library tambahan). Ini jauh lebih cepat dari BART
# dan memangkas teks panjang jadi hanya bagian yang paling penting.
def extractive_filter(teks, maks_karakter=4000):
    """
    Pilih kalimat-kalimat paling informatif dari teks menggunakan
    skor frekuensi kata (extractive). Output dibatasi maks_karakter
    supaya input ke BART tidak terlalu panjang.
    """
    # Jika teks sudah pendek, langsung kembalikan
    if len(teks) <= maks_karakter:
        return teks

    # Pecah jadi kalimat
    kalimat_list = re.split(r'(?<=[.!?])\s+', teks)
    kalimat_list = [k.strip() for k in kalimat_list if len(k.strip()) > 20]

    if not kalimat_list:
        return teks[:maks_karakter]

    # Hitung frekuensi kata (abaikan stopword pendek)
    stopwords = {'yang', 'dan', 'di', 'ke', 'dari', 'ini', 'itu', 'atau',
                 'pada', 'dengan', 'untuk', 'dalam', 'adalah', 'oleh',
                 'juga', 'tidak', 'akan', 'dapat', 'telah', 'sudah',
                 'ada', 'lebih', 'satu', 'serta', 'bahwa', 'karena',
                 'the', 'a', 'an', 'of', 'in', 'to', 'and', 'is',
                 'are', 'was', 'were', 'be', 'been', 'being', 'have',
                 'has', 'had', 'do', 'does', 'did', 'but', 'as', 'at',
                 'by', 'for', 'with', 'about', 'against', 'it', 'its'}

    semua_kata = re.findall(r'\b\w+\b', teks.lower())
    frekuensi = {}
    for kata in semua_kata:
        if kata not in stopwords and len(kata) > 3:
            frekuensi[kata] = frekuensi.get(kata, 0) + 1

    # Normalisasi frekuensi
    maks_freq = max(frekuensi.values()) if frekuensi else 1
    for kata in frekuensi:
        frekuensi[kata] /= maks_freq

    # Skor tiap kalimat = rata-rata skor kata di dalamnya
    skor_kalimat = []
    for kalimat in kalimat_list:
        kata_kalimat = re.findall(r'\b\w+\b', kalimat.lower())
        if not kata_kalimat:
            skor_kalimat.append(0)
            continue
        skor = sum(frekuensi.get(k, 0) for k in kata_kalimat) / len(kata_kalimat)
        skor_kalimat.append(skor)

    # Urutkan kalimat berdasarkan skor, ambil yang tertinggi
    # tapi pertahankan urutan asli supaya teks tetap koheren
    indexed = sorted(enumerate(skor_kalimat), key=lambda x: x[1], reverse=True)
    total = 0
    indeks_terpilih = set()
    for idx, _ in indexed:
        panjang = len(kalimat_list[idx])
        if total + panjang > maks_karakter:
            break
        indeks_terpilih.add(idx)
        total += panjang

    # Susun ulang sesuai urutan asli
    teks_terpilih = " ".join(
        kalimat_list[i] for i in sorted(indeks_terpilih)
    )

    return teks_terpilih if teks_terpilih else teks[:maks_karakter]


# ── 3. Chunking dengan overlap ───────────────────────────────────────────────
def split_into_chunks(teks, ukuran_chunk=1800, overlap=150):
    """
    Pecah teks menjadi chunk ~1800 karakter dengan overlap 150 karakter.
    1800 karakter ≈ 300 token, masih jauh di bawah batas 512 token BART
    sehingga model punya ruang untuk menghasilkan output 128 token
    tanpa terpotong.
    """
    chunks = []
    start = 0
    panjang = len(teks)

    while start < panjang:
        end = start + ukuran_chunk

        if end < panjang:
            # Potong di batas kalimat terdekat supaya tidak terpotong tengah kalimat
            batas = teks.rfind(". ", start, end)
            if batas != -1 and batas > start + ukuran_chunk // 2:
                end = batas + 1

        chunk = teks[start:end].strip()
        if len(chunk) > 80:
            chunks.append(chunk)

        start = end - overlap
        if start >= panjang:
            break

    return chunks


# ── 4. Ringkas satu chunk dengan model fine-tuned ────────────────────────────
def ringkas_satu_chunk(teks):
    inputs = tokenizer(
        teks,
        max_length=MAX_INPUT_LENGTH,
        truncation=True,
        return_tensors="pt",
    ).to(device)

    with torch.no_grad():
        output_ids = model.generate(
            **inputs,
            max_length=MAX_TARGET_LENGTH,
            min_length=20,
            num_beams=4,
            length_penalty=1.5,
            no_repeat_ngram_size=3,
            early_stopping=True,
        )

    hasil = tokenizer.decode(output_ids[0], skip_special_tokens=True).strip()
    return hasil


# ── 5. Pipeline utama ────────────────────────────────────────────────────────
def summarize_chunks(teks_lengkap):
    """
    Pipeline extractive + abstractive:
    1. Extractive pre-filtering — pilih kalimat paling penting (cepat, tanpa model)
    2. Chunking teks hasil filter dengan overlap
    3. Ringkas tiap chunk dengan BART fine-tuned
    4. Gabungkan semua ringkasan
    5. Recursive summarization jika hasil gabungan masih terlalu panjang
    """
    print(f"  Teks asli: {len(teks_lengkap)} karakter")

    # Step 1: extractive filter — pangkas teks panjang jadi ~4000 karakter terbaik
    teks_filter = extractive_filter(teks_lengkap, maks_karakter=4000)
    print(f"  Setelah extractive filter: {len(teks_filter)} karakter")

    # Step 2: chunking
    chunks = split_into_chunks(teks_filter, ukuran_chunk=1800, overlap=150)
    print(f"  Jumlah chunk: {len(chunks)}")

    if not chunks:
        return ""

    # Step 3: ringkas tiap chunk
    ringkasan_per_chunk = []
    for i, chunk in enumerate(chunks):
        print(f"  Chunk {i+1}/{len(chunks)} ({len(chunk)} karakter)...")
        hasil = ringkas_satu_chunk(chunk)
        if hasil:
            ringkasan_per_chunk.append(hasil)

    if not ringkasan_per_chunk:
        return ""

    # Step 4: gabungkan
    gabungan = " ".join(ringkasan_per_chunk)

    # Step 5: recursive summarization jika gabungan masih panjang
    if len(gabungan) > 2500:
        print("  Recursive summarization...")
        final = ringkas_satu_chunk(gabungan)
        return final if final else gabungan

    return gabungan


# ── Routes ───────────────────────────────────────────────────────────────────
@app.route("/")
def index():
    return render_template("index.html", model_config=model_config)


@app.route("/summarize", methods=["POST"])
def summarize():
    if "file" not in request.files:
        return jsonify({"status": "error", "pesan": "Tidak ada file yang dikirim."}), 400

    file = request.files["file"]
    if file.filename == "":
        return jsonify({"status": "error", "pesan": "Nama file kosong."}), 400

    if not file.filename.lower().endswith(".pdf"):
        return jsonify({"status": "error", "pesan": "Hanya file PDF yang didukung."}), 400

    filename = secure_filename(file.filename)
    filepath = os.path.join(app.config["UPLOAD_FOLDER"], filename)
    file.save(filepath)

    try:
        teks = ekstrak_teks_pdf(filepath)

        if len(teks.strip()) < 50:
            return jsonify({
                "status": "error",
                "pesan": "Teks tidak dapat diekstrak. Pastikan PDF bukan hasil scan gambar."
            }), 422

        print(f"Teks terekstrak: {len(teks)} karakter, {len(teks.split())} kata")

        ringkasan = summarize_chunks(teks)

        jumlah_kata_asli      = len(teks.split())
        jumlah_kata_ringkasan = len(ringkasan.split())
        rasio_kompresi = (
            round((1 - jumlah_kata_ringkasan / jumlah_kata_asli) * 100, 1)
            if jumlah_kata_asli > 0 else 0
        )

        return jsonify({
            "status": "berhasil",
            "ringkasan": ringkasan,
            "jumlah_karakter_asli": len(teks),
            "jumlah_kata_asli": jumlah_kata_asli,
            "jumlah_kata_ringkasan": jumlah_kata_ringkasan,
            "rasio_kompresi": rasio_kompresi,
        })

    except Exception as e:
        return jsonify({"status": "error", "pesan": str(e)}), 500

    finally:
        if os.path.exists(filepath):
            os.remove(filepath)


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)