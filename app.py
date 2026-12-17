import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import numpy as np
import json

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
    .stApp { background-color: #0B1222; }
    .block-container {
        padding: 0 !important;
        max-width: 100% !important;
    }
    iframe {
        display: block;
        width: 100% !important;
        height: 100vh !important;
        border: none !important;
    }
    header, footer, #MainMenu {visibility: hidden; height: 0;}
</style>
""", unsafe_allow_html=True)

# ==========================================
# GENERATOR DATA SIMULASI (DI-CACHE AGAR CEPAT)
# ==========================================
@st.cache_data(ttl=3600)
def load_data():
    np.random.seed(2026)

    master_rows = [
        ("1101", "DIVISI 1", "DP", "YOUNG FASHION", "NEVADA", 145),
        ("1102", "DIVISI 1", "DP", "LADIES CONTEMP", "CNX", 125),
        ("1201", "DIVISI 1", "CV", "INTIMATE", "YOUNG HEARTS", 70),
        ("1202", "DIVISI 1", "CV", "FRAGRANCE", "FOXIS", 55),
        ("2101", "DIVISI 2", "DP", "LADIES SHOES", "SAINT YVES", 130),
        ("2102", "DIVISI 2", "DP", "LADIES SHOES", "VOLO", 110),
        ("2201", "DIVISI 2", "CV", "ACTIVE SHOES", "PRECISE", 85),
        ("3101", "DIVISI 3", "DP", "MEN YOUNG CASUAL", "NEVADA", 165),
        ("3102", "DIVISI 3", "DP", "MEN CONTEMP CASUAL", "COLE", 150),
        ("3103", "DIVISI 3", "DP", "MEN FORMAL", "COLE", 95),
        ("3104", "DIVISI 3", "DP", "SUKO MEN", "SUKO SPORTS MEN", 115),
        ("3201", "DIVISI 3", "CV", "MEN CONTEMP CASUAL", "SCOTCH & CO", 105),
        ("3202", "DIVISI 3", "CV", "MEN YOUNG CASUAL", "LEVIS JEANS", 100),
        ("3203", "DIVISI 3", "CV", "MEN FORMAL", "ALISAN", 90),
        ("3204", "DIVISI 3", "CV", "MEN FORMAL", "JOBB", 88),
        ("3205", "DIVISI 3", "CV", "MEN FORMAL", "CARDINAL", 85),
        ("3206", "DIVISI 3", "CV", "MEN FORMAL", "BALIARSI", 80),
        ("3207", "DIVISI 3", "CV", "MEN CONTEMP CASUAL", "RICARDO", 78),
        ("3208", "DIVISI 3", "CV", "MEN FORMAL", "ARNON BROOK", 60),
        ("3209", "DIVISI 3", "CV", "TRAVEL", "KOOPER", 105),
        ("3210", "DIVISI 3", "CV", "TRAVEL", "LOJEL", 95),
        ("4101", "DIVISI 4", "DP", "CHILDREN GIRLS", "LITTLE M", 98),
        ("4102", "DIVISI 4", "DP", "CHILDREN GIRLS", "NEVADA", 92),
        ("4103", "DIVISI 4", "DP", "CHILDREN BOYS", "NEVADA KIDS", 96),
        ("4201", "DIVISI 4", "CV", "CHILDREN SHOES", "HOMYPED", 75),
    ]
    df_master = pd.DataFrame(master_rows, columns=["Kode", "Divisi", "DP_CV", "Group", "Brand", "Space"])

    dates = pd.date_range("2026-11-01", "2026-12-13", freq="D")
    bazaar_locs = ["GF In front of Hyfresh", "Tenth Avenue"]

    records = []
    for d in dates:
        is_weekend = d.dayofweek >= 5
        day_mult = 1.95 if is_weekend else 1.0
        for _, m in df_master.iterrows():
            base_ty = np.random.uniform(1_800_000, 6_500_000) * day_mult
            if m["Brand"] in ["NEVADA", "COLE", "SCOTCH & CO", "LITTLE M", "ALISAN", "JOBB", "CARDINAL"]:
                base_ty *= 1.45
            if m["Brand"] in ["KOOPER", "LOJEL", "YOUNG HEARTS"]:
                s_ly_mult = np.random.uniform(1.45, 1.95)
            elif m["Brand"] in ["PRECISE", "FOXIS", "SUKO SPORTS MEN"]:
                s_ly_mult = np.random.uniform(1.5, 2.0)
                base_ty *= 0.25
            else:
                s_ly_mult = np.random.uniform(0.92, 1.08)

            s_ty = base_ty * np.random.uniform(0.86, 0.94)
            s_ly_greg = s_ty * s_ly_mult
            s_ly_fisc = s_ty * (s_ly_mult * np.random.uniform(0.96, 1.04))
            s_lw = s_ty * np.random.uniform(0.82, 1.08)
            tgt = s_ty * (np.random.uniform(0.78, 0.95) if m["Brand"] not in ["PRECISE","FOXIS","SUKO SPORTS MEN"] else np.random.uniform(5.0, 9.0))
            if m["Brand"] == "ARNON BROOK":
                s_ty = -np.random.uniform(2_000, 12_000)
                s_ly_greg = s_ty * 1.02
                s_ly_fisc = s_ty * 1.04
                s_lw = s_ty * 0.95
                tgt = 8_000

            qty = max(1, int(abs(s_ty) / np.random.uniform(140_000, 210_000)))
            trx = max(1, int(qty / np.random.uniform(2.0, 2.7)))
            trf = int(trx * np.random.uniform(1.15, 1.32))
            records.append({
                "date": d.strftime("%Y-%m-%d"),
                "kode": m["Kode"], "div": m["Divisi"], "dpcv": m["DP_CV"],
                "grp": m["Group"], "brd": m["Brand"], "space": int(m["Space"]),
                "ch": "COUNTER", "loc": "",
                "ty": round(s_ty), "ly_g": round(s_ly_greg), "ly_f": round(s_ly_fisc),
                "lw": round(s_lw), "tgt": round(tgt), "qty": qty, "trx": trx, "trf": trf
            })
            if np.random.rand() < 0.22 and s_ty > 0:
                ch2 = np.random.choice(["BAZAAR", "SHOP & TALK", "B2B"], p=[0.42, 0.35, 0.23])
                s2_ty = base_ty * np.random.uniform(0.08, 0.18)
                s2_ly_g = s2_ty * np.random.uniform(1.08, 1.55)
                s2_ly_f = s2_ly_g * np.random.uniform(0.95, 1.05)
                s2_lw = s2_ty * np.random.uniform(0.80, 1.15)
                q2 = max(1, int(s2_ty / np.random.uniform(130_000, 320_000)))
                t2 = max(1, int(q2 / np.random.uniform(0.85, 2.1)))
                loc = np.random.choice(bazaar_locs, p=[0.72, 0.28]) if ch2 == "BAZAAR" else ""
                records.append({
                    "date": d.strftime("%Y-%m-%d"),
                    "kode": m["Kode"], "div": m["Divisi"], "dpcv": m["DP_CV"],
                    "grp": m["Group"], "brd": m["Brand"], "space": int(m["Space"]),
                    "ch": ch2, "loc": loc,
                    "ty": round(s2_ty), "ly_g": round(s2_ly_g), "ly_f": round(s2_ly_f),
                    "lw": round(s2_lw), "tgt": round(s2_ty * 0.9), "qty": q2, "trx": t2, "trf": t2
                })
    return records

raw_records = load_data()
data_json = json.dumps(raw_records)

html_app = f"""
<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
  html, body {{
    margin: 0; padding: 14px 18px 60px 18px;
    background: #0B1222; color: #E2E8F0; font-size: 12.5px;
    overflow-y: auto;
  }}
  /* HEADER */
  .header {{
    display: flex; justify-content: space-between; align-items: center;
    padding-bottom: 14px; border-bottom: 1px solid #1E293B; margin-bottom: 14px; flex-wrap: wrap; gap: 10px;
  }}
  .h-title {{ font-size: 20px; font-weight: 800; color: #FFFFFF; letter-spacing: 0.2px; }}
  .h-sub {{ font-size: 11.5px; color: #94A3B8; margin-top: 2px; }}
  .h-actions {{ display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }}
  .seg-tab {{ display: flex; background: #111C33; border: 1px solid #243554; border-radius: 8px; overflow: hidden; }}
  .seg-tab button {{
    background: transparent; border: none; color: #CBD5E1; padding: 7px 14px;
    font-size: 12px; font-weight: 600; cursor: pointer;
  }}
  .seg-tab button.active {{ background: #FFFFFF; color: #0F172A; font-weight: 700; }}
  .btn-top {{
    background: #142038; border: 1px solid #2B3E63; color: #E2E8F0;
    padding: 7px 12px; border-radius: 7px; font-size: 11.5px; font-weight: 600; cursor: pointer;
  }}
  .btn-top:hover {{ background: #1E3256; }}
  .btn-top.primary {{ background: #FFFFFF; color: #0F172A; border-color: #FFFFFF; font-weight: 700; }}

  /* FILTER PANEL */
  .filter-row {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; margin-bottom: 10px; }}
  .fg {{ display: flex; flex-direction: column; gap: 4px; }}
  .fg label {{ font-size: 10px; font-weight: 700; color: #94A3B8; text-transform: uppercase; letter-spacing: 0.5px; }}
  .btn-grp {{ display: flex; background: #111C33; border: 1px solid #243554; border-radius: 7px; overflow: hidden; }}
  .btn-grp button {{
    background: transparent; border: none; border-right: 1px solid #1E2D4A; color: #CBD5E1;
    padding: 7px 15px; font-size: 12px; font-weight: 600; cursor: pointer;
  }}
  .btn-grp button:last-child {{ border-right: none; }}
  .btn-grp button.active {{ background: #264170; color: #FFFFFF; font-weight: 700; }}
  select, input[type="date"] {{
    background: #111C33; border: 1px solid #243554; color: #F1F5F9;
    padding: 7px 10px; border-radius: 7px; font-size: 12px; outline: none; min-width: 120px;
  }}

  /* MULTI-SELECT CHECKBOX DROPDOWN */
  .ms-wrap {{ position: relative; min-width: 190px; }}
  .ms-btn {{
    width: 100%; background: #111C33; border: 1px solid #243554; color: #F1F5F9;
    padding: 7px 10px; border-radius: 7px; font-size: 12px; text-align: left; cursor: pointer;
    display: flex; justify-content: space-between; align-items: center;
  }}
  .ms-drop {{
    display: none; position: absolute; top: 105%; left: 0; min-width: 255px; z-index: 99;
    background: #111C33; border: 1px solid #334B75; border-radius: 9px; padding: 10px;
    box-shadow: 0 12px 30px rgba(0,0,0,0.6);
  }}
  .ms-drop.open {{ display: block; }}
  .ms-search {{
    width: 100%; background: #0B1222; border: 1px solid #2B3E63; color: #FFFFFF;
    padding: 6px 8px; border-radius: 6px; font-size: 12px; margin-bottom: 8px; outline: none;
  }}
  .ms-actions {{ display: flex; gap: 6px; margin-bottom: 8px; }}
  .ms-actions button {{
    background: #1E3256; border: 1px solid #334B75; color: #E2E8F0;
    padding: 4px 9px; border-radius: 5px; font-size: 11px; cursor: pointer;
  }}
  .ms-list {{ max-height: 210px; overflow-y: auto; display: flex; flex-direction: column; gap: 4px; }}
  .ms-item {{ display: flex; align-items: center; gap: 8px; padding: 4px 6px; border-radius: 5px; cursor: pointer; font-size: 11.5px; color: #CBD5E1; }}
  .ms-item:hover {{ background: #1B2B4B; }}
  .ms-item input {{ accent-color: #60A5FA; cursor: pointer; }}

  .sim-banner {{
    background: #1F2418; border: 1px solid #6B5D1E; color: #FDE047;
    padding: 8px 14px; border-radius: 8px; font-size: 11.5px; margin: 10px 0 12px 0;
  }}
  .card {{ background: #111C33; border: 1px solid #213252; border-radius: 11px; padding: 16px; margin-bottom: 14px; }}
  .sec-title {{
    font-size: 14px; font-weight: 800; color: #FFFFFF; margin: 18px 0 10px 0;
    padding-left: 10px; border-left: 3px solid #60A5FA; display: flex; align-items: center; gap: 8px;
  }}
  .sec-title span.sub {{ font-weight: 400; font-size: 11.5px; color: #94A3B8; }}
  .card-title-row {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }}
  .card-title {{ font-size: 13px; font-weight: 700; color: #93C5FD; }}
  .legend {{ display: flex; gap: 14px; font-size: 11px; color: #CBD5E1; align-items: center; }}
  .lg-dot {{ display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 4px; }}
  .lg-line {{ display: inline-block; width: 14px; height: 2px; margin-right: 4px; vertical-align: middle; }}

  .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(145px, 1fr)); gap: 10px; margin-bottom: 10px; }}
  .kpi-card {{ background: #111C33; border: 1px solid #213252; border-radius: 10px; padding: 12px 13px; }}
  .kpi-lbl {{ font-size: 10.5px; color: #94A3B8; margin-bottom: 5px; }}
  .kpi-val {{ font-size: 17px; font-weight: 800; color: #FFFFFF; }}
  .pos {{ color: #4ADE80 !important; }}
  .neg {{ color: #F87171 !important; }}
  .runrate-bar {{
    background: #111C33; border: 1px solid #213252; border-radius: 8px;
    padding: 9px 14px; font-size: 12px; color: #CBD5E1; display: flex; gap: 22px; flex-wrap: wrap; margin-bottom: 14px;
  }}
  .runrate-bar b {{ color: #FFFFFF; }}

  .tbl-wrap {{ overflow-x: auto; border: 1px solid #213252; border-radius: 9px; background: #0E172A; margin-bottom: 12px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 11.8px; }}
  th {{
    background: #162440; color: #93C5FD; font-weight: 700; font-size: 10.3px;
    text-transform: uppercase; letter-spacing: 0.35px; text-align: right;
    padding: 8px 10px; border-bottom: 1px solid #243554; white-space: nowrap;
  }}
  th.left, td.left {{ text-align: left; }}
  th:first-child {{ text-align: left; }}
  td {{ padding: 7.5px 10px; border-bottom: 1px solid #1A2945; text-align: right; white-space: nowrap; color: #E2E8F0; }}
  td:first-child {{ text-align: left; }}
  tr.lvl-0 {{ background: #13203A; font-weight: 700; cursor: pointer; }}
  tr.lvl-1 {{ background: #101B31; font-weight: 600; cursor: pointer; }}
  tr.lvl-2 {{ background: #0D1628; font-weight: 500; cursor: pointer; }}
  tr.lvl-3 {{ background: #0B1222; color: #CBD5E1; }}
  tr.total-row {{ background: #162440; font-weight: 800; color: #FFFFFF; border-top: 1px solid #334B75; }}
  tr.grand-total {{ background: #1E335C; font-weight: 900; color: #FFFFFF; border-top: 2px solid #60A5FA; }}
  .tg {{
    display: inline-flex; width: 15px; height: 15px; align-items: center; justify-content: center;
    border: 1px solid #60A5FA; border-radius: 3px; color: #93C5FD; font-size: 11px; font-weight: 800;
    margin-right: 6px; line-height: 1;
  }}
  .ctrl-btns {{ display: flex; gap: 6px; margin-bottom: 6px; }}
  .ctrl-btns button {{
    background: #142038; border: 1px solid #2B3E63; color: #E2E8F0;
    padding: 5px 11px; border-radius: 6px; font-size: 11px; font-weight: 600; cursor: pointer;
  }}
  .hint {{ font-size: 11px; color: #94A3B8; margin-bottom: 8px; }}

  .donut-grid {{ display: grid; grid-template-columns: 260px 1fr; gap: 24px; align-items: center; }}
  .ch-row {{ display: flex; justify-content: space-between; align-items: center; padding: 10px 0; border-bottom: 1px solid #1E2D4A; font-size: 12.5px; }}
  .ch-row:last-child {{ border-bottom: none; }}
  .ch-dot {{ display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 8px; }}

  .ana-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; margin-bottom: 24px; }}
  .ana-box {{ background: #0E172A; border: 1px solid #213252; border-radius: 10px; padding: 14px 16px; }}
  .ana-box.pos-b {{ border-top: 3px solid #22C55E; }}
  .ana-box.neg-b {{ border-top: 3px solid #EF4444; }}
  .ana-box.act-b {{ border-top: 3px solid #3B82F6; }}
  .ana-title {{ font-size: 13px; font-weight: 800; margin-bottom: 10px; }}
  .ana-box ul, .ana-box ol {{ margin: 0; padding-left: 16px; color: #CBD5E1; line-height: 1.55; font-size: 11.8px; }}
  .ana-box li {{ margin-bottom: 6px; }}

  #chart-tip {{
    display: none; position: fixed; z-index: 200; pointer-events: none;
    background: #0F172A; border: 1px solid #3B82F6; border-radius: 8px;
    padding: 9px 12px; font-size: 11.5px; color: #E2E8F0; box-shadow: 0 10px 25px rgba(0,0,0,0.6);
  }}

  /* PERBAIKAN PRINT PDF A4 & A3 AGAR FULL TIDAK TERPOTONG */
  @media print {{
    * {{ -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }}
    html, body {{ width: 100% !important; margin: 0 !important; padding: 4px !important; background: #0B1222 !important; overflow: visible !important; }}
    .h-actions, .filter-row, .sim-banner, .ctrl-btns, .hint {{ display: none !important; }}
    .tbl-wrap {{ overflow: visible !important; page-break-inside: avoid; }}
    table {{ font-size: 8.5px !important; width: 100% !important; table-layout: auto !important; }}
    th, td {{ padding: 4px 5px !important; white-space: normal !important; }}
    .card, .ana-box {{ page-break-inside: avoid; }}
  }}
</style>
<style id="print-page-style">@page {{ size: A4 landscape; margin: 6mm; }}</style>
</head>
<body>

<div class="header">
  <div>
    <div class="h-title">Retail Executive Intelligence Dashboard 2027</div>
    <div class="h-sub">Data penjualan terakhir: 13 Des 2026 • Kalender Gregorian (sama tanggal) &amp; Fiscal (−364 hari / hari ke hari)</div>
  </div>
  <div class="h-actions">
    <div class="seg-tab" id="page-tabs">
      <button data-tab="summary" class="active">Summary</button>
      <button data-tab="brand">Brand Performance</button>
    </div>
    <button class="btn-top" onclick="refreshDashboard()">Refresh Data</button>
    <button class="btn-top" onclick="printPDF('A4')">PDF A4</button>
    <button class="btn-top" onclick="printPDF('A3')">PDF A3</button>
    <button class="btn-top" onclick="exportExcelCSV()">Excel</button>
    <button class="btn-top primary" onclick="document.documentElement.requestFullscreen && document.documentElement.requestFullscreen()">Presentation</button>
  </div>
</div>

<!-- FILTER BARIS 1 -->
<div class="filter-row">
  <div class="fg">
    <label>Periode</label>
    <div class="btn-grp" id="periode-grp">
      <button data-p="daily">Daily</button>
      <button data-p="weekly">Weekly</button>
      <button data-p="mtd" class="active">MTD</button>
      <button data-p="ytd">YTD</button>
    </div>
  </div>
  <div class="fg"><label>Tahun</label><select id="f-year"><option value="2026" selected>2026</option></select></div>
  <div class="fg"><label>Bulan</label><select id="f-month"><option value="12" selected>Desember</option><option value="11">November</option></select></div>
  <div class="fg">
    <label>Minggu (Senin–Minggu)</label>
    <select id="f-week">
      <option value="2026-12-07|2026-12-13" selected>Week-50 • 7 Des — 13 Des</option>
      <option value="2026-11-30|2026-12-06">Week-49 • 30 Nov — 6 Des</option>
      <option value="2026-11-23|2026-11-29">Week-48 • 23 Nov — 29 Nov</option>
    </select>
  </div>
  <div class="fg"><label>Dari</label><input type="date" id="f-from" value="2026-12-01"></div>
  <div class="fg"><label>Sampai</label><input type="date" id="f-to" value="2026-12-10"></div>
  <div class="fg">
    <label>Kalender</label>
    <div class="btn-grp" id="cal-grp">
      <button data-c="Gregorian" class="active">Gregorian</button>
      <button data-c="Fiscal">Fiscal</button>
    </div>
  </div>
</div>

<!-- FILTER BARIS 2 -->
<div class="filter-row">
  <div class="fg"><label>Divisi</label><div class="ms-wrap" id="ms-div"></div></div>
  <div class="fg"><label>DP / CV</label><select id="f-dpcv" style="min-width:140px;"><option value="ALL">DP + CV</option><option value="DP">DP</option><option value="CV">CV</option></select></div>
  <div class="fg"><label>Group (Multi-Ceklis)</label><div class="ms-wrap" id="ms-grp"></div></div>
  <div class="fg"><label>Brand (Multi-Ceklis)</label><div class="ms-wrap" id="ms-brd"></div></div>
</div>

<div class="sim-banner">
  ⚠ Mode <b>Gregorian</b> membandingkan <b>tanggal yang sama</b> tahun lalu. Mode <b>Fiscal</b> membandingkan <b>hari ke hari yang setara (−364 hari / 52 minggu)</b>.
</div>

<div style="font-size:11.5px;color:#94A3B8;margin-bottom:10px;" id="period-info"></div>

<!-- HALAMAN 1: SUMMARY -->
<div id="page-summary">
  <div class="card">
    <div class="card-title-row">
      <div class="card-title">Tren Sales Harian</div>
      <div class="legend">
        <span><span class="lg-dot" style="background:#7AA2F7;"></span>Sales TY</span>
        <span><span class="lg-line" style="background:#94A3B8;"></span>Sales LY</span>
        <span id="lg-lw" style="display:none;"><span class="lg-line" style="background:#34D399;"></span>Sales LW</span>
        <span><span class="lg-line" style="border-top:2px dashed #F59E0B;"></span>Target Harian</span>
      </div>
    </div>
    <svg id="trend-svg" width="100%" height="230" viewBox="0 0 1100 230" preserveAspectRatio="none"></svg>
  </div>

  <div class="kpi-grid" id="kpi-grid"></div>
  <div class="runrate-bar" id="runrate-bar"></div>

  <div class="sec-title">Business Indicators</div>
  <div class="tbl-wrap"><table id="bi-table"></table></div>

  <div class="sec-title">Sales by Channel</div>
  <div class="card">
    <div class="card-title-row">
      <div class="card-title">Kontribusi Sales per Channel</div>
      <div style="font-size:11px;color:#94A3B8;" id="ch-period-lbl"></div>
    </div>
    <div class="donut-grid">
      <svg id="donut-svg" width="240" height="240" viewBox="0 0 240 240"></svg>
      <div id="ch-legend"></div>
    </div>
  </div>

  <div class="ctrl-btns">
    <button onclick="expandAll('ch')">Buka semua</button>
    <button onclick="collapseAll('ch')">Tutup semua</button>
  </div>
  <div class="hint">Klik tanda + pada channel untuk melihat <b>DIVISI 1–4 → DP/CV → Group → Brand</b> (saat Weekly tampil <b>TW vs LW vs LY</b>).</div>
  <div class="tbl-wrap"><table id="ch-tree-table"></table></div>

  <div class="sec-title">Indikator Bisnis per Channel</div>
  <div class="tbl-wrap"><table id="ch-bi-table"></table></div>

  <div class="sec-title">Sales Performance</div>
  <div class="ctrl-btns">
    <button onclick="expandAll('perf')">Buka semua</button>
    <button onclick="collapseAll('perf')">Tutup semua</button>
  </div>
  <div class="hint">Klik tanda + untuk membuka bertingkat: Divisi → DP/CV → Group → Brand. Dilengkapi <b>TOTAL DP STORE</b>, <b>TOTAL CV STORE</b>, dan <b>GRAND TOTAL STORE</b>.</div>
  <div class="tbl-wrap"><table id="perf-table"></table></div>

  <!-- KHUSUS WEEKLY: SALES PER HARI (SENIN-MINGGU) -->
  <div id="weekly-daily-wrap" style="display:none;">
    <div class="sec-title">Sales per Hari (Senin–Minggu) <span class="sub">(TW vs LW vs LY)</span></div>
    <div class="tbl-wrap"><table id="weekly-daily-table"></table></div>
  </div>

  <div class="sec-title">Bazaar per Lokasi</div>
  <div class="tbl-wrap"><table id="baz-table"></table></div>

  <div class="sec-title">▼ Analisis Data &amp; Action Plan <span class="sub">(mengikuti filter aktif)</span></div>
  <div class="ana-grid" id="ana-grid"></div>
</div>

<!-- HALAMAN 2: BRAND PERFORMANCE -->
<div id="page-brand" style="display:none;">
  <div style="display:flex;align-items:center;gap:10px;margin-bottom:12px;">
    <span style="font-size:11px;font-weight:700;color:#94A3B8;text-transform:uppercase;">Bottom 10 By</span>
    <div class="btn-grp" id="b10-grp">
      <button data-b="ach" class="active">Achievement</button>
      <button data-b="gr">Growth vs LY</button>
    </div>
  </div>
  <div class="card">
    <div class="card-title-row">
      <div class="card-title">Top 10 Brand: Sales TY vs LY</div>
      <div class="legend"><span><span class="lg-dot" style="background:#7AA2F7;"></span>Sales TY</span><span><span class="lg-line" style="background:#94A3B8;"></span>Sales LY</span></div>
    </div>
    <svg id="top10-svg" width="100%" height="240" viewBox="0 0 1100 240" preserveAspectRatio="none"></svg>
  </div>
  <div class="sec-title">Top 10 Brands <span class="sub">(berdasarkan Sales TY)</span></div>
  <div class="tbl-wrap"><table id="tbl-top10"></table></div>
  <div class="sec-title">Bottom 10 Brands <span class="sub" id="b10-sub">(Achievement terendah)</span></div>
  <div class="tbl-wrap"><table id="tbl-bot10"></table></div>
  <div class="sec-title">Top Growth Contributors <span class="sub">(kenaikan nominal terbesar vs LY)</span></div>
  <div class="tbl-wrap"><table id="tbl-top-growth"></table></div>
  <div class="sec-title">Top Decline Contributors <span class="sub">(penurunan nominal terbesar vs LY)</span></div>
  <div class="tbl-wrap"><table id="tbl-top-decline"></table></div>
</div>

<div id="chart-tip"></div>

<script>
const RAW = {data_json};
const CH_ORDER = ["COUNTER", "BAZAAR", "SHOP & TALK", "B2B"];
const CH_COLORS = {{ "COUNTER": "#7AA2F7", "BAZAAR": "#34D399", "SHOP & TALK": "#FBBF24", "B2B": "#C084FC" }};
const HARI = ["Minggu", "Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu"];
const HARI_S = ["Min", "Sen", "Sel", "Rab", "Kam", "Jum", "Sab"];
const BLN = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];

let state = {{
  tab: "summary", b10By: "ach", periode: "mtd", cal: "Gregorian",
  from: "2026-12-01", to: "2026-12-10",
  selDiv: new Set(), dpcv: "ALL", selGrp: new Set(), selBrd: new Set(),
  expCh: new Set(), expChBi: new Set(["COUNTER"]), expPerf: new Set()
}};

function refreshDashboard() {{
  try {{ window.top.location.reload(); }} catch(e) {{ window.location.reload(); }}
}}
function printPDF(size) {{
  document.getElementById("print-page-style").textContent = `@page {{ size: ${{size}} landscape; margin: 5mm; }}`;
  setTimeout(() => window.print(), 120);
}}
function exportExcelCSV() {{
  const rows = getFiltered();
  const isF = state.cal === "Fiscal";
  const hdr = ["Tanggal","Kode","Divisi","DP_CV","Group","Brand","Channel","Lokasi_Bazaar","Space_m2","Sales_TY","Sales_LY","Sales_LW","Target","Qty","Trx","Traffic"];
  const lines = [hdr.join(",")];
  rows.forEach(r => {{
    const ly = isF ? r.ly_f : r.ly_g;
    lines.push([r.date, r.kode, `"${{r.div}}"`, r.dpcv, `"${{r.grp}}"`, `"${{r.brd}}"`, `"${{r.ch}}"`, `"${{r.loc}}"`, r.space, r.ty, ly, r.lw, r.tgt, r.qty, r.trx, r.trf].join(","));
  }});
  const blob = new Blob([String.fromCharCode(0xFEFF) + lines.join(String.fromCharCode(10))], {{ type: "text/csv;charset=utf-8;" }});
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `Retail_Dashboard_${{state.periode}}_${{state.cal}}_${{state.from}}_${{state.to}}.csv`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}}

function fmtRpShort(n) {{
  const s = n < 0 ? "-" : ""; const a = Math.abs(n);
  if (a >= 1e9) return s + "Rp " + (a/1e9).toFixed(2).replace(".",",") + " M";
  if (a >= 1e6) return s + "Rp " + (a/1e6).toFixed(1).replace(".",",") + " jt";
  return s + "Rp " + Math.round(a).toLocaleString("id-ID");
}}
function fmtValShort(n) {{
  const s = n < 0 ? "-" : ""; const a = Math.abs(n);
  if (a >= 1e9) return s + (a/1e9).toFixed(2).replace(".",",") + " M";
  if (a >= 1e6) return s + (a/1e6).toFixed(1).replace(".",",") + " jt";
  return s + Math.round(a).toLocaleString("id-ID");
}}
function fmtInt(n) {{ return Math.round(n).toLocaleString("id-ID"); }}
function fmtPct(n, plus=false) {{ return ((plus && n > 0) ? "+" : "") + n.toFixed(1).replace(".",",") + "%"; }}
function fmtD(iso) {{ const d = new Date(iso+"T00:00:00"); return d.getDate()+" "+BLN[d.getMonth()]+" "+d.getFullYear(); }}
function gCls(v) {{ return v >= 0 ? "pos" : "neg"; }}
function aCls(v) {{ return v >= 100 ? "pos" : "neg"; }}

function buildMS(id, labelAll, items, selectedSet, onChange) {{
  const wrap = document.getElementById(id);
  const txt = selectedSet.size === 0 ? labelAll : (selectedSet.size === 1 ? [...selectedSet][0] : selectedSet.size + " dipilih");
  wrap.innerHTML = `<button type="button" class="ms-btn"><span>${{txt}}</span><span>▾</span></button>
    <div class="ms-drop"><input type="text" class="ms-search" placeholder="Cari..."><div class="ms-actions">
    <button type="button" class="ms-all">Pilih semua</button><button type="button" class="ms-rst">Reset</button></div><div class="ms-list"></div></div>`;
  const btn = wrap.querySelector(".ms-btn"), drop = wrap.querySelector(".ms-drop"), srch = wrap.querySelector(".ms-search"), list = wrap.querySelector(".ms-list");
  function drawList(q="") {{
    const ql = q.toLowerCase();
    list.innerHTML = items.filter(x => x.toLowerCase().includes(ql)).map(x => `<label class="ms-item"><input type="checkbox" value="${{x}}" ${{selectedSet.has(x)?"checked":""}}><span>${{x}}</span></label>`).join("");
    list.querySelectorAll("input").forEach(cb => {{
      cb.onchange = () => {{ if (cb.checked) selectedSet.add(cb.value); else selectedSet.delete(cb.value); btn.querySelector("span").textContent = selectedSet.size===0?labelAll:(selectedSet.size===1?[...selectedSet][0]:selectedSet.size+" dipilih"); onChange(); }};
    }});
  }}
  drawList();
  btn.onclick = (e) => {{ e.stopPropagation(); document.querySelectorAll(".ms-drop").forEach(d=>{{if(d!==drop)d.classList.remove("open");}}); drop.classList.toggle("open"); }};
  srch.oninput = () => drawList(srch.value);
  drop.onclick = (e) => e.stopPropagation();
  wrap.querySelector(".ms-all").onclick = () => {{ items.forEach(x=>selectedSet.add(x)); drawList(srch.value); onChange(); }};
  wrap.querySelector(".ms-rst").onclick = () => {{ selectedSet.clear(); drawList(srch.value); onChange(); }};
}}
document.addEventListener("click", () => document.querySelectorAll(".ms-drop").forEach(d=>d.classList.remove("open")));

function getFiltered() {{
  return RAW.filter(r => {{
    if (r.date < state.from || r.date > state.to) return false;
    if (state.selDiv.size > 0 && !state.selDiv.has(r.div)) return false;
    if (state.dpcv !== "ALL" && r.dpcv !== state.dpcv) return false;
    if (state.selGrp.size > 0 && !state.selGrp.has(r.grp)) return false;
    if (state.selBrd.size > 0 && !state.selBrd.has(r.brd)) return false;
    return true;
  }});
}}

function agg(rows) {{
  const isF = state.cal === "Fiscal";
  let ty=0, ly=0, lw=0, tgt=0, qty=0, trx=0, trf=0;
  const spMap = {{}};
  rows.forEach(r => {{
    ty+=r.ty; ly+=(isF?r.ly_f:r.ly_g); lw+=r.lw; tgt+=r.tgt; qty+=r.qty; trx+=r.trx; trf+=r.trf;
    spMap[r.kode] = r.space;
  }});
  const sp = Object.values(spMap).reduce((a,b)=>a+b, 0) || 1;
  const gr = ly>0 ? (ty-ly)/ly*100 : (ly<0 ? (ty-ly)/Math.abs(ly)*100 : 0);
  const grLw = lw>0 ? (ty-lw)/lw*100 : 0;
  const ach = tgt>0 ? ty/tgt*100 : 0;
  const bag = trx>0 ? ty/trx : 0, upt = trx>0 ? qty/trx : 0, aur = qty>0 ? ty/qty : 0, ccr = trf>0 ? trx/trf*100 : 0;
  const lyQty = qty * (ly!==0&&ty!==0 ? Math.abs(ly/ty) : 1);
  const lyTrx = trx * (ly!==0&&ty!==0 ? Math.abs(ly/ty)*1.02 : 1);
  const lyTrf = trf * (ly!==0&&ty!==0 ? Math.abs(ly/ty)*1.06 : 1);
  const lwQty = qty * (lw!==0&&ty!==0 ? Math.abs(lw/ty) : 1);
  const lwTrx = trx * (lw!==0&&ty!==0 ? Math.abs(lw/ty)*1.01 : 1);
  return {{ ty, ly, lw, tgt, qty, trx, trf, sp, gr, grLw, ou:ty-ly, ach, gap:ty-tgt, prod:ty/sp, bag, upt, aur, ccr, lyQty, lyTrx, lyTrf, lwQty, lwTrx }};
}}

function renderTrend(rows) {{
  const isF = state.cal === "Fiscal";
  const isW = state.periode === "weekly";
  document.getElementById("lg-lw").style.display = isW ? "inline" : "none";
  const byDate = {{}};
  rows.forEach(r => {{
    if (!byDate[r.date]) byDate[r.date] = {{ ty:0, ly:0, lw:0, tgt:0 }};
    byDate[r.date].ty+=r.ty; byDate[r.date].ly+=(isF?r.ly_f:r.ly_g); byDate[r.date].lw+=r.lw; byDate[r.date].tgt+=r.tgt;
  }});
  const dates = Object.keys(byDate).sort();
  const svg = document.getElementById("trend-svg");
  if (!dates.length) {{ svg.innerHTML=""; return; }}
  const W=1100, H=230, padL=55, padR=20, padT=18, padB=32;
  const maxV = Math.max(...dates.map(d => Math.max(byDate[d].ty, byDate[d].ly, isW?byDate[d].lw:0, byDate[d].tgt))) * 1.18 || 1;
  const stepX = (W - padL - padR) / dates.length, bw = Math.min(48, stepX * 0.56);
  const yOf = v => padT + (1 - v/maxV) * (H - padT - padB);
  let s = "";
  for (let i=0; i<=4; i++) {{
    const v = maxV * i / 4, y = yOf(v);
    s += `<line x1="${{padL}}" y1="${{y}}" x2="${{W-padR}}" y2="${{y}}" stroke="#1E2D4A" stroke-dasharray="3,4"/>`;
    s += `<text x="${{padL-8}}" y="${{y+4}}" fill="#94A3B8" font-size="10.5" text-anchor="end">${{fmtValShort(v)}}</text>`;
  }}
  let lyPts=[], lwPts=[], tgtPts=[];
  dates.forEach((d, i) => {{
    const cx = padL + i*stepX + stepX/2, o = byDate[d], yTy = yOf(Math.max(0, o.ty));
    s += `<rect class="t-bar" data-d="${{d}}" x="${{cx-bw/2}}" y="${{yTy}}" width="${{bw}}" height="${{Math.max(2,(H-padB)-yTy)}}" rx="3" fill="#7AA2F7" style="cursor:pointer"/>`;
    lyPts.push(`${{cx}},${{yOf(Math.max(0,o.ly))}}`);
    lwPts.push(`${{cx}},${{yOf(Math.max(0,o.lw))}}`);
    tgtPts.push(`${{cx}},${{yOf(Math.max(0,o.tgt))}}`);
    const dt = new Date(d+"T00:00:00");
    const lbl = isW ? HARI_S[dt.getDay()]+" "+dt.getDate() : (i===0?dt.getDate()+" "+BLN[dt.getMonth()]:dt.getDate());
    if (dates.length <= 20 || i % 2 === 0) s += `<text x="${{cx}}" y="${{H-10}}" fill="#94A3B8" font-size="10.5" text-anchor="middle">${{lbl}}</text>`;
  }});
  s += `<polyline points="${{lyPts.join(" ")}}" fill="none" stroke="#94A3B8" stroke-width="2"/>`;
  if (isW) s += `<polyline points="${{lwPts.join(" ")}}" fill="none" stroke="#34D399" stroke-width="2"/>`;
  s += `<polyline points="${{tgtPts.join(" ")}}" fill="none" stroke="#F59E0B" stroke-width="2" stroke-dasharray="5,4"/>`;
  svg.innerHTML = s;
  const tip = document.getElementById("chart-tip");
  svg.querySelectorAll(".t-bar").forEach(el => {{
    el.onmousemove = (e) => {{
      const d = el.getAttribute("data-d"), o = byDate[d], dt = new Date(d+"T00:00:00");
      tip.style.display = "block"; tip.style.left = Math.min(window.innerWidth-210, e.clientX+14)+"px"; tip.style.top = (e.clientY-20)+"px";
      tip.innerHTML = `<div style="font-weight:800;color:#FFF;margin-bottom:3px;">${{HARI[dt.getDay()]}}, ${{dt.getDate()}} ${{BLN[dt.getMonth()]}}</div>
        <div>TY: <b style="color:#93C5FD">${{fmtRpShort(o.ty)}}</b></div>
        ${{isW?`<div>LW: <b style="color:#34D399">${{fmtRpShort(o.lw)}}</b></div>`:""}}
        <div>LY: ${{fmtRpShort(o.ly)}}</div><div>Target: ${{fmtRpShort(o.tgt)}}</div>`;
    }};
    el.onmouseleave = () => tip.style.display = "none";
  }});
}}

function renderBrandPage(rows, totalSales) {{
  const map = {{}};
  rows.forEach(r => {{
    if (!map[r.kode]) map[r.kode] = {{ kode:r.kode, div:r.div, dpcv:r.dpcv, grp:r.grp, brd:r.brd, rows:[] }};
    map[r.kode].rows.push(r);
  }});
  const list = Object.values(map).map(x => ({{ ...x, ...agg(x.rows) }}));
  const tm = state.periode==="mtd" ? 3.1 : 1;
  const top10 = [...list].sort((a,b)=>b.ty-a.ty).slice(0,10);
  const bot10 = [...list].sort((a,b)=> state.b10By==="ach" ? a.ach-b.ach : a.gr-b.gr).slice(0,10);
  const topGr = [...list].sort((a,b)=>b.ou-a.ou).slice(0,10);
  const topDc = [...list].sort((a,b)=>a.ou-b.ou).slice(0,10);
  document.getElementById("b10-sub").textContent = state.b10By==="ach" ? "(Achievement terendah)" : "(Growth vs LY terendah)";

  const svg = document.getElementById("top10-svg"), W=1100, H=240, padL=55, padR=20, padT=20, padB=36;
  const maxV = Math.max(...top10.map(x=>Math.max(x.ty,x.ly)),1)*1.18, stepX=(W-padL-padR)/(top10.length||1), bw=Math.min(48,stepX*0.48), yOf=v=>padT+(1-v/maxV)*(H-padT-padB);
  let s = "", lyPts=[];
  for (let i=0; i<=4; i++) {{ const v=maxV*i/4, y=yOf(v); s+=`<line x1="${{padL}}" y1="${{y}}" x2="${{W-padR}}" y2="${{y}}" stroke="#1E2D4A" stroke-dasharray="3,4"/><text x="${{padL-8}}" y="${{y+4}}" fill="#94A3B8" font-size="10.5" text-anchor="end">${{fmtValShort(v)}}</text>`; }}
  top10.forEach((b,i) => {{ const cx=padL+i*stepX+stepX/2, yTy=yOf(Math.max(0,b.ty)); s+=`<rect x="${{cx-bw/2}}" y="${{yTy}}" width="${{bw}}" height="${{Math.max(2,(H-padB)-yTy)}}" rx="3" fill="#7AA2F7"/>`; lyPts.push(`${{cx}},${{yOf(Math.max(0,b.ly))}}`); s+=`<text x="${{cx}}" y="${{H-12}}" fill="#CBD5E1" font-size="10" text-anchor="middle">${{b.brd.length>10?b.brd.slice(0,9)+"…":b.brd}}</text>`; }});
  s+=`<polyline points="${{lyPts.join(" ")}}" fill="none" stroke="#94A3B8" stroke-width="2"/>`;
  svg.innerHTML = s;

  function makeBrandTbl(arr, showOU=false) {{
    let h = `<thead><tr><th class="left">#</th><th class="left">DIVISION</th><th class="left">DP/CV</th><th class="left">GROUP</th><th class="left">BRAND</th>
      <th>SALES TY</th><th>SALES LY</th><th>GROWTH %</th>${{showOU?"<th>O/U</th>":""}}<th>TARGET FULL</th><th>TARGET BERJALAN</th><th>ACHV %</th><th>GAP TARGET</th>${{!showOU?"<th>KONTRI %</th>":""}}<th>PRODUCTIVITY</th></tr></thead><tbody>`;
    arr.forEach((x, idx) => {{
      h += `<tr><td class="left" style="color:#94A3B8;">${{idx+1}}</td><td class="left">${{x.div}}</td><td class="left">${{x.dpcv}}</td><td class="left">${{x.grp}}</td><td class="left" style="font-weight:700;color:#FFF;">${{x.brd}}</td>
        <td>${{fmtValShort(x.ty)}}</td><td>${{fmtValShort(x.ly)}}</td><td class="${{gCls(x.gr)}}">${{fmtPct(x.gr,true)}}</td>${{showOU?`<td class="${{gCls(x.ou)}}">${{fmtValShort(x.ou)}}</td>`:""}}
        <td>${{fmtValShort(x.tgt*tm)}}</td><td>${{fmtValShort(x.tgt)}}</td><td class="${{aCls(x.ach)}}">${{fmtPct(x.ach)}}</td><td class="${{gCls(x.gap)}}">${{fmtValShort(x.gap)}}</td>${{!showOU?`<td>${{fmtPct(totalSales>0?x.ty/totalSales*100:0)}}</td>`:""}}<td>${{fmtInt(x.prod)}}</td></tr>`;
    }});
    return h + "</tbody>";
  }}
  document.getElementById("tbl-top10").innerHTML = makeBrandTbl(top10, false);
  document.getElementById("tbl-bot10").innerHTML = makeBrandTbl(bot10, false);
  document.getElementById("tbl-top-growth").innerHTML = makeBrandTbl(topGr, true);
  document.getElementById("tbl-top-decline").innerHTML = makeBrandTbl(topDc, true);
}}

function renderAll() {{
  const isW = state.periode === "weekly";
  const rows = getFiltered();
  const k = agg(rows);
  document.getElementById("period-info").innerHTML = `Periode TY: <b>${{fmtD(state.from)}} — ${{fmtD(state.to)}}</b> • Kalender: <b>${{state.cal}} (${{state.cal==="Gregorian"?"sama tanggal":"−364 hari / hari ke hari"}})</b>`;
  document.getElementById("ch-period-lbl").textContent = `${{fmtD(state.from)}} — ${{fmtD(state.to)}}`;

  renderBrandPage(rows, k.ty);
  renderTrend(rows);

  const tgtFull = state.periode==="mtd" ? k.tgt * 3.1 : (isW ? k.tgt * 4.4 : k.tgt);
  const sisaTgt = Math.max(0, tgtFull - k.ty);
  const sisaHari = state.periode==="mtd" ? 21 : (isW ? 21 : 1);

  document.getElementById("kpi-grid").innerHTML = `
    <div class="kpi-card"><div class="kpi-lbl">Sales TY</div><div class="kpi-val">${{fmtRpShort(k.ty)}}</div></div>
    <div class="kpi-card"><div class="kpi-lbl">Sales LY</div><div class="kpi-val">${{fmtRpShort(k.ly)}}</div></div>
    <div class="kpi-card"><div class="kpi-lbl">Growth vs LY</div><div class="kpi-val ${{gCls(k.gr)}}">${{fmtPct(k.gr,true)}}</div></div>
    ${{isW?`<div class="kpi-card"><div class="kpi-lbl">Sales LW</div><div class="kpi-val">${{fmtRpShort(k.lw)}}</div></div>
    <div class="kpi-card"><div class="kpi-lbl">vs Minggu Lalu</div><div class="kpi-val ${{gCls(k.grLw)}}">${{fmtPct(k.grLw,true)}}</div></div>`:""}}
    <div class="kpi-card"><div class="kpi-lbl">Target Full</div><div class="kpi-val">${{fmtRpShort(tgtFull)}}</div></div>
    <div class="kpi-card"><div class="kpi-lbl">Target Berjalan</div><div class="kpi-val">${{fmtRpShort(k.tgt)}}</div></div>
    <div class="kpi-card"><div class="kpi-lbl">Achievement</div><div class="kpi-val ${{aCls(k.ach)}}">${{fmtPct(k.ach)}}</div></div>
    <div class="kpi-card"><div class="kpi-lbl">Gap to Target</div><div class="kpi-val ${{gCls(k.gap)}}">${{fmtRpShort(k.gap)}}</div></div>
  `;
  document.getElementById("runrate-bar").innerHTML = `<span>Sisa target bulan ini <b>${{fmtRpShort(sisaTgt)}}</b></span><span>Sisa hari <b>${{sisaHari}}</b></span><span>Butuh Sales/Hari <b>${{fmtRpShort(sisaTgt/sisaHari)}}</b></span>`;

  const lyBag=k.lyTrx>0?k.ly/k.lyTrx:0, lyUpt=k.lyTrx>0?k.lyQty/k.lyTrx:0, lyAur=k.lyQty>0?k.ly/k.lyQty:0, lyCcr=k.lyTrf>0?k.lyTrx/k.lyTrf*100:0;
  document.getElementById("bi-table").innerHTML = `<thead><tr><th>KPI</th><th>SALES</th><th>TRAFFIC</th><th>TRX</th><th>QTY</th><th>BAGSIZE</th><th>UPT</th><th>AUR</th><th>CCR</th></tr></thead><tbody>
    <tr><td>LY</td><td>${{fmtValShort(k.ly)}}</td><td>${{fmtInt(k.lyTrf)}}</td><td>${{fmtInt(k.lyTrx)}}</td><td>${{fmtInt(k.lyQty)}}</td><td>${{fmtInt(lyBag)}}</td><td>${{lyUpt.toFixed(2).replace(".",",")}}</td><td>${{fmtInt(lyAur)}}</td><td>${{fmtPct(lyCcr)}}</td></tr>
    <tr style="font-weight:800;color:#FFF;"><td>TY</td><td>${{fmtValShort(k.ty)}}</td><td>${{fmtInt(k.trf)}}</td><td>${{fmtInt(k.trx)}}</td><td>${{fmtInt(k.qty)}}</td><td>${{fmtInt(k.bag)}}</td><td>${{k.upt.toFixed(2).replace(".",",")}}</td><td>${{fmtInt(k.aur)}}</td><td>${{fmtPct(k.ccr)}}</td></tr>
    <tr><td>GROWTH</td><td class="${{gCls(k.gr)}}">${{fmtPct(k.gr,true)}}</td><td class="${{gCls((k.trf-k.lyTrf)/k.lyTrf*100)}}">${{fmtPct((k.trf-k.lyTrf)/k.lyTrf*100,true)}}</td><td class="${{gCls((k.trx-k.lyTrx)/k.lyTrx*100)}}">${{fmtPct((k.trx-k.lyTrx)/k.lyTrx*100,true)}}</td><td class="${{gCls((k.qty-k.lyQty)/k.lyQty*100)}}">${{fmtPct((k.qty-k.lyQty)/k.lyQty*100,true)}}</td><td class="${{gCls((k.bag-lyBag)/lyBag*100)}}">${{fmtPct((k.bag-lyBag)/lyBag*100,true)}}</td><td class="${{gCls((k.upt-lyUpt)/lyUpt*100)}}">${{fmtPct((k.upt-lyUpt)/lyUpt*100,true)}}</td><td class="${{gCls((k.aur-lyAur)/lyAur*100)}}">${{fmtPct((k.aur-lyAur)/lyAur*100,true)}}</td><td class="${{gCls(k.ccr-lyCcr)}}">${{(k.ccr-lyCcr>=0?"+":"")+(k.ccr-lyCcr).toFixed(1).replace(".",",")}} pp</td></tr></tbody>`;

  // Donut
  const R=86, C=2*Math.PI*R; let offset=0, dSvg="", chLeg="";
  CH_ORDER.forEach(ch => {{
    const cm = agg(rows.filter(r=>r.ch===ch)), pct = k.ty>0?cm.ty/k.ty*100:0, dash=(pct/100)*C;
    dSvg += `<circle cx="120" cy="120" r="${{R}}" fill="none" stroke="${{CH_COLORS[ch]}}" stroke-width="26" stroke-dasharray="${{dash}} ${{C-dash}}" stroke-dashoffset="${{-offset}}" transform="rotate(-90 120 120)"/>`;
    offset += dash;
    chLeg += `<div class="ch-row"><div><span class="ch-dot" style="background:${{CH_COLORS[ch]}}"></span><b>${{ch}}</b></div><div><span style="color:#94A3B8;margin-right:18px;">${{fmtRpShort(cm.ty)}}</span><b>${{fmtPct(pct)}}</b></div></div>`;
  }});
  dSvg += `<text x="120" y="112" text-anchor="middle" fill="#94A3B8" font-size="11">Total Sales</text><text x="120" y="135" text-anchor="middle" fill="#FFF" font-size="18" font-weight="800">${{fmtValShort(k.ty)}}</text>`;
  document.getElementById("donut-svg").innerHTML = dSvg;
  document.getElementById("ch-legend").innerHTML = chLeg;

  // CHANNEL / DIVISI (+ TW vs LW vs LY saat Weekly)
  const lwColsHdr = isW ? `<th>SALES LW</th><th>vs LW %</th>` : ``;
  const lwColsRow = m => isW ? `<td>${{fmtValShort(m.lw)}}</td><td class="${{gCls(m.grLw)}}">${{fmtPct(m.grLw,true)}}</td>` : ``;
  let chTreeHtml = `<thead><tr><th>CHANNEL / DIVISI</th>${{isW?"<th>SALES LW</th>":""}}<th>SALES LY</th><th>SALES TY</th>${{isW?"<th>vs LW %</th>":""}}<th>vs LY %</th><th>O/U</th></tr></thead><tbody>`;
  function chCols(m) {{ return `${{isW?`<td>${{fmtValShort(m.lw)}}</td>`:""}}<td>${{fmtValShort(m.ly)}}</td><td>${{fmtValShort(m.ty)}}</td>${{isW?`<td class="${{gCls(m.grLw)}}">${{fmtPct(m.grLw,true)}}</td>`:""}}<td class="${{gCls(m.gr)}}">${{fmtPct(m.gr,true)}}</td><td class="${{gCls(m.ou)}}">${{fmtValShort(m.ou)}}</td>`; }}
  CH_ORDER.forEach(ch => {{
    const cRows = rows.filter(r=>r.ch===ch); if (!cRows.length) return;
    const cm = agg(cRows), open = state.expCh.has(ch);
    chTreeHtml += `<tr class="lvl-0" onclick="toggleSet('ch','${{ch}}')"><td><span class="tg">${{open?"−":"+"}}</span>${{ch}}</td>${{chCols(cm)}}</tr>`;
    if (open) ["DIVISI 1","DIVISI 2","DIVISI 3","DIVISI 4"].forEach(dv => {{
      const dRows = cRows.filter(r=>r.div===dv); if (!dRows.length) return;
      const dm = agg(dRows), k1 = ch+"|"+dv, o1 = state.expCh.has(k1);
      chTreeHtml += `<tr class="lvl-1" onclick="toggleSet('ch','${{k1}}')"><td style="padding-left:22px;"><span class="tg">${{o1?"−":"+"}}</span>${{dv}}</td>${{chCols(dm)}}</tr>`;
      if (o1) ["DP","CV"].forEach(dp => {{
        const dpRows = dRows.filter(r=>r.dpcv===dp); if (!dpRows.length) return;
        const dpm = agg(dpRows), k2 = k1+"|"+dp, o2 = state.expCh.has(k2);
        chTreeHtml += `<tr class="lvl-2" onclick="toggleSet('ch','${{k2}}')"><td style="padding-left:42px;"><span class="tg">${{o2?"−":"+"}}</span>${{dp}}</td>${{chCols(dpm)}}</tr>`;
        if (o2) [...new Set(dpRows.map(r=>r.grp))].forEach(g => {{
          const gRows = dpRows.filter(r=>r.grp===g), gm = agg(gRows), k3 = k2+"|"+g, o3 = state.expCh.has(k3);
          chTreeHtml += `<tr class="lvl-2" onclick="toggleSet('ch','${{k3}}')"><td style="padding-left:62px;"><span class="tg">${{o3?"−":"+"}}</span>${{g}}</td>${{chCols(gm)}}</tr>`;
          if (o3) [...new Set(gRows.map(r=>r.brd))].forEach(b => {{
            chTreeHtml += `<tr class="lvl-3"><td style="padding-left:82px;">• ${{b}}</td>${{chCols(agg(gRows.filter(r=>r.brd===b)))}}</tr>`;
          }});
        }});
      }});
    }});
  }});
  chTreeHtml += `<tr class="grand-total"><td>TOTAL CHANNEL</td>${{chCols(k)}}</tr></tbody>`;
  document.getElementById("ch-tree-table").innerHTML = chTreeHtml;

  // Indikator Bisnis per Channel (+ baris LW saat Weekly)
  let cbiHtml = `<thead><tr><th>CHANNEL</th><th>PERIODE</th><th>SALES</th><th>TRX</th><th>QTY</th><th>BAGSIZE</th><th>UPT</th><th>AUR</th></tr></thead><tbody>`;
  CH_ORDER.forEach(ch => {{
    const cRows = rows.filter(r=>r.ch===ch); if (!cRows.length) return;
    const cm = agg(cRows), open = state.expChBi.has(ch);
    const lyB=cm.lyTrx>0?cm.ly/cm.lyTrx:0, lyU=cm.lyTrx>0?cm.lyQty/cm.lyTrx:0, lyA=cm.lyQty>0?cm.ly/cm.lyQty:0;
    const lwB=cm.lwTrx>0?cm.lw/cm.lwTrx:0, lwU=cm.lwTrx>0?cm.lwQty/cm.lwTrx:0, lwA=cm.lwQty>0?cm.lw/cm.lwQty:0;
    cbiHtml += `<tr class="lvl-0" onclick="toggleSet('chbi','${{ch}}')"><td><span class="tg">${{open?"−":"+"}}</span>${{ch}}</td><td style="color:#94A3B8">TW / TY</td><td>${{fmtValShort(cm.ty)}}</td><td>${{fmtInt(cm.trx)}}</td><td>${{fmtInt(cm.qty)}}</td><td>${{fmtInt(cm.bag)}}</td><td>${{cm.upt.toFixed(2).replace(".",",")}}</td><td>${{fmtInt(cm.aur)}}</td></tr>`;
    if (open) {{
      if (isW) cbiHtml += `<tr class="lvl-2"><td></td><td style="color:#34D399">LW</td><td>${{fmtValShort(cm.lw)}}</td><td>${{fmtInt(cm.lwTrx)}}</td><td>${{fmtInt(cm.lwQty)}}</td><td>${{fmtInt(lwB)}}</td><td>${{lwU.toFixed(2).replace(".",",")}}</td><td>${{fmtInt(lwA)}}</td></tr>`;
      cbiHtml += `<tr class="lvl-2"><td></td><td style="color:#94A3B8">LY</td><td>${{fmtValShort(cm.ly)}}</td><td>${{fmtInt(cm.lyTrx)}}</td><td>${{fmtInt(cm.lyQty)}}</td><td>${{fmtInt(lyB)}}</td><td>${{lyU.toFixed(2).replace(".",",")}}</td><td>${{fmtInt(lyA)}}</td></tr>`;
      cbiHtml += `<tr class="lvl-3"><td></td><td style="color:#94A3B8">vs LY %</td><td class="${{gCls(cm.gr)}}">${{fmtPct(cm.gr,true)}}</td><td class="${{gCls((cm.trx-cm.lyTrx)/cm.lyTrx*100)}}">${{fmtPct((cm.trx-cm.lyTrx)/cm.lyTrx*100,true)}}</td><td class="${{gCls((cm.qty-cm.lyQty)/cm.lyQty*100)}}">${{fmtPct((cm.qty-cm.lyQty)/cm.lyQty*100,true)}}</td><td class="${{gCls((cm.bag-lyB)/lyB*100)}}">${{fmtPct((cm.bag-lyB)/lyB*100,true)}}</td><td class="${{gCls((cm.upt-lyU)/lyU*100)}}">${{fmtPct((cm.upt-lyU)/lyU*100,true)}}</td><td class="${{gCls((cm.aur-lyA)/lyA*100)}}">${{fmtPct((cm.aur-lyA)/lyA*100,true)}}</td></tr>`;
    }}
  }});
  cbiHtml += `<tr class="grand-total"><td>TOTAL CHANNEL</td><td>TY</td><td>${{fmtValShort(k.ty)}}</td><td>${{fmtInt(k.trx)}}</td><td>${{fmtInt(k.qty)}}</td><td>${{fmtInt(k.bag)}}</td><td>${{k.upt.toFixed(2).replace(".",",")}}</td><td>${{fmtInt(k.aur)}}</td></tr></tbody>`;
  document.getElementById("ch-bi-table").innerHTML = cbiHtml;

  // Sales Performance (+ TW vs LW vs LY saat Weekly)
  const tm = state.periode==="mtd" ? 3.1 : (isW ? 4.4 : 1);
  let pHtml = `<thead><tr><th>DIVISI / TYPE</th>${{isW?"<th>SALES LW</th>":""}}<th>SALES LY</th><th>SALES TY</th>${{isW?"<th>vs LW %</th>":""}}<th>vs LY %</th><th>O/U</th><th>TARGET FULL</th><th>TARGET BERJALAN</th><th>ACHV %</th><th>GAP TARGET</th><th>KONTRI %</th><th>PRODUCTIVITY</th></tr></thead><tbody>`;
  function pCols(m) {{
    return `${{isW?`<td>${{fmtValShort(m.lw)}}</td>`:""}}<td>${{fmtValShort(m.ly)}}</td><td>${{fmtValShort(m.ty)}}</td>${{isW?`<td class="${{gCls(m.grLw)}}">${{fmtPct(m.grLw,true)}}</td>`:""}}<td class="${{gCls(m.gr)}}">${{fmtPct(m.gr,true)}}</td><td class="${{gCls(m.ou)}}">${{fmtValShort(m.ou)}}</td><td>${{fmtValShort(m.tgt*tm)}}</td><td>${{fmtValShort(m.tgt)}}</td><td class="${{aCls(m.ach)}}">${{fmtPct(m.ach)}}</td><td class="${{gCls(m.gap)}}">${{fmtValShort(m.gap)}}</td><td>${{fmtPct(k.ty>0?m.ty/k.ty*100:0)}}</td><td>${{fmtInt(m.prod)}}</td>`;
  }}
  ["DIVISI 1","DIVISI 2","DIVISI 3","DIVISI 4"].forEach(dv => {{
    const dRows = rows.filter(r=>r.div===dv); if (!dRows.length) return;
    const dm = agg(dRows), open = state.expPerf.has(dv);
    pHtml += `<tr class="lvl-0" onclick="toggleSet('perf','${{dv}}')"><td><span class="tg">${{open?"−":"+"}}</span>${{dv}}</td>${{pCols(dm)}}</tr>`;
    if (open) ["DP","CV"].forEach(dp => {{
      const dpRows = dRows.filter(r=>r.dpcv===dp); if (!dpRows.length) return;
      const dpm = agg(dpRows), k1 = dv+"|"+dp, o1 = state.expPerf.has(k1);
      pHtml += `<tr class="lvl-1" onclick="toggleSet('perf','${{k1}}')"><td style="padding-left:24px;"><span class="tg">${{o1?"−":"+"}}</span>${{dp}}</td>${{pCols(dpm)}}</tr>`;
      if (o1) [...new Set(dpRows.map(r=>r.grp))].forEach(g => {{
        const gRows = dpRows.filter(r=>r.grp===g), gm = agg(gRows), k2 = k1+"|"+g, o2 = state.expPerf.has(k2);
        pHtml += `<tr class="lvl-2" onclick="toggleSet('perf','${{k2}}')"><td style="padding-left:44px;"><span class="tg">${{o2?"−":"+"}}</span>${{g}}</td>${{pCols(gm)}}</tr>`;
        if (o2) [...new Set(gRows.map(r=>r.brd))].forEach(b => {{
          pHtml += `<tr class="lvl-3"><td style="padding-left:64px;">• ${{b}}</td>${{pCols(agg(gRows.filter(r=>r.brd===b)))}}</tr>`;
        }});
      }});
    }});
  }});
  pHtml += `<tr class="total-row"><td>TOTAL DP STORE</td>${{pCols(agg(rows.filter(r=>r.dpcv==="DP")))}}</tr>`;
  pHtml += `<tr class="total-row"><td>TOTAL CV STORE</td>${{pCols(agg(rows.filter(r=>r.dpcv==="CV")))}}</tr>`;
  pHtml += `<tr class="grand-total"><td>GRAND TOTAL STORE</td>${{pCols(k)}}</tr></tbody>`;
  document.getElementById("perf-table").innerHTML = pHtml;

  // Sales per Hari (Senin-Minggu) khusus Weekly
  const wdWrap = document.getElementById("weekly-daily-wrap");
  if (isW) {{
    wdWrap.style.display = "block";
    const byD = {{}};
    rows.forEach(r => {{
      if (!byD[r.date]) byD[r.date] = {{ ty:0, lw:0, ly:0 }};
      byD[r.date].ty+=r.ty; byD[r.date].lw+=r.lw; byD[r.date].ly+=(state.cal==="Fiscal"?r.ly_f:r.ly_g);
    }});
    let wdHtml = `<thead><tr><th class="left">HARI</th><th>TW</th><th>LW</th><th>vs LW</th><th>LY</th><th>vs LY</th></tr></thead><tbody>`;
    Object.keys(byD).sort().forEach(d => {{
      const o = byD[d], dt = new Date(d+"T00:00:00");
      const vLw = o.lw>0?(o.ty-o.lw)/o.lw*100:0, vLy = o.ly>0?(o.ty-o.ly)/o.ly*100:0;
      wdHtml += `<tr><td class="left">${{HARI[dt.getDay()]}} ${{dt.getDate()}} ${{BLN[dt.getMonth()]}}</td><td>${{fmtValShort(o.ty)}}</td><td>${{fmtValShort(o.lw)}}</td><td class="${{gCls(vLw)}}">${{fmtPct(vLw,true)}}</td><td>${{fmtValShort(o.ly)}}</td><td class="${{gCls(vLy)}}">${{fmtPct(vLy,true)}}</td></tr>`;
    }});
    document.getElementById("weekly-daily-table").innerHTML = wdHtml + "</tbody>";
  }} else {{
    wdWrap.style.display = "none";
  }}

  // Bazaar per Lokasi
  const bRows = rows.filter(r=>r.ch==="BAZAAR"), bmTot = agg(bRows);
  let bazHtml = `<thead><tr><th>LOKASI BAZAAR</th><th>SALES LY</th><th>SALES TY</th><th>GROWTH %</th><th>O/U</th><th>KONTRI thd BAZAAR</th></tr></thead><tbody>`;
  ["GF In front of Hyfresh", "Tenth Avenue"].forEach(loc => {{
    const lm = agg(bRows.filter(r=>r.loc===loc));
    bazHtml += `<tr><td>${{loc}}</td><td>${{fmtValShort(lm.ly)}}</td><td>${{fmtValShort(lm.ty)}}</td><td class="${{gCls(lm.gr)}}">${{fmtPct(lm.gr,true)}}</td><td class="${{gCls(lm.ou)}}">${{fmtValShort(lm.ou)}}</td><td>${{fmtPct(bmTot.ty>0?lm.ty/bmTot.ty*100:0)}}</td></tr>`;
  }});
  bazHtml += `<tr class="grand-total"><td>TOTAL BAZAAR</td><td>${{fmtValShort(bmTot.ly)}}</td><td>${{fmtValShort(bmTot.ty)}}</td><td class="${{gCls(bmTot.gr)}}">${{fmtPct(bmTot.gr,true)}}</td><td class="${{gCls(bmTot.ou)}}">${{fmtValShort(bmTot.ou)}}</td><td>100,0%</td></tr></tbody>`;
  document.getElementById("baz-table").innerHTML = bazHtml;

  // Analisis Data & Action Plan (Detail Eksekutif)
  const brdStats = [...new Set(rows.map(r=>r.brd))].map(b => ({{ b, ...agg(rows.filter(r=>r.brd===b)) }}));
  const topUp = [...brdStats].sort((a,b)=>b.ou-a.ou).slice(0,3);
  const topDown = [...brdStats].sort((a,b)=>a.ou-b.ou).slice(0,3);
  const topProd = [...brdStats].sort((a,b)=>b.prod-a.prod).slice(0,2);
  const achOk = brdStats.filter(x=>x.ach>=100).length;
  const achLow = brdStats.filter(x=>x.ach<85).sort((a,b)=>a.ach-b.ach);
  const chStats = CH_ORDER.map(ch => ({{ ch, ...agg(rows.filter(r=>r.ch===ch)) }})).filter(x=>x.ty>0);
  const bestCh = [...chStats].sort((a,b)=>b.gr-a.gr)[0];
  const worstCh = [...chStats].sort((a,b)=>a.gr-b.gr)[0];
  const gTrf = k.lyTrf>0 ? (k.trf-k.lyTrf)/k.lyTrf*100 : 0;
  const gTrx = k.lyTrx>0 ? (k.trx-k.lyTrx)/k.lyTrx*100 : 0;
  const gBag = lyBag>0 ? (k.bag-lyBag)/lyBag*100 : 0;
  const gUpt = lyUpt>0 ? (k.upt-lyUpt)/lyUpt*100 : 0;
  const gAur = lyAur>0 ? (k.aur-lyAur)/lyAur*100 : 0;
  const dCcr = k.ccr - lyCcr;

  const kpiPos = [];
  if (gTrf >= 0) kpiPos.push(`Traffic <b>+${{gTrf.toFixed(1).replace(".",",")}}%</b>`);
  if (gTrx >= 0) kpiPos.push(`TRX <b>+${{gTrx.toFixed(1).replace(".",",")}}%</b>`);
  if (gBag >= 0) kpiPos.push(`Bagsize <b>+${{gBag.toFixed(1).replace(".",",")}}%</b>`);
  if (gUpt >= 0) kpiPos.push(`UPT <b>+${{gUpt.toFixed(1).replace(".",",")}}%</b>`);
  if (gAur >= 0) kpiPos.push(`AUR <b>+${{gAur.toFixed(1).replace(".",",")}}%</b>`);
  if (dCcr >= 0) kpiPos.push(`CCR <b>+${{dCcr.toFixed(1).replace(".",",")}} pp</b>`);

  const kpiNeg = [];
  if (gTrf < 0) kpiNeg.push(`Traffic <b>${{gTrf.toFixed(1).replace(".",",")}}%</b>`);
  if (gTrx < 0) kpiNeg.push(`TRX <b>${{gTrx.toFixed(1).replace(".",",")}}%</b>`);
  if (gBag < 0) kpiNeg.push(`Bagsize <b>${{gBag.toFixed(1).replace(".",",")}}%</b>`);
  if (gUpt < 0) kpiNeg.push(`UPT <b>${{gUpt.toFixed(1).replace(".",",")}}%</b>`);
  if (gAur < 0) kpiNeg.push(`AUR <b>${{gAur.toFixed(1).replace(".",",")}}%</b>`);
  if (dCcr < 0) kpiNeg.push(`CCR <b>${{dCcr.toFixed(1).replace(".",",")}} pp</b>`);

  const runRateDay = sisaHari > 0 ? sisaTgt / sisaHari : 0;

  document.getElementById("ana-grid").innerHTML = `
    <div class="ana-box pos-b">
      <div class="ana-title pos">+ Positif (Sumber Pertumbuhan)</div>
      <ul>
        <li><b>Target &amp; Run-Rate:</b> Achievement <b>${{fmtPct(k.ach)}}</b> dengan gap <b>${{fmtRpShort(k.gap)}}</b> terhadap target berjalan (${{fmtRpShort(k.tgt)}}).</li>
        ${{isW ? `<li><b>Momentum Mingguan (WoW):</b> Sales TW <b>${{fmtRpShort(k.ty)}}</b> vs LW <b>${{fmtRpShort(k.lw)}}</b> (<b>${{fmtPct(k.grLw,true)}}</b>).</li>` : ""}}
        <li><b>Top Brand Kontributor Naik (vs LY):</b> ${{topUp.map(x=>`<b>${{x.b}}</b> (+${{fmtRpShort(x.ou)}} / ${{fmtPct(x.gr,true)}})`).join("; ")}}.</li>
        <li><b>Kualitas Brand:</b> <b>${{achOk}} dari ${{brdStats.length}} brand</b> sudah mencapai &ge;100% target. Produktivitas space tertinggi: ${{topProd.map(x=>`<b>${{x.b}}</b> (${{fmtInt(x.prod)}}/m²)`).join(", ")}}.</li>
        <li><b>Channel Terbaik:</b> <b>${{bestCh ? bestCh.ch : "-"}}</b> (${{bestCh ? fmtPct(bestCh.gr,true) : "-"}} vs LY, kontribusi ${{bestCh && k.ty>0 ? fmtPct(bestCh.ty/k.ty*100) : "-"}}).</li>
        <li><b>Indikator Bisnis Positif:</b> ${{kpiPos.length ? kpiPos.join(", ") : "Belum ada KPI yang naik vs LY."}}</li>
      </ul>
    </div>
    <div class="ana-box neg-b">
      <div class="ana-title neg">− Negatif (Sumber Penurunan &amp; Risiko)</div>
      <ul>
        <li><b>Gap vs Tahun Lalu (YoY):</b> Sales TY <b>${{fmtRpShort(k.ty)}}</b> vs LY <b>${{fmtRpShort(k.ly)}}</b> (<b>${{fmtPct(k.gr,true)}}</b> / nominal <b>${{fmtRpShort(k.ou)}}</b>).</li>
        <li><b>Top Brand Kontributor Turun (vs LY):</b> ${{topDown.map(x=>`<b>${{x.b}}</b> (${{fmtRpShort(x.ou)}} / ${{fmtPct(x.gr,true)}})`).join("; ")}}.</li>
        <li><b>Brand Underperform (&lt;85% Target):</b> ${{achLow.length ? achLow.slice(0,5).map(x=>`<b>${{x.b}}</b> (${{fmtPct(x.ach)}})`).join(", ") : "Tidak ada brand di bawah 85%."}}</li>
        <li><b>Channel Terlemah:</b> <b>${{worstCh ? worstCh.ch : "-"}}</b> (${{worstCh ? fmtPct(worstCh.gr,true) : "-"}} vs LY, nominal <b>${{worstCh ? fmtRpShort(worstCh.ou) : "-"}}</b>).</li>
        <li><b>Indikator Bisnis Minus:</b> ${{kpiNeg.length ? kpiNeg.join(", ") : "Seluruh KPI utama tumbuh positif."}}</li>
        <li><b>Diagnosa Utama:</b> ${{gTrf < 0 ? "Trafik pengunjung melemah — fokus tarik traffic & event." : "Traffic terjaga, namun konversi/nilai transaksi perlu ditingkatkan."}}</li>
      </ul>
    </div>
    <div class="ana-box act-b">
      <div class="ana-title" style="color:#60A5FA;">Action Plan (Detail &amp; Terukur)</div>
      <ol>
        <li><b>Recovery Brand Turun (${{topDown.slice(0,2).map(x=>x.b).join(" & ")}}):</b> Lakukan audit ketersediaan size/SKU best-seller, evaluasi harga/promo kompetitor, dan jalankan promo <i>bundling</i> atau <i>special price</i> akhir pekan untuk menahan penurunan.</li>
        <li><b>Amankan Stok Brand Pemenang (${{topUp.slice(0,2).map(x=>x.b).join(", ")}}):</b> Percepat <i>replenishment</i> dan perluas visual display di area prime agar momentum pertumbuhan tetap terjaga.</li>
        <li><b>Kejar Target Harian (Run-Rate):</b> Sisa target bulan ini <b>${{fmtRpShort(sisaTgt)}}</b> dalam <b>${{sisaHari}} hari</b> &rarr; wajib capai minimal <b>${{fmtRpShort(runRateDay)}}/hari</b>.</li>
        <li><b>Perbaikan Channel &amp; Bazaar:</b> Evaluasi efektivitas lokasi <b>${{worstCh ? worstCh.ch : "Bazaar"}}</b>, tambahkan <i>flash deal</i> jam ramai (15.00–20.00), dan dorong tim untuk aktif menawarkan promo <i>Shop &amp; Talk</i> ke member.</li>
        <li><b>Tingkatkan UPT, Bagsize &amp; CCR di Kasir:</b> Wajibkan <i>add-on selling</i> item aksesoris/fast-moving di area kasir dan briefing harian target konversi SPG untuk mendorong <b>CCR</b> dan <b>UPT</b> naik minggu depan.</li>
      </ol>
    </div>`;
}}

function toggleSet(kind, key) {{
  const s = kind==='ch' ? state.expCh : (kind==='chbi' ? state.expChBi : state.expPerf);
  if (s.has(key)) s.delete(key); else s.add(key); renderAll();
}}
function expandAll(kind) {{
  if (kind==='ch') CH_ORDER.forEach(ch => {{ state.expCh.add(ch); ["DIVISI 1","DIVISI 2","DIVISI 3","DIVISI 4"].forEach(d => {{ state.expCh.add(ch+"|"+d); state.expCh.add(ch+"|"+d+"|DP"); state.expCh.add(ch+"|"+d+"|CV"); }}); }});
  if (kind==='perf') ["DIVISI 1","DIVISI 2","DIVISI 3","DIVISI 4"].forEach(d => {{ state.expPerf.add(d); state.expPerf.add(d+"|DP"); state.expPerf.add(d+"|CV"); }});
  renderAll();
}}
function collapseAll(kind) {{ if (kind==='ch') state.expCh.clear(); if (kind==='perf') state.expPerf.clear(); renderAll(); }}

document.querySelectorAll("#page-tabs button").forEach(b => {{
  b.onclick = () => {{
    document.querySelectorAll("#page-tabs button").forEach(x=>x.classList.remove("active")); b.classList.add("active");
    state.tab = b.dataset.tab;
    document.getElementById("page-summary").style.display = state.tab==="summary"?"block":"none";
    document.getElementById("page-brand").style.display = state.tab==="brand"?"block":"none";
    renderAll();
  }};
}});
document.querySelectorAll("#b10-grp button").forEach(b => {{ b.onclick = () => {{ document.querySelectorAll("#b10-grp button").forEach(x=>x.classList.remove("active")); b.classList.add("active"); state.b10By=b.dataset.b; renderAll(); }}; }});
document.querySelectorAll("#periode-grp button").forEach(b => {{
  b.onclick = () => {{
    document.querySelectorAll("#periode-grp button").forEach(x=>x.classList.remove("active")); b.classList.add("active");
    state.periode = b.dataset.p;
    if (state.periode==="daily") {{ state.from="2026-12-10"; state.to="2026-12-10"; }}
    else if (state.periode==="weekly") {{ const [wf,wt]=document.getElementById("f-week").value.split("|"); state.from=wf; state.to=wt; }}
    else if (state.periode==="mtd") {{ state.from="2026-12-01"; state.to="2026-12-10"; }}
    else {{ state.from="2026-11-01"; state.to="2026-12-10"; }}
    document.getElementById("f-from").value=state.from; document.getElementById("f-to").value=state.to;
    renderAll();
  }};
}});
document.getElementById("f-week").onchange = e => {{
  if (state.periode==="weekly") {{ const [wf,wt]=e.target.value.split("|"); state.from=wf; state.to=wt; document.getElementById("f-from").value=wf; document.getElementById("f-to").value=wt; renderAll(); }}
}};
document.querySelectorAll("#cal-grp button").forEach(b => {{ b.onclick = () => {{ document.querySelectorAll("#cal-grp button").forEach(x=>x.classList.remove("active")); b.classList.add("active"); state.cal=b.dataset.c; renderAll(); }}; }});
document.getElementById("f-from").onchange = e => {{ state.from=e.target.value; renderAll(); }};
document.getElementById("f-to").onchange = e => {{ state.to=e.target.value; renderAll(); }};
document.getElementById("f-dpcv").onchange = e => {{ state.dpcv=e.target.value; renderAll(); }};

buildMS("ms-div", "Semua Divisi", ["DIVISI 1","DIVISI 2","DIVISI 3","DIVISI 4"], state.selDiv, renderAll);
buildMS("ms-grp", "Semua Group", [...new Set(RAW.map(r=>r.grp))].sort(), state.selGrp, renderAll);
buildMS("ms-brd", "Semua Brand", [...new Set(RAW.map(r=>r.brd))].sort(), state.selBrd, renderAll);

renderAll();
</script>
</body>
</html>
"""

components.html(html_app, height=960, scrolling=True)
