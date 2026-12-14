from pathlib import Path
import geopandas as gpd
import pandas as pd
from shapely import wkt
from shapely.ops import unary_union
from shapely.validation import make_valid
from sqlalchemy import text

CRS_GEO = "EPSG:4326"      # Koordinat geografis lat/lon untuk Plotly map
CRS_PROJ = "EPSG:32749"    # UTM Zone 49S (satuan meter) untuk hitung panjang & luas akurat

EXPORT_DIR = Path("exports")
EXPORT_DIR.mkdir(exist_ok=True)


def _safe_geom(wkt_str):
    if not isinstance(wkt_str, str) or not wkt_str.strip():
        return None
    try:
        geom = wkt.loads(wkt_str)
        if geom is None or geom.is_empty:
            return None
        if not geom.is_valid:
            geom = make_valid(geom)
        return geom
    except Exception:
        return None


def _safe_union(geoms):
    valid_geoms = []
    for g in geoms:
        if g is None or g.is_empty:
            continue
        vg = make_valid(g)
        if vg is not None and not vg.is_empty:
            valid_geoms.append(vg)
    if not valid_geoms:
        return None
    if len(valid_geoms) == 1:
        return valid_geoms[0]
    try:
        return unary_union(valid_geoms)
    except TypeError:
        acc = valid_geoms[0]
        for g in valid_geoms[1:]:
            acc = acc.union(g)
        return acc


def load_and_clean_data(engine):
    with engine.connect() as conn:
        wilayah_df = pd.read_sql(text("SELECT * FROM wilayah"), conn)
        jaringan_raw = pd.read_sql(text("SELECT * FROM jaringan_irigasi"), conn)
        sawah_raw = pd.read_sql(text("SELECT * FROM polygon_sawah"), conn)
        debit_raw = pd.read_sql(text("SELECT * FROM debit_air"), conn)

    # 1. Bersihkan data jaringan irigasi
    jaringan_raw = jaringan_raw.drop_duplicates(subset=["kode_saluran"]).copy()
    jaringan_raw["geometry"] = jaringan_raw["wkt_line"].apply(_safe_geom)
    jaringan_raw = jaringan_raw.dropna(subset=["geometry", "id_wilayah"])
    jaringan_raw = jaringan_raw[jaringan_raw["panjang_km"] > 0]
    gdf_jaringan = gpd.GeoDataFrame(jaringan_raw, geometry="geometry", crs=CRS_GEO)

    # 2. Bersihkan data polygon sawah
    sawah_raw = sawah_raw.drop_duplicates(subset=["kode_blok"]).copy()
    sawah_raw["geometry"] = sawah_raw["wkt_polygon"].apply(_safe_geom)
    sawah_raw = sawah_raw.dropna(subset=["geometry", "id_wilayah"])
    sawah_raw = sawah_raw[sawah_raw["luas_ha"] > 0]
    gdf_sawah = gpd.GeoDataFrame(sawah_raw, geometry="geometry", crs=CRS_GEO)

    # 3. Bersihkan data debit air
    debit_raw = debit_raw.dropna(subset=["id_wilayah", "debit_lps", "lat", "lon"]).copy()
    debit_raw = debit_raw[(debit_raw["debit_lps"] >= 0) & (debit_raw["debit_lps"] <= 5000)]
    debit_raw["tanggal_ukur"] = pd.to_datetime(debit_raw["tanggal_ukur"], errors="coerce")
    debit_raw = debit_raw.dropna(subset=["tanggal_ukur"])
    gdf_debit = gpd.GeoDataFrame(
        debit_raw,
        geometry=gpd.points_from_xy(debit_raw["lon"], debit_raw["lat"]),
        crs=CRS_GEO,
    )

    # Gabungkan nama wilayah
    w_map = wilayah_df[["id_wilayah", "nama_wilayah", "kecamatan", "lat_pusat", "lon_pusat"]]
    gdf_jaringan = gdf_jaringan.merge(w_map, on="id_wilayah", how="left")
    gdf_sawah = gdf_sawah.merge(w_map, on="id_wilayah", how="left")
    gdf_debit = gdf_debit.merge(w_map, on="id_wilayah", how="left")

    return wilayah_df, gdf_jaringan, gdf_sawah, gdf_debit


def run_coverage_analysis(
    wilayah_df: pd.DataFrame,
    gdf_jaringan: gpd.GeoDataFrame,
    gdf_sawah: gpd.GeoDataFrame,
    gdf_debit: gpd.GeoDataFrame,
    buffer_radius_m: float = 500.0,
    selected_wilayah: str = "ALL",
    min_debit_lps: float = 0.0,
):
    debit_filt = gdf_debit[gdf_debit["debit_lps"] >= float(min_debit_lps)].copy()

    if selected_wilayah != "ALL":
        w_sub = wilayah_df[wilayah_df["nama_wilayah"] == selected_wilayah].copy()
        jar_sub = gdf_jaringan[gdf_jaringan["nama_wilayah"] == selected_wilayah].copy()
        saw_sub = gdf_sawah[gdf_sawah["nama_wilayah"] == selected_wilayah].copy()
        deb_sub = debit_filt[debit_filt["nama_wilayah"] == selected_wilayah].copy()
    else:
        w_sub = wilayah_df.copy()
        jar_sub = gdf_jaringan.copy()
        saw_sub = gdf_sawah.copy()
        deb_sub = debit_filt.copy()

    jar_proj = jar_sub.to_crs(CRS_PROJ) if len(jar_sub) > 0 else jar_sub
    saw_proj = saw_sub.to_crs(CRS_PROJ) if len(saw_sub) > 0 else saw_sub

    if len(jar_proj) > 0:
        jar_proj["panjang_terukur_km"] = jar_proj.geometry.length / 1000.0
        jar_proj["buffer_geom"] = jar_proj.geometry.buffer(float(buffer_radius_m))
        buffer_gdf_proj = gpd.GeoDataFrame(
            jar_proj[["id_jaringan", "id_wilayah", "nama_wilayah", "jenis_saluran", "kondisi"]],
            geometry=jar_proj["buffer_geom"],
            crs=CRS_PROJ,
        )
    else:
        buffer_gdf_proj = gpd.GeoDataFrame(
            columns=["id_jaringan", "id_wilayah", "nama_wilayah", "jenis_saluran", "kondisi", "geometry"],
            crs=CRS_PROJ,
        )

    summary_rows = []
    covered_parts_list = []

    for _, w_row in w_sub.iterrows():
        wid = int(w_row["id_wilayah"])
        wnama = w_row["nama_wilayah"]

        w_sawah = saw_proj[saw_proj["id_wilayah"] == wid]
        w_jar = jar_proj[jar_proj["id_wilayah"] == wid]
        w_buf = buffer_gdf_proj[buffer_gdf_proj["id_wilayah"] == wid]
        w_deb = deb_sub[deb_sub["id_wilayah"] == wid]

        total_luas_ha = float(w_sawah.geometry.area.sum() / 10_000.0) if len(w_sawah) > 0 else 0.0
        total_panjang_km = float(w_jar.geometry.length.sum() / 1000.0) if len(w_jar) > 0 else 0.0
        avg_debit = float(w_deb["debit_lps"].mean()) if len(w_deb) > 0 else 0.0

        sawah_union = _safe_union(w_sawah.geometry) if len(w_sawah) > 0 else None
        buf_union = _safe_union(w_buf.geometry) if len(w_buf) > 0 else None

        if sawah_union is not None and buf_union is not None:
            inter_geom = sawah_union.intersection(buf_union)
            luas_tercakup_ha = (
                float(inter_geom.area / 10_000.0)
                if (inter_geom is not None and not inter_geom.is_empty)
                else 0.0
            )
            if inter_geom is not None and not inter_geom.is_empty:
                covered_parts_list.append(
                    {"id_wilayah": wid, "nama_wilayah": wnama, "geometry": inter_geom}
                )
        else:
            luas_tercakup_ha = 0.0

        luas_tercakup_ha = min(luas_tercakup_ha, total_luas_ha)
        persen_cakupan = (luas_tercakup_ha / total_luas_ha * 100.0) if total_luas_ha > 0 else 0.0

        summary_rows.append(
            {
                "id_wilayah": wid,
                "nama_wilayah": wnama,
                "kecamatan": w_row["kecamatan"],
                "lat_pusat": float(w_row["lat_pusat"]),
                "lon_pusat": float(w_row["lon_pusat"]),
                "jumlah_sawah": int(len(w_sawah)),
                "jumlah_saluran": int(len(w_jar)),
                "jumlah_observasi_debit": int(len(w_deb)),
                "panjang_jaringan_km": round(total_panjang_km, 2),
                "total_luas_sawah_ha": round(total_luas_ha, 2),
                "luas_sawah_tercakup_ha": round(luas_tercakup_ha, 2),
                "luas_tidak_tercakup_ha": round(max(0.0, total_luas_ha - luas_tercakup_ha), 2),
                "persentase_cakupan": round(persen_cakupan, 2),
                "rata_rata_debit_lps": round(avg_debit, 2),
                "status_cakupan": (
                    "Rendah (<50%)"
                    if persen_cakupan < 50.0
                    else ("Sedang (50-75%)" if persen_cakupan < 75.0 else "Tinggi (>=75%)")
                ),
            }
        )

    summary_df = pd.DataFrame(summary_rows)
    if len(summary_df) > 0:
        summary_df = summary_df.sort_values("persentase_cakupan", ascending=True).reset_index(drop=True)

    kpi_panjang_km = round(float(summary_df["panjang_jaringan_km"].sum()), 2) if len(summary_df) > 0 else 0.0
    kpi_luas_tercakup_ha = round(float(summary_df["luas_sawah_tercakup_ha"].sum()), 2) if len(summary_df) > 0 else 0.0
    kpi_total_sawah_ha = float(summary_df["total_luas_sawah_ha"].sum()) if len(summary_df) > 0 else 0.0
    kpi_persen_cakupan = round((kpi_luas_tercakup_ha / kpi_total_sawah_ha * 100.0), 2) if kpi_total_sawah_ha > 0 else 0.0

    lowest_regions = summary_df.nsmallest(2, "persentase_cakupan")[
        ["nama_wilayah", "persentase_cakupan", "luas_sawah_tercakup_ha", "total_luas_sawah_ha", "rata_rata_debit_lps"]
    ].to_dict(orient="records")

    gdf_covered_geo = (
        gpd.GeoDataFrame(covered_parts_list, crs=CRS_PROJ).to_crs(CRS_GEO)
        if len(covered_parts_list) > 0
        else gpd.GeoDataFrame(columns=["id_wilayah", "nama_wilayah", "geometry"], crs=CRS_GEO)
    )
    gdf_buffer_geo = (
        buffer_gdf_proj.to_crs(CRS_GEO)
        if len(buffer_gdf_proj) > 0
        else gpd.GeoDataFrame(columns=["id_wilayah", "nama_wilayah", "geometry"], crs=CRS_GEO)
    )

    return {
        "kpi": {
            "panjang_jaringan_km": kpi_panjang_km,
            "luas_sawah_tercakup_ha": kpi_luas_tercakup_ha,
            "persentase_cakupan": kpi_persen_cakupan,
            "total_observasi_debit": int(len(deb_sub)),
            "total_objek_sawah": int(len(saw_sub)),
        },
        "summary_df": summary_df,
        "lowest_regions": lowest_regions,
        "gdf_jaringan": jar_sub,
        "gdf_sawah": saw_sub,
        "gdf_debit": deb_sub,
        "gdf_buffer": gdf_buffer_geo,
        "gdf_covered": gdf_covered_geo,
    }


def export_analysis_outputs(result: dict, buffer_radius_m: float):
    summary_df = result["summary_df"]
    csv_path = EXPORT_DIR / f"ringkasan_cakupan_irigasi_buf{int(buffer_radius_m)}m.csv"
    summary_df.to_csv(csv_path, index=False)

    geojson_path = EXPORT_DIR / f"area_sawah_tercakup_buf{int(buffer_radius_m)}m.geojson"
    if len(result["gdf_covered"]) > 0:
        cov_with_metrics = result["gdf_covered"].merge(
            summary_df[["id_wilayah", "persentase_cakupan", "luas_sawah_tercakup_ha", "panjang_jaringan_km"]],
            on="id_wilayah",
            how="left",
        )
        cov_with_metrics.to_file(geojson_path, driver="GeoJSON")
    else:
        gpd.GeoDataFrame(columns=["id_wilayah", "nama_wilayah", "geometry"], crs=CRS_GEO).to_file(
            geojson_path, driver="GeoJSON"
        )

    return str(csv_path), str(geojson_path)