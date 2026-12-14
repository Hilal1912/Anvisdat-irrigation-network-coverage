import random
import numpy as np
import pandas as pd
import pymysql
from sqlalchemy import create_engine, text

MYSQL_CONFIG = {
    "host": "localhost",
    "port": 3306,
    "user": "root",
    "password": "",
    "database": "irrigation_coverage_db",
}


def get_sqlalchemy_url() -> str:
    return (
        f"mysql+pymysql://{MYSQL_CONFIG['user']}:{MYSQL_CONFIG['password']}"
        f"@{MYSQL_CONFIG['host']}:{MYSQL_CONFIG['port']}/{MYSQL_CONFIG['database']}"
        f"?charset=utf8mb4"
    )


def create_database_and_tables():
    conn = pymysql.connect(
        host=MYSQL_CONFIG["host"],
        port=MYSQL_CONFIG["port"],
        user=MYSQL_CONFIG["user"],
        password=MYSQL_CONFIG["password"],
        charset="utf8mb4",
    )
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{MYSQL_CONFIG['database']}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
            )
        conn.commit()
    finally:
        conn.close()

    engine = create_engine(get_sqlalchemy_url())
    ddl_statements = [
        """
        CREATE TABLE IF NOT EXISTS wilayah (
            id_wilayah INT AUTO_INCREMENT PRIMARY KEY,
            kode_wilayah VARCHAR(20) UNIQUE NOT NULL,
            nama_wilayah VARCHAR(100) NOT NULL,
            kecamatan VARCHAR(100) NOT NULL,
            lat_pusat DOUBLE NOT NULL,
            lon_pusat DOUBLE NOT NULL
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS jaringan_irigasi (
            id_jaringan INT AUTO_INCREMENT PRIMARY KEY,
            kode_saluran VARCHAR(30) UNIQUE NOT NULL,
            nama_saluran VARCHAR(120) NOT NULL,
            id_wilayah INT NOT NULL,
            jenis_saluran ENUM('Primer', 'Sekunder', 'Tersier') NOT NULL,
            kondisi ENUM('Baik', 'Rusak Ringan', 'Rusak Berat') NOT NULL,
            wkt_line LONGTEXT NOT NULL,
            panjang_km DOUBLE NOT NULL,
            FOREIGN KEY (id_wilayah) REFERENCES wilayah(id_wilayah)
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS polygon_sawah (
            id_sawah INT AUTO_INCREMENT PRIMARY KEY,
            kode_blok VARCHAR(30) UNIQUE NOT NULL,
            id_wilayah INT NOT NULL,
            tipe_tanah VARCHAR(60) NOT NULL,
            wkt_polygon LONGTEXT NOT NULL,
            luas_ha DOUBLE NOT NULL,
            FOREIGN KEY (id_wilayah) REFERENCES wilayah(id_wilayah)
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS debit_air (
            id_debit INT AUTO_INCREMENT PRIMARY KEY,
            kode_pos VARCHAR(30) NOT NULL,
            id_wilayah INT NOT NULL,
            id_jaringan INT NULL,
            tanggal_ukur DATE NOT NULL,
            debit_lps DOUBLE NOT NULL,
            lat DOUBLE NOT NULL,
            lon DOUBLE NOT NULL,
            FOREIGN KEY (id_wilayah) REFERENCES wilayah(id_wilayah),
            FOREIGN KEY (id_jaringan) REFERENCES jaringan_irigasi(id_jaringan)
        );
        """,
    ]

    with engine.begin() as conn:
        for ddl in ddl_statements:
            conn.execute(text(ddl))
    return engine


def seed_sample_data(engine, n_sawah: int = 240, n_debit: int = 560, n_jaringan: int = 90):
    rng = np.random.default_rng(42)
    random.seed(42)

    wilayah_rows = [
        ("W01", "Talun", "Kec. Talun", -6.768, 108.532),
        ("W02", "Kesambi", "Kec. Kesambi", -6.742, 108.550),
        ("W03", "Klangenan", "Kec. Klangenan", -6.735, 108.395),
        ("W04", "Arjawinangun", "Kec. Arjawinangun", -6.655, 108.408),
        ("W05", "Losari", "Kec. Losari", -6.842, 108.812),
        ("W06", "Waled", "Kec. Waled", -6.925, 108.718),
    ]

    with engine.begin() as conn:
        existing_w = conn.execute(text("SELECT COUNT(*) FROM wilayah")).scalar()
        if existing_w == 0:
            conn.execute(
                text(
                    """
                    INSERT INTO wilayah (kode_wilayah, nama_wilayah, kecamatan, lat_pusat, lon_pusat)
                    VALUES (:kode_wilayah, :nama_wilayah, :kecamatan, :lat_pusat, :lon_pusat)
                    """
                ),
                [
                    {
                        "kode_wilayah": r[0],
                        "nama_wilayah": r[1],
                        "kecamatan": r[2],
                        "lat_pusat": r[3],
                        "lon_pusat": r[4],
                    }
                    for r in wilayah_rows
                ],
            )

        w_df = pd.read_sql("SELECT id_wilayah, nama_wilayah, lat_pusat, lon_pusat FROM wilayah", conn)

        if conn.execute(text("SELECT COUNT(*) FROM jaringan_irigasi")).scalar() == 0:
            jaringan_records = []
            weights_w = [0.22, 0.16, 0.20, 0.20, 0.12, 0.10]
            for i in range(1, n_jaringan + 1):
                w = w_df.sample(1, weights=weights_w, random_state=int(rng.integers(0, 100000))).iloc[0]
                lat0 = float(w["lat_pusat"]) + float(rng.uniform(-0.025, 0.025))
                lon0 = float(w["lon_pusat"]) + float(rng.uniform(-0.025, 0.025))
                lat1 = lat0 + float(rng.uniform(-0.015, 0.015))
                lon1 = lon0 + float(rng.uniform(0.008, 0.022))
                wkt = f"LINESTRING ({lon0:.6f} {lat0:.6f}, {(lon0+lon1)/2:.6f} {(lat0+lat1)/2 + 0.003:.6f}, {lon1:.6f} {lat1:.6f})"
                panjang_km = round(float(rng.uniform(0.8, 4.5)), 2)
                jaringan_records.append(
                    {
                        "kode_saluran": f"SAL-{i:04d}",
                        "nama_saluran": f"Saluran {w['nama_wilayah']} #{i}",
                        "id_wilayah": int(w["id_wilayah"]),
                        "jenis_saluran": random.choice(["Primer", "Sekunder", "Tersier"]),
                        "kondisi": random.choices(["Baik", "Rusak Ringan", "Rusak Berat"], weights=[0.6, 0.25, 0.15])[0],
                        "wkt_line": wkt,
                        "panjang_km": panjang_km,
                    }
                )
            conn.execute(
                text(
                    """
                    INSERT INTO jaringan_irigasi
                    (kode_saluran, nama_saluran, id_wilayah, jenis_saluran, kondisi, wkt_line, panjang_km)
                    VALUES (:kode_saluran, :nama_saluran, :id_wilayah, :jenis_saluran, :kondisi, :wkt_line, :panjang_km)
                    """
                ),
                jaringan_records,
            )

        j_df = pd.read_sql("SELECT id_jaringan, id_wilayah FROM jaringan_irigasi", conn)

        if conn.execute(text("SELECT COUNT(*) FROM polygon_sawah")).scalar() == 0:
            sawah_records = []
            for i in range(1, n_sawah + 1):
                w = w_df.sample(1, random_state=int(rng.integers(0, 100000))).iloc[0]
                cx = float(w["lon_pusat"]) + float(rng.uniform(-0.022, 0.022))
                cy = float(w["lat_pusat"]) + float(rng.uniform(-0.022, 0.022))
                dx = float(rng.uniform(0.0025, 0.0055))
                dy = float(rng.uniform(0.0020, 0.0045))
                coords = [
                    (cx - dx, cy - dy),
                    (cx + dx, cy - dy),
                    (cx + dx, cy + dy),
                    (cx - dx, cy + dy),
                    (cx - dx, cy - dy),
                ]
                wkt_poly = "POLYGON ((" + ", ".join(f"{x:.6f} {y:.6f}" for x, y in coords) + "))"
                luas_ha = round(float(rng.uniform(1.5, 9.5)), 2)
                sawah_records.append(
                    {
                        "kode_blok": f"SWH-{i:04d}",
                        "id_wilayah": int(w["id_wilayah"]),
                        "tipe_tanah": random.choice(["Aluvial", "Grumosol", "Litosol", "Regosol"]),
                        "wkt_polygon": wkt_poly,
                        "luas_ha": luas_ha,
                    }
                )
            conn.execute(
                text(
                    """
                    INSERT INTO polygon_sawah
                    (kode_blok, id_wilayah, tipe_tanah, wkt_polygon, luas_ha)
                    VALUES (:kode_blok, :id_wilayah, :tipe_tanah, :wkt_polygon, :luas_ha)
                    """
                ),
                sawah_records,
            )

        if conn.execute(text("SELECT COUNT(*) FROM debit_air")).scalar() == 0:
            debit_records = []
            base_dates = pd.date_range("2025-01-01", periods=120, freq="D")
            for i in range(1, n_debit + 1):
                w = w_df.sample(1, random_state=int(rng.integers(0, 100000))).iloc[0]
                w_j = j_df[j_df["id_wilayah"] == w["id_wilayah"]]
                id_jar = int(w_j.sample(1, random_state=int(rng.integers(0, 100000))).iloc[0]["id_jaringan"]) if len(w_j) > 0 else None
                mean_debit = 45.0 if w["nama_wilayah"] in ("Waled", "Losari") else 115.0
                debit_val = max(5.0, round(float(rng.normal(mean_debit, 28.0)), 2))
                lat = float(w["lat_pusat"]) + float(rng.uniform(-0.02, 0.02))
                lon = float(w["lon_pusat"]) + float(rng.uniform(-0.02, 0.02))
                tgl = str(pd.Timestamp(random.choice(base_dates)).date())
                debit_records.append(
                    {
                        "kode_pos": f"POS-{(i % 25) + 1:02d}",
                        "id_wilayah": int(w["id_wilayah"]),
                        "id_jaringan": id_jar,
                        "tanggal_ukur": tgl,
                        "debit_lps": debit_val,
                        "lat": round(lat, 6),
                        "lon": round(lon, 6),
                    }
                )
            conn.execute(
                text(
                    """
                    INSERT INTO debit_air
                    (kode_pos, id_wilayah, id_jaringan, tanggal_ukur, debit_lps, lat, lon)
                    VALUES (:kode_pos, :id_wilayah, :id_jaringan, :tanggal_ukur, :debit_lps, :lat, :lon)
                    """
                ),
                debit_records,
            )


if __name__ == "__main__":
    eng = create_database_and_tables()
    seed_sample_data(eng)
    print("Database MySQL & data (>= 500 observasi) berhasil disiapkan.")