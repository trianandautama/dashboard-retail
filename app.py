import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime, timedelta

# ==========================================
# KONFIGURASI HALAMAN
# ==========================================
st.set_page_config(
    page_title="Retail Executive Intelligence Dashboard",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS agar tampilan bersih & modern seperti dashboard eksekutif
st.markdown("""
<style>
    .main {background-color: #F4F6F9;}
    .kpi-card {
        background-color: #FFFFFF;
        padding: 16px 20px;
        border-radius: 12px;
        border-left: 4px solid #1E3A8A;
        box-shadow: 0 2px 6px rgba(0,0,0,0.05);
        margin-bottom: 10px;
    }
    .kpi-title {font-size: 13px; color: #64748B; font-weight: 600; margin-bottom: 4px;}
    .kpi-value {font-size: 24px; color: #0F172A; font-weight: 700; margin-bottom: 2px;}
    .kpi-sub {font-size: 12px; font-weight: 600;}
    .pos {color: #16A34A;}
    .neg {color: #DC2626;}
    .section-title {font-size: 16px; font-weight: 700; color: #1E293B; margin-top: 12px; margin-bottom: 8px;}
</style>
""", unsafe_allow_html=True)

# ==========================================
# GENERATOR DATA SIMULASI (DI-CACHE AGAR CEPAT)
# ==========================================
@st.cache_data(ttl=3600)
def load_simulation_data():
    """Membuat data simulasi yang mencerminkan struktur Excel/Google Sheets Anda."""
    np.random.seed(42)

    # Master DEPT: Divisi -> DP/CV -> Group -> Brand
    master_rows = [
        ("1011", "MEN", "DP", "Apparel", "Brand Alpha"),
        ("1012", "MEN", "DP", "Apparel", "Brand Beta"),
        ("1021", "MEN", "CV", "Footwear", "Brand Gamma"),
        ("2011", "LADIES", "DP", "Casual", "Brand Delta"),
        ("2012", "LADIES", "DP", "Formal", "Brand Epsilon"),
        ("2021", "LADIES", "CV", "Accessories", "Brand Zeta"),
        ("3011", "KIDS", "DP", "Boys", "Brand Eta"),
        ("3021", "KIDS", "CV", "Girls", "Brand Theta"),
        ("4011", "HOME", "DP", "Living", "Brand Iota"),
        ("4021", "HOME", "CV", "Kitchen", "Brand Kappa"),
    ]
    df_master = pd.DataFrame(master_rows, columns=["Kode_DEPT", "Divisi", "DP_CV", "Group", "Brand"])

    # Rentang tanggal 2026 (1 Jan 2026 - 17 Des 2026)
    dates = pd.date_range("2026-01-01", "2026-12-17", freq="D")
    channels = ["Counter", "Bazaar", "Shop & Talk", "B2B"]
    channel_probs = [0.68, 0.14, 0.10, 0.08]

    records = []
    for d in dates:
        is_weekend = d.dayofweek >= 5
        day_mult = 1.45 if is_weekend else 1.0
        for _, m in df_master.iterrows():
            # Simulasi 1-2 channel aktif per DEPT per hari
            n_ch = np.random.choice([1, 2], p=[0.6, 0.4])
            chosen_ch = np.random.choice(channels, size=n_ch, replace=False, p=channel_probs)
            for ch in chosen_ch:
                base_sales = np.random.uniform(3_500_000, 14_000_000) * day_mult
                if ch != "Counter":
                    base_sales *= 0.45
                qty = max(1, int(base_sales / np.random.uniform(180_000, 420_000)))
                target = base_sales * np.random.uniform(0.92, 1.08)
                sales_ly = base_sales * np.random.uniform(0.85, 1.12)
                trx = max(1, int(qty * np.random.uniform(0.6, 0.9)))
                traffic = int(trx * np.random.uniform(4.5, 8.0))
                records.append({
                    "Tanggal": d,
                    "Kode_DEPT": m["Kode_DEPT"],
                    "Channel": ch,
                    "Net_Sales": round(base_sales, 0),
                    "Target": round(target, 0),
                    "Sales_LY": round(sales_ly, 0),
                    "Qty": qty,
                    "TRX": trx,
                    "Traffic": traffic,
                })

    df_sales = pd.DataFrame(records)
    df = df_sales.merge(df_master, on="Kode_DEPT", how="left")
    # Simulasi Space m2 per Brand
    space_map = {m[0]: np.random.randint(40, 180) for m in master_rows}
    df["Space_m2"] = df["Kode_DEPT"].map(space_map)
    return df, df_master

# Fungsi format Rupiah ringkas (Miliar / Juta)
def fmt_rp(val):
    if abs(val) >= 1_000_000_000:
        return f"Rp {val/1_000_000_000:,.2f} M"
    elif abs(val) >= 1_000_000:
        return f"Rp {val/1_000_000:,.1f} Jt"
    return f"Rp {val:,.0f}"

df_all, df_master = load_simulation_data()

# ==========================================
# SIDEBAR FILTER
# ==========================================
st.sidebar.title("🎛️ Filter Dashboard")
st.sidebar.caption("Data percobaan (otomatis ter-cache)")

max_date = df_all["Tanggal"].max().date()
min_date = df_all["Tanggal"].min().date()

periode = st.sidebar.selectbox(
    "Pilih Periode",
    ["MTD (Bulan Ini)", "YTD (Tahun Ini)", "7 Hari Terakhir", "Hari Terakhir", "Rentang Kustom"]
)

if periode == "MTD (Bulan Ini)":
    start_d = max_date.replace(day=1)
    end_d = max_date
elif periode == "YTD (Tahun Ini)":
    start_d = min_date
    end_d = max_date
elif periode == "7 Hari Terakhir":
    start_d = max_date - timedelta(days=6)
    end_d = max_date
elif periode == "Hari Terakhir":
    start_d = max_date
    end_d = max_date
else:
    dr = st.sidebar.date_input("Pilih Rentang Tanggal", [max_date - timedelta(days=30), max_date], min_value=min_date, max_value=max_date)
    if len(dr) == 2:
        start_d, end_d = dr[0], dr[1]
    else:
        start_d, end_d = dr[0], dr[0]

st.sidebar.markdown("---")
sel_div = st.sidebar.multiselect("Divisi", sorted(df_all["Divisi"].unique()), default=sorted(df_all["Divisi"].unique()))
df_f = df_all[(df_all["Tanggal"].dt.date >= start_d) & (df_all["Tanggal"].dt.date <= end_d) & (df_all["Divisi"].isin(sel_div))]

sel_dpcv = st.sidebar.multiselect("DP / CV", sorted(df_f["DP_CV"].unique()), default=sorted(df_f["DP_CV"].unique()))
df_f = df_f[df_f["DP_CV"].isin(sel_dpcv)]

sel_ch = st.sidebar.multiselect("Sales Channel", sorted(df_all["Channel"].unique()), default=sorted(df_all["Channel"].unique()))
df_f = df_f[df_f["Channel"].isin(sel_ch)]

# ==========================================
# HEADER
# ==========================================
st.title("📊 Retail Executive Intelligence Dashboard")
st.caption(f"Periode aktif: **{start_d.strftime('%d %b %Y')}** s/d **{end_d.strftime('%d %b %Y')}** | Total baris terfilter: **{len(df_f):,}** | Mode: *Prototipe Python + Streamlit*")

if df_f.empty:
    st.warning("Tidak ada data untuk filter yang dipilih. Silakan ubah filter di sidebar.")
    st.stop()

# ==========================================
# KPI CARDS
# ==========================================
tot_sales = df_f["Net_Sales"].sum()
tot_target = df_f["Target"].sum()
tot_ly = df_f["Sales_LY"].sum()
tot_qty = df_f["Qty"].sum()
tot_trx = df_f["TRX"].sum()
tot_traffic = df_f["Traffic"].sum()

ach_pct = (tot_sales / tot_target * 100) if tot_target > 0 else 0
growth_pct = ((tot_sales - tot_ly) / tot_ly * 100) if tot_ly > 0 else 0
cr_pct = (tot_trx / tot_traffic * 100) if tot_traffic > 0 else 0
atv = (tot_sales / tot_trx) if tot_trx > 0 else 0

c1, c2, c3, c4, c5 = st.columns(5)
with c1:
    st.markdown(f"""<div class="kpi-card">
        <div class="kpi-title">NET SALES</div>
        <div class="kpi-value">{fmt_rp(tot_sales)}</div>
        <div class="kpi-sub {'pos' if ach_pct>=100 else 'neg'}">Ach: {ach_pct:.1f}% vs Target</div>
    </div>""", unsafe_allow_html=True)
with c2:
    st.markdown(f"""<div class="kpi-card" style="border-left-color:#0284C7;">
        <div class="kpi-title">TARGET SALES</div>
        <div class="kpi-value">{fmt_rp(tot_target)}</div>
        <div class="kpi-sub" style="color:#64748B;">Gap: {fmt_rp(tot_sales - tot_target)}</div>
    </div>""", unsafe_allow_html=True)
with c3:
    st.markdown(f"""<div class="kpi-card" style="border-left-color:{'#16A34A' if growth_pct>=0 else '#DC2626'};">
        <div class="kpi-title">GROWTH (vs LY)</div>
        <div class="kpi-value">{growth_pct:+.1f}%</div>
        <div class="kpi-sub" style="color:#64748B;">LY: {fmt_rp(tot_ly)}</div>
    </div>""", unsafe_allow_html=True)
with c4:
    st.markdown(f"""<div class="kpi-card" style="border-left-color:#7C3AED;">
        <div class="kpi-title">TOTAL QTY / TRX</div>
        <div class="kpi-value">{tot_qty:,.0f} pcs</div>
        <div class="kpi-sub" style="color:#64748B;">TRX: {tot_trx:,.0f} | CR: {cr_pct:.1f}%</div>
    </div>""", unsafe_allow_html=True)
with c5:
    st.markdown(f"""<div class="kpi-card" style="border-left-color:#D97706;">
        <div class="kpi-title">AVG. TRANSACTION (ATV)</div>
        <div class="kpi-value">{fmt_rp(atv)}</div>
        <div class="kpi-sub" style="color:#64748B;">Traffic: {tot_traffic:,.0f}</div>
    </div>""", unsafe_allow_html=True)

# ==========================================
# GRAFIK UTAMA: TREND & SALES CHANNEL
# ==========================================
col_left, col_right = st.columns([2, 1])

with col_left:
    st.markdown('<div class="section-title">📈 Tren Penjualan vs Target</div>', unsafe_allow_html=True)
    df_trend = df_f.groupby("Tanggal", as_index=False)[["Net_Sales", "Target"]].sum()
    fig_trend = go.Figure()
    fig_trend.add_trace(go.Scatter(x=df_trend["Tanggal"], y=df_trend["Net_Sales"], name="Net Sales", mode="lines+markers", line=dict(color="#1E3A8A", width=2.5)))
    fig_trend.add_trace(go.Scatter(x=df_trend["Tanggal"], y=df_trend["Target"], name="Target", mode="lines", line=dict(color="#94A3B8", width=2, dash="dash")))
    fig_trend.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10), legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1))
    st.plotly_chart(fig_trend, use_container_width=True)

with col_right:
    st.markdown('<div class="section-title">🛍️ Sales Channel Contribution</div>', unsafe_allow_html=True)
    df_ch = df_f.groupby("Channel", as_index=False)[["Net_Sales", "Qty"]].sum()
    fig_donut = px.pie(df_ch, values="Net_Sales", names="Channel", hole=0.55, color_discrete_sequence=["#1E3A8A", "#0284C7", "#14B8A6", "#F59E0B"])
    fig_donut.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10), legend=dict(orientation="h", yanchor="bottom", y=-0.15, xanchor="center", x=0.5))
    st.plotly_chart(fig_donut, use_container_width=True)

# ==========================================
# TABEL HIRARKI: DIVISI -> DP/CV -> GROUP -> BRAND
# ==========================================
st.markdown('<div class="section-title">🗂️ Sales Performance Detail (Divisi → DP/CV → Group → Brand)</div>', unsafe_allow_html=True)
level = st.radio(
    "Pilih Tingkat Tampilan Tabel (Drill-Down):",
    ["Divisi", "DP_CV", "Group", "Brand"],
    horizontal=True
)

group_cols_map = {
    "Divisi": ["Divisi"],
    "DP_CV": ["Divisi", "DP_CV"],
    "Group": ["Divisi", "DP_CV", "Group"],
    "Brand": ["Divisi", "DP_CV", "Group", "Brand"],
}
gcols = group_cols_map[level]

df_tbl = df_f.groupby(gcols, as_index=False).agg(
    Net_Sales=("Net_Sales", "sum"),
    Target=("Target", "sum"),
    Sales_LY=("Sales_LY", "sum"),
    Qty=("Qty", "sum"),
    TRX=("TRX", "sum"),
    Space_m2=("Space_m2", "mean")
)
df_tbl["Ach_%"] = np.where(df_tbl["Target"] > 0, df_tbl["Net_Sales"] / df_tbl["Target"] * 100, 0)
df_tbl["Growth_%"] = np.where(df_tbl["Sales_LY"] > 0, (df_tbl["Net_Sales"] - df_tbl["Sales_LY"]) / df_tbl["Sales_LY"] * 100, 0)
df_tbl["Sales_per_m2"] = np.where(df_tbl["Space_m2"] > 0, df_tbl["Net_Sales"] / df_tbl["Space_m2"], 0)
df_tbl = df_tbl.sort_values("Net_Sales", ascending=False)

# Tampilkan tabel dengan format rapi
st.dataframe(
    df_tbl.style.format({
        "Net_Sales": "Rp {:,.0f}",
        "Target": "Rp {:,.0f}",
        "Sales_LY": "Rp {:,.0f}",
        "Qty": "{:,.0f}",
        "TRX": "{:,.0f}",
        "Space_m2": "{:,.0f}",
        "Ach_%": "{:.1f}%",
        "Growth_%": "{:+.1f}%",
        "Sales_per_m2": "Rp {:,.0f}",
    }),
    use_container_width=True,
    hide_index=True
)

# ==========================================
# DETAIL SALES CHANNEL
# ==========================================
st.markdown('<div class="section-title">🏬 Sales Channel Detail</div>', unsafe_allow_html=True)
df_ch_det = df_f.groupby("Channel", as_index=False).agg(
    Net_Sales=("Net_Sales", "sum"),
    Target=("Target", "sum"),
    Qty=("Qty", "sum"),
    TRX=("TRX", "sum")
)
df_ch_det["Share_%"] = df_ch_det["Net_Sales"] / df_ch_det["Net_Sales"].sum() * 100
df_ch_det["Ach_%"] = np.where(df_ch_det["Target"] > 0, df_ch_det["Net_Sales"] / df_ch_det["Target"] * 100, 0)
df_ch_det["ATV"] = np.where(df_ch_det["TRX"] > 0, df_ch_det["Net_Sales"] / df_ch_det["TRX"], 0)
st.dataframe(
    df_ch_det.sort_values("Net_Sales", ascending=False).style.format({
        "Net_Sales": "Rp {:,.0f}",
        "Target": "Rp {:,.0f}",
        "Qty": "{:,.0f}",
        "TRX": "{:,.0f}",
        "Share_%": "{:.1f}%",
        "Ach_%": "{:.1f}%",
        "ATV": "Rp {:,.0f}",
    }),
    use_container_width=True,
    hide_index=True
)
