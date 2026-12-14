import json
from flask import Flask, jsonify, render_template, request, send_file
import plotly.express as px
import plotly.graph_objects as go
from plotly.utils import PlotlyJSONEncoder

from db_setup import create_database_and_tables, seed_sample_data
from geo_analysis import export_analysis_outputs, load_and_clean_data, run_coverage_analysis

app = Flask(__name__)

ENGINE = create_database_and_tables()
seed_sample_data(ENGINE)


def build_five_plotly_charts(result: dict):
    summary_df = result["summary_df"]
    gdf_jaringan = result["gdf_jaringan"]
    gdf_debit = result["gdf_debit"]

    center_lat = float(summary_df["lat_pusat"].mean()) if len(summary_df) > 0 else -6.75
    center_lon = float(summary_df["lon_pusat"].mean()) if len(summary_df) > 0 else 108.55

    # 1. line_map (Scattermapbox)
    fig_line = go.Figure()
    for _, row in gdf_jaringan.iterrows():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        xs, ys = geom.xy
        fig_line.add_trace(
            go.Scattermapbox(
                lon=list(xs),
                lat=list(ys),
                mode="lines+markers",
                name=row["nama_saluran"],
                text=f"{row['nama_saluran']} ({row['jenis_saluran']}, {row['kondisi']}) - {row['panjang_km']} km",
                hoverinfo="text",
                line=dict(width=3),
                marker=dict(size=5),
                showlegend=False,
            )
        )
    fig_line.update_layout(
        title="1. Line Map — Sebaran Jalur Jaringan Irigasi",
        mapbox=dict(style="open-street-map", center=dict(lat=center_lat, lon=center_lon), zoom=10),
        margin=dict(l=0, r=0, t=40, b=0),
        height=380,
    )

    # 2. choropleth_map (choropleth_mapbox)
    if len(summary_df) > 0:
        fig_choro = px.choropleth_mapbox(
            summary_df,
            geojson={
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "id": r["nama_wilayah"],
                        "properties": {"nama_wilayah": r["nama_wilayah"]},
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [[
                                [r["lon_pusat"] - 0.035, r["lat_pusat"] - 0.035],
                                [r["lon_pusat"] + 0.035, r["lat_pusat"] - 0.035],
                                [r["lon_pusat"] + 0.035, r["lat_pusat"] + 0.035],
                                [r["lon_pusat"] - 0.035, r["lat_pusat"] + 0.035],
                                [r["lon_pusat"] - 0.035, r["lat_pusat"] - 0.035],
                            ]],
                        },
                    }
                    for _, r in summary_df.iterrows()
                ],
            },
            locations="nama_wilayah",
            featureidkey="properties.nama_wilayah",
            color="persentase_cakupan",
            color_continuous_scale="YlGnBu",
            range_color=(0, 100),
            hover_data=["panjang_jaringan_km", "luas_sawah_tercakup_ha", "total_luas_sawah_ha"],
            title="2. Choropleth Map — Persentase Cakupan Irigasi per Wilayah (%)",
        )
        fig_choro.update_layout(
            mapbox=dict(style="open-street-map", center=dict(lat=center_lat, lon=center_lon), zoom=10),
            margin=dict(l=0, r=0, t=40, b=0),
            height=380,
        )
    else:
        fig_choro = go.Figure().update_layout(title="2. Choropleth Map — Tidak ada data", height=380)

    # 3. scatter_map (scatter_mapbox)
    if len(gdf_debit) > 0:
        fig_scatter = px.scatter_mapbox(
            gdf_debit,
            lat="lat",
            lon="lon",
            color="debit_lps",
            size="debit_lps",
            hover_name="kode_pos",
            hover_data=["nama_wilayah", "debit_lps", "tanggal_ukur"],
            color_continuous_scale="Viridis",
            size_max=14,
            title="3. Scatter Map — Sebaran Titik Observasi Debit Air (L/s)",
        )
        fig_scatter.update_layout(
            mapbox=dict(style="open-street-map", center=dict(lat=center_lat, lon=center_lon), zoom=10),
            margin=dict(l=0, r=0, t=40, b=0),
            height=380,
        )
    else:
        fig_scatter = go.Figure().update_layout(title="3. Scatter Map — Tidak ada data debit", height=380)

    # 4. bar
    if len(summary_df) > 0:
        fig_bar = px.bar(
            summary_df.sort_values("persentase_cakupan", ascending=True),
            x="nama_wilayah",
            y="persentase_cakupan",
            color="status_cakupan",
            text="persentase_cakupan",
            hover_data=["panjang_jaringan_km", "luas_sawah_tercakup_ha", "total_luas_sawah_ha"],
            title="4. Bar Chart — Persentase Cakupan Sawah per Wilayah (Terendah ke Tertinggi)",
            labels={"nama_wilayah": "Wilayah", "persentase_cakupan": "Cakupan (%)"},
        )
        fig_bar.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
        fig_bar.update_layout(yaxis_range=[0, 110], margin=dict(l=20, r=20, t=45, b=20), height=360)
    else:
        fig_bar = go.Figure().update_layout(title="4. Bar Chart — Tidak ada data", height=360)

    # 5. box
    if len(gdf_debit) > 0:
        fig_box = px.box(
            gdf_debit,
            x="nama_wilayah",
            y="debit_lps",
            color="nama_wilayah",
            points="outliers",
            title="5. Box Plot — Distribusi Debit Air (Liter/Detik) per Wilayah",
            labels={"nama_wilayah": "Wilayah", "debit_lps": "Debit Air (L/s)"},
        )
        fig_box.update_layout(showlegend=False, margin=dict(l=20, r=20, t=45, b=20), height=360)
    else:
        fig_box = go.Figure().update_layout(title="5. Box Plot — Tidak ada data debit", height=360)

    return {
        "line_map": json.dumps(fig_line, cls=PlotlyJSONEncoder),
        "choropleth_map": json.dumps(fig_choro, cls=PlotlyJSONEncoder),
        "scatter_map": json.dumps(fig_scatter, cls=PlotlyJSONEncoder),
        "bar": json.dumps(fig_bar, cls=PlotlyJSONEncoder),
        "box": json.dumps(fig_box, cls=PlotlyJSONEncoder),
    }


def generate_analytical_insights(result: dict, buffer_radius_m: float):
    low_list = result["lowest_regions"]
    low_names = (
        ", ".join(f"{item['nama_wilayah']} ({item['persentase_cakupan']}%)" for item in low_list)
        if low_list
        else "-"
    )

    pola = (
        f"Dengan radius buffer {buffer_radius_m:.0f} meter, cakupan sawah terlayani jaringan irigasi bervariasi antarwilayah. "
        f"Wilayah dengan cakupan terendah adalah {low_names}. Wilayah yang memiliki kepadatan saluran primer/sekunder lebih tinggi "
        f"dan rata-rata debit lebih besar cenderung memiliki persentase sawah tercakup lebih tinggi, sedangkan wilayah pinggiran/hilir "
        f"dengan jarak saluran lebih jauh dari blok sawah menunjukkan proporsi sawah tidak tercakup yang lebih besar."
    )

    bias = (
        "1) Bias Proximity/Buffer: Pendekatan buffer jarak tetap (misalnya 500 m) mengasumsikan sawah di dalam radius otomatis terairi, "
        "padahal topografi mikro, elevasi, pintu air, dan kondisi fisik saluran ('Rusak Berat') memengaruhi distribusi aktual. "
        "2) Bias Data Sintetis/Observasi: Sebaran titik debit air dan batas poligon sawah pada data uji terdistribusi merata di sekitar pusat "
        "wilayah sehingga mungkin belum merepresentasikan jaringan irigasi teknis tersier secara detail di lapangan. "
        "3) Bias Musiman: Pengukuran debit pada periode tertentu dapat menyamarkan defisit air saat musim kemarau."
    )

    rekomendasi = (
        f"1) Prioritaskan rehabilitasi saluran dan penambahan jaringan tersier pada wilayah bercakupan rendah ({low_names}). "
        "2) Integrasikan data elevasi/DEM, kondisi fisik saluran, dan debit aktual musiman ke dalam model kelayakan irigasi (bukan sekadar jarak buffer). "
        "3) Lakukan pemantauan debit real-time di titik-titik hilir yang memiliki sawah luas namun cakupan irigasinya rendah."
    )

    return {
        "pertanyaan_jawaban": f"Wilayah dengan cakupan irigasi rendah: {low_names}.",
        "pola": pola,
        "bias": bias,
        "rekomendasi": rekomendasi,
    }


@app.route("/", methods=["GET"])
def dashboard():
    selected_wilayah = request.args.get("wilayah", "ALL")
    buffer_radius_m = float(request.args.get("buffer_m", "500"))
    min_debit_lps = float(request.args.get("min_debit", "0"))

    wilayah_df, gdf_jaringan, gdf_sawah, gdf_debit = load_and_clean_data(ENGINE)
    result = run_coverage_analysis(
        wilayah_df=wilayah_df,
        gdf_jaringan=gdf_jaringan,
        gdf_sawah=gdf_sawah,
        gdf_debit=gdf_debit,
        buffer_radius_m=buffer_radius_m,
        selected_wilayah=selected_wilayah,
        min_debit_lps=min_debit_lps,
    )
    charts = build_five_plotly_charts(result)
    insights = generate_analytical_insights(result, buffer_radius_m)

    table_records = result["summary_df"].to_dict(orient="records")
    wilayah_options = sorted(wilayah_df["nama_wilayah"].unique().tolist())

    return render_template(
        "dashboard.html",
        kpi=result["kpi"],
        charts=charts,
        insights=insights,
        table_records=table_records,
        wilayah_options=wilayah_options,
        selected_wilayah=selected_wilayah,
        buffer_radius_m=buffer_radius_m,
        min_debit_lps=min_debit_lps,
    )


@app.route("/export", methods=["GET"])
def export_results():
    selected_wilayah = request.args.get("wilayah", "ALL")
    buffer_radius_m = float(request.args.get("buffer_m", "500"))
    min_debit_lps = float(request.args.get("min_debit", "0"))
    fmt = request.args.get("format", "csv")

    wilayah_df, gdf_jaringan, gdf_sawah, gdf_debit = load_and_clean_data(ENGINE)
    result = run_coverage_analysis(
        wilayah_df=wilayah_df,
        gdf_jaringan=gdf_jaringan,
        gdf_sawah=gdf_sawah,
        gdf_debit=gdf_debit,
        buffer_radius_m=buffer_radius_m,
        selected_wilayah=selected_wilayah,
        min_debit_lps=min_debit_lps,
    )
    csv_path, geojson_path = export_analysis_outputs(result, buffer_radius_m)
    target = geojson_path if fmt == "geojson" else csv_path
    return send_file(target, as_attachment=True)


@app.route("/api/summary", methods=["GET"])
def api_summary():
    selected_wilayah = request.args.get("wilayah", "ALL")
    buffer_radius_m = float(request.args.get("buffer_m", "500"))
    min_debit_lps = float(request.args.get("min_debit", "0"))

    wilayah_df, gdf_jaringan, gdf_sawah, gdf_debit = load_and_clean_data(ENGINE)
    result = run_coverage_analysis(
        wilayah_df=wilayah_df,
        gdf_jaringan=gdf_jaringan,
        gdf_sawah=gdf_sawah,
        gdf_debit=gdf_debit,
        buffer_radius_m=buffer_radius_m,
        selected_wilayah=selected_wilayah,
        min_debit_lps=min_debit_lps,
    )
    return jsonify(
        {
            "kpi": result["kpi"],
            "lowest_regions": result["lowest_regions"],
            "summary": result["summary_df"].to_dict(orient="records"),
        }
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)