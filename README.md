# Irrigation Network Coverage Analysis (`uas-anvisdat-irrigation-coverage`)

Aplikasi web **UAS Analisis dan Visualisasi Data (Anvisdat)** berbasis **Flask**, **MySQL**, **GeoPandas**, dan **Plotly** untuk menganalisis cakupan jaringan irigasi terhadap poligon sawah dan observasi debit air secara spasial.

## Ringkasan Proyek
- **Topik:** Irrigation Network Coverage Analysis
- **Target Data:** $\ge$ 500 objek/observasi lintas tabel (`wilayah`, `jaringan_irigasi`, `polygon_sawah`, `debit_air`)
- **Analisis Geospasial:**
  - Pembersihan data & validasi geometri (`make_valid`, penghapusan duplikat, penyaringan nilai tidak valid)
  - Normalisasi CRS: `EPSG:4326` (koordinat geografis untuk peta web) dan `EPSG:32749` / UTM Zone 49S (satuan meter untuk perhitungan panjang dan luas akurat)
  - Buffer jaringan irigasi (`buffer(radius_m)`) dan *overlay* sawah **tanpa hitung ganda** menggunakan `unary_union` sebelum `intersection`
- **Tiga KPI Utama:**
  1. **Panjang Jaringan Irigasi (km)**
  2. **Luas Sawah Tercakup (ha)**
  3. **Persentase Cakupan (%)**
- **Lima Visualisasi Plotly:**
  1. `line_map` — Sebaran jalur jaringan irigasi
  2. `choropleth_map` — Persentase cakupan irigasi per wilayah (%)
  3. `scatter_map` — Sebaran titik observasi debit air (L/s)
  4. `bar` — Persentase cakupan sawah per wilayah (terendah ke tertinggi)
  5. `box` — Distribusi debit air (L/s) per wilayah
- **Pertanyaan Analisis & Evaluasi:** Mengidentifikasi wilayah dengan cakupan irigasi rendah, serta menyajikan analisis **pola**, **potensi bias**, dan **rekomendasi**.
- **Ekspor Hasil:** Unduh ringkasan metrik (`.csv`) dan geometri area sawah tercakup (`.geojson`) ke folder `exports/`.

## Struktur Folder
```text
irrigation_coverage_app/
├── app.py                  # Aplikasi utama Flask, visualisasi Plotly, insight & ekspor
├── db_setup.py             # Pembuatan database/tabel MySQL & seeding data (>= 500 record)
├── geo_analysis.py         # Pembersihan data, normalisasi CRS, analisis buffer/overlay & ekspor
├── requirements.txt        # Daftar dependensi Python
├── templates/
│   └── dashboard.html      # Tampilan dashboard interaktif (filter, KPI, 5 grafik, insight, tabel)
└── exports/                # Hasil ekspor CSV & GeoJSON (dibuat saat ekspor)
