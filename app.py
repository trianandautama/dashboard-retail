import streamlit as st
import pandas as pd
import numpy as np
import urllib.parse

# ==========================================
# KONFIGURASI HALAMAN (DARK NAVY EXECUTIVE)
# ==========================================
st.set_page_config(
    page_title="Retail Executive Intelligence Dashboard 2027",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="collapsed"
)

st.markdown("""
<style>
    .stApp {
        background-color: #0B1222;
        color: #E2E8F0;
    }
    .block-container {
        padding: 1.2rem 1.8rem 3rem 1.8rem !important;
        max-width: 100% !important;
    }
    div[data-testid="stMetric"] {
        background-color: #111C33;
        border: 1px solid #213252;
        border-radius: 10px;
        padding: 12px 14px;
    }
    div[data-testid="stMetricLabel"] {
        color: #94A3B8 !important;
        font-size: 12px !important;
    }
    div[data-testid="stMetricValue"] {
        color: #FFFFFF !important;
        font-size: 20px !important;
        font-weight: 800 !important;
    }
    .stTabs [data-baseweb="tab-list"] {
        gap: 8px;
    }
    .stTabs [data-baseweb="tab"] {
        background-color: #111C33;
        border: 1px solid #243554;
        border-radius: 8px;
        color: #CBD5E1;
        padding: 8px 18px;
    }
    .stTabs [aria-selected="true"] {
        background-color: #FFFFFF !important;
        color: #0F172A !important;
        font-weight: 700 !important;
    }
    .sec-title {
        font-size: 15px;
        font-weight: 800;
        color: #FFFFFF;
        margin: 18px 0 8px 0;
        padding-left: 10px;
        border-left: 3px solid #60A5FA;
    }
</style>
""", unsafe_allow_html=True)

SHEET_ID = "1eO9GNMHxHWF9vzyo_OOouoKoaQk8i_T1OdEdoO6LSAo"

def parse_id_num(series):
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_numeric(series, errors="coerce").fillna(0.0)
    s = (
        series.astype(str)
        .str.strip()
        .str.replace("Rp", "", regex=False)
        .str.replace(" ", "", regex=False)
        .str.replace("%", "", regex=False)
    )
    has_comma = s.str.contains(",", na=False)
    s_clean = np.where(
        has_comma,
        s.str.replace(".", "", regex=False).str.replace(",", ".", regex=False),
        s.str.replace(".", "", regex=False)
    )
    return pd.to_numeric(pd.Series(s_clean, index=series.index), errors="coerce").fillna(0.0)

def parse_flex_date(series):
    id_months = {
        "Des": "Dec", "Mei": "May", "Agu": "Aug", "Okt": "Oct", "Nop": "Nov",
        "Jan": "Jan", "Feb": "Feb", "Mar": "Mar", "Apr": "Apr", "Jun": "Jun", "Jul": "Jul", "Sep": "Sep"
    }
    s = series.astype(str).str.strip()
    num_s = pd.to_numeric(s, errors="coerce")
    is_serial = num_s.notna() & (num_s > 30000) & (num_s < 60000)
    res = pd.Series(pd.NaT, index=series.index)
    if is_serial.any():
        res.loc[is_serial] = pd.to_datetime(num_s.loc[is_serial], unit="D", origin="1899-12-30", errors="coerce")
    if (~is_serial).any():
        txt = s.loc[~is_serial]
        for k, v in id_months.items():
            txt = txt.str.replace(k, v, regex=False)
        res.loc[~is_serial] = pd.to_datetime(txt, dayfirst=True, errors="coerce")
    return res

def fetch_sheet(sheet_name):
    url = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/gviz/tq?tqx=out:csv&sheet={urllib.parse.quote(sheet_name)}"
    df = pd.read_csv(url, dtype=str)
    df.columns = df.columns.str.strip()
    return df

def fmt_rp(n):
    s = "-" if n < 0 else ""
    a = abs(n)
    if a >= 1e9:
        return f"{s}Rp {a/1e9:.2f} M".replace(".", ",")
    if a >= 1e6:
        return f"{s}Rp {a/1e6:.1f} jt".replace(".", ",")
    return f"{s}Rp {round(a):,}".replace(",", ".")

def fmt_pct(n, plus=False):
    prefix = "+" if (plus and n > 0) else ""
    return f"{prefix}{n:.1f}%".replace(".", ",")

@st.cache_data(ttl=1800, show_spinner="Memuat dan memproses data dari Google Sheets...")
def load_data():
    # 1. Master Dept
    df_master = fetch_sheet("MASTER_DEPT")
    df_master["dept"] = df_master["dept"].astype(str).str.strip().str.zfill(4)
    df_master = df_master.drop_duplicates(subset=["dept"], keep="first")
    master_cols = {
        "dept": "kode",
        "divisi": "div",
        "purchase_type": "dpcv",
        "group_name": "grp",
        "dept_name": "brd"
    }
    df_m = df_master[[c for c in master_cols if c in df_master.columns]].rename(columns=master_cols)
    for c in ["div", "dpcv", "grp", "brd"]:
        if c not in df_m.columns:
            df_m[c] = "UNMAPPED"
        df_m[c] = df_m[c].fillna("UNMAPPED").astype(str).str.strip()

    # 2. Space m2
    df_sp = fetch_sheet("MASTER_SPACE")
    df_sp["DEPT"] = df_sp["DEPT"].astype(str).str.strip().str.zfill(4)
    df_sp["SPACE_M2"] = parse_id_num(df_sp["SPACE_M2"])
    df_sp = df_sp.sort_values("TAHUN").drop_duplicates(subset=["DEPT"], keep="last")[["DEPT", "SPACE_M2"]]
    df_sp.columns = ["kode", "space"]

    # 3. Target Bulanan & Persen Harian
    df_tm = fetch_sheet("TARGET_MONTHLY")
    df_tm["DEPT"] = df_tm["DEPT"].astype(str).str.strip().str.zfill(4)
    df_tm["TAHUN"] = pd.to_numeric(df_tm["TAHUN"], errors="coerce")
    df_tm["BULAN_ANGKA"] = pd.to_numeric(df_tm["BULAN_ANGKA"], errors="coerce")
    df_tm["TARGET_BULANAN"] = parse_id_num(df_tm["TARGET_BULANAN"])

    df_tdp = fetch_sheet("TARGET_DAILY_PERCENT")
    df_tdp["dt"] = parse_flex_date(df_tdp["TANGGAL"])
    df_tdp["pct"] = parse_id_num(df_tdp["PERSEN_TARGET"]) / 100.0
    df_tdp = df_tdp.dropna(subset=["dt"])[["dt", "pct"]]

    # 4. Sales Store
    df_s = fetch_sheet("SALES_STORE")
    df_s["dt"] = parse_flex_date(df_s["TANGGAL"])
    df_s = df_s.dropna(subset=["dt"])
    df_s["kode"] = df_s["DEPT"].astype(str).str.strip().str.zfill(4)
    df_s["ty"] = parse_id_num(df_s["NET_SALES"])
    df_s["qty"] = parse_id_num(df_s["QTY"])
    df_s = df_s.groupby(["dt", "kode"], as_index=False)[["ty", "qty"]].sum()

    # 5. Sales Channel
    try:
        df_c = fetch_sheet("SALES_CHANNEL")
        df_c["dt"] = parse_flex_date(df_c["TANGGAL"])
        df_c = df_c.dropna(subset=["dt"])
        df_c["kode"] = df_c["DEPT"].astype(str).str.strip().str.zfill(4)
        df_c["ch"] = df_c["CHANNEL"].fillna("BAZAAR").astype(str).str.strip().str.upper()
        df_c["loc"] = df_c["LOKASI"].fillna("").astype(str).str.strip()
        df_c["ty"] = parse_id_num(df_c["NET_SALES"])
        df_c["qty"] = parse_id_num(df_c["QTY"])
        df_c = df_c.groupby(["dt", "kode", "ch", "loc"], as_index=False)[["ty", "qty"]].sum()
    except Exception:
        df_c = pd.DataFrame(columns=["dt", "kode", "ch", "loc", "ty", "qty"])

    # 6. Daily Business (Traffic & TRX)
    try:
        df_b = fetch_sheet("DAILY_BUSINESS")
        df_b["dt"] = parse_flex_date(df_b["TANGGAL"])
        df_b = df_b.dropna(subset=["dt"])
        df_b["trf"] = parse_id_num(df_b["TRAFFIC_STORE"])
        df_b["trx"] = parse_id_num(df_b["TRX_STORE"])
        df_b = df_b.groupby("dt", as_index=False)[["trf", "trx"]].sum()
    except Exception:
        df_b = pd.DataFrame(columns=["dt", "trf", "trx"])

    # Lookup histori LY_G, LY_F, LW secara vectorized (cepat untuk ratusan ribu baris!)
    s_lu = df_s[["dt", "kode", "ty"]].copy()
    s_counter = df_s.copy()
    s_counter["ch"] = "COUNTER"
    s_counter["loc"] = ""

    combined = pd.concat([
        s_counter[["dt", "kode", "ch", "loc", "ty", "qty"]],
        df_c[["dt", "kode", "ch", "loc", "ty", "qty"]]
    ], ignore_index=True)

    # Merge LY Gregorian (-1 tahun)
    s_lyg = s_lu.copy()
    s_lyg["dt"] = s_lyg["dt"] + pd.DateOffset(years=1)
    s_lyg = s_lyg.rename(columns={"ty": "ly_g"})

    # Merge LY Fiscal (-364 hari)
    s_lyf = s_lu.copy()
    s_lyf["dt"] = s_lyf["dt"] + pd.Timedelta(days=364)
    s_lyf = s_lyf.rename(columns={"ty": "ly_f"})

    # Merge LW (-7 hari)
    s_lw = s_lu.copy()
    s_lw["dt"] = s_lw["dt"] + pd.Timedelta(days=7)
    s_lw = s_lw.rename(columns={"ty": "lw"})

    combined = combined.merge(s_lyg, on=["dt", "kode"], how="left")
    combined = combined.merge(s_lyf, on=["dt", "kode"], how="left")
    combined = combined.merge(s_lw, on=["dt", "kode"], how="left")

    is_counter = combined["ch"] == "COUNTER"
    for col in ["ly_g", "ly_f", "lw"]:
        combined[col] = np.where(is_counter, combined[col].fillna(0.0), 0.0)

    # Merge Master & Space
    combined = combined.merge(df_m, on="kode", how="left").merge(df_sp, on="kode", how="left")
    combined["div"] = combined["div"].fillna("DIVISI LAIN")
    combined["dpcv"] = combined["dpcv"].fillna("DP")
    combined["grp"] = combined["grp"].fillna("OTHER")
    combined["brd"] = combined["brd"].fillna(combined["kode"])
    combined["space"] = pd.to_numeric(combined["space"], errors="coerce").fillna(1.0).replace(0, 1.0)

    # Merge Target Harian
    combined["TAHUN"] = combined["dt"].dt.year
    combined["BULAN_ANGKA"] = combined["dt"].dt.month
    combined = combined.merge(
        df_tm[["TAHUN", "BULAN_ANGKA", "DEPT", "TARGET_BULANAN"]].rename(columns={"DEPT": "kode"}),
        on=["TAHUN", "BULAN_ANGKA", "kode"], how="left"
    ).merge(df_tdp, on="dt", how="left")
    combined["tgt"] = np.where(
        is_counter,
        combined["TARGET_BULANAN"].fillna(0.0) * combined["pct"].fillna(1.0 / 30.0),
        0.0
    )

    return combined, df_b

# ==========================================
# HEADER & LOAD DATA
# ==========================================
col_h1, col_h2 = st.columns([4, 1])
with col_h1:
    st.markdown("## Retail Executive Intelligence Dashboard 2027")
    st.caption("Arsitektur Server-Side (Streamlit Native) • Aman untuk data yang terus bertambah hingga 500.000+ baris")
with col_h2:
    if st.button("🔄 Refresh Data", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

try:
    df, df_biz = load_data()
except Exception as e:
    st.error(f"Gagal memuat data dari Google Sheets: {e}")
    st.info("Pastikan link spreadsheet sudah diatur ke **Anyone with the link can view** dan nama tab sesuai (`MASTER_DEPT`, `MASTER_SPACE`, `TARGET_MONTHLY`, `TARGET_DAILY_PERCENT`, `SALES_STORE`, `SALES_CHANNEL`, `DAILY_BUSINESS`).")
    st.stop()

if df.empty:
    st.warning("Data kosong. Periksa isi sheet `SALES_STORE`.")
    st.stop()

max_dt = df["dt"].max()
min_dt = df["dt"].min()
ytd_start = pd.Timestamp(year=max_dt.year, month=1, day=1)
mtd_start = max_dt.replace(day=1)
week_start = max_dt - pd.Timedelta(days=max_dt.dayofweek)

# ==========================================
# FILTER BAR
# ==========================================
f1, f2, f3, f4 = st.columns([1.2, 1.2, 1, 1])
with f1:
    periode = st.radio("Periode", ["Daily", "Weekly", "MTD", "YTD", "Custom"], index=2, horizontal=True)
with f2:
    cal_mode = st.radio("Kalender", ["Gregorian", "Fiscal"], index=0, horizontal=True)

if periode == "Daily":
    default_from, default_to = max_dt.date(), max_dt.date()
elif periode == "Weekly":
    default_from, default_to = week_start.date(), max_dt.date()
elif periode == "MTD":
    default_from, default_to = mtd_start.date(), max_dt.date()
elif periode == "YTD":
    default_from, default_to = ytd_start.date(), max_dt.date()
else:
    default_from, default_to = mtd_start.date(), max_dt.date()

with f3:
    d_from = st.date_input("Dari", value=default_from, min_value=min_dt.date(), max_value=max_dt.date())
with f4:
    d_to = st.date_input("Sampai", value=default_to, min_value=min_dt.date(), max_value=max_dt.date())

m1, m2, m3, m4 = st.columns(4)
with m1:
    sel_div = st.multiselect("Divisi", sorted(df["div"].unique()))
with m2:
    sel_dpcv = st.selectbox("DP / CV", ["ALL", "DP", "CV"])
with m3:
    sel_grp = st.multiselect("Group", sorted(df["grp"].unique()))
with m4:
    sel_brd = st.multiselect("Brand", sorted(df["brd"].unique()))

# Filter di server (cepat & hemat RAM browser)
mask = (df["dt"] >= pd.Timestamp(d_from)) & (df["dt"] <= pd.Timestamp(d_to))
if sel_div:
    mask &= df["div"].isin(sel_div)
if sel_dpcv != "ALL":
    mask &= df["dpcv"] == sel_dpcv
if sel_grp:
    mask &= df["grp"].isin(sel_grp)
if sel_brd:
    mask &= df["brd"].isin(sel_brd)

df_f = df.loc[mask].copy()
ly_col = "ly_f" if cal_mode == "Fiscal" else "ly_g"
df_f["ly"] = df_f[ly_col]

df_counter = df_f[df_f["ch"] == "COUNTER"]
df_biz_f = df_biz[(df_biz["dt"] >= pd.Timestamp(d_from)) & (df_biz["dt"] <= pd.Timestamp(d_to))] if not df_biz.empty else pd.DataFrame()

st.success(f"✅ **LIVE GOOGLE SHEETS** — Total baris histori: **{len(df):,}** | Baris sesuai filter: **{len(df_f):,}** | Periode: **{d_from} s/d {d_to}** ({cal_mode})")

# ==========================================
# TABS
# ==========================================
tab_sum, tab_brd = st.tabs(["Summary", "Brand Performance"])

def calc_metrics(sub_df):
    ty = sub_df["ty"].sum()
    ly = sub_df["ly"].sum()
    lw = sub_df["lw"].sum()
    tgt = sub_df["tgt"].sum()
    qty = sub_df["qty"].sum()
    gr = ((ty - ly) / ly * 100) if ly > 0 else 0.0
    gr_lw = ((ty - lw) / lw * 100) if lw > 0 else 0.0
    ach = (ty / tgt * 100) if tgt > 0 else 0.0
    gap = ty - tgt
    return ty, ly, lw, tgt, qty, gr, gr_lw, ach, gap

with tab_sum:
    ty, ly, lw, tgt, qty, gr, gr_lw, ach, gap = calc_metrics(df_counter)
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Sales TY", fmt_rp(ty))
    c2.metric("Sales LY", fmt_rp(ly))
    c3.metric("Growth vs LY", fmt_pct(gr, plus=True))
    c4.metric("Target Berjalan", fmt_rp(tgt))
    c5.metric("Achievement", fmt_pct(ach))
    c6.metric("Gap to Target", fmt_rp(gap))

    # Tren Sales Harian (Counter)
    st.markdown('<div class="sec-title">Tren Sales Harian (Counter)</div>', unsafe_allow_html=True)
    if not df_counter.empty:
        daily = df_counter.groupby("dt", as_index=False)[["ty", "ly", "tgt"]].sum().set_index("dt")
        daily.columns = ["Sales TY", "Sales LY", "Target Harian"]
        st.line_chart(daily, height=280)
    else:
        st.info("Tidak ada data COUNTER pada rentang tanggal/filter ini.")

    # Business Indicators
    st.markdown('<div class="sec-title">Business Indicators</div>', unsafe_allow_html=True)
    trf = df_biz_f["trf"].sum() if not df_biz_f.empty else 0.0
    trx = df_biz_f["trx"].sum() if not df_biz_f.empty else 0.0
    bagsize = (ty / trx) if trx > 0 else 0.0
    upt = (qty / trx) if trx > 0 else 0.0
    aur = (ty / qty) if qty > 0 else 0.0
    ccr = (trx / trf * 100) if trf > 0 else 0.0

    bi_df = pd.DataFrame([{
        "Sales TY": fmt_rp(ty),
        "Traffic": f"{round(trf):,}",
        "TRX": f"{round(trx):,}",
        "QTY": f"{round(qty):,}",
        "Bagsize": f"{round(bagsize):,}",
        "UPT": f"{upt:.2f}",
        "AUR": f"{round(aur):,}",
        "CCR": fmt_pct(ccr),
    }])
    st.dataframe(bi_df, use_container_width=True, hide_index=True)

    # Sales by Channel
    st.markdown('<div class="sec-title">Sales by Channel</div>', unsafe_allow_html=True)
    if not df_f.empty:
        ch_agg = df_f.groupby("ch", as_index=False)[["ty", "ly", "lw", "qty"]].sum()
        tot_ch_ty = ch_agg["ty"].sum()
        ch_agg["Growth %"] = np.where(ch_agg["ly"] > 0, (ch_agg["ty"] - ch_agg["ly"]) / ch_agg["ly"] * 100, 0.0)
        ch_agg["O/U"] = ch_agg["ty"] - ch_agg["ly"]
        ch_agg["Kontri %"] = np.where(tot_ch_ty > 0, ch_agg["ty"] / tot_ch_ty * 100, 0.0)
        ch_agg = ch_agg.sort_values("ty", ascending=False)
        st.dataframe(
            ch_agg.rename(columns={"ch": "Channel", "ty": "Sales TY", "ly": "Sales LY", "lw": "Sales LW", "qty": "QTY"}),
            use_container_width=True,
            hide_index=True
        )

    # Sales Performance per Divisi & DP/CV
    st.markdown('<div class="sec-title">Sales Performance (Divisi / DP-CV)</div>', unsafe_allow_html=True)
    if not df_counter.empty:
        perf = df_counter.groupby(["div", "dpcv"], as_index=False)[["ty", "ly", "tgt", "qty"]].sum()
        sp_map = df_counter.drop_duplicates("kode").groupby(["div", "dpcv"])["space"].sum().reset_index()
        perf = perf.merge(sp_map, on=["div", "dpcv"], how="left")
        perf["space"] = perf["space"].fillna(1.0).replace(0, 1.0)
        perf["Growth %"] = np.where(perf["ly"] > 0, (perf["ty"] - perf["ly"]) / perf["ly"] * 100, 0.0)
        perf["Achv %"] = np.where(perf["tgt"] > 0, perf["ty"] / perf["tgt"] * 100, 0.0)
        perf["Gap Target"] = perf["ty"] - perf["tgt"]
        perf["Productivity"] = perf["ty"] / perf["space"]
        perf = perf.sort_values("ty", ascending=False)
        st.dataframe(
            perf.rename(columns={"div": "Divisi", "dpcv": "DP/CV", "ty": "Sales TY", "ly": "Sales LY", "tgt": "Target"}),
            use_container_width=True,
            hide_index=True
        )

    # Bazaar per Lokasi
    st.markdown('<div class="sec-title">Bazaar per Lokasi</div>', unsafe_allow_html=True)
    df_baz = df_f[df_f["ch"] == "BAZAAR"]
    if not df_baz.empty:
        baz = df_baz.groupby("loc", as_index=False)[["ty", "ly", "qty"]].sum()
        baz["Growth %"] = np.where(baz["ly"] > 0, (baz["ty"] - baz["ly"]) / baz["ly"] * 100, 0.0)
        baz = baz.sort_values("ty", ascending=False)
        st.dataframe(baz.rename(columns={"loc": "Lokasi", "ty": "Sales TY", "ly": "Sales LY", "qty": "QTY"}), use_container_width=True, hide_index=True)
    else:
        st.caption("Tidak ada transaksi Bazaar pada periode/filter ini.")

with tab_brd:
    st.markdown('<div class="sec-title">Top & Bottom Brand Performance</div>', unsafe_allow_html=True)
    if not df_counter.empty:
        b_agg = df_counter.groupby(["kode", "div", "dpcv", "grp", "brd"], as_index=False)[["ty", "ly", "tgt", "qty"]].sum()
        sp_b = df_counter.drop_duplicates("kode")[["kode", "space"]]
        b_agg = b_agg.merge(sp_b, on="kode", how="left")
        b_agg["space"] = b_agg["space"].fillna(1.0).replace(0, 1.0)
        b_agg["O/U"] = b_agg["ty"] - b_agg["ly"]
        b_agg["Growth %"] = np.where(b_agg["ly"] > 0, (b_agg["ty"] - b_agg["ly"]) / b_agg["ly"] * 100, 0.0)
        b_agg["Achv %"] = np.where(b_agg["tgt"] > 0, b_agg["ty"] / b_agg["tgt"] * 100, 0.0)
        b_agg["Gap Target"] = b_agg["ty"] - b_agg["tgt"]
        b_agg["Productivity"] = b_agg["ty"] / b_agg["space"]

        b_sort_mode = st.radio("Urutkan Bottom 10 berdasarkan:", ["Achievement", "Growth vs LY"], horizontal=True)
        col_t1, col_t2 = st.columns(2)
        with col_t1:
            st.markdown("**Top 10 Brands (Sales TY)**")
            st.dataframe(b_agg.sort_values("ty", ascending=False).head(10), use_container_width=True, hide_index=True)
            st.markdown("**Top Growth Contributors (O/U Terbesar)**")
            st.dataframe(b_agg.sort_values("O/U", ascending=False).head(10), use_container_width=True, hide_index=True)
        with col_t2:
            st.markdown(f"**Bottom 10 Brands ({b_sort_mode})**")
            sc = "Achv %" if b_sort_mode == "Achievement" else "Growth %"
            st.dataframe(b_agg.sort_values(sc, ascending=True).head(10), use_container_width=True, hide_index=True)
            st.markdown("**Top Decline Contributors (O/U Terendah)**")
            st.dataframe(b_agg.sort_values("O/U", ascending=True).head(10), use_container_width=True, hide_index=True)
    else:
        st.info("Tidak ada data brand pada periode/filter ini.")
