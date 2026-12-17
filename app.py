import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import numpy as np
import json
from datetime import datetime, timedelta

# ==========================================
# KONFIGURASI HALAMAN
# ==========================================
st.set_page_config(
    page_title="Retail Executive Intelligence Dashboard",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# Hilangkan padding default Streamlit agar terlihat seperti web dashboard penuh
st.markdown("""
<style>
    .block-container {
        padding-top: 1.2rem;
        padding-bottom: 1.5rem;
        padding-left: 1.8rem;
        padding-right: 1.8rem;
        max-width: 100%;
    }
    header {visibility: hidden;}
    footer {visibility: hidden;}
    .main {background-color: #F1F5F9;}
</style>
""", unsafe_allow_html=True)

# ==========================================
# GENERATOR DATA SIMULASI (DI-CACHE AGAR CEPAT)
# ==========================================
@st.cache_data(ttl=3600)
def load_data():
    """Membuat data simulasi dengan struktur DIVISI 1, 2, 3, 4 -> DP/CV -> Group -> Brand."""
    np.random.seed(42)

    master_rows = [
        ("1101", "DIVISI 1", "DP", "Group 1A", "Brand 101"),
        ("1102", "DIVISI 1", "DP", "Group 1A", "Brand 102"),
        ("1103", "DIVISI 1", "DP", "Group 1B", "Brand 103"),
        ("1201", "DIVISI 1", "CV", "Group 1C", "Brand 104"),
        ("2101", "DIVISI 2", "DP", "Group 2A", "Brand 201"),
        ("2102", "DIVISI 2", "DP", "Group 2B", "Brand 202"),
        ("2201", "DIVISI 2", "CV", "Group 2C", "Brand 203"),
        ("3101", "DIVISI 3", "DP", "Group 3A", "Brand 301"),
        ("3201", "DIVISI 3", "CV", "Group 3B", "Brand 302"),
        ("4101", "DIVISI 4", "DP", "Group 4A", "Brand 401"),
        ("4201", "DIVISI 4", "CV", "Group 4B", "Brand 402"),
    ]
    df_master = pd.DataFrame(master_rows, columns=["Kode_DEPT", "Divisi", "DP_CV", "Group", "Brand"])

    dates = pd.date_range("2026-01-01", "2026-12-17", freq="D")
    channels = ["Counter", "Bazaar", "Shop & Talk", "B2B"]
    channel_probs = [0.68, 0.14, 0.10, 0.08]

    records = []
    for d in dates:
        is_weekend = d.dayofweek >= 5
        day_mult = 1.45 if is_weekend else 1.0
        for _, m in df_master.iterrows():
            n_ch = np.random.choice([1, 2], p=[0.6, 0.4])
            chosen_ch = np.random.choice(channels, size=n_ch, replace=False, p=channel_probs)
            for ch in chosen_ch:
                base_sales = np.random.uniform(3_500_000, 14_000_000) * day_mult
                if ch != "Counter":
                    base_sales *= 0.45
                qty = max(1, int(base_sales / np.random.uniform(180_000, 420_000)))
                target = base_sales * np.random.uniform(0.90, 1.10)
                sales_ly = base_sales * np.random.uniform(0.84, 1.14)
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
    space_map = {m[0]: np.random.randint(40, 180) for m in master_rows}
    df["Space_m2"] = df["Kode_DEPT"].map(space_map)
    return df

df_all = load_data()
max_date = df_all["Tanggal"].max().date()
min_date = df_all["Tanggal"].min().date()

# ==========================================
# HEADER & FILTER BERTANGGA (ATAS)
# ==========================================
st.markdown("""
<div style="background: linear-gradient(135deg, #0F172A 0%, #1E3A8A 100%); color: white; padding: 16px 24px; border-radius: 12px; margin-bottom: 14px; display: flex; justify-content: space-between; align-items: center;">
  <div>
    <div style="font-size: 20px; font-weight: 800; letter-spacing: 0.3px;">RETAIL EXECUTIVE INTELLIGENCE DASHBOARD</div>
    <div style="font-size: 12px; color: #CBD5E1;">Hierarchical Sales Performance • Divisi → DP/CV → Group → Brand • Sales Channel Detail</div>
  </div>
  <div style="background: rgba(255,255,255,0.12); padding: 6px 14px; border-radius: 20px; font-size: 12px; font-weight: 600;">
    Update Terakhir: 17 Des 2026
  </div>
</div>
""", unsafe_allow_html=True)

# Baris Filter 1: Kalender, Periode, Tanggal
f1, f2, f3, f4 = st.columns([1.1, 1.3, 1.6, 1.2])
with f1:
    cal_mode = st.selectbox("Kalender", ["Gregorian", "Fiscal"])
with f2:
    periode = st.selectbox("Periode", ["MTD", "YTD", "Weekly (7 Hari)", "Daily", "Rentang Kustom"])
with f3:
    if periode == "MTD":
        start_d, end_d = max_date.replace(day=1), max_date
        st.text_input("Rentang Aktif", f"{start_d.strftime('%d %b %Y')} - {end_d.strftime('%d %b %Y')}", disabled=True)
    elif periode == "YTD":
        start_d, end_d = min_date, max_date
        st.text_input("Rentang Aktif", f"{start_d.strftime('%d %b %Y')} - {end_d.strftime('%d %b %Y')}", disabled=True)
    elif periode == "Weekly (7 Hari)":
        start_d, end_d = max_date - timedelta(days=6), max_date
        st.text_input("Rentang Aktif", f"{start_d.strftime('%d %b %Y')} - {end_d.strftime('%d %b %Y')}", disabled=True)
    elif periode == "Daily":
        start_d = end_d = max_date
        st.text_input("Rentang Aktif", f"{start_d.strftime('%d %b %Y')}", disabled=True)
    else:
        dr = st.date_input("Pilih Tanggal", [max_date - timedelta(days=30), max_date], min_value=min_date, max_value=max_date)
        start_d, end_d = (dr[0], dr[1]) if len(dr) == 2 else (dr[0], dr[0])
with f4:
    sel_ch = st.multiselect("Sales Channel", sorted(df_all["Channel"].unique()), default=sorted(df_all["Channel"].unique()))

# Filter dasar tanggal & channel
df_base = df_all[(df_all["Tanggal"].dt.date >= start_d) & (df_all["Tanggal"].dt.date <= end_d)]
if sel_ch:
    df_base = df_base[df_base["Channel"].isin(sel_ch)]

# Baris Filter 2: FILTER BERTANGGA (Divisi -> DP/CV -> Group -> Brand)
c_div, c_dpcv, c_grp, c_brd = st.columns(4)
with c_div:
    opt_div = sorted(df_base["Divisi"].unique())
    sel_div = st.multiselect("1. DIVISI", opt_div, placeholder="Semua Divisi")
    df_f1 = df_base[df_base["Divisi"].isin(sel_div)] if sel_div else df_base
with c_dpcv:
    opt_dpcv = sorted(df_f1["DP_CV"].unique())
    sel_dpcv = st.multiselect("2. DP / CV", opt_dpcv, placeholder="Semua DP/CV")
    df_f2 = df_f1[df_f1["DP_CV"].isin(sel_dpcv)] if sel_dpcv else df_f1
with c_grp:
    opt_grp = sorted(df_f2["Group"].unique())
    sel_grp = st.multiselect("3. GROUP", opt_grp, placeholder="Semua Group")
    df_f3 = df_f2[df_f2["Group"].isin(sel_grp)] if sel_grp else df_f2
with c_brd:
    opt_brd = sorted(df_f3["Brand"].unique())
    sel_brd = st.multiselect("4. BRAND", opt_brd, placeholder="Semua Brand")
    df_f = df_f3[df_f3["Brand"].isin(sel_brd)] if sel_brd else df_f3

if df_f.empty:
    st.warning("Tidak ada data untuk kombinasi filter ini.")
    st.stop()

# ==========================================
# HITUNG RINGKASAN KPI & STRUKTUR HIRARKI JSON
# ==========================================
def agg_metrics(d):
    s = float(d["Net_Sales"].sum())
    t = float(d["Target"].sum())
    ly = float(d["Sales_LY"].sum())
    q = int(d["Qty"].sum())
    trx = int(d["TRX"].sum())
    trf = int(d["Traffic"].sum())
    # Space unik per Kode_DEPT
    sp = float(d.groupby("Kode_DEPT")["Space_m2"].first().sum())
    return {
        "sales": s,
        "target": t,
        "ly": ly,
        "qty": q,
        "trx": trx,
        "traffic": trf,
        "space": sp,
        "ach": (s / t * 100) if t > 0 else 0,
        "growth": ((s - ly) / ly * 100) if ly > 0 else 0,
        "sm2": (s / sp) if sp > 0 else 0,
        "atv": (s / trx) if trx > 0 else 0,
        "cr": (trx / trf * 100) if trf > 0 else 0,
    }

kpi = agg_metrics(df_f)

# Bangun JSON bertingkat untuk Accordion HTML
tree = []
for div_name, d_div in df_f.groupby("Divisi"):
    div_node = {"name": div_name, "level": 0, "m": agg_metrics(d_div), "children": []}
    for dp_name, d_dp in d_div.groupby("DP_CV"):
        dp_node = {"name": dp_name, "level": 1, "m": agg_metrics(d_dp), "children": []}
        for grp_name, d_grp in d_dp.groupby("Group"):
            grp_node = {"name": grp_name, "level": 2, "m": agg_metrics(d_grp), "children": []}
            for brd_name, d_brd in d_grp.groupby("Brand"):
                kode = d_brd["Kode_DEPT"].iloc[0]
                grp_node["children"].append({
                    "name": f"{brd_name} ({kode})",
                    "level": 3,
                    "m": agg_metrics(d_brd),
                    "children": []
                })
            dp_node["children"].append(grp_node)
        div_node["children"].append(dp_node)
    tree.append(div_node)

# Data Sales Channel
ch_list = []
total_sales_all = kpi["sales"] if kpi["sales"] > 0 else 1
for ch_name, d_ch in df_f.groupby("Channel"):
    cm = agg_metrics(d_ch)
    cm["name"] = ch_name
    cm["share"] = cm["sales"] / total_sales_all * 100
    ch_list.append(cm)
ch_list.sort(key=lambda x: x["sales"], reverse=True)

payload_json = json.dumps({"kpi": kpi, "tree": tree, "channels": ch_list, "cal_mode": cal_mode, "periode": periode})

# ==========================================
# RENDER KOMPONEN HTML EKSEKUTIF (ACCORDION + DONUT)
# ==========================================
html_code = f"""
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
  body {{ margin: 0; padding: 0; background: transparent; color: #0F172A; }}
  .kpi-grid {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; margin-bottom: 16px; }}
  .kpi-card {{ background: #FFFFFF; border-radius: 10px; padding: 14px 16px; box-shadow: 0 1px 4px rgba(15,23,42,0.08); border-top: 3px solid #1E3A8A; }}
  .kpi-card.c2 {{ border-top-color: #0284C7; }}
  .kpi-card.c3 {{ border-top-color: #16A34A; }}
  .kpi-card.c4 {{ border-top-color: #7C3AED; }}
  .kpi-card.c5 {{ border-top-color: #D97706; }}
  .kpi-lbl {{ font-size: 11px; font-weight: 700; color: #64748B; text-transform: uppercase; letter-spacing: 0.4px; }}
  .kpi-val {{ font-size: 21px; font-weight: 800; color: #0F172A; margin: 4px 0; }}
  .kpi-sub {{ font-size: 11.5px; font-weight: 600; }}
  .pos {{ color: #16A34A; }}
  .neg {{ color: #DC2626; }}
  .card {{ background: #FFFFFF; border-radius: 10px; padding: 16px; box-shadow: 0 1px 4px rgba(15,23,42,0.08); margin-bottom: 16px; }}
  .card-header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }}
  .card-title {{ font-size: 14px; font-weight: 800; color: #1E293B; }}
  .btn-group button {{ background: #EFF6FF; color: #1E3A8A; border: 1px solid #BFDBFE; border-radius: 6px; padding: 4px 10px; font-size: 11px; font-weight: 700; cursor: pointer; margin-left: 4px; }}
  .btn-group button:hover {{ background: #DBEAFE; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12px; }}
  th {{ background: #F8FAFC; color: #475569; font-weight: 700; text-align: right; padding: 9px 10px; border-bottom: 2px solid #E2E8F0; white-space: nowrap; }}
  th:first-child {{ text-align: left; }}
  td {{ padding: 8px 10px; border-bottom: 1px solid #F1F5F9; text-align: right; white-space: nowrap; }}
  td:first-child {{ text-align: left; }}
  tr.lvl-0 {{ background: #F8FAFC; font-weight: 800; color: #0F172A; cursor: pointer; }}
  tr.lvl-0:hover {{ background: #EFF6FF; }}
  tr.lvl-1 {{ background: #FFFFFF; font-weight: 700; color: #1E293B; cursor: pointer; }}
  tr.lvl-1:hover {{ background: #F8FAFC; }}
  tr.lvl-2 {{ background: #FFFFFF; font-weight: 600; color: #334155; cursor: pointer; }}
  tr.lvl-2:hover {{ background: #F8FAFC; }}
  tr.lvl-3 {{ background: #FFFFFF; font-weight: 400; color: #475569; }}
  .toggle-btn {{ display: inline-flex; width: 18px; height: 18px; align-items: center; justify-content: center; border-radius: 4px; background: #E2E8F0; color: #1E293B; font-weight: 800; font-size: 12px; margin-right: 6px; }}
  .lvl-0 .toggle-btn {{ background: #1E3A8A; color: #FFFFFF; }}
  .badge {{ padding: 2px 7px; border-radius: 10px; font-size: 11px; font-weight: 700; }}
  .b-pos {{ background: #DCFCE7; color: #166534; }}
  .b-neg {{ background: #FEE2E2; color: #991B1B; }}
  .bottom-grid {{ display: grid; grid-template-columns: 1fr 1.6fr; gap: 16px; }}
  .ch-bar-bg {{ background: #E2E8F0; border-radius: 6px; height: 8px; width: 100%; overflow: hidden; margin-top: 4px; }}
  .ch-bar-fill {{ height: 100%; border-radius: 6px; }}
  @media (max-width: 900px) {{
    .kpi-grid {{ grid-template-columns: repeat(2, 1fr); }}
    .bottom-grid {{ grid-template-columns: 1fr; }}
  }}
</style>
</head>
<body>

<div class="kpi-grid" id="kpi-container"></div>

<div class="card">
  <div class="card-header">
    <div class="card-title">Sales Performance Detail — Hierarki Bertingkat (DIVISI → DP/CV → Group → Brand)</div>
    <div class="btn-group">
      <button onclick="expandAll()">+ Expand All</button>
      <button onclick="collapseAll()">− Collapse All</button>
    </div>
  </div>
  <div style="overflow-x:auto;">
    <table id="perf-table">
      <thead>
        <tr>
          <th style="min-width:220px;">Hierarki</th>
          <th>Net Sales</th>
          <th>Target</th>
          <th>Ach %</th>
          <th>Growth vs LY</th>
          <th>Qty</th>
          <th>TRX</th>
          <th>Space (m²)</th>
          <th>Sales / m²</th>
        </tr>
      </thead>
      <tbody id="perf-body"></tbody>
    </table>
  </div>
</div>

<div class="bottom-grid">
  <div class="card">
    <div class="card-header">
      <div class="card-title">Sales Channel Contribution</div>
    </div>
    <div id="channel-bars"></div>
  </div>
  <div class="card">
    <div class="card-header">
      <div class="card-title">Sales Channel Detail</div>
    </div>
    <div style="overflow-x:auto;">
      <table>
        <thead>
          <tr>
            <th>Channel</th>
            <th>Net Sales</th>
            <th>Share %</th>
            <th>Ach %</th>
            <th>Qty</th>
            <th>ATV</th>
          </tr>
        </thead>
        <tbody id="channel-body"></tbody>
      </table>
    </div>
  </div>
</div>

<script>
const data = {payload_json};
const expanded = new Set();

function fmtRp(n) {{
  if (Math.abs(n) >= 1e9) return "Rp " + (n/1e9).toFixed(2) + " M";
  if (Math.abs(n) >= 1e6) return "Rp " + (n/1e6).toFixed(1) + " Jt";
  return "Rp " + Math.round(n).toLocaleString("id-ID");
}}
function fmtFull(n) {{ return "Rp " + Math.round(n).toLocaleString("id-ID"); }}
function fmtNum(n) {{ return Math.round(n).toLocaleString("id-ID"); }}

// 1. Render KPI
const k = data.kpi;
document.getElementById("kpi-container").innerHTML = `
  <div class="kpi-card">
    <div class="kpi-lbl">NET SALES (${{data.periode}})</div>
    <div class="kpi-val">${{fmtRp(k.sales)}}</div>
    <div class="kpi-sub ${{k.ach>=100?'pos':'neg'}}">Ach: ${{k.ach.toFixed(1)}}% vs Target</div>
  </div>
  <div class="kpi-card c2">
    <div class="kpi-lbl">TARGET (${{data.cal_mode}})</div>
    <div class="kpi-val">${{fmtRp(k.target)}}</div>
    <div class="kpi-sub" style="color:#64748B;">Gap: ${{fmtRp(k.sales - k.target)}}</div>
  </div>
  <div class="kpi-card c3">
    <div class="kpi-lbl">GROWTH vs LY</div>
    <div class="kpi-val ${{k.growth>=0?'pos':'neg'}}">${{k.growth>=0?'+':''}}${{k.growth.toFixed(1)}}%</div>
    <div class="kpi-sub" style="color:#64748B;">LY: ${{fmtRp(k.ly)}}</div>
  </div>
  <div class="kpi-card c4">
    <div class="kpi-lbl">QTY / TRX / CR</div>
    <div class="kpi-val">${{fmtNum(k.qty)}} pcs</div>
    <div class="kpi-sub" style="color:#64748B;">TRX: ${{fmtNum(k.trx)}} | CR: ${{k.cr.toFixed(1)}}%</div>
  </div>
  <div class="kpi-card c5">
    <div class="kpi-lbl">ATV / SALES m²</div>
    <div class="kpi-val">${{fmtRp(k.atv)}}</div>
    <div class="kpi-sub" style="color:#64748B;">${{fmtRp(k.sm2)}} / m²</div>
  </div>
`;

// 2. Render Accordion Table
function renderTree() {{
  const tbody = document.getElementById("perf-body");
  let html = "";

  function walk(nodes, parentKey) {{
    nodes.sort((a,b) => b.m.sales - a.m.sales).forEach((node, idx) => {{
      const key = parentKey + "/" + node.name;
      const hasChild = node.children && node.children.length > 0;
      const isOpen = expanded.has(key);
      const indent = node.level * 22;
      const m = node.m;
      const achCls = m.ach >= 100 ? "b-pos" : "b-neg";
      const grCls = m.growth >= 0 ? "pos" : "neg";

      html += `<tr class="lvl-${{node.level}}" onclick="${{hasChild ? `toggle('${{key}}')` : ''}}">
        <td style="padding-left:${{10 + indent}}px;">
          ${{hasChild ? `<span class="toggle-btn">${{isOpen ? '−' : '+'}}</span>` : `<span style="display:inline-block;width:24px;">•</span>`}}
          ${{node.name}}
        </td>
        <td>${{fmtFull(m.sales)}}</td>
        <td>${{fmtFull(m.target)}}</td>
        <td><span class="badge ${{achCls}}">${{m.ach.toFixed(1)}}%</span></td>
        <td class="${{grCls}}"><b>${{m.growth>=0?'+':''}}${{m.growth.toFixed(1)}}%</b></td>
        <td>${{fmtNum(m.qty)}}</td>
        <td>${{fmtNum(m.trx)}}</td>
        <td>${{fmtNum(m.space)}}</td>
        <td>${{fmtRp(m.sm2)}}</td>
      </tr>`;

      if (hasChild && isOpen) {{
        walk(node.children, key);
      }}
    }});
  }}
  walk(data.tree, "root");
  tbody.innerHTML = html;
}}

function toggle(key) {{
  if (expanded.has(key)) expanded.delete(key);
  else expanded.add(key);
  renderTree();
}}
function expandAll() {{
  function mark(nodes, parentKey) {{
    nodes.forEach(n => {{
      const key = parentKey + "/" + n.name;
      if (n.children && n.children.length > 0) {{
        expanded.add(key);
        mark(n.children, key);
      }}
    }});
  }}
  mark(data.tree, "root");
  renderTree();
}}
function collapseAll() {{
  expanded.clear();
  renderTree();
}}

// 3. Render Sales Channel
const colors = ["#1E3A8A", "#0284C7", "#14B8A6", "#F59E0B"];
let chBarHtml = "";
let chTblHtml = "";
data.channels.forEach((c, i) => {{
  const col = colors[i % colors.length];
  chBarHtml += `<div style="margin-bottom:12px;">
    <div style="display:flex;justify-content:space-between;font-size:12px;font-weight:700;">
      <span>${{c.name}}</span>
      <span>${{c.share.toFixed(1)}}% (${{fmtRp(c.sales)}})</span>
    </div>
    <div class="ch-bar-bg"><div class="ch-bar-fill" style="width:${{c.share}}%;background:${{col}};"></div></div>
  </div>`;

  chTblHtml += `<tr>
    <td style="font-weight:700;">${{c.name}}</td>
    <td>${{fmtFull(c.sales)}}</td>
    <td><b>${{c.share.toFixed(1)}}%</b></td>
    <td><span class="badge ${{c.ach>=100?'b-pos':'b-neg'}}">${{c.ach.toFixed(1)}}%</span></td>
    <td>${{fmtNum(c.qty)}}</td>
    <td>${{fmtRp(c.atv)}}</td>
  </tr>`;
}});
document.getElementById("channel-bars").innerHTML = chBarHtml;
document.getElementById("channel-body").innerHTML = chTblHtml;

renderTree();
</script>
</body>
</html>
"""

components.html(html_code, height=760, scrolling=True)
