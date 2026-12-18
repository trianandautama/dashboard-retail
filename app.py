# -*- coding: utf-8 -*-
"""
Retail Executive Intelligence Dashboard 2027  -  Streamlit

Langsung jalan dengan DATA SIMULASI (tanpa Google Sheets):
    pip install -r requirements.txt
    streamlit run app.py

Tampilan dashboard = HTML/JS yang SAMA PERSIS dengan versi Apps Script terakhir (di bagian paling bawah
file ini). Python hanya menyiapkan data: mengambil, merangkum (pandas + duckdb), lalu menanamkannya ke
dashboard. Jadi semua fitur ikut: filter multi-pilih, Daily/Weekly/MTD/YTD/Bulan/Minggu/rentang tanggal,
Gregorian/Fiscal, tabel bertingkat +/-, Sales by Channel + donut, Bazaar per Lokasi, Analisis & Action Plan,
Export PDF/Excel, Presentation Mode, dan Cek Kualitas Data.

CARA PINDAH KE DATA ASLI (Google Sheets)
  1. Di Google Sheets: Bagikan > "Siapa saja yang memiliki link" > Pelihat. Pakai nama sheet & kolom seperti
     Template_Executive_Retail_2027_V9 (SALES_STORE, MASTER_DEPT, MASTER_SPACE, TARGET_MONTHLY,
     TARGET_DAILY_PERCENT, DAILY_BUSINESS, SALES_CHANNEL). Format kolom tanggal: yyyy-mm-dd.
  2. Isi GSHEET_URL di bawah ini dengan link Google Sheets Anda (atau simpan di Streamlit Cloud:
     Settings > Secrets:  GSHEET_URL = "https://docs.google.com/spreadsheets/d/XXXX/edit").
  3. Selesai. Aplikasi otomatis memakai Google Sheets bila GSHEET_URL terisi. Sumber juga bisa diganti dari sidebar.
"""
import hashlib
import io
import json
import os
import pickle
import re
import time
from datetime import date, datetime, timedelta
from urllib.parse import quote

import numpy as np
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

try:
    import duckdb
except Exception:                      # tetap jalan tanpa duckdb (lebih lambat)
    duckdb = None

# =====================================================================================================
#  >>> SUMBER DATA  -  GANTI DI SINI SAAT SUDAH SIAP MEMAKAI GOOGLE SHEETS ANDA <<<
# =====================================================================================================
GSHEET_URL = "https://docs.google.com/spreadsheets/d/1eO9GNMHxHWF9vzyo_OOouoKoaQk8i_T1OdEdoO6LSAo/edit"
GSHEET_MODE = "csv"        # "csv" = per sheet (ringan, disarankan) | "xlsx" = unduh seluruh workbook
TAHUN_DIMUAT = 2           # tahun yang dimuat ke dashboard: tahun berjalan + tahun lalu (0 = semua tahun)
CACHE_TTL_DETIK = 1800     # data disimpan di cache selama ini; tombol "Muat ulang data" mengabaikannya
# =====================================================================================================

SHEETS = ['SALES_STORE', 'MASTER_DEPT', 'MASTER_SPACE', 'TARGET_MONTHLY',
          'TARGET_DAILY_PERCENT', 'DAILY_BUSINESS', 'SALES_CHANNEL']
# kolom yang benar-benar dipakai dashboard (sisanya tidak dibaca dari Google Sheets)
KOLOM_DIPAKAI = {'TANGGAL', 'DEPT', 'NET_SALES', 'QTY', 'TRAFFIC_STORE', 'TRX_STORE', 'TRX_COUNTER',
                 'TRX_BAZAAR', 'TRX_SHOP_TALK', 'TRX_B2B', 'CHANNEL', 'LOKASI', 'TAHUN', 'BULAN',
                 'BULAN_ANGKA', 'TARGET_BULANAN', 'PERSEN_TARGET', 'SPACE_M2', 'DIVISI',
                 'PURCHASE_TYPE', 'GROUP_NAME', 'DEPT_NAME'}
CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.cache')
BULAN3 = ['JAN', 'FEB', 'MAR', 'APR', 'MEI', 'JUN', 'JUL', 'AGU', 'SEP', 'OKT', 'NOV', 'DES']
BULAN3_EN = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC']


# -----------------------------------------------------------------------------------------------------
#  Pembersihan nilai
# -----------------------------------------------------------------------------------------------------
def to_date(s):
    """Tanggal Excel (serial), datetime, 'yyyy-mm-dd', atau 'dd/mm/yyyy' -> datetime64 (jam dibuang)."""
    if pd.api.types.is_datetime64_any_dtype(s):
        return s.dt.normalize()
    out = pd.Series(pd.NaT, index=s.index, dtype='datetime64[ns]')
    num = pd.to_numeric(s, errors='coerce')
    m = num.notna() & (num > 20000) & (num < 80000)
    if m.any():
        out.loc[m] = pd.Timestamp('1899-12-30') + pd.to_timedelta(num[m], unit='D')
    rest = ~m
    if rest.any():
        t = s[rest]
        isdt = t.map(lambda x: isinstance(x, (datetime, pd.Timestamp)))
        if isdt.any():
            out.loc[t.index[isdt]] = pd.to_datetime(t[isdt].astype('datetime64[ns]'), errors='coerce')
        st_ = t[~isdt].astype(str).str.strip()
        iso = st_.str.match(r'^\d{4}-\d{1,2}-\d{1,2}')
        if iso.any():
            out.loc[st_.index[iso]] = pd.to_datetime(st_[iso].str.slice(0, 10), format='%Y-%m-%d', errors='coerce')
        oth = ~iso
        if oth.any():
            v = st_[oth]
            r = pd.to_datetime(v, format='%d/%m/%Y', errors='coerce')
            for f in ('%d-%m-%Y', '%d-%b-%y', '%d-%b-%Y', '%d %b %Y', '%d %b %y'):   # 1-Oct-26, 01 Okt 2026 dsb.
                r = r.fillna(pd.to_datetime(v, format=f, errors='coerce'))
            out.loc[v.index] = r
    return out.dt.normalize()


def to_num(s):
    """Angka biasa, atau teks seperti 'Rp 1.234.567,89' -> float. Kosong -> NaN."""
    if pd.api.types.is_numeric_dtype(s):
        return s.astype(float)
    t = s.astype(str).str.replace(r'[Rr][Pp]\.?|\s', '', regex=True)
    id_fmt = t.str.match(r'^-?\d{1,3}(\.\d{3})+(,\d+)?$')
    t = t.where(~id_fmt, t.str.replace('.', '', regex=False).str.replace(',', '.', regex=False))
    dec = t.str.match(r'^-?\d+,\d+$')
    t = t.where(~dec, t.str.replace(',', '.', regex=False))
    t = t.str.replace(',', '', regex=False)
    return pd.to_numeric(t, errors='coerce')


def dept_no(s):
    return pd.to_numeric(s.astype(str).str.extract(r'^\s*(\d+)')[0], errors='coerce').fillna(0).astype(int)


def clean_div(v):
    v = re.sub(r'\s+', ' ', str(v).strip().upper())
    return 'DIVISI ' + v if re.fullmatch(r'[1-4]', v) else v


def month_no(df):
    col = 'BULAN_ANGKA' if 'BULAN_ANGKA' in df.columns else 'BULAN'
    b = df[col]
    n = pd.to_numeric(b, errors='coerce')
    names = b.astype(str).str.strip().str.upper().str.slice(0, 3)
    idn = names.map({m: i + 1 for i, m in enumerate(BULAN3)})
    ien = names.map({m: i + 1 for i, m in enumerate(BULAN3_EN)})
    return n.fillna(idn).fillna(ien).fillna(0).astype(int)


def num(x):
    """Angka ringkas untuk JSON: bulat jika bulat, selain itu 2 desimal."""
    if x is None or (isinstance(x, float) and x != x):
        return None
    r = round(float(x), 2)
    return int(r) if r == int(r) else r


def need(df, name, cols):
    miss = [c for c in cols if c not in df.columns]
    if miss:
        raise ValueError('Sheet %s kekurangan kolom: %s (kolom yang ada: %s)' % (name, ', '.join(miss), ', '.join(df.columns)))


def aggregate(df, keys, sums):
    """GROUP BY keys, SUM sums. duckdb bila tersedia (cepat untuk ratusan ribu baris), cadangan: pandas."""
    if duckdb is not None:
        con = duckdb.connect()
        con.register('t', df)
        sel = ', '.join(keys + ['SUM(%s) AS %s' % (c, c) for c in sums])
        out = con.execute('SELECT %s FROM t GROUP BY %s ORDER BY %s' % (sel, ', '.join(keys), ', '.join(keys))).fetchdf()
        con.close()
        return out
    return df.groupby(keys, as_index=False, sort=True)[sums].sum()


# -----------------------------------------------------------------------------------------------------
#  Mengubah data mentah (7 sheet) -> struktur ringkas untuk dashboard
# -----------------------------------------------------------------------------------------------------
def build_payload(fr, tahun_dimuat=0):
    info, S, T, PC, B, C, SP, stt = {}, {}, {}, {}, {}, [], {}, {}

    # MASTER_DEPT: 1 baris unik per DEPT (dept boleh berulang akibat Class/Subclass)
    m = fr['MASTER_DEPT'].copy()
    need(m, 'MASTER_DEPT', ['DEPT', 'DIVISI', 'PURCHASE_TYPE', 'GROUP_NAME', 'DEPT_NAME'])
    m['K'] = dept_no(m['DEPT'])
    m = m[m['K'] > 0].drop_duplicates('K', keep='first')
    for r in m.itertuples(index=False):
        info[str(r.K)] = [clean_div(r.DIVISI), str(r.PURCHASE_TYPE).strip().upper(), str(r.GROUP_NAME).strip(), str(r.DEPT_NAME).strip()]

    # SALES_STORE: DEPT + tanggal yang sama dijumlahkan otomatis
    s = fr['SALES_STORE'].copy()
    need(s, 'SALES_STORE', ['TANGGAL', 'DEPT', 'NET_SALES', 'QTY'])
    s['TGL'] = to_date(s['TANGGAL'])
    s['K'] = dept_no(s['DEPT'])
    s['SALES'] = to_num(s['NET_SALES']).fillna(0)
    s['QTY2'] = to_num(s['QTY']).fillna(0)
    s = s[s['TGL'].notna() & (s['K'] > 0)]
    if s.empty:
        raise ValueError('Tidak ada data penjualan yang terbaca. Periksa kolom TANGGAL, DEPT, NET_SALES di SALES_STORE.')
    min_date = None
    if tahun_dimuat and tahun_dimuat > 0:
        min_date = pd.Timestamp(int(s['TGL'].dt.year.max()) - tahun_dimuat + 1, 1, 1)
        s = s[s['TGL'] >= min_date]
    s['TGL'] = s['TGL'].dt.strftime('%Y-%m-%d')
    raw_rows = len(s)
    agg = aggregate(s[['TGL', 'K', 'SALES', 'QTY2']], ['TGL', 'K'], ['SALES', 'QTY2'])
    for d, k, a, q in zip(agg['TGL'], agg['K'], agg['SALES'], agg['QTY2']):
        S.setdefault(d, {})[str(int(k))] = [num(a), num(q)]
    del s, agg

    # TARGET_MONTHLY
    t = fr['TARGET_MONTHLY'].copy()
    need(t, 'TARGET_MONTHLY', ['TAHUN', 'DEPT', 'TARGET_BULANAN'])
    t['M'] = month_no(t)
    t['Y'] = to_num(t['TAHUN']).fillna(0).astype(int)
    t['K'] = dept_no(t['DEPT'])
    t = t[(t['K'] > 0) & (t['M'] > 0)]
    t['YM'] = t['Y'].astype(str) + '-' + t['M'].astype(str).str.zfill(2)
    stt['dupT'] = int(t.duplicated(['YM', 'K']).sum())
    t = t.drop_duplicates(['YM', 'K'], keep='last')
    t['V'] = to_num(t['TARGET_BULANAN']).fillna(0)
    stt['missT'] = int((~t['K'].astype(str).isin(info)).groupby(t['K']).max().sum()) if len(t) else 0
    for ym, k, v in zip(t['YM'], t['K'], t['V']):
        T.setdefault(ym, {})[str(int(k))] = num(v)

    # TARGET_DAILY_PERCENT
    p = fr['TARGET_DAILY_PERCENT'].copy()
    need(p, 'TARGET_DAILY_PERCENT', ['TANGGAL', 'PERSEN_TARGET'])
    p['TGL'] = to_date(p['TANGGAL'])
    stt['badP'] = int(p['TGL'].isna().sum())
    stt['exP'] = p.loc[p['TGL'].isna(), 'TANGGAL'].astype(str).head(3).tolist()
    p = p[p['TGL'].notna()].drop_duplicates('TGL', keep='last')
    for d, v in zip(p['TGL'].dt.strftime('%Y-%m-%d'), to_num(p['PERSEN_TARGET']).fillna(0)):
        PC[d] = round(float(v), 8)

    # MASTER_SPACE
    sp = fr['MASTER_SPACE'].copy()
    need(sp, 'MASTER_SPACE', ['TAHUN', 'DEPT', 'SPACE_M2'])
    sp['Y'] = to_num(sp['TAHUN']).fillna(0).astype(int)
    sp['K'] = dept_no(sp['DEPT'])
    sp = sp[(sp['K'] > 0) & (sp['Y'] > 0)]
    stt['dupS'] = int(sp.duplicated(['Y', 'K']).sum())
    sp = sp.drop_duplicates(['Y', 'K'], keep='last')
    stt['missSp'] = int((~sp['K'].astype(str).isin(info)).groupby(sp['K']).max().sum()) if len(sp) else 0
    for y, k, v in zip(sp['Y'], sp['K'], to_num(sp['SPACE_M2']).fillna(0)):
        SP.setdefault(str(int(y)), {})[str(int(k))] = num(v)

    # DAILY_BUSINESS: [traffic, trx store, trx counter, trx bazaar, trx shop&talk, trx b2b]
    b = fr['DAILY_BUSINESS'].copy()
    need(b, 'DAILY_BUSINESS', ['TANGGAL', 'TRAFFIC_STORE', 'TRX_STORE'])
    b['TGL'] = to_date(b['TANGGAL'])
    cols = {'TRAFFIC_STORE': 'TR', 'TRX_STORE': 'TX', 'TRX_COUNTER': 'CT', 'TRX_BAZAAR': 'BZ', 'TRX_SHOP_TALK': 'SN', 'TRX_B2B': 'B2'}
    for c, n in cols.items():
        b[n] = to_num(b[c]) if c in b.columns else float('nan')
    b = b[b['TGL'].notna() & b['TR'].notna()].drop_duplicates('TGL', keep='last')
    if min_date is not None:
        b = b[b['TGL'] >= min_date]
    for d, tr, tx, ct, bz, sn, b2 in zip(b['TGL'].dt.strftime('%Y-%m-%d'), b['TR'], b['TX'], b['CT'], b['BZ'], b['SN'], b['B2']):
        B[d] = [num(tr), num(tx if tx == tx else 0), num(ct), num(bz), num(sn), num(b2)]

    # SALES_CHANNEL (Counter tidak diinput: dihitung di dashboard = Sales Store - channel lain)
    c = fr['SALES_CHANNEL'].copy()
    need(c, 'SALES_CHANNEL', ['TANGGAL', 'DEPT', 'NET_SALES'])
    c['CH'] = (c['CHANNEL'] if 'CHANNEL' in c.columns else pd.Series('BAZAAR', index=c.index)).astype(str).str.upper().str.replace(r'[^A-Z0-9]', '', regex=True)
    c = c[~c['CH'].str.contains('COUNTER')]
    c['CODE'] = 'BAZAAR'
    c.loc[c['CH'].str.contains('SHOP|TALK') | c['CH'].isin(['SNT', 'ST']), 'CODE'] = 'SNT'
    c.loc[c['CH'].str.contains('B2B'), 'CODE'] = 'B2B'
    c['TGL'] = to_date(c['TANGGAL'])
    c['K'] = dept_no(c['DEPT'])
    c['SALES'] = to_num(c['NET_SALES']).fillna(0)
    c['QTY2'] = to_num(c['QTY']).fillna(0) if 'QTY' in c.columns else 0.0
    c['LOK'] = (c['LOKASI'] if 'LOKASI' in c.columns else pd.Series('', index=c.index)).fillna('').astype(str)
    c = c[c['TGL'].notna() & (c['K'] > 0)]
    if min_date is not None:
        c = c[c['TGL'] >= min_date]
    c['TGL'] = c['TGL'].dt.strftime('%Y-%m-%d')
    if len(c):
        ca = aggregate(c[['TGL', 'LOK', 'K', 'CODE', 'SALES', 'QTY2']], ['TGL', 'LOK', 'K', 'CODE'], ['SALES', 'QTY2'])
        for d, lok, k, code, a, q in zip(ca['TGL'], ca['LOK'], ca['K'], ca['CODE'], ca['SALES'], ca['QTY2']):
            C.append([d, lok, int(k), num(a), code, num(q)])

    V = checks(info, S, T, PC, B, C, stt)
    return {'d': info, 'S': S, 'T': T, 'PC': PC, 'B': B, 'C': C, 'SP': SP, 'V': V}, raw_rows


def checks(info, S, T, PC, B, C, st_):
    """Cek Kualitas Data (teks sama dengan versi Apps Script)."""
    V, miss, outside = [], set(), 0
    for d in S:
        for k in S[d]:
            if k not in info:
                miss.add(k)
            elif not re.fullmatch(r'DIVISI [1-4]', info[k][0]):
                outside += 1
    tot = len(miss) + st_['missT'] + st_['missSp']
    V.append(['warn' if tot else 'ok', 'DEPT tidak ditemukan di MASTER_DEPT: Sales %d, Target %d, Space %d%s' % (
        len(miss), st_['missT'], st_['missSp'], (' (contoh Sales: ' + ', '.join(sorted(miss, key=int)[:6]) + ')') if miss else '')])
    V.append(['warn' if outside else 'ok', 'Baris sales di luar Divisi 1-4 (tidak masuk tabel): %d' % outside])
    V.append(['warn' if st_['dupT'] else 'ok', 'Target bulanan duplikat (TAHUN+BULAN+DEPT): %d' % st_['dupT']])
    V.append(['warn' if st_['dupS'] else 'ok', 'Space duplikat (TAHUN+DEPT): %d' % st_['dupS']])
    ps = {}
    for d, v in PC.items():
        ps[d[:7]] = ps.get(d[:7], 0) + v
    bad = sorted(mm for mm in ps if abs(ps[mm] - 1) > 0.005)   # toleransi 0,5% (pembulatan)
    V.append(['warn' if bad else 'ok', ('Bobot target harian tidak 100%% pada: %s' % ', '.join(bad)) if bad else 'Bobot target harian = 100% di semua bulan'])
    cs = {}
    for r in C:
        cs[(r[0], str(r[2]))] = cs.get((r[0], str(r[2])), 0) + r[3]
    over = sum(1 for (d, k), v in cs.items() if d not in S or k not in S[d] or v > S[d][k][0] + 1)
    V.append(['warn' if over else 'ok', 'Sales Channel melebihi Sales Store (tidak seharusnya, karena Sales Store sudah termasuk Bazaar, Shop & Talk, B2B): %d kombinasi tanggal-DEPT' % over])
    no_biz = sum(1 for d in S if d not in B)
    V.append(['warn' if no_biz else 'ok', 'Hari ber-Sales tanpa data Traffic/TRX Store: %d' % no_biz])
    ds = sorted(S)
    first, last = (ds[0], ds[-1]) if ds else ('-', '-')
    ly = str(int(last[:4]) - 1) if last != '-' else ''
    has_ly = any(d[:4] == ly for d in ds)
    V.append(['ok' if has_ly else 'warn', 'Data penjualan %s s/d %s%s' % (first, last, '' if has_ly else '. Data LY (%s) belum ada, Growth tampil N/A.' % ly)])
    yr = last[:4] if last != '-' else ''
    mT = {mm for mm in T if T[mm]}
    mP = {d[:7] for d in PC}
    mS = {d[:7] for d in ds if d[:4] == yr}
    t_miss = sorted(mm for mm in mS if mm not in mT or mm not in mP)
    V.append(['warn' if t_miss else 'ok', ('Target bulanan atau bobot harian belum lengkap untuk bulan: %s. Periode yang mencakup bulan itu (mis. YTD) menampilkan Target, Achievement, dan Gap sebagai N/A.' % ', '.join(t_miss)) if t_miss
              else 'Target bulanan dan bobot harian lengkap untuk semua bulan ber-Sales tahun %s' % yr])
    tb = ta = 0
    for bb in B.values():
        if any(x is not None for x in bb[2:]):
            ta += 1
            if abs(sum(x or 0 for x in bb[2:]) - bb[1]) > 0.5:
                tb += 1
    V.append(['warn' if (not ta or tb) else 'ok', ('TRX per channel tidak sama dengan TRX Store pada %d hari' % tb) if ta else
              'TRX per channel (Counter, Bazaar, Shop & Talk, B2B) belum diisi: TRX, Bagsize, dan UPT per channel tidak ditampilkan.'])
    bp = st_.get('badP', 0)
    V.append(['warn' if bp else 'ok', ('Tanggal TARGET_DAILY_PERCENT tidak terbaca: %d baris (contoh: %s). Bulan terkait tampil N/A. Ubah kolom TANGGAL ke format tanggal (dd/mm/yyyy).' % (bp, ', '.join(st_.get('exP', [])))) if bp else 'Semua tanggal TARGET_DAILY_PERCENT terbaca'])
    V.append(['warn', 'Counter dihitung = Sales Store - Bazaar - Shop & Talk - B2B (Sales Store sudah termasuk semua channel).'])
    return V


# -----------------------------------------------------------------------------------------------------
#  SUMBER 1: Data simulasi (otomatis, bukan data asli)
# -----------------------------------------------------------------------------------------------------
def simulate_frames(seed=2027):
    rng = np.random.default_rng(seed)
    last = date.today() - timedelta(days=1)
    days = pd.date_range(date(last.year - 1, 1, 1), last, freq='D')
    N = len(days)
    structure = {
        'DIVISI 1': ['LADIES CONTEMP', 'LADIES CASUAL', 'LADIES FORMAL', 'LADIES FASHION'],
        'DIVISI 2': ['MEN CASUAL', 'MEN FORMAL', 'MEN SPORT', 'MEN ACCESSORIES'],
        'DIVISI 3': ['KIDS BOYS', 'KIDS GIRLS', 'BABY', 'YOUNG CASUAL'],
        'DIVISI 4': ['HOME LIVING', 'BEAUTY', 'SHOES', 'BAGS'],
    }
    pre = ['VEL', 'MOR', 'KAI', 'ZEN', 'LUX', 'ORA', 'TRI', 'ALTA', 'BEL', 'CORA', 'DUNE', 'ELM', 'FJO', 'GALE', 'HAZE', 'IVO', 'JADE', 'KORA', 'LUNA', 'MIRA']
    suf = ['TON', 'RA', 'VIA', 'NO', 'LIS', 'MAX', 'DO', 'ZA', 'NE', 'TA']
    names = [a + b for a in pre for b in suf]
    rng.shuffle(names)
    depts, code, ni = [], 3201, 0
    for div, groups in structure.items():
        for g in groups:
            for _ in range(int(rng.integers(5, 9))):
                depts.append((code, div, 'DP' if rng.random() < 0.38 else 'CV', g, names[ni]))
                code += 1
                ni += 1
    all_groups = [(div, g) for div, gs in structure.items() for g in gs]
    for _ in range(3):        # nama brand sama, tetapi Group dan DP/CV berbeda -> tetap diperlakukan terpisah
        s_ = depts[int(rng.integers(0, len(depts)))]
        cand = [(dv, g) for dv, g in all_groups if g != s_[3]]
        dv, g = cand[int(rng.integers(0, len(cand)))]
        depts.append((code, dv, 'CV' if s_[2] == 'DP' else 'DP', g, s_[4]))
        code += 1
    D = len(depts)
    codes = np.array([d[0] for d in depts])

    # MASTER_DEPT (dept berulang akibat Class/Subclass)
    md = []
    for (k, div, typ, g, br) in depts:
        for ci in range(int(rng.integers(1, 4))):
            md.append({'DEPT': k, 'DIVISION': int(div[-1]), 'DIV_NAME': div, 'GROUP_NO': 1, 'GROUP_NAME': g, 'DEPT_NAME': br,
                       'CLASS': ci + 1, 'CLASS_NAME': 'CLASS %d' % (ci + 1), 'SUBCLASS': 1, 'SUB_NAME': 'SUB 1',
                       'PURCHASE_TYPE': typ, 'DIVISI': div})
    master = pd.DataFrame(md)

    # Penjualan harian per DEPT
    base = rng.lognormal(np.log(1.3e6), 0.75, D)
    base = base * (1.9e8 / base.sum())
    dow = np.array([0.85, 0.85, 0.9, 0.95, 1.1, 1.25, 1.3])[days.dayofweek.values]
    mon = np.array([0.92, 0.90, 1.00, 1.02, 1.05, 1.00, 0.98, 1.00, 1.00, 1.03, 1.12, 1.30])[days.month.values - 1]
    yr_idx = (days.year.values - days.year.values[0])
    gr = rng.normal(1.045, 0.10, D)
    noise = rng.lognormal(0, 0.33, (N, D))
    Sm = base[None, :] * (dow * mon)[:, None] * (gr[None, :] ** yr_idx[:, None]) * noise
    Sm[rng.random((N, D)) < 0.12] = 0                                    # hari tanpa penjualan
    start_late = rng.choice(D, 8, replace=False)
    for j in start_late:
        Sm[:int(rng.integers(N // 3, N // 2)), j] = 0                    # brand baru
    for j in rng.choice(D, 4, replace=False):
        Sm[int(N * 0.8):, j] = 0                                         # brand berhenti
    Sm = np.round(Sm, -2)
    aur = np.clip(rng.lognormal(np.log(230000), 0.5, D), 60000, 900000)
    Qm = np.round(Sm / aur[None, :] * rng.lognormal(0, 0.15, (N, D)))
    Qm[Sm > 0] = np.maximum(Qm[Sm > 0], 1)
    ii, jj = np.nonzero(Sm > 0)
    rows = pd.DataFrame({'TANGGAL': days.strftime('%Y-%m-%d').values[ii], 'DEPT': codes[jj], 'NET_SALES': Sm[ii, jj], 'QTY': Qm[ii, jj]})
    sp_mask = rng.random(len(rows)) < 0.35                               # sebagian DEPT-hari terpecah jadi 2 baris
    part = rng.uniform(0.4, 0.7, sp_mask.sum())
    a = rows[sp_mask].copy()
    b = a.copy()
    a['NET_SALES'] = np.round(a['NET_SALES'] * part, -2)
    b['NET_SALES'] = rows.loc[sp_mask, 'NET_SALES'].values - a['NET_SALES'].values
    a['QTY'] = np.round(a['QTY'] * part)
    b['QTY'] = rows.loc[sp_mask, 'QTY'].values - a['QTY'].values
    sales_store = pd.concat([rows[~sp_mask], a, b], ignore_index=True).sample(frac=1, random_state=1).reset_index(drop=True)

    # Target bulanan + bobot harian + space
    tm, sp, pc = [], [], []
    for Y in (last.year - 1, last.year):
        ydays = pd.date_range(date(Y, 1, 1), date(Y, 12, 31), freq='D')
        dwf = np.array([0.85, 0.85, 0.9, 0.95, 1.1, 1.25, 1.3])[ydays.dayofweek.values]
        for mth in range(1, 13):
            mm = ydays.month.values == mth
            w = dwf[mm] / dwf[mm].sum()
            for d_, w_ in zip(ydays[mm], w):
                pc.append({'TANGGAL': d_.strftime('%Y-%m-%d'), 'PERSEN_TARGET': round(float(w_), 8)})
            ndays = int(mm.sum())
            mfac = [0.92, 0.90, 1.00, 1.02, 1.05, 1.00, 0.98, 1.00, 1.00, 1.03, 1.12, 1.30][mth - 1]
            for j in range(D):
                exp_ = base[j] * ndays * mfac * 1.07 * (gr[j] ** (Y - days.year.values[0]))
                tm.append({'TAHUN': Y, 'BULAN_ANGKA': mth, 'DEPT': codes[j], 'TARGET_BULANAN': float(round(exp_ * rng.uniform(1.0, 1.10), -3))})
        for j in range(D):
            sp.append({'TAHUN': Y, 'DEPT': codes[j], 'SPACE_M2': int(rng.integers(8, 220))})

    # Traffic, TRX, channel
    tot = Sm.sum(axis=1)
    bag = rng.normal(385000, 35000, N)
    trx = np.round(tot / bag)
    traffic = np.round(trx / rng.uniform(0.72, 0.90, N))
    bz_day, sn_day, b2_day = rng.random(N) < 0.35, rng.random(N) < 0.5, rng.random(N) < 0.25
    bz = np.where(bz_day, np.round(trx * rng.uniform(0.04, 0.08, N)), 0)
    sn = np.where(sn_day, np.round(trx * rng.uniform(0.03, 0.06, N)), 0)
    b2 = np.where(b2_day, np.round(trx * rng.uniform(0.02, 0.04, N)), 0)
    ct = trx - bz - sn - b2
    biz = pd.DataFrame({'TANGGAL': days.strftime('%Y-%m-%d'), 'TRAFFIC_STORE': traffic, 'TRX_STORE': trx, 'TRX_COUNTER': ct,
                        'TRX_BAZAAR': bz, 'TRX_SHOP_TALK': sn, 'TRX_B2B': b2})
    lokasi = ['Lobby Atrium', 'Plaza Timur', 'Area Parkir Utara']
    chn = []
    for cname, dayflag, lo in [('BAZAAR', bz_day, None), ('SHOP & TALK', sn_day, 'Store'), ('B2B', b2_day, 'Corporate')]:
        msk = (rng.random((N, D)) < 0.25) & (Sm > 0) & dayflag[:, None]
        ci, cj = np.nonzero(msk)
        fr = rng.uniform(0.05, 0.25, len(ci))
        lk = rng.choice(lokasi, len(ci)) if lo is None else np.full(len(ci), lo)
        chn.append(pd.DataFrame({'TANGGAL': days.strftime('%Y-%m-%d').values[ci], 'CHANNEL': cname, 'LOKASI': lk,
                                 'DEPT': ['%d-%s' % (codes[j], depts[j][4]) for j in cj],
                                 'NET_SALES': np.round(Sm[ci, cj] * fr, -2), 'QTY': np.round(Qm[ci, cj] * fr)}))
    return {'SALES_STORE': sales_store, 'MASTER_DEPT': master, 'MASTER_SPACE': pd.DataFrame(sp), 'TARGET_MONTHLY': pd.DataFrame(tm),
            'TARGET_DAILY_PERCENT': pd.DataFrame(pc), 'DAILY_BUSINESS': biz, 'SALES_CHANNEL': pd.concat(chn, ignore_index=True)}


# -----------------------------------------------------------------------------------------------------
#  SUMBER 2: Google Sheets (link dibagikan "siapa saja yang memiliki link")
# -----------------------------------------------------------------------------------------------------
def _norm(df):
    df.columns = [str(c).strip().upper() for c in df.columns]
    return df


def load_gsheet(url, mode='csv'):
    mid = re.search(r'/d/([a-zA-Z0-9_-]+)', url or '')
    if not mid:
        raise ValueError('Link Google Sheets tidak valid. Contoh: https://docs.google.com/spreadsheets/d/XXXX/edit')
    sid = mid.group(1)
    fr = {}
    if mode == 'xlsx':
        import requests
        r = requests.get('https://docs.google.com/spreadsheets/d/%s/export?format=xlsx' % sid, timeout=300)
        r.raise_for_status()
        xl = pd.ExcelFile(io.BytesIO(r.content))
        names = {n.upper(): n for n in xl.sheet_names}
        for n in SHEETS:
            if n not in names:
                raise ValueError('Sheet %s tidak ada di Google Sheets Anda.' % n)
            fr[n] = _norm(xl.parse(names[n]))
        return fr
    for n in SHEETS:
        u = 'https://docs.google.com/spreadsheets/d/%s/gviz/tq?tqx=out:csv&sheet=%s' % (sid, quote(n))
        try:
            keep = KOLOM_DIPAKAI
            fr[n] = _norm(pd.read_csv(u, dtype=object, low_memory=False,
                                      usecols=lambda c: str(c).strip().upper() in keep))
        except Exception as e:
            raise ValueError('Gagal membaca sheet %s. Pastikan nama sheet benar dan file dibagikan ke "siapa saja yang memiliki link". (%s)' % (n, e))
    return fr


# -----------------------------------------------------------------------------------------------------
#  SUMBER 3: Upload Excel / CSV dari sidebar
# -----------------------------------------------------------------------------------------------------
def load_uploaded(files):
    fr = {}
    for name, content in files:
        if name.lower().endswith(('.xlsx', '.xlsm')):
            xl = pd.ExcelFile(io.BytesIO(content))
            for sn in xl.sheet_names:
                if sn.upper() in SHEETS:
                    fr[sn.upper()] = _norm(xl.parse(sn))
        elif name.lower().endswith('.csv'):
            stem = re.sub(r'\.csv$', '', name, flags=re.I).upper()
            if stem in SHEETS:
                first = content[:4096].decode('utf-8-sig', 'ignore').split('\n')[0]
                sep = ';' if first.count(';') > first.count(',') else ','
                fr[stem] = _norm(pd.read_csv(io.BytesIO(content), sep=sep, dtype=object, low_memory=False))
    miss = [n for n in SHEETS if n not in fr]
    if miss:
        raise ValueError('Sheet/CSV belum lengkap: %s' % ', '.join(miss))
    return fr


# -----------------------------------------------------------------------------------------------------
#  Cache (agar tidak memuat ulang setiap interaksi)
# -----------------------------------------------------------------------------------------------------
def get_frames(source, gs_url, gs_mode, upl_key, _upl):
    # tidak di-cache: data mentah dibuang dari memori setelah dirangkum (hemat RAM di Streamlit Cloud)
    if source == 'sim':
        return simulate_frames()
    if source == 'gsheet':
        return load_gsheet(gs_url, gs_mode)
    return load_uploaded(_upl)


def _cache_file(source, gs_url, tahun):
    key = hashlib.sha1(('v3|%s|%s|%s' % (source, gs_url, tahun)).encode('utf-8')).hexdigest()[:16]
    return os.path.join(CACHE_DIR, 'payload_%s.pkl' % key)


def _read_pack(path):
    with open(path, 'rb') as f:
        pack = pickle.load(f)
    return pack['raw'], pack['meta']


def _write_pack(path, raw, meta):
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        tmp = path + '.tmp'
        with open(tmp, 'wb') as f:
            pickle.dump({'raw': raw, 'meta': meta}, f, protocol=4)
        os.replace(tmp, path)            # tulis aman (tidak rusak bila proses berhenti di tengah)
    except Exception:
        pass                             # cache disk hanya percepatan; gagal tulis tidak menghentikan dashboard


def _clear_disk():
    try:
        for fn in os.listdir(CACHE_DIR):
            if fn.startswith('payload_'):
                os.remove(os.path.join(CACHE_DIR, fn))
    except Exception:
        pass


@st.cache_data(ttl=CACHE_TTL_DETIK, show_spinner=False)
def get_payload(source, gs_url, gs_mode, upl_key, tahun, _upl):
    path = _cache_file(source, gs_url, tahun)
    # 1) cache disk masih segar -> tidak membaca Google Sheets sama sekali
    if os.path.exists(path) and time.time() - os.path.getmtime(path) < CACHE_TTL_DETIK:
        try:
            return _read_pack(path)
        except Exception:
            pass
    # 2) baca dari sumber lalu rangkum
    try:
        fr = get_frames(source, gs_url, gs_mode, upl_key, _upl)
        data, raw_rows = build_payload(fr, tahun)
    except Exception:
        # sumber gagal (misal timeout Google): pakai cache terakhir bila ada
        if os.path.exists(path):
            try:
                return _read_pack(path)
            except Exception:
                pass
        raise
    now = datetime.now()
    data['at'] = int(now.timestamp() * 1000)
    data['built'] = now.strftime('%Y-%m-%d %H:%M:%S')
    data['src'] = {'sim': 'Data simulasi', 'gsheet': 'Google Sheets', 'upload': 'File upload'}[source]
    raw = json.dumps(data, separators=(',', ':'), ensure_ascii=False)
    ds = sorted(data['S'])
    meta = {'rows': raw_rows, 'first': ds[0], 'last': ds[-1], 'days': len(ds), 'depts': len(data['d']),
            'mb': len(raw.encode('utf-8')) / 1048576}
    _write_pack(path, raw, meta)
    return raw, meta


# -----------------------------------------------------------------------------------------------------
#  Aplikasi Streamlit
# -----------------------------------------------------------------------------------------------------
def main():
    st.set_page_config(page_title='Retail Executive Intelligence Dashboard 2027', page_icon='📊',
                       layout='wide', initial_sidebar_state='collapsed')
    st.markdown('<style>footer,#MainMenu{visibility:hidden}.block-container{padding:0.6rem 0 0 0!important;max-width:100%!important}'
                'iframe{border:0!important}'
                '[data-testid="stHeader"]{background:transparent!important;pointer-events:none}'
                '[data-testid="stHeader"] button{pointer-events:auto}'
                '[data-testid="stToolbar"],[data-testid="stDecoration"],[data-testid="stStatusWidget"]{display:none!important}</style>', unsafe_allow_html=True)

    if 'refresh' in st.query_params:               # dipicu tombol "Refresh Data" di dalam dashboard
        _clear_disk()
        st.cache_data.clear()
        st.cache_resource.clear()
        st.query_params.clear()

    try:
        secret_url = st.secrets.get('GSHEET_URL', '')
    except Exception:
        secret_url = ''
    gs_default = GSHEET_URL or secret_url

    sb = st.sidebar
    sb.header('Sumber data')
    opts = ['Data simulasi (percobaan)', 'Google Sheets (link)', 'Upload Excel / CSV']
    source = {0: 'sim', 1: 'gsheet', 2: 'upload'}[sb.radio('Pilih sumber', range(3), format_func=lambda i: opts[i], index=1 if gs_default else 0)]
    gs_url, gs_mode, upl, upl_key = '', GSHEET_MODE, [], ''
    if source == 'gsheet':
        gs_url = sb.text_input('Link Google Sheets', value=gs_default, placeholder='https://docs.google.com/spreadsheets/d/.../edit')
        gs_mode = sb.selectbox('Cara baca', ['csv', 'xlsx'], index=0 if GSHEET_MODE == 'csv' else 1,
                               help='csv = per sheet (ringan). xlsx = unduh seluruh workbook (tipe data lebih akurat, lebih berat).')
        if not gs_url:
            sb.info('Tempel link Google Sheets, atau isi GSHEET_URL di app.py / Secrets.')
            st.info('Isi link Google Sheets di sidebar, atau pilih "Data simulasi".')
            return
    elif source == 'upload':
        files = sb.file_uploader('Excel (.xlsx) berisi 7 sheet, atau 7 file CSV', type=['xlsx', 'xlsm', 'csv'], accept_multiple_files=True)
        if not files:
            st.info('Unggah file Excel atau CSV di sidebar, atau pilih "Data simulasi".')
            return
        upl = [(f.name, f.getvalue()) for f in files]
        upl_key = hashlib.sha1(b'|'.join(n.encode() + hashlib.sha1(c).digest() for n, c in upl)).hexdigest()
    tahun = sb.selectbox('Tahun data dimuat', [2, 3, 5, 0], index={2: 0, 3: 1, 5: 2, 0: 3}.get(TAHUN_DIMUAT, 0),
                         format_func=lambda v: 'Semua tahun' if v == 0 else '%d tahun terakhir' % v,
                         help='Makin sedikit tahun, makin cepat dan ringan. Minimal 2 tahun agar perbandingan LY tersedia.')
    height = sb.slider('Tinggi tampilan (px)', 900, 6000, 2600, 100, help='Dashboard menyesuaikan tinggi otomatis; ini hanya nilai awal.')
    if sb.button('Muat ulang data', use_container_width=True):
        _clear_disk()
        st.cache_data.clear()
        st.cache_resource.clear()
        st.rerun()

    prog = st.progress(5, text='Menyiapkan…')
    t0 = time.time()
    try:
        prog.progress(30, text='Mengambil dan merangkum data (%s)… pertama kali bisa beberapa saat' % {'sim': 'simulasi', 'gsheet': 'Google Sheets', 'upload': 'file upload'}[source])
        raw, meta = get_payload(source, gs_url, gs_mode, upl_key, tahun, upl)
        prog.progress(90, text='Menampilkan dashboard…')
    except Exception as e:
        prog.empty()
        st.error('Gagal memuat data: %s' % e)
        return
    prog.empty()

    if source == 'sim':
        st.info('MODE PERCOBAAN: angka di bawah adalah data simulasi (bukan data asli). Untuk data asli, isi link Google Sheets di sidebar atau di GSHEET_URL pada app.py.')
    sb.caption('%s baris mentah → %s hari, %d DEPT, %.1f MB data (%.1f detik)' % (format(meta['rows'], ','), meta['days'], meta['depts'], meta['mb'], time.time() - t0))
    sb.caption('Periode data: %s s/d %s' % (meta['first'], meta['last']))

    emb = '<script id="embedded-data" type="application/json">' + raw.replace('</', '<\\/') + '</script>'
    components.html(DASHBOARD_HTML.replace('<!--EMBED-->', emb), height=height, scrolling=True)


# =====================================================================================================
#  TAMPILAN DASHBOARD (HTML/JS) - sama persis dengan versi Apps Script terakhir
# =====================================================================================================
DASHBOARD_HTML = r'''<!DOCTYPE html>
<html lang="id"><head><title>Retail Executive Intelligence Dashboard 2027</title><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<style>
:root{--hd:#14284b;--c1:#14284b;--c2:#9aa6bd;--c3:#e8890c;--c4:#1f9d8b;--c5:#7b4fc4;--bar:#14284b;--bg:#f3f5f9;--card:#fff;--tx:#1b2438;--mu:#6b768c;--nv:#14284b;--ln:#e3e7ef;--up:#12803c;--dn:#c62828;--tt:#e9eef8;box-sizing:border-box;padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}
@media(prefers-color-scheme:dark){:root:not([data-theme="light"]){--hd:#a9c2ff;--c1:#7fa6ff;--c2:#7d8aa6;--c3:#ffb454;--c4:#4fd1c0;--c5:#b794f6;--bar:#7fa6ff;--bg:#0f1626;--card:#18223a;--tx:#e8edf8;--mu:#97a3bd;--nv:#243a66;--ln:#2b3858;--up:#4cd07d;--dn:#ff7a7a;--tt:#223155;color-scheme:dark}}
:root[data-theme="dark"]{--hd:#a9c2ff;--c1:#7fa6ff;--c2:#7d8aa6;--c3:#ffb454;--c4:#4fd1c0;--c5:#b794f6;--bar:#7fa6ff;--bg:#0f1626;--card:#18223a;--tx:#e8edf8;--mu:#97a3bd;--nv:#243a66;--ln:#2b3858;--up:#4cd07d;--dn:#ff7a7a;--tt:#223155;color-scheme:dark}
html{scroll-padding-top:env(safe-area-inset-top,0px)}*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--tx);font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
body.hdr-off header{display:none}#hdrB{position:fixed;top:6px;right:8px;z-index:60;font-size:12px;padding:4px 10px;border-radius:14px;opacity:.9}header{background:linear-gradient(135deg,#14284b,#1d3a6e);color:#fff;padding:16px 20px}.hw{max-width:1250px;margin:0 auto;display:flex;flex-wrap:wrap;gap:12px 24px;align-items:center;justify-content:space-between}header h1{margin:0;font-size:20px;letter-spacing:.01em}header p{margin:3px 0 0;font-size:12.5px;opacity:.8}
.hr{display:flex;flex-wrap:wrap;gap:10px 16px;align-items:center}.hact{display:flex;flex-wrap:wrap;gap:6px}
header .seg{border-color:rgba(255,255,255,.3)}header .seg button{background:transparent;color:#fff;border-color:rgba(255,255,255,.25)}header .seg button.on{background:#fff;color:#14284b}
header .ab{background:rgba(255,255,255,.12);color:#fff;border-color:rgba(255,255,255,.3)}header .ab.pri{background:#fff;color:#14284b;border-color:#fff;font-weight:600}
.cp{background:var(--card);border-bottom:1px solid var(--ln);padding:14px 20px 10px}.cp>div{max-width:1250px;margin:0 auto}.cg{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px 12px;margin-bottom:10px}
.f label{display:block;font-size:10.5px;color:var(--mu);text-transform:uppercase;letter-spacing:.05em;margin-bottom:3px}.f select,.f input{width:100%}.f.w2{grid-column:span 2}.cp .seg{display:flex}.cp .seg button{flex:1;padding:8px 6px}
.cp input,.cp select{padding:7px 8px;border:1px solid var(--ln);border-radius:8px;font:inherit;background:var(--bg);color:var(--tx)}.cp select.on{border-color:var(--bar);box-shadow:0 0 0 1px var(--bar)}
.bar{position:sticky;top:env(safe-area-inset-top,0px);z-index:5;background:var(--card);border-bottom:1px solid var(--ln);padding:6px 12px}
@media(max-width:700px){.bar{position:static}}
.r{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:5px 0}.lb{font-size:11px;color:var(--mu);text-transform:uppercase;letter-spacing:.04em;min-width:58px}
.seg{display:inline-flex;border:1px solid var(--ln);border-radius:10px;overflow:hidden}
.seg button{border:0;background:var(--bg);color:var(--tx);padding:8px 14px;font:inherit;cursor:pointer;border-right:1px solid var(--ln)}.seg button:last-child{border:0}
.seg button.on{background:var(--nv);color:#fff;font-weight:600}
.bar input,.bar select{padding:7px 8px;border:1px solid var(--ln);border-radius:8px;font:inherit;background:var(--bg);color:var(--tx)}.bar select.on{border-color:var(--bar);box-shadow:0 0 0 1px var(--bar)}
.bar label{font-size:13px;color:var(--mu)}
main{max-width:1250px;margin:0 auto;padding:14px 12px 40px}
h2{font-size:16px;margin:30px 0 10px;color:var(--hd);border-left:4px solid var(--bar);padding-left:10px;line-height:1.3}h3.sub{font-size:14px;margin:18px 0 8px;color:var(--hd)}.note{font-size:12.5px;color:var(--mu);margin:4px 0 10px}
.tb{display:flex;gap:8px;margin:0 0 8px}.tb button{border:1px solid var(--ln);background:var(--card);color:var(--tx);padding:6px 12px;border-radius:8px;font:inherit;font-size:13px;cursor:pointer}
.kp{display:grid;grid-template-columns:repeat(auto-fit,minmax(165px,1fr));gap:10px;margin-bottom:10px}
.k{background:var(--card);border:1px solid var(--ln);border-radius:12px;padding:12px 14px;border-left:4px solid var(--nv)}.k small{color:var(--mu);font-size:12px}.k b{display:block;font-size:21px;margin-top:2px}.k em{display:block;font-style:normal;font-size:12px;color:var(--mu);margin-top:2px}
.st{display:flex;flex-wrap:wrap;gap:8px 28px;background:var(--card);border:1px solid var(--ln);border-radius:12px;padding:10px 16px;margin:0 0 4px;font-size:13.5px}.st span{color:var(--mu)}
.card{background:var(--card);border:1px solid var(--ln);border-radius:12px;box-shadow:0 1px 3px rgba(20,40,75,.06)}.chc{padding:14px 14px 8px;margin-bottom:14px}
.chh{display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px 16px;align-items:center;margin-bottom:6px}.chh b{font-size:15px;color:var(--hd)}
.lgs{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12.5px;color:var(--mu)}.lgs i{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:6px;vertical-align:-1px}.lgs i.ln{height:0;border-top:3px solid;border-radius:0;width:16px;vertical-align:3px}.lgs i.ds{border-top-style:dashed}
.chw{position:relative;width:100%}.chw svg{display:block;max-width:100%}.hit{fill:transparent;cursor:pointer}
.tp{position:absolute;z-index:3;pointer-events:none;background:var(--card);color:var(--tx);border:1px solid var(--ln);border-radius:10px;box-shadow:0 6px 20px rgba(0,0,0,.18);padding:8px 11px;font-size:12.5px;line-height:1.55;white-space:nowrap}.tp b{color:var(--hd)}
.w{overflow-x:auto;background:var(--card);border:1px solid var(--ln);border-radius:12px}
table{border-collapse:collapse;width:100%;font-size:13.5px;white-space:nowrap;font-variant-numeric:tabular-nums}tbody tr:hover,tr:hover{filter:brightness(.98)}
th{background:var(--nv);color:#fff;padding:10px 12px;text-align:right;font-weight:600;font-size:12px;letter-spacing:.03em}td{padding:9px 12px;text-align:right;border-top:1px solid var(--ln)}
th.fc,td:first-child{text-align:left;position:sticky;left:0;background:inherit;z-index:1;min-width:150px}th.fc{background:var(--nv);z-index:2}
.nk th.fc,.nk td:first-child{min-width:0;width:34px;padding:9px 4px 9px 12px}.gh{text-align:center!important;border-left:1px solid rgba(255,255,255,.3)}th.gb{border-left:1px solid rgba(255,255,255,.3)}td.gb{border-left:1px solid var(--ln)}
tr{background:var(--card)}tr.ch{background:var(--tt);font-weight:700;box-shadow:inset 4px 0 0 var(--bar)}tr.dv{background:var(--tt);font-weight:700}tr.ty{font-weight:600;background:color-mix(in srgb,var(--tt) 45%,var(--card))}tr.dv2{font-weight:600}tr.gr{font-weight:600}tr.br{font-size:13px}tr.t{background:var(--tt);font-weight:700}tr.g{background:var(--nv);color:#fff;font-weight:700}
tr.tg{cursor:pointer}tr.tg:hover{filter:brightness(.97)}
.pm{display:inline-flex;width:16px;height:16px;align-items:center;justify-content:center;border:1.5px solid var(--bar);border-radius:3px;color:var(--bar);font-weight:700;font-size:14px;line-height:1;margin-right:7px;vertical-align:middle;background:var(--card)}.pm.e{visibility:hidden}
.i1{padding-left:16px}.i2{padding-left:32px}.i3{padding-left:48px}.i4{padding-left:64px}
.up{color:var(--up)}.dn{color:var(--dn)}tr.g .up{color:#7dffa8}tr.g .dn{color:#ffb0b0}.mu{color:var(--mu)}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(310px,1fr));gap:14px}
.li{display:flex;gap:8px;padding:8px 12px;border-top:1px solid var(--ln)}.li:first-child{border:0}.ok{color:var(--up)}.warn{color:#b26a00}
details{background:var(--card);border:1px solid var(--ln);border-radius:12px;padding:10px 14px;margin-top:24px}summary{cursor:pointer;color:var(--hd);font-weight:600}
.bt{margin-top:26px}.bt details{margin-top:12px}.bt summary{font-size:15.5px}.an3{display:grid;grid-template-columns:repeat(auto-fit,minmax(290px,1fr));gap:12px;margin:12px 0 4px}
.anc{border:1px solid var(--ln);border-radius:12px;background:var(--card);padding:12px 16px;border-top:4px solid var(--nv)}.anc.pl{border-top-color:var(--up)}.anc.mn{border-top-color:var(--dn)}
.anc h3{margin:0 0 8px;font-size:15px}.anc.pl h3{color:var(--up)}.anc.mn h3{color:var(--dn)}.anc.ac h3{color:var(--hd)}.anc ul,.anc ol{margin:0;padding-left:20px}.anc li{margin-bottom:8px;font-size:13.5px}
.two2{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,470px),1fr));gap:14px;align-items:start}
td.l,th.l{text-align:left}.rk{display:inline-block;min-width:22px;color:var(--mu);font-weight:600}
.ab{border:1px solid var(--ln);background:var(--card);color:var(--tx);padding:7px 12px;border-radius:8px;font:inherit;font-size:13px;cursor:pointer}.ab.pri{background:var(--nv);color:#fff;border-color:var(--nv)}
.toast{position:fixed;left:50%;bottom:22px;transform:translateX(-50%);background:var(--nv);color:#fff;padding:10px 18px;border-radius:10px;font-size:13.5px;z-index:20;box-shadow:0 6px 20px rgba(0,0,0,.3);max-width:90vw}
#pP{display:none;padding:18px 22px 40px;max-width:1500px;margin:0 auto}.pres #pP{display:block}.pres header,.pres .cp,.pres main,.pres #sim{display:none}
.ph{display:flex;flex-wrap:wrap;justify-content:space-between;gap:12px 20px;align-items:flex-start;margin-bottom:16px}.pt{font-size:clamp(22px,2.6vw,34px);font-weight:700;color:var(--hd)}.ps{font-size:14px;color:var(--mu);margin-top:4px}
.pc{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.pk{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px;margin-bottom:16px}.pk .k{padding:18px 20px;border-left-width:6px}.pk .k small{font-size:15px}.pk .k b{font-size:clamp(26px,3vw,42px);margin-top:4px;overflow-wrap:anywhere}.pk .k em{font-size:14px}
.pg2{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(0,1fr);gap:14px;align-items:start}@media(max-width:900px){.pg2{grid-template-columns:minmax(0,1fr)}}
.pin{padding:18px 20px}.pin h3{margin:0 0 10px;color:var(--hd);font-size:18px}.pin ul{margin:0;padding-left:20px}.pin li{font-size:clamp(15px,1.4vw,19px);margin-bottom:10px;line-height:1.45}
#pP .lgs{font-size:14px}#pP .chh b{font-size:18px}
#ld{padding:56px 16px;text-align:center;color:var(--mu)}.lw{display:flex;flex-direction:column;align-items:center;gap:14px}
.spin{width:52px;height:52px;border:5px solid var(--ln);border-top-color:var(--bar);border-right-color:var(--c4);border-radius:50%;animation:spn .9s linear infinite}@keyframes spn{to{transform:rotate(360deg)}}
.lt{font-size:16px;font-weight:600;color:var(--hd)}.pb{height:12px;background:var(--ln);border-radius:8px;overflow:hidden;width:min(460px,84vw)}.pf{height:100%;width:0;background:linear-gradient(90deg,var(--c1),var(--c4));border-radius:8px;transition:width .3s ease}
.lp{font-size:13.5px}.lp b{font-size:20px;color:var(--tx);margin-right:6px}
.ms{position:relative}.msb{width:100%;display:flex;justify-content:space-between;align-items:center;gap:6px;padding:7px 8px;border:1px solid var(--ln);border-radius:8px;background:var(--bg);color:var(--tx);font:inherit;cursor:pointer;text-align:left}.msb span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.msb i{font-style:normal;color:var(--mu)}.ms.act .msb{border-color:var(--bar);box-shadow:0 0 0 1px var(--bar)}
.msp{position:absolute;left:0;top:calc(100% + 4px);z-index:40;min-width:100%;width:max-content;max-width:min(380px,92vw);background:var(--card);border:1px solid var(--ln);border-radius:10px;box-shadow:0 10px 28px rgba(0,0,0,.28);padding:8px}
.msh{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:6px}.msh input{flex:1 1 100%}.msh button{border:1px solid var(--ln);background:var(--bg);color:var(--tx);border-radius:6px;padding:4px 10px;font:inherit;font-size:12.5px;cursor:pointer}
.msl{max-height:260px;overflow:auto}.mso{display:flex;gap:8px;align-items:flex-start;padding:5px 4px;font-size:13.5px;cursor:pointer;border-radius:6px;color:var(--tx)}.mso:hover{background:var(--tt)}.cp .mso input{margin:3px 0 0;width:auto;padding:0}
.dnw{display:flex;flex-wrap:wrap;gap:16px 32px;align-items:center;justify-content:center;padding:6px 4px 14px}.dnl{flex:1;min-width:250px;max-width:480px}.dnr{display:flex;align-items:center;gap:10px;padding:8px 2px;border-top:1px solid var(--ln);font-size:14px}.dnr:first-child{border:0}.dnr i{width:12px;height:12px;border-radius:3px;display:inline-block;flex:none}.dnr .n{flex:1}.dnr .v{color:var(--mu)}.dnr b{min-width:54px;text-align:right}
td.l,th.l{text-align:left}
</style>
<script src="https://cdnjs.cloudflare.com/ajax/libs/jspdf/2.5.1/jspdf.umd.min.js"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/jspdf-autotable/3.8.2/jspdf.plugin.autotable.min.js"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/xlsx/0.18.5/xlsx.full.min.js"></script>
</head><body>
<button class="ab" id="hdrB" title="Tampilkan atau sembunyikan judul dan tombol">Tampilkan judul</button>
<header><div class="hw"><div><h1>Retail Executive Intelligence Dashboard 2027</h1><p id="sub">Memuat data…</p></div>
<div class="hr"><span class="seg"><button class="pg on" data-p="s">Summary</button><button class="pg" data-p="b">Brand Performance</button></span>
<span class="hact"><button class="ab" id="xr" title="Muat ulang data terbaru (abaikan cache)">Refresh Data</button><button class="ab" id="xa4">PDF A4</button><button class="ab" id="xa3">PDF A3</button><button class="ab" id="xx">Excel</button><button class="ab pri" id="xp">Presentation</button></span></div></div></header>
<div class="cp"><div>
<div class="cg"><div class="f w2"><label>Periode</label><span class="seg" id="sp"><button data-m="D">Daily</button><button data-m="W">Weekly</button><button data-m="MTD">MTD</button><button data-m="YTD">YTD</button></span></div>
<div class="f"><label>Tahun</label><select id="sy" title="Tahun"></select></div><div class="f"><label>Bulan</label><select id="sm" title="Bulan"></select></div><div class="f w2"><label>Minggu</label><select id="sw" title="Minggu"></select></div>
<div class="f"><label>Dari</label><input type="date" id="da"></div><div class="f"><label>Sampai</label><input type="date" id="db"></div>
<div class="f w2"><label>Kalender</label><span class="seg"><button class="cl on" data-c="G">Gregorian</button><button class="cl" data-c="F">Fiscal</button></span></div></div>
<div class="cg"><div class="f"><label>Divisi</label><div class="ms" id="msd"></div></div><div class="f"><label>DP / CV</label><select id="bft"><option value="">DP + CV</option><option>DP</option><option>CV</option></select></div><div class="f w2"><label>Group</label><div class="ms" id="msg"></div></div><div class="f w2" id="fb"><label>Brand</label><div class="ms" id="msb"></div></div></div>
</div></div>
<main><div id="ld"><div class="lw"><div class="spin"></div><div class="lt">Memuat data dari Google Sheets…</div><div class="pb"><div class="pf" id="pf"></div></div><div class="lp"><b id="lpc">0%</b><span id="lm">Menyiapkan…</span></div></div></div>
<div id="pS" hidden><div class="note" id="rn"></div>
<div class="card chc"><div class="chh"><b id="ctS"></b><span class="lgs" id="lgS"></span></div><div class="chw" id="cwS"></div></div>
<div id="kS"></div>
<h2>Business Indicators</h2><div class="w"><table id="tbi"></table></div>
<h2>Sales by Channel</h2><div class="card chc"><div class="chh"><b>Kontribusi Sales per Channel</b><span class="mu" id="dnt"></span></div><div class="dnw"><div id="dnC"></div><div class="dnl" id="dnL"></div></div></div><div class="tb"><button class="oa" data-t="c">Buka semua</button><button class="ca">Tutup semua</button></div><div class="note">Klik tanda <b>+</b> pada channel untuk melihat <b>Divisi 1, 2, 3, 4</b>, lalu <b>Total DP</b> dan <b>Total CV</b> channel tersebut. Klik <b>+</b> pada Divisi untuk membuka DP/CV → Group → Brand. Counter = Sales Store - Bazaar - Shop &amp; Talk - B2B. Channel tanpa penjualan tidak ditampilkan.</div><div class="w"><table id="tch"></table></div>
<h3 class="sub">Indikator Bisnis per Channel</h3><div class="tb"><button class="oa" data-t="bi">Buka semua</button><button class="ca">Tutup semua</button></div><div class="note">Tampil ringkas (angka TY). Klik tanda <b>+</b> pada channel untuk melihat LY dan Growth. Traffic dan CCR hanya tersedia di level total Store, jadi tidak ada per channel. TRX, Bagsize, dan UPT tampil jika TRX channel diisi di DAILY_BUSINESS.</div><div class="w"><table id="tcb"></table></div>
<h2>Sales Performance</h2><div class="tb"><button class="oa" data-t="p">Buka semua</button><button class="ca">Tutup semua</button></div><div class="note">Klik tanda <b>+</b> untuk membuka bertingkat: Divisi → DP/CV → Group → Brand. Tanda <b>−</b> untuk menutup. Nilai dalam Rupiah (jt = juta, M = miliar). Baris tanpa penjualan tidak ditampilkan.</div><div class="w"><table id="tp"></table></div>
<div id="wkd" hidden><h2>Sales per Hari (Senin–Minggu)</h2><div class="w"><table id="td"></table></div></div><div id="wkS"></div>
<div id="lkw"><h2>Bazaar per Lokasi</h2><div class="w"><table id="tlk"></table></div></div>
<div class="bt"><details open><summary><b>Analisis Data &amp; Action Plan</b> <span class="mu">(mengikuti filter aktif)</span></summary><div id="anS"></div></details><details><summary id="vsS">Cek Kualitas Data</summary><div id="vlS" style="margin-top:8px"></div></details></div></div>
<div id="pB" hidden><div class="note" id="rn4"></div>
<div class="r" style="margin:6px 0 12px"><span class="lb">Bottom 10 by</span><span class="seg"><button class="bb on" data-b="A">Achievement</button><button class="bb" data-b="G">Growth vs LY</button></span></div>
<div class="card chc"><div class="chh"><b id="ctB"></b><span class="lgs" id="lgB"></span></div><div class="chw" id="cwB"></div></div>
<h2>Top 10 Brands <span class="mu" style="font-weight:400;font-size:13px">(berdasarkan Sales TY)</span></h2><div class="w"><table id="tb1" class="nk"></table></div>
<h2 id="h2b">Bottom 10 Brands</h2><div class="w"><table id="tb2" class="nk"></table></div>
<h2>Top Growth Contributors <span class="mu" style="font-weight:400;font-size:13px">(kenaikan nominal terbesar vs LY)</span></h2><div class="w"><table id="tb3" class="nk"></table></div>
<h2>Top Decline Contributors <span class="mu" style="font-weight:400;font-size:13px">(penurunan nominal terbesar vs LY)</span></h2><div class="w"><table id="tb4" class="nk"></table></div>
<div class="note">Brand tanpa penjualan tidak diikutkan. Contribution % = Sales TY brand terhadap total Sales Store. O/U = Sales TY - Sales LY. Filter Divisi, DP/CV, Group, dan periode berlaku di semua halaman.</div><div class="bt"><details open><summary><b>Analisis Data &amp; Action Plan</b> <span class="mu">(mengikuti filter aktif)</span></summary><div id="anB"></div></details><details><summary id="vsB">Cek Kualitas Data</summary><div id="vlB" style="margin-top:8px"></div></details></div></div>
<p class="note">Target Berjalan = target bulanan × persentase harian sampai tanggal laporan. Achievement dibanding Target Berjalan. Periode yang belum selesai dihitung sampai data terakhir. Data yang belum ada ditulis N/A atau tidak ditampilkan.</p></main>
<div id="pP" hidden><div class="ph"><div><div class="pt">Retail Executive Intelligence Dashboard 2027</div><div class="ps" id="ppn"></div></div>
<div class="pc"><span class="seg" id="ppm"><button data-m="D">Daily</button><button data-m="W">Weekly</button><button data-m="MTD">MTD</button><button data-m="YTD">YTD</button></span><button class="ab" id="pdt">Tampilkan Detail</button><button class="ab" id="pex">Keluar</button></div></div>
<div class="pk" id="pkk"></div>
<div class="pg2"><div class="card chc"><div class="chh"><b id="ctP"></b><span class="lgs" id="lgP"></span></div><div class="chw" id="cwP"></div></div><div class="card pin"><h3>Insight Utama</h3><ul id="pin"></ul></div></div>
<div id="pdet" hidden><h2>Sales Performance</h2><div class="w"><table id="tpP"></table></div><div class="two"><div><h2>5 Brand Teratas</h2><div class="w"><table id="tbP1" class="nk"></table></div></div><div><h2>5 Brand Terendah</h2><div class="w"><table id="tbP2" class="nk"></table></div></div></div></div></div>
<div class="toast" id="toast" hidden></div>
<!--EMBED-->
<script>
const $=i=>document.getElementById(i),P=n=>String(n).padStart(2,'0');
let PRES=false,PDET=false,BB='A';const BF={d:[],t:'',g:[],b:[]};let TM,PM,ids0,AP,D,S,T,PC,DI,ids,LAST,mode='MTD',cal='G',pg='s',y,mo,wk,wky,A,B,HT,HL,HLW,rt;const open=new Set(),CT={};
const MN=['Januari','Februari','Maret','April','Mei','Juni','Juli','Agustus','September','Oktober','November','Desember'],MS=MN.map(m=>m.slice(0,3));
const iso=d=>d.getUTCFullYear()+'-'+P(d.getUTCMonth()+1)+'-'+P(d.getUTCDate()),dt=s=>new Date(s+'T00:00:00Z'),add=(d,n)=>new Date(d.getTime()+n*864e5);
const days=(a,b)=>{const r=[];for(let d=a;d<=b;d=add(d,1))r.push(iso(d));return r};
const L=(v,o)=>v.toLocaleString('id-ID',o),rp=v=>v==null?'N/A':Math.abs(v)>=1e9?L(v/1e9,{maximumFractionDigits:2})+' M':Math.abs(v)>=1e6?L(v/1e6,{maximumFractionDigits:1})+' jt':L(Math.round(v)),rpc=v=>v==null?'N/A':'Rp '+rp(v);
const pc=v=>v==null?'N/A':L(v*100,{maximumFractionDigits:1})+'%',nm=(v,x=1)=>v==null?'N/A':L(v,{maximumFractionDigits:x});
const dv=(a,b)=>a==null||b==null||b===0?null:a/b,sub=(a,b)=>a==null||b==null?null:a-b,cl=v=>v==null?'':v>=0?'up':'dn',sg=v=>v==null?'N/A':(v>=0?'+':'')+pc(v),ac=v=>v==null?'':v>=1?'up':'dn';
const g=(x,y)=>x==null||!y?null:x/y-1,td=(v,c)=>`<td class="${c||''}">${v}</td>`;
const fm=a=>a.toLocaleDateString('id-ID',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'}),fs=d=>d.getUTCDate()+' '+MS[d.getUTCMonth()];
const isoW=d=>{const t=new Date(Date.UTC(d.getUTCFullYear(),d.getUTCMonth(),d.getUTCDate())),dn=(t.getUTCDay()+6)%7;t.setUTCDate(t.getUTCDate()-dn+3);const Y=t.getUTCFullYear(),f=new Date(Date.UTC(Y,0,4));return[Y,1+Math.round(((t-f)/864e5-3+((f.getUTCDay()+6)%7))/7)]};
const weeksOf=Y=>{const j=new Date(Date.UTC(Y,0,4));let m=add(j,-((j.getUTCDay()+6)%7)),o=[];while(isoW(m)[0]==Y){o.push(m);m=add(m,7)}return o};
const lyd=d=>{const t=dt(d);if(mode=='W'||cal=='F')return iso(add(t,-364));const x=new Date(t);x.setUTCFullYear(x.getUTCFullYear()-1);return iso(x)},lyr=r=>r.map(d=>dt(lyd(iso(d))));
const rng=()=>[dt(A),dt(B<LAST?B:LAST)];
const hasS=a=>days(a[0],a[1]).some(d=>S[d]);
function sl(pr,gg){let s=0,h=0;days(gg[0],gg[1]).forEach(d=>{const x=S[d];if(x){h=1;for(const k in x)if(pr(k))s+=x[k][0]}});return h?s:null}
const tot=d=>{const x=S[d];if(!x)return null;let s=0;for(const k of ids)if(x[k])s+=x[k][0];return s};
const spr=k=>{const i=DI[k];return(!BF.d.length||BF.d.includes(i[0]))&&(!BF.t||i[1]==BF.t)&&(!BF.g.length||BF.g.includes(i[2]))&&(!BF.b.length||BF.b.includes(i[0]+'|'+i[1]+'|'+i[2]+'|'+i[3]))},SC=()=>!!(BF.d.length||BF.t||BF.g.length||BF.b.length),applyF=()=>{ids=ids0.filter(spr);AP=setPr(ids)},typePr=t=>setPr(ids.filter(k=>DI[k][1]==t));
function chS(c,pr,a){let s=0;const m=D.CH[c]||{};days(a[0],a[1]).forEach(d=>{const x=m[d];if(x)for(const k in x)if(pr(k))s+=x[k]});return s}
function chv(c,pr,a,has){if(!has)return null;if(c=='CT')return sl(pr,a)-['BAZAAR','SNT','B2B'].reduce((z,q)=>z+(chv(q,pr,a,has)||0),0);return D.CH[c]&&Object.keys(D.CH[c]).length?chS(c,pr,a):null}
const chm=(c,pr,r,l)=>{const ty=chv(c,pr,r,HT),ly=chv(c,pr,l,HL);return{ty,ly,gr:g(ty,ly),ou:sub(ty,ly)}};
const CHS=[['COUNTER','CT'],['BAZAAR','BAZAAR'],['SHOP & TALK','SNT'],['B2B','B2B']];
function met(pr,r,l,md){md=md||mode;const o={ty:0,qty:0,tb:0,tf:0,ly:null,lq:null},ds=days(r[0],r[1]),ls=pr.list,ea=(ob,f)=>{if(ls){for(const k of ls){const v=ob[k];if(v!==undefined)f(k,v)}}else for(const k in ob)if(pr(k))f(k,ob[k])};
 for(const d of ds){const s=S[d];if(s)ea(s,(k,v)=>{o.ty+=v[0];o.qty+=v[1]});const t=T[d.slice(0,7)],q=PC[d];if(t&&q!=null)ea(t,(k,v)=>{o.tb+=v*q})}
 const ms=new Set(md=='YTD'?Object.keys(T).filter(m=>m.slice(0,4)==String(r[0].getUTCFullYear())):ds.map(d=>d.slice(0,7)));
 ms.forEach(m=>{const t=T[m];if(t)ea(t,(k,v)=>{o.tf+=v})});
 const ld=days(l[0],l[1]);if(ld.some(d=>S[d])){o.ly=0;o.lq=0;ld.forEach(d=>{const s=S[d];if(s)ea(s,(k,v)=>{o.ly+=v[0];o.lq+=v[1]})})}
 const sp=D.SP[r[1].getUTCFullYear()]||{};let space=0;ea(sp,(k,v)=>{space+=v});
 o.pd=space?o.ty/space/(md=='YTD'?r[1].getUTCMonth()+1:1):null;o.gr=g(o.ty,o.ly);o.ou=sub(o.ty,o.ly);const miss=[...new Set(ds.map(d=>d.slice(0,7)))].filter(m=>!TM.has(m)||!PM.has(m));o.miss=miss;if(miss.length||!ds.length){o.tf=null;o.tb=null}o.ac=dv(o.ty,o.tb);o.gap=o.tb?o.ty-o.tb:null;return o}
const hd=a=>'<tr>'+a.map((h,i)=>`<th${i?'':' class="fc"'}>${h}</th>`).join('')+'</tr>',setPr=a=>{const s=new Set(a),f=k=>s.has(k);f.list=a;return f},esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function tree(deep,ch,pfx){const o=ch?1:0,out=[];for(let i=1;i<=4;i++){const d='DIVISI '+i,q=ids.filter(k=>DI[k][0]==d),p=(pfx||ch||'')+d;if(!q.length)continue;
 out.push({id:p,label:d,lv:o,k:'dv',ch,f:[d,'','',''],pr:setPr(q),kids:()=>['DP','CV'].map(t=>{const qq=q.filter(k=>DI[k][1]==t);return qq.length?{id:p+t,label:d+' '+t,lv:o+1,k:'ty',ch,f:[d,t,'',''],pr:setPr(qq),kids:deep?()=>groupNodes(qq,p+t,o,ch,d,t):null}:null}).filter(Boolean)})}return out}
function groupNodes(q,pid,o,ch,d,t){const gm=new Map();q.forEach(k=>{const n=DI[k][2];(gm.get(n)||gm.set(n,[]).get(n)).push(k)});return[...gm].map(([gn,a])=>({id:pid+'|'+gn,label:gn,lv:o+2,k:'gr',sort:1,ch,f:[d,t,gn,''],pr:setPr(a),kids:()=>brandNodes(a,pid+'|'+gn,o,ch,d,t,gn)}))}
function brandNodes(q,pid,o,ch,d,t,gn){const bm=new Map();q.forEach(k=>{const e=DI[k][3];(bm.get(e)||bm.set(e,[]).get(e)).push(k)});return[...bm].map(([e,a])=>({id:pid+'|'+e,label:e,lv:o+3,k:'br',sort:1,ch,f:[d,t,gn,e],pr:setPr(a)}))}
const allOpen=ns=>ns.forEach(n=>{if(n.kids){open.add(n.id);allOpen(n.kids())}});
const totals=()=>[{id:'tdp',label:'TOTAL DP STORE',lv:0,cls:'t',f:['TOTAL DP STORE','','',''],pr:typePr('DP')},{id:'tcv',label:'TOTAL CV STORE',lv:0,cls:'t',f:['TOTAL CV STORE','','',''],pr:typePr('CV')},{id:'gt',label:'GRAND TOTAL STORE',lv:0,cls:'g',f:['GRAND TOTAL STORE','','',''],pr:AP}];
const has=m=>(m.ty||0)!==0||(m.ly||0)!==0||(m.lw||0)!==0;
function rows(nodes,mf,cf){nodes.forEach(n=>{if(!n.m)n.m=mf(n.pr,n)});nodes=nodes.filter(n=>has(n.m));if(nodes[0]&&nodes[0].sort)nodes.sort((a,b)=>(b.m.ty||0)-(a.m.ty||0));let h='';
 nodes.forEach(n=>{const kids=n.kids?n.kids():null,o=open.has(n.id);
  h+=`<tr class="${n.cls||n.k}${kids?' tg':''}" data-id="${encodeURIComponent(n.id)}"><td><span class="i${n.lv}"><span class="pm${kids?'':' e'}">${kids?(o?'−':'+'):''}</span>${esc(n.label)}</span></td>${cf(n.m,n)}</tr>`;
  if(kids&&o)h+=rows(kids,mf,cf)});return h}
const EMPTY='<tr><td>Tidak ada penjualan pada periode ini</td></tr>';
function perfCols(G){const W=mode=='W';return[
 {h:'SALES LW',v:m=>m.lw,f:rp,t:'n',show:W&&HLW},{h:'SALES LY',v:m=>m.ly,f:rp,t:'n',show:HL},{h:'SALES TY',v:m=>m.ty,f:rp,t:'n'},
 {h:'vs LW %',v:m=>g(m.ty,m.lw),f:sg,c:cl,t:'p',show:W&&HLW},{h:W?'vs LY %':'GROWTH %',v:m=>m.gr,f:sg,c:cl,t:'p',show:HL},{h:'O/U',v:m=>m.ou,f:rp,c:cl,t:'n',show:HL},
 {h:'TARGET FULL',v:m=>m.tf,f:rp,t:'n'},{h:'TARGET BERJALAN',v:m=>m.tb,f:rp,t:'n'},{h:'ACHV %',v:m=>m.ac,f:pc,c:ac,t:'p'},{h:'GAP TARGET',v:m=>m.gap,f:rp,c:cl,t:'n'},
 {h:'KONTRI %',v:m=>dv(m.ty,G.ty),f:pc,t:'p'},{h:'PRODUCTIVITY',v:m=>m.pd,f:rp,t:'n'}].filter(c=>c.show==null||c.show)}
const cellH=(c,m)=>{const v=c.v(m);return td(c.f(v),c.c?c.c(v):'')};
const perfMf=(r,l,lw)=>pr=>{const m=met(pr,r,l);if(mode=='W')m.lw=sl(pr,lw);return m};
function perf(G,r,l,lw,id,deep){const cols=perfCols(G),h=rows(tree(deep!==false).concat(totals()),perfMf(r,l,lw),m=>cols.map(c=>cellH(c,m)).join(''));$(id||'tp').innerHTML=hd(['DIVISI / TYPE'].concat(cols.map(c=>c.h)))+(h||EMPTY)}
function flat(nodes,mf,maxD,d){d=d||0;nodes.forEach(n=>{if(!n.m)n.m=mf(n.pr,n)});nodes=nodes.filter(n=>has(n.m));if(nodes[0]&&nodes[0].sort)nodes.sort((a,b)=>(b.m.ty||0)-(a.m.ty||0));let o=[];nodes.forEach(n=>{o.push({n,d,m:n.m});if(n.kids&&d<maxD)o=o.concat(flat(n.kids(),mf,maxD,d+1))});return o}
function biData(G,r,l,lw){const bd=a=>{let tr=0,tx=0,ok=0;days(a[0],a[1]).forEach(d=>{const b=D.B[d];if(b){tr+=b[0];tx+=b[1];ok=1}});return ok&&!SC()?[tr,tx]:[null,null]};
 const [tr,tx]=bd(r),[lt,lx]=bd(l),bs=(s,q,t,x)=>({s,tf:t,x,q,bag:dv(s,x),upt:dv(q,x),aur:dv(s,q),ccr:dv(x,t)}),T1=bs(G.ty,G.qty,tr,tx),L1=bs(G.ly,G.lq,lt,lx);
 const wk=mode=='W'&&HLW&&lw,W2=wk?met(AP,lw,lyr(lw)):null,[wt,wx]=wk?bd(lw):[null,null],W1=wk?bs(W2.ty,W2.qty,wt,wx):null;
 return[['SALES','s',rp],['TRAFFIC','tf',v=>nm(v,0)],['TRX','x',v=>nm(v,0)],['QTY','q',v=>nm(v,0)],['BAGSIZE','bag',rp],['UPT','upt',v=>nm(v,2)],['AUR','aur',rp],['CCR','ccr',pc]].map(([n,k,f])=>{const a=T1[k],b=L1[k],w=W1?W1[k]:null;return{n,f,a,b,w,g:g(a,b),o:sub(a,b),gw:g(a,w),ccr:n=='CCR'}})}
function biTable(G,r,l,lw){const R=biData(G,r,l,lw).filter(x=>!SC()||['SALES','QTY','AUR'].includes(x.n)),pp=x=>x.ccr&&x.a!=null&&x.b!=null?L((x.a-x.b)*100,{maximumFractionDigits:1})+' pp':sg(x.g);
 const ppw=x=>x.ccr&&x.a!=null&&x.w!=null?L((x.a-x.w)*100,{maximumFractionDigits:1})+' pp':sg(x.gw);const wk=!!(mode=='W'&&HLW&&R.some(x=>x.w!=null));const def=[].concat(wk?[['LW',x=>x.f(x.w),null,'']]:[],HL?[['LY',x=>x.f(x.b),null,'']]:[],[['TY',x=>x.f(x.a),null,'t']],wk?[['vs LW %',ppw,x=>cl(x.gw),'']]:[],HL?[['GROWTH',pp,x=>cl(x.g),''],['O/U',x=>x.ccr?'':x.f(x.o),x=>cl(x.o),'']]:[]);
 $('tbi').innerHTML=hd(['KPI'].concat(R.map(x=>x.n)))+def.map(([n,f,c,k])=>`<tr class="${k}"><td>${n}</td>${R.map(x=>td(f(x),c?c(x):'')).join('')}</tr>`).join('')+(SC()?`<tr><td colspan="${R.length+1}" class="l mu" style="white-space:normal">Traffic, TRX, Bagsize, UPT, dan CCR hanya tersedia di level total Store, sehingga disembunyikan saat filter aktif.</td></tr>`:'')}
function chData(G,r,l){return CHS.map(([n,c])=>({n,c,m:chm(c,AP,r,l)})).filter(x=>has(x.m))}
function kpiData(G,r){const e=r[1],m0=new Date(Date.UTC(e.getUTCFullYear(),e.getUTCMonth(),1)),me=new Date(Date.UTC(e.getUTCFullYear(),e.getUTCMonth()+1,0)),mt=met(AP,[m0,e],lyr([m0,e]),'MTD');
 const ml=me.getUTCDate()-e.getUTCDate(),rem=mt.tf?Math.max(0,mt.tf-mt.ty):null,need=ml>0&&rem!=null?rem/ml:null,c=[['Sales TY',rpc(G.ty)]];
 if(HL)c.push(['Sales LY',rpc(G.ly)],['Growth vs LY',sg(G.gr),cl(G.gr)]);
 if(HLW){const v=g(G.ty,G.lw);c.push(['Sales LW',rpc(G.lw)],['vs Minggu Lalu',sg(v),cl(v)])}
 c.push(['Target Full',rpc(G.tf)],['Target Berjalan',rpc(G.tb)],['Achievement',pc(G.ac),ac(G.ac)],['Gap to Target',rpc(G.gap),cl(G.gap)]);return{cards:c,rem,ml,need}}
function kpiHTML(G,r){const k=kpiData(G,r);return'<div class="kp">'+k.cards.map(([a,b,x])=>`<div class="k"><small>${a}</small><b class="${x||''}">${b}</b></div>`).join('')+`</div><div class="st"><div><span>Sisa target bulan ini</span> <b>${rpc(k.rem)}</b></div><div><span>Sisa hari</span> <b>${k.ml}</b></div><div><span>Butuh Sales/Hari</span> <b>${rpc(k.need)}</b></div></div>`}
/* ---------- grafik ---------- */
const nice=v=>{if(v<=0)return 1;const e=Math.pow(10,Math.floor(Math.log10(v))),f=v/e;return(f<=1?1:f<=2?2:f<=2.5?2.5:f<=5?5:10)*e},ax=v=>v>=1e9?L(v/1e9,{maximumFractionDigits:1})+' M':v>=1e6?L(v/1e6,{maximumFractionDigits:0})+' jt':v>=1e3?L(v/1e3,{maximumFractionDigits:0})+' rb':String(Math.round(v));
function buckets(r){const ds=days(r[0],r[1]),n=ds.length,o=[];if(!n)return o;
 if(n<=45)return ds.map((d,i)=>{const t=dt(d),w=['Min','Sen','Sel','Rab','Kam','Jum','Sab'][t.getUTCDay()];return{a:d,b:d,lab:n<=8?w+' '+P(t.getUTCDate()):(t.getUTCDate()==1||i==0?fs(t):String(t.getUTCDate())),tip:w+', '+fm(t)}});
 const grp=n<=130?d=>{const t=dt(d),m=add(t,-((t.getUTCDay()+6)%7));return iso(m)}:d=>d.slice(0,7),mp=new Map();
 ds.forEach(d=>{const k=grp(d);(mp.get(k)||mp.set(k,[]).get(k)).push(d)});
 mp.forEach((a,k)=>{const f=dt(a[0]);o.push(n<=130?{a:a[0],b:a[a.length-1],lab:'W'+P(isoW(f)[1]),tip:'Week-'+P(isoW(f)[1])+' · '+fs(f)+' – '+fs(dt(a[a.length-1]))}:{a:a[0],b:a[a.length-1],lab:MS[f.getUTCMonth()],tip:MN[f.getUTCMonth()]+' '+f.getUTCFullYear()})});return o}
function draw(pf,labs,bars,lines,tips,big){const el=$('cw'+pf),W=Math.max(300,el.clientWidth||720),H=big?350:270,fz=big?13:11,ml=52,mr=10,mt=12,mb=28,w=W-ml-mr,h=H-mt-mb,n=labs.length;CT[pf]=tips;
 if(!n){el.innerHTML='<div class="note">Tidak ada data pada periode ini.</div>';return}
 const st=labs.map((_,i)=>bars.reduce((s,b)=>s+(b.v[i]||0),0)),mx=nice(Math.max(1,...st,...lines.flatMap(l=>l.v.map(x=>x||0)))),X=i=>ml+(i+.5)*w/n,Y=v=>mt+h-v/mx*h,bw=Math.min(48,w/n*.62);
 if(!st.some(v=>v>0)&&!lines.some(l=>l.v.some(x=>x>0))){el.innerHTML='<div class="note" style="padding:22px;text-align:center">Belum ada penjualan pada periode ini.</div>';return}
 let s=`<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" font-family="inherit">`;
 for(let i=0;i<=4;i++){const v=mx*i/4,yy=Y(v);s+=`<line x1="${ml}" x2="${W-mr}" y1="${yy}" y2="${yy}" stroke="var(--ln)" ${i?'stroke-dasharray="3 4"':''}/><text x="${ml-8}" y="${yy+4}" text-anchor="end" font-size="${fz}" fill="var(--mu)">${ax(v)}</text>`}
 for(let i=0;i<n;i++){let y0=0;bars.forEach(b=>{const v=b.v[i]||0;if(v>0){s+=`<rect x="${X(i)-bw/2}" y="${Y(y0+v)}" width="${bw}" height="${Math.max(1,v/mx*h)}" rx="3" style="fill:var(${b.c})" opacity=".93"/>`;y0+=v}})}
 lines.forEach(l=>{let seg=[];const fl=()=>{if(seg.length>1)s+=`<polyline fill="none" stroke-linejoin="round" stroke-linecap="round" style="stroke:var(${l.c})" stroke-width="2.4" ${l.dash?'stroke-dasharray="6 5"':''} points="${seg.join(' ')}"/>`;seg=[]};
  l.v.forEach((v,i)=>{if(v==null)fl();else{seg.push(X(i)+','+Y(v));if(n<=31)s+=`<circle cx="${X(i)}" cy="${Y(v)}" r="3" style="stroke:var(${l.c})" fill="var(--card)" stroke-width="2"/>`}});fl()});
 const step=Math.max(1,Math.ceil(n/Math.max(2,Math.floor(w/46))));labs.forEach((t,i)=>{if(i%step==0)s+=`<text x="${X(i)}" y="${H-8}" text-anchor="middle" font-size="${fz}" fill="var(--mu)">${t}</text>`});
 for(let i=0;i<n;i++)s+=`<rect class="hit" data-i="${i}" x="${ml+i*w/n}" y="${mt}" width="${w/n}" height="${h}"/>`;
 el.innerHTML=s+'</svg><div class="tp" hidden></div>'}
const lg=(a,c,k)=>`<span><i class="${k||''}" style="${k?'border-color':'background'}:var(${c})"></i>${a}</span>`;
function chartSummary(r,l,lw,pf,big){pf=pf||'S';const bk=buckets(r),ds=days(r[0],r[1]),tm={};Object.keys(T).forEach(m=>tm[m]=ids.reduce((s,k)=>s+(T[m][k]||0),0));
 const sum=(a,b,f)=>{let s=0,h=0;days(dt(a),dt(b)).forEach(d=>{const v=f(d);if(v!=null){s+=v;h=1}});return h?s:null};
 const ty=bk.map(k=>sum(k.a,k.b,d=>tot(d))||0),ly=bk.map(k=>sum(k.a,k.b,d=>tot(lyd(d)))),tg=bk.map(k=>sum(k.a,k.b,d=>tm[d.slice(0,7)]!=null&&PC[d]!=null?tm[d.slice(0,7)]*PC[d]:null)),lwv=bk.map(k=>sum(k.a,k.b,d=>tot(iso(add(dt(d),-7)))));
 const hasT=tg.some(v=>v),lines=[],lgd=[lg('Sales TY','--c1')];if(HL){lines.push({v:ly,c:'--c2'});lgd.push(lg('Sales LY','--c2','ln'))}if(HLW){lines.push({v:lwv,c:'--c4'});lgd.push(lg('Sales LW','--c4','ln'))}if(hasT){lines.push({v:tg,c:'--c3',dash:1});lgd.push(lg('Target Harian','--c3','ln ds'))}
 const gran=ds.length<=45?'Harian':ds.length<=130?'Mingguan':'Bulanan';$('ct'+pf).textContent='Tren Sales '+gran;$('lg'+pf).innerHTML=lgd.join('');
 draw(pf,bk.map(k=>k.lab),[{v:ty,c:'--c1'}],lines,bk.map((k,i)=>`<b>${k.tip}</b><br>Sales TY: <b>${rpc(ty[i])}</b>${HL?`<br>Sales LY: ${rpc(ly[i])}`:''}${HLW?`<br>Sales LW: ${rpc(lwv[i])}`:''}${hasT?`<br>Target: ${rpc(tg[i])}<br>Achv: ${pc(dv(ty[i],tg[i]))}`:''}`),big)}
function dayTable(r,G){const a=dt(A),hr=['Senin','Selasa','Rabu','Kamis','Jumat','Sabtu','Minggu'];let h='';
 for(let i=0;i<7;i++){const d=add(a,i),v=[tot(iso(d)),tot(iso(add(d,-7))),tot(lyd(iso(d)))];if(v[0]==null)continue;const x=g(v[0],v[1]),z=g(v[0],v[2]);
  h+=`<tr><td>${hr[i]} ${fs(d)}</td>${td(rp(v[0]))}${HLW?td(rp(v[1]))+td(sg(x),cl(x)):''}${HL?td(rp(v[2]))+td(sg(z),cl(z)):''}</tr>`}
 $('td').innerHTML=hd(['HARI','TW'].concat(HLW?['LW','vs LW']:[],HL?['LY','vs LY']:[]))+(h||EMPTY)}
/* ---------- weekly: TW vs LW vs LY per hari (Senin-Minggu) ---------- */
const WD=['Senin','Selasa','Rabu','Kamis','Jumat','Sabtu','Minggu'];
const apDay=d=>{const x=S[d];if(!x)return null;let s=null;for(const k in x)if(AP(k))s=(s||0)+x[k][0];return s};
const divDay=(i,d)=>{const x=S[d];if(!x)return null;let s=null;for(const k of ids)if(x[k]&&DI[k][0]=='DIVISI '+i)s=(s||0)+x[k][0];return s};
const chDay=(c,d)=>{if(c=='CT'){const t=apDay(d);return t==null?null:t-['BAZAAR','SNT','B2B'].reduce((z,q)=>z+(chDay(q,d)||0),0)}const m=D.CH[c]&&D.CH[c][d];if(!m)return null;let s=null;for(const k in m)if(AP(k))s=(s||0)+m[k];return s};
const tgtDay=d=>{const m=T[d.slice(0,7)],q=PC[d];if(!m||q==null)return null;let s=null;for(const k of ids)if(m[k]!=null)s=(s||0)+m[k]*q;return s};
function wkBlock(title,fn){
  const a=dt(A);let rw='',tT=0,tL=0,tY=0,any=0;
  for(let i=0;i<7;i++){
    const d=iso(add(a,i)),ld=iso(add(a,i-7)),yd=lyd(d);
    const tw=fn(d),lw=fn(ld),ly=fn(yd);
    if(tw==null&&lw==null&&ly==null)continue;
    any=1;if(tw!=null){tT+=tw;tL+=lw||0;tY+=ly||0}   /* total hanya hari yang sudah ada datanya */
    const x=g(tw,lw),z=g(tw,ly);
    rw+=`<tr><td>${WD[i]} ${fs(add(a,i))}</td>${td(rp(tw))}${td(rp(lw))}${td(rp(ly))}${td(sg(x),cl(x))}${td(sg(z),cl(z))}</tr>`;
  }
  if(!any)return '';
  const x=g(tT,tL),z=g(tT,tY);
  rw+=`<tr class="t"><td>TOTAL MINGGU</td>${td(rp(tT))}${td(rp(tL))}${td(rp(tY))}${td(sg(x),cl(x))}${td(sg(z),cl(z))}</tr>`;
  return `<h3 class="sub">${title}</h3><div class="w"><table>${hd(['HARI','TW','LW','LY','vs LW %','vs LY %'])}${rw}</table></div>`;
}
function weekAll(){
  const el=$('wkS');if(!el)return;
  if(mode!='W'||!D){el.innerHTML='';return}
  const b=[];
  b.push(wkBlock('Bisnis Indikator: Traffic Store',d=>!SC()&&D.B[d]?D.B[d][0]:null));
  b.push(wkBlock('Bisnis Indikator: TRX Store',d=>!SC()&&D.B[d]?D.B[d][1]:null));
  b.push(wkBlock('Sales Total (Store)',apDay));
  b.push(wkBlock('Target Harian (Store)',tgtDay));
  CHS.forEach(([n,c])=>b.push(wkBlock('Channel: '+n,d=>chDay(c,d))));
  [1,2,3,4].forEach(i=>b.push(wkBlock('Divisi '+i,d=>divDay(i,d))));
  el.innerHTML=b.join('');
}
/* ---------- render ---------- */
function ctx(){const r=rng(),l=lyr(r),lw=r.map(d=>add(d,-7));HT=hasS(r);HL=hasS(l);HLW=mode=='W'&&hasS(lw);const G=met(AP,r,l);if(mode=='W')G.lw=sl(AP,lw);return{r,l,lw,G}}
function render(){if(!D)return;const {r,l,lw,G}=ctx();if(PRES){renderPres(G,r,l,lw);return}render0(r,l,lw,G);bottom(G,r,l,lw)}
function render0(r,l,lw,G){
 const clip=B>LAST?' (sampai data terakhir)':'',txt=`Periode TY: <b>${fm(r[0])} – ${fm(r[1])}</b>${clip} · LY (${mode=='W'?'minggu setara, −364 hari':cal=='F'?'Fiscal, −364 hari':'Gregorian'}): <b>${fm(l[0])} – ${fm(l[1])}</b>${HLW?` · LW: <b>${fm(lw[0])} – ${fm(lw[1])}</b>`:''}${HL?'':' · <span class="warn">Data LY belum tersedia untuk periode ini</span>'}${r[0]>r[1]?' · <span class="warn">Periode ini belum memiliki data penjualan (data terakhir '+fm(dt(LAST))+')</span>':''}${(G.miss&&G.miss.length)?' · <span class="warn">Target belum lengkap untuk bulan '+(G.miss.length>4?MS[+G.miss[0].slice(5)-1]+' '+G.miss[0].slice(0,4)+' s/d '+MS[+G.miss[G.miss.length-1].slice(5)-1]+' '+G.miss[G.miss.length-1].slice(0,4)+' ('+G.miss.length+' bulan)':G.miss.map(m=>MS[+m.slice(5)-1]+' '+m.slice(0,4)).join(', '))+': Target, Achievement, dan Gap tampil N/A</span>':''}`;
 $('rn').innerHTML=txt;$('rn4').innerHTML=txt;
 if(pg=='s'){chartSummary(r,l,lw);$('kS').innerHTML=kpiHTML(G,r);perf(G,r,l,lw);$('wkd').hidden=mode!='W';if(mode=='W')dayTable(r,G);biTable(G,r,l,lw);channelSection(G,r,l,lw);weekAll();}
 else if(pg=='b'){renderBrand(G,r,l)}}
/* ---------- filter periode ---------- */
function fillWeeks(){$('sw').innerHTML=weeksOf(y).map((m,i)=>`<option value="${i+1}">Week-${P(i+1)} · ${fs(m)} – ${fs(add(m,6))}</option>`).join('')}
function syncUI(){const e=dt(B<LAST?B:LAST);if(!['W','M','YTD'].includes(mode))y=e.getUTCFullYear();if(mode!='M')mo=e.getUTCMonth()+1;if(mode!='W'){wk=isoW(e)[1];wky=isoW(e)[0]}
 $('sy').value=y;$('sm').value=mo;fillWeeks();$('sw').value=Math.min(wk,weeksOf(y).length);$('da').value=A;$('db').value=B;
 document.querySelectorAll('#sp button,#ppm button').forEach(b=>b.classList.toggle('on',b.dataset.m==mode));$('sm').classList.toggle('on',mode=='M');$('sw').classList.toggle('on',mode=='W')}
function apply(){const Lt=dt(LAST);
 if(mode=='D'){A=B=LAST}else if(mode=='MTD'){A=iso(new Date(Date.UTC(Lt.getUTCFullYear(),Lt.getUTCMonth(),1)));B=LAST}
 else if(mode=='YTD'){A=y+'-01-01';B=y==Lt.getUTCFullYear()?LAST:y+'-12-31'}
 else if(mode=='M'){A=y+'-'+P(mo)+'-01';B=iso(new Date(Date.UTC(y,mo,0)))}
 else if(mode=='W'){const w=weeksOf(y),m=w[Math.min(wk,w.length)-1];A=iso(m);B=iso(add(m,6))}
 syncUI();render()}
function show(){if(pg=='b'&&BF.b.length){BF.b=[];fillBF();applyF()}$('fb').style.display=pg=='b'?'none':'';['s','b'].forEach(p=>$('p'+p.toUpperCase()).hidden=pg!=p);document.querySelectorAll('.pg').forEach(b=>b.classList.toggle('on',b.dataset.p==pg));document.querySelectorAll('.cl').forEach(b=>b.classList.toggle('on',b.dataset.c==cal));render()}
document.querySelectorAll('.pg').forEach(b=>b.onclick=()=>{pg=b.dataset.p;show()});document.querySelectorAll('.cl').forEach(b=>b.onclick=()=>{cal=b.dataset.c;show()});
document.querySelectorAll('#sp button,#ppm button').forEach(b=>b.onclick=()=>{mode=b.dataset.m;if(mode=='W')y=wky;apply()});
$('sy').onchange=()=>{y=+$('sy').value;if(['D','MTD','C'].includes(mode))mode='M';apply()};$('sm').onchange=()=>{mo=+$('sm').value;mode='M';apply()};$('sw').onchange=()=>{wk=+$('sw').value;mode='W';apply()};
const cust=()=>{let a=$('da').value,b=$('db').value;if(!a||!b)return;if(a>b)[a,b]=[b,a];mode='C';A=a;B=b;apply()};$('da').onchange=cust;$('db').onchange=cust;
document.querySelectorAll('.oa').forEach(b=>b.onclick=()=>{if(b.dataset.t=='bi'){CHS.forEach(([n])=>open.add('BI'+n));open.add('BITOTAL CHANNEL')}else allOpen(b.dataset.t=='c'?CHS.map(([n,c])=>({id:'C'+c,kids:()=>tree(true,c)})):tree(true));render()});document.querySelectorAll('.ca').forEach(b=>b.onclick=()=>{open.clear();render()});
document.addEventListener('click',e=>{const h=e.target.closest&&e.target.closest('.hit');if(h){tip(e,h);return}const tr=e.target.closest&&e.target.closest('tr.tg');if(!tr)return;const id=decodeURIComponent(tr.dataset.id);open.has(id)?open.delete(id):open.add(id);render()});
function tip(e,h){const w=h.closest('.chw'),t=w.querySelector('.tp'),i=+h.dataset.i,pf=w.id.slice(2);t.innerHTML=(CT[pf]||[])[i]||'';t.hidden=false;const R=w.getBoundingClientRect();let x=e.clientX-R.left+14;if(x+t.offsetWidth>R.width)x=e.clientX-R.left-t.offsetWidth-14;t.style.left=Math.max(0,x)+'px';t.style.top=Math.max(0,e.clientY-R.top-t.offsetHeight-8)+'px'}
document.addEventListener('mousemove',e=>{const h=e.target.closest&&e.target.closest('.hit');if(h)tip(e,h);else document.querySelectorAll('.tp').forEach(t=>t.hidden=true)});
window.addEventListener('resize',()=>{clearTimeout(rt);rt=setTimeout(render,150)});

/* ---------- Brand Performance ---------- */
const modeName={D:'Daily',W:'Weekly',M:'Bulanan',MTD:'MTD',YTD:'YTD',C:'Custom'};
function filterText(){const f=[modeName[mode]+(mode=='W'?' (Week-'+P(wk)+')':mode=='M'?' ('+MN[mo-1]+' '+y+')':''),'Kalender '+(mode=='W'?'Fiscal (364 hari)':cal=='F'?'Fiscal':'Gregorian')];if(BF.d.length)f.push('Divisi: '+BF.d.join(', '));if(BF.t)f.push('DP/CV: '+BF.t);if(BF.g.length)f.push('Group: '+(BF.g.length>3?BF.g.length+' group':BF.g.join(', ')));if(BF.b.length)f.push('Brand: '+(BF.b.length>3?BF.b.length+' brand':BF.b.map(k=>k.split('|')[3]).join(', ')));return f.join(' | ')}
function brandData(G,r,l,nof){const bm=new Map();ids.forEach(k=>{const i=DI[k],e=i[0]+'|'+i[1]+'|'+i[2]+'|'+i[3];(bm.get(e)||bm.set(e,[]).get(e)).push(k)});
 let A0=[...bm].map(([e,a])=>{const f=e.split('|');return{div:f[0],type:f[1],grp:f[2],brand:f[3],m:met(setPr(a),r,l)}}).filter(x=>has(x.m));
 const gb=BB=='G'&&HL;
 return{all:A0,top:[...A0].sort((a,b)=>b.m.ty-a.m.ty).slice(0,10),
  bottom:gb?A0.filter(x=>x.m.ly>0).sort((a,b)=>a.m.gr-b.m.gr).slice(0,10):A0.filter(x=>x.m.tb>0&&x.m.ac!=null).sort((a,b)=>a.m.ac-b.m.ac).slice(0,10),
  gain:HL?A0.filter(x=>(x.m.ou||0)>0).sort((a,b)=>b.m.ou-a.m.ou).slice(0,10):[],loss:HL?A0.filter(x=>(x.m.ou||0)<0).sort((a,b)=>a.m.ou-b.m.ou).slice(0,10):[],gb}}
const bCols=(G,ou)=>[{h:'SALES TY',v:m=>m.ty,f:rp,t:'n'},{h:'SALES LY',v:m=>m.ly,f:rp,t:'n',show:HL},{h:'GROWTH %',v:m=>m.gr,f:sg,c:cl,t:'p',show:HL},{h:'O/U',v:m=>m.ou,f:rp,c:cl,t:'n',show:ou&&HL},
 {h:'TARGET FULL',v:m=>m.tf,f:rp,t:'n'},{h:'TARGET BERJALAN',v:m=>m.tb,f:rp,t:'n'},{h:'ACHIEVEMENT %',v:m=>m.ac,f:pc,c:ac,t:'p'},{h:'GAP TARGET',v:m=>m.gap,f:rp,c:cl,t:'n'},{h:'CONTRIBUTION %',v:m=>dv(m.ty,G.ty),f:pc,t:'p'},{h:'PRODUCTIVITY',v:m=>m.pd,f:rp,t:'n'}].filter(c=>c.show==null||c.show);
function brandTable(id,list,G,ou,msg){const cols=bCols(G,ou),n=cols.length+5;
 $(id).innerHTML='<tr><th class="l fc">#</th><th class="l">DIVISION</th><th class="l">DP/CV</th><th class="l">GROUP</th><th class="l">BRAND</th>'+cols.map(c=>`<th>${c.h}</th>`).join('')+'</tr>'+
 (list.length?list.map((x,i)=>`<tr><td><span class="rk">${i+1}</span></td><td class="l">${esc(x.div)}</td><td class="l">${esc(x.type)}</td><td class="l">${esc(x.grp)}</td><td class="l"><b>${esc(x.brand)}</b></td>${cols.map(c=>cellH(c,x.m)).join('')}</tr>`).join(''):`<tr><td class="l" colspan="${n}">${msg||'Tidak ada data pada periode ini'}</td></tr>`)}
function renderBrand(G,r,l){const B=brandData(G,r,l);if(BB=='G'&&!HL)document.querySelectorAll('.bb').forEach(x=>x.classList.toggle('on',x.dataset.b=='A'));
 const lm='Data LY belum tersedia untuk periode ini',tp=B.top;
 $('ctB').textContent='Top 10 Brand: Sales TY'+(HL?' vs LY':'');$('lgB').innerHTML=lg('Sales TY','--c1')+(HL?lg('Sales LY','--c2','ln'):'');
 draw('B',tp.map(x=>x.brand.length>9?x.brand.slice(0,8)+'…':x.brand),[{v:tp.map(x=>x.m.ty),c:'--c1'}],HL?[{v:tp.map(x=>x.m.ly),c:'--c2'}]:[],tp.map(x=>`<b>${esc(x.brand)}</b><br>${esc(x.div)} | ${esc(x.type)}<br>Sales TY: <b>${rpc(x.m.ty)}</b>${HL?`<br>Sales LY: ${rpc(x.m.ly)}<br>Growth: ${sg(x.m.gr)}`:''}<br>Achv: ${pc(x.m.ac)}`));
 $('h2b').innerHTML='Bottom 10 Brands <span class="mu" style="font-weight:400;font-size:13px">('+(B.gb?'Growth vs LY terendah / penurunan terbesar':'Achievement terendah')+')</span>';
 brandTable('tb1',B.top,G,false);brandTable('tb2',B.bottom,G,false,B.gb?'Tidak ada brand dengan Sales LY':'Tidak ada brand dengan Target Berjalan');brandTable('tb3',B.gain,G,true,HL?'Tidak ada brand yang naik':lm);brandTable('tb4',B.loss,G,true,HL?'Tidak ada brand yang turun':lm)}
const MSF={d:{id:'msd',all:'Semua Divisi',ph:'Cari divisi…'},g:{id:'msg',all:'Semua Group',ph:'Cari group…'},b:{id:'msb',all:'Semua Brand',ph:'Cari brand…'}},MSO={d:[],g:[],b:[]};
function msLbl(k){const s=BF[k];return!s.length?MSF[k].all:s.length==1?(MSO[k].find(x=>x.v==s[0])||{l:s[0]}).l:s.length+' dipilih'}
function msRender(k){const el=$(MSF[k].id),o=MSO[k],sel=BF[k],op=el.dataset.open=='1';el.classList.toggle('act',sel.length>0);
 el.innerHTML=`<button type="button" class="msb" data-k="${k}"><span>${esc(msLbl(k))}</span><i>▾</i></button><div class="msp"${op?'':' hidden'}><div class="msh"><input type="search" class="mss" data-k="${k}" placeholder="${MSF[k].ph}"><button type="button" class="msa" data-k="${k}">Pilih semua</button><button type="button" class="msr" data-k="${k}">Reset</button></div><div class="msl">${o.map(x=>`<label class="mso" data-t="${esc(x.l.toLowerCase())}"><input type="checkbox" data-k="${k}" value="${esc(x.v)}"${sel.includes(x.v)?' checked':''}><span>${esc(x.l)}</span></label>`).join('')||'<div class="mu" style="padding:8px">Tidak ada pilihan</div>'}</div></div>`}
function fillBF(skip){const m=k=>(!BF.d.length||BF.d.includes(DI[k][0]))&&(!BF.t||DI[k][1]==BF.t);
 MSO.d=[...new Set(ids0.map(k=>DI[k][0]))].sort().map(x=>({v:x,l:x}));
 const gs=[...new Set(ids0.filter(m).map(k=>DI[k][2]))].sort();MSO.g=gs.map(x=>({v:x,l:x}));BF.g=BF.g.filter(x=>gs.includes(x));
 const bm=new Map();ids0.filter(k=>m(k)&&(!BF.g.length||BF.g.includes(DI[k][2]))).forEach(k=>{const i=DI[k];bm.set(i[0]+'|'+i[1]+'|'+i[2]+'|'+i[3],i[3]+' ('+i[1]+' · '+i[2]+')')});
 MSO.b=[...bm].sort((a,b)=>a[1]<b[1]?-1:1).map(([v,l])=>({v,l}));BF.b=BF.b.filter(x=>bm.has(x));
 ['d','g','b'].forEach(k=>{if(k!=skip)msRender(k)});if(skip){const el=$(MSF[skip].id),sp=el.querySelector('.msb span');if(sp)sp.textContent=msLbl(skip);el.classList.toggle('act',BF[skip].length>0)}$('bft').value=BF.t}
function msChanged(k){fillBF(k);applyF();render()}
function msToggle(k,v,on){const a=BF[k],i=a.indexOf(v);if(on&&i<0)a.push(v);if(!on&&i>=0)a.splice(i,1);msChanged(k)}
function msClose(){['d','g','b'].forEach(k=>{const el=$(MSF[k].id);if(el.dataset.open=='1'){el.dataset.open='0';const p=el.querySelector('.msp');if(p)p.hidden=true}})}
function lokData(r,l){const a0=iso(r[0]),a1=iso(r[1]),b0=iso(l[0]),b1=iso(l[1]),ls=new Set(ids),ty={},ly={};let hl=false;
 D.C.forEach(([d,loc,k,s,c])=>{if((c||'BAZAAR')!='BAZAAR'||!ls.has(String(k)))return;if(d>=a0&&d<=a1)ty[loc]=(ty[loc]||0)+s;if(d>=b0&&d<=b1){ly[loc]=(ly[loc]||0)+s;hl=true}});
 const rows=[...new Set(Object.keys(ty).concat(Object.keys(ly)))].map(n=>({n,ty:ty[n]||0,ly:hl?(ly[n]||0):null})).filter(x=>x.ty||x.ly).sort((a,b)=>b.ty-a.ty).map(x=>({...x,gr:g(x.ty,x.ly),ou:sub(x.ty,x.ly)}));
 return{rows,hl,bt:rows.reduce((s,x)=>s+x.ty,0),bl:hl?rows.reduce((s,x)=>s+(x.ly||0),0):null}}
function donutChannel(G,r,l){const col={CT:'--c1',BAZAAR:'--c4',SNT:'--c3',B2B:'--c5'},it=chData(G,r,l).map(x=>({n:x.n,v:Math.max(0,x.m.ty||0),c:col[x.c]})).filter(x=>x.v>0),tot=it.reduce((s,x)=>s+x.v,0);
 $('dnt').textContent=fm(r[0])+' – '+fm(r[1]);
 if(!tot){$('dnC').innerHTML='';$('dnL').innerHTML='<div class="mu">Tidak ada penjualan pada periode ini</div>';return}
 const R_=70,C_=2*Math.PI*R_;let off=0;
 const segs=it.map(x=>{const f=x.v/tot,len=f*C_,s=`<circle r="${R_}" cx="100" cy="100" fill="none" stroke-width="30" style="stroke:var(${x.c})" stroke-dasharray="${Math.max(0,len-(it.length>1?1.5:0))} ${C_-len+(it.length>1?1.5:0)}" stroke-dashoffset="${-off}" transform="rotate(-90 100 100)"><title>${esc(x.n)}: ${rpc(x.v)} (${pc(f)})</title></circle>`;off+=len;return s}).join('');
 $('dnC').innerHTML=`<svg viewBox="0 0 200 200" width="230" height="230" role="img" aria-label="Kontribusi Sales per Channel">${segs}<text x="100" y="95" text-anchor="middle" font-size="11" fill="var(--mu)">Total Sales</text><text x="100" y="116" text-anchor="middle" font-size="17" font-weight="700" fill="var(--tx)">${rp(tot)}</text></svg>`;
 $('dnL').innerHTML=it.map(x=>`<div class="dnr"><i style="background:var(${x.c})"></i><span class="n">${esc(x.n)}</span><span class="v">${rpc(x.v)}</span><b>${pc(x.v/tot)}</b></div>`).join('')}
function channelSection_(){}

/* ---------- Indikator bisnis per channel ---------- */
const CHX={CT:2,BAZAAR:3,SNT:4,B2B:5};
function qs(pr,a){let s=0,h=0;days(a[0],a[1]).forEach(d=>{const x=S[d];if(x){h=1;for(const k in x)if(pr(k))s+=x[k][1]}});return h?s:null}
function chQS(c,pr,a){let s=0;const m=D.CQ[c]||{};days(a[0],a[1]).forEach(d=>{const x=m[d];if(x)for(const k in x)if(pr(k))s+=x[k]});return s}
function chQ(c,pr,a,has){if(!has)return null;if(c=='CT')return qs(pr,a)-['BAZAAR','SNT','B2B'].reduce((z,q)=>z+(chQ(q,pr,a,has)||0),0);return D.CQ[c]&&Object.keys(D.CQ[c]).length?chQS(c,pr,a):null}
function chTrx(c,a){if(SC())return null;const i=c=='ALL'?1:CHX[c];let s=0,ok=0;days(a[0],a[1]).forEach(d=>{const b=D.B[d];if(b&&b[i]!=null){s+=b[i];ok=1}});return ok?s:null}
function chBiData(G,r,l,lw){const it=CHS.map(([n,c])=>({n,c})).concat([{n:'TOTAL CHANNEL',c:'ALL'}]),
 val=(c,a,has)=>{if(!has)return null;const all=c=='ALL',s=all?sl(AP,a):chv(c,AP,a,has),q=all?qs(AP,a):chQ(c,AP,a,has),x=chTrx(c,a);return{s,x,q,bag:dv(s,x),upt:dv(q,x),aur:dv(s,q)}};
 const gs=it.map(i=>({n:i.n,all:i.c=='ALL',ty:val(i.c,r,HT),ly:val(i.c,l,HL),wv:val(i.c,lw,!!(mode=='W'&&HLW&&lw))})).filter(x=>x.ty&&((x.ty.s||0)!==0||(x.ly&&(x.ly.s||0)!==0)));
 const anyX=gs.some(x=>x.ty.x!=null||(x.ly&&x.ly.x!=null)),n0=v=>nm(v,0);
 const cols=[{h:'SALES',k:'s',f:rp},{h:'TRX',k:'x',f:n0,need:1},{h:'QTY',k:'q',f:n0},{h:'BAGSIZE',k:'bag',f:rp,need:1},{h:'UPT',k:'upt',f:v=>nm(v,2),need:1},{h:'AUR',k:'aur',f:rp}].filter(c=>!c.need||anyX);
 return{cols,gs}}
function chBiRows(D2){const {cols,gs}=D2,out=[];gs.forEach(x=>{const nf=c=>v=>v==null?'–':c.f(v);out.push({n:x.n,all:x.all,gn:x.n,more:!!((HL&&x.ly)||x.wv),p:'TY',v:cols.map(c=>x.ty[c.k]),f:cols.map(nf),first:1});
 if(x.wv){out.push({n:'',all:x.all,gn:x.n,p:'LW',v:cols.map(c=>x.wv[c.k]),f:cols.map(nf)});out.push({n:'',all:x.all,gn:x.n,p:'vs LW',v:cols.map(c=>g(x.ty[c.k],x.wv[c.k])),f:cols.map(()=>v=>v==null?'–':sg(v)),g:1})}
 if(HL&&x.ly){out.push({n:'',all:x.all,gn:x.n,p:'LY',v:cols.map(c=>x.ly[c.k]),f:cols.map(nf)});out.push({n:'',all:x.all,gn:x.n,p:'GROWTH',v:cols.map(c=>g(x.ty[c.k],x.ly[c.k])),f:cols.map(()=>v=>v==null?'–':sg(v)),g:1})}});return out}
function chBiTable(G,r,l,lw){const D2=chBiData(G,r,l,lw),R2=chBiRows(D2).filter(x=>x.first||mode=='W'||open.has('BI'+x.gn));
 $('tcb').innerHTML=hd(['CHANNEL','PERIODE'].concat(D2.cols.map(c=>c.h)))+(R2.length?R2.map(x=>{const o=open.has('BI'+x.gn);
  return`<tr class="${x.all?'t':''}${x.first&&x.more?' tg':''}"${x.first?` data-id="${encodeURIComponent('BI'+x.gn)}"`:''}><td>${x.first?`<span class="pm${x.more?'':' e'}">${x.more?(o?'−':'+'):''}</span>${esc(x.n)}`:'<span class="mu"></span>'}</td>${td(x.p,'l mu')}${x.v.map((v,i)=>td(x.f[i](v),x.g?cl(v):'')).join('')}</tr>`}).join(''):'<tr><td>Tidak ada penjualan pada periode ini</td></tr>')}
function channelSection(G,r,l,lw){chBiTable(G,r,l,lw);donutChannel(G,r,l);
 const tots=c=>[{id:c+'tdp',label:'TOTAL DP',lv:1,cls:'t',ch:c,f:['TOTAL DP','','',''],pr:typePr('DP')},{id:c+'tcv',label:'TOTAL CV',lv:1,cls:'t',ch:c,f:['TOTAL CV','','',''],pr:typePr('CV')}];
 const roots=CHS.map(([n,c])=>({id:'C'+c,label:n,lv:0,k:'ch',ch:c,pr:AP,kids:()=>tree(true,c).concat(tots(c))})).concat([{id:'ctot',label:'TOTAL CHANNEL',lv:0,cls:'g',ch:'ALL',pr:AP}]);
 const mf=(pr,n)=>{const wv=(mode=='W'&&HLW&&lw)?(n.ch=='ALL'?sl(pr,lw):chv(n.ch,pr,lw,HLW)):null,m=n.ch=='ALL'?{ty:G.ty,ly:G.ly,gr:G.gr,ou:G.ou}:chm(n.ch,pr,r,l);m.wv=wv;m.vw=g(m.ty,wv);return m};
 const wk=!!(mode=='W'&&HLW&&lw);$('tch').innerHTML=hd(['CHANNEL / DIVISI'].concat(wk?['SALES LW']:[],HL?['SALES LY']:[],['SALES TY'],wk?['vs LW %']:[],HL?['GROWTH %','O/U']:[]))+(rows(roots,mf,m=>(wk?td(rp(m.wv)):'')+(HL?td(rp(m.ly)):'')+td(rp(m.ty))+(wk?td(sg(m.vw),cl(m.vw)):'')+(HL?td(sg(m.gr),cl(m.gr))+td(rp(m.ou),cl(m.ou)):'')+'')||'<tr><td>Tidak ada penjualan pada periode ini</td></tr>');
 const o=lokData(r,l);$('lkw').hidden=!o.rows.length;if(!o.rows.length)return;const gt=g(o.bt,o.bl);
 $('tlk').innerHTML=hd(['LOKASI BAZAAR'].concat(o.hl?['SALES LY']:[],['SALES TY'],o.hl?['GROWTH %','O/U']:[],['KONTRI thd BAZAAR']))+o.rows.map(x=>`<tr><td>${esc(x.n)}</td>${o.hl?td(rp(x.ly)):''}${td(rp(x.ty))}${o.hl?td(sg(x.gr),cl(x.gr))+td(rp(x.ou),cl(x.ou)):''}${td(pc(dv(x.ty,o.bt)))}</tr>`).join('')+`<tr class="t"><td>TOTAL BAZAAR</td>${o.hl?td(rp(o.bl)):''}${td(rp(o.bt))}${o.hl?td(sg(gt),cl(gt))+td(rp(sub(o.bt,o.bl)),cl(sub(o.bt,o.bl))):''}${td(pc(1))}</tr>`}
/* ---------- Export ---------- */
function toast(m){const e=$('toast');e.textContent=m;e.hidden=false;clearTimeout(toast.t);toast.t=setTimeout(()=>e.hidden=true,3500)}
async function saveFile(name,blob){try{const dl=window.claude&&claude.use?await claude.use('downloads'):null;if(dl){await dl.save({filename:name,data:blob});toast('File disimpan: '+name);return}}catch(e){if(e&&e.code=='declined')return}
 const u=URL.createObjectURL(blob),a=document.createElement('a');a.href=u;a.download=name;document.body.appendChild(a);a.click();setTimeout(()=>{URL.revokeObjectURL(u);a.remove()},1500);toast('Mengunduh '+name)}
const DEF=[['Sales TY','Net Sales periode terpilih (TY).'],['Sales LY','Periode pembanding: Gregorian = tanggal kalender sama tahun lalu; Fiscal dan Weekly = geser 364 hari agar hari dalam minggu sejajar.'],['Growth %','Sales TY / Sales LY - 1.'],['O/U','Selisih nominal Sales TY - Sales LY.'],
 ['Target Full','Target bulanan penuh (Daily, MTD, Bulan); total bulan yang tercakup (Weekly, Custom); target setahun Januari-Desember (YTD).'],['Target Berjalan','Jumlah target harian (Target Bulanan DEPT x Persentase Target Tanggal) sampai tanggal data terakhir.'],
 ['Achievement %','Sales TY / Target Berjalan (bukan Target Full).'],['Gap Target','Sales TY - Target Berjalan.'],['Contribution / Kontri %','Sales TY brand, divisi, atau channel terhadap total Sales Store TY.'],
 ['Productivity','Sales / Space M2. YTD dibagi jumlah bulan berjalan. Subtotal = total Sales / total Space.'],['Bagsize, UPT, AUR, CCR','Sales / TRX; Qty / TRX; Sales / Qty; TRX Store / Traffic Store. Traffic hanya tersedia di level total Store.'],
 ['Counter','Sales Store - Bazaar - Shop & Talk - B2B.'],['Ranking Brand','Brand tanpa penjualan tidak diikutkan. Bottom 10 = Achievement terendah atau Growth vs LY terendah. Kontributor = O/U nominal terbesar.'],['N/A','Data belum tersedia; tidak ada angka asumsi.']];
async function exportPDF(size){const J=window.jspdf&&window.jspdf.jsPDF;if(!J){toast('Library PDF belum termuat (butuh koneksi internet).');return}
 toast('Menyusun PDF '+size+'...');await new Promise(z=>setTimeout(z,40));
 const {r,l,lw,G}=ctx(),A3=size=='A3',doc=new J({orientation:'landscape',unit:'mm',format:size.toLowerCase()}),PW=doc.internal.pageSize.getWidth(),PH=doc.internal.pageSize.getHeight(),M=10,FS=A3?8.5:7.2;
 const san=s=>String(s==null?'':s).replace(/[−–—]/g,'-').replace(/→/g,'>').replace(/[·↳]/g,'|').replace(/[‘’]/g,"'").replace(/[“”]/g,'"').replace(/…/g,'...'),NAVY=[20,40,75],TINT=[233,238,248],UP=[18,128,60],DN=[198,40,40];
 const cell=(t,c,st)=>{const s=Object.assign({},st||{});if(c&&!s.textColor)s.textColor=c=='up'?UP:DN;return{content:san(t),styles:s}};
 const tbl=(head,body,o)=>{o=o||{};const left=o.left||1;doc.autoTable({head:[head.map(h=>san(h))],body,startY:o.y,theme:'grid',margin:{top:22,left:o.ml==null?M:o.ml,right:o.mr==null?M:o.mr,bottom:14},
  styles:{fontSize:FS,cellPadding:1.7,textColor:[27,36,56],lineColor:[227,231,239],lineWidth:.1,halign:'right',overflow:'linebreak'},headStyles:{fillColor:NAVY,textColor:255,fontStyle:'bold',halign:'right'},alternateRowStyles:{fillColor:[250,251,253]},
  didParseCell:d=>{if(d.column.index<left)d.cell.styles.halign='left'}});return doc.lastAutoTable.finalY};
 const H=(txt,y)=>{if(y>PH-36){doc.addPage();y=22}doc.setFont('helvetica','bold');doc.setFontSize(11);doc.setTextColor(...NAVY);doc.text(san(txt),M,y);return y+3};
 let y=22;doc.setFont('helvetica','bold');doc.setFontSize(15);doc.setTextColor(...NAVY);doc.text('Executive Sales Performance Report',M,y+3);
 doc.setFont('helvetica','normal');doc.setFontSize(8.5);doc.setTextColor(60,70,90);
 const info=[['Periode TY',fm(r[0])+' - '+fm(r[1])],['Pembanding LY',fm(l[0])+' - '+fm(l[1])+(HL?'':' (data LY belum tersedia)')],['Filter aktif',filterText()],['Data terakhir',fm(dt(LAST))],['Dicetak',new Date().toLocaleString('id-ID')]];
 info.forEach((x,i)=>{doc.text(san(x[0]+': '+x[1]),i<3?M:PW/2,y+9+(i%3)*4.6)});y+=25;
 const kd=kpiData(G,r),cards=kd.cards.map(c=>[c[0],c[1],c[2]]).concat([['Sisa Target Bulan',rpc(kd.rem),''],['Butuh Sales/Hari',rpc(kd.need),'']]),per=cards.length>6?Math.ceil(cards.length/2):cards.length,cw=(PW-2*M-(per-1)*3)/per,chh=A3?15:13;
 cards.forEach((c,i)=>{const x=M+(i%per)*(cw+3),yy=y+Math.floor(i/per)*(chh+3);doc.setDrawColor(200,208,222);doc.roundedRect(x,yy,cw,chh,1.5,1.5,'S');doc.setFont('helvetica','normal');doc.setFontSize(7);doc.setTextColor(110,120,140);doc.text(san(c[0]),x+2.5,yy+4.5);
  doc.setFont('helvetica','bold');doc.setFontSize(A3?11:9.5);const col=c[2]=='up'?UP:c[2]=='dn'?DN:NAVY;doc.setTextColor(...col);doc.text(san(c[1]),x+2.5,yy+chh-3.5)});
 y+=Math.ceil(cards.length/per)*(chh+3)+4;
 y=H('Sales Performance',y);const cols=perfCols(G),mf=perfMf(r,l,lw),fr=flat(tree(true).concat(totals()),mf,A3?9:1);
 const rs=n=>n.cls=='g'?{fillColor:NAVY,textColor:255,fontStyle:'bold'}:(n.cls=='t'||n.k=='dv')?{fillColor:TINT,fontStyle:'bold'}:(n.k=='ty'||n.k=='gr')?{fontStyle:'bold'}:{};
 y=tbl(['DIVISI / TYPE'].concat(cols.map(c=>c.h)),fr.map(x=>{const s=rs(x.n),c0=cell(x.n.label,'',Object.assign({},s,{cellPadding:{top:1.7,bottom:1.7,right:1.7,left:1.7+3.2*x.d}}));return[c0].concat(cols.map(c=>{const v=c.v(x.m);return cell(c.f(v),c.c?c.c(v):'',s)}))}),{y})+8;
 if(y>PH-70){doc.addPage();y=22}
 const y0=H('Business Indicators  |  Sales by Channel',y),hw=PW/2+2,bi=biData(G,r,l);
 const yb=tbl(['KPI'].concat(HL?['LY']:[],['TY'],HL?['GROWTH','O/U']:[]),bi.map(x=>[cell(x.n)].concat(HL?[cell(x.f(x.b))]:[],[cell(x.f(x.a))],HL?[cell(x.ccr&&x.a!=null&&x.b!=null?L((x.a-x.b)*100,{maximumFractionDigits:1})+' pp':sg(x.g),cl(x.g)),cell(x.ccr?'':x.f(x.o),cl(x.o))]:[])),{y:y0,mr:PW-hw+2});
 const cd=chData(G,r,l),yc=tbl(['CHANNEL'].concat(HL?['SALES LY']:[],['SALES TY'],HL?['GROWTH','O/U']:[],['KONTRI']),cd.map(x=>[cell(x.n)].concat(HL?[cell(rp(x.m.ly))]:[],[cell(rp(x.m.ty))],HL?[cell(sg(x.m.gr),cl(x.m.gr)),cell(rp(x.m.ou),cl(x.m.ou))]:[],[cell(pc(dv(x.m.ty,G.ty)))])).concat([[cell('TOTAL CHANNEL','',{fontStyle:'bold',fillColor:TINT})].concat(HL?[cell(rp(G.ly),'',{fontStyle:'bold',fillColor:TINT})]:[],[cell(rp(G.ty),'',{fontStyle:'bold',fillColor:TINT})],HL?[cell(sg(G.gr),cl(G.gr),{fontStyle:'bold',fillColor:TINT}),cell(rp(G.ou),cl(G.ou),{fontStyle:'bold',fillColor:TINT})]:[],[cell(pc(G.ty?1:null),'',{fontStyle:'bold',fillColor:TINT})])]),{y:y0,ml:hw});
 y=Math.max(yb,yc)+8;{const cb=chBiData(G,r,l),cr=chBiRows(cb);if(cr.length){if(y>PH-50){doc.addPage();y=22}y=H('Indikator Bisnis per Channel (Traffic dan CCR hanya level Store)',y);y=tbl(['CHANNEL','PERIODE'].concat(cb.cols.map(c=>c.h)),cr.map(x=>[cell(x.first?x.n:'','',x.first?{fontStyle:'bold'}:{}),cell(x.p)].concat(x.v.map((v,i)=>cell(x.f[i](v),x.g?cl(v):'')))),{y,left:2})+8}}const lk=lokData(r,l);if(lk.rows.length){if(y>PH-45){doc.addPage();y=22}y=H('Bazaar per Lokasi',y);y=tbl(['LOKASI BAZAAR'].concat(lk.hl?['SALES LY']:[],['SALES TY'],lk.hl?['GROWTH %','O/U']:[],['KONTRI thd BAZAAR']),lk.rows.map(x=>[cell(x.n)].concat(lk.hl?[cell(rp(x.ly))]:[],[cell(rp(x.ty))],lk.hl?[cell(sg(x.gr),cl(x.gr)),cell(rp(x.ou),cl(x.ou))]:[],[cell(pc(dv(x.ty,lk.bt)))])),{y})+8}
 const B=brandData(G,r,l),NN=A3?10:5,bcols=bCols(G,false),gcols=bCols(G,true),blist=(title,list,cs)=>{if(y>PH-50){doc.addPage();y=22}y=H(title,y);
  y=tbl(['#','DIVISION','DP/CV','GROUP','BRAND'].concat(cs.map(c=>c.h)),list.slice(0,NN).map((x,i)=>[cell(String(i+1)),cell(x.div),cell(x.type),cell(x.grp),cell(x.brand,'',{fontStyle:'bold'})].concat(cs.map(c=>{const v=c.v(x.m);return cell(c.f(v),c.c?c.c(v):'')}))).concat(list.length?[]:[[cell('Tidak ada data')]]),{y,left:5})+8};
 blist('Top '+NN+' Brands (Sales TY)',B.top,bcols);blist('Bottom '+NN+' Brands ('+(B.gb?'Growth vs LY terendah':'Achievement terendah')+')',B.bottom,bcols);
 if(HL){blist('Top Growth Contributors',B.gain,gcols);blist('Top Decline Contributors',B.loss,gcols)}
 doc.addPage();y=H('Catatan Definisi KPI',22);tbl(['KPI','DEFINISI'].map(x=>x),DEF.map(d=>[cell(d[0],'',{fontStyle:'bold'}),cell(d[1])]),{y,left:2});
 const N=doc.getNumberOfPages();for(let i=1;i<=N;i++){doc.setPage(i);doc.setFillColor(...NAVY);doc.rect(0,0,PW,15,'F');doc.setTextColor(255);doc.setFont('helvetica','bold');doc.setFontSize(11);doc.text('Retail Executive Intelligence Dashboard 2027',M,9.5);
  doc.setFont('helvetica','normal');doc.setFontSize(8.5);doc.text(san('Periode '+fm(r[0])+' - '+fm(r[1])+'  |  '+modeName[mode]),PW-M,9.5,{align:'right'});
  doc.setDrawColor(200,208,222);doc.line(M,PH-9,PW-M,PH-9);doc.setTextColor(110,120,140);doc.setFontSize(7.5);doc.text(san('Data terakhir '+fm(dt(LAST))+'  |  '+filterText()),M,PH-5);doc.text('Halaman '+i+' dari '+N,PW-M,PH-5,{align:'right'})}
 await saveFile('Retail_Executive_'+modeName[mode]+'_'+A+'_'+B_(r)+'_'+size+'.pdf',doc.output('blob'))}
const B_=r=>iso(r[1]);
async function exportXLSX(){const X=window.XLSX;if(!X){toast('Library Excel belum termuat (butuh koneksi internet).');return}
 const {r,l,lw,G}=ctx(),wb=X.utils.book_new(),add_=(name,aoa,types,w)=>{const ws=X.utils.aoa_to_sheet(aoa);aoa.forEach((row,i)=>{if(!i)return;row.forEach((v,j)=>{const c=ws[X.utils.encode_cell({r:i,c:j})];if(c&&typeof v=='number')c.z=types[j]=='p'?'0.0%':'#,##0'})});ws['!cols']=(w||aoa[0].map(()=>16)).map(x=>({wch:x}));X.utils.book_append_sheet(wb,ws,name)};
 add_('Info',[['Retail Executive Intelligence Dashboard 2027'],['Periode TY',fm(r[0])+' - '+fm(r[1])],['Pembanding LY',fm(l[0])+' - '+fm(l[1])+(HL?'':' (data LY belum tersedia)')],['Filter aktif',filterText()],['Data terakhir',fm(dt(LAST))],['Dibuat',new Date().toLocaleString('id-ID')],[],['Catatan definisi KPI']].concat(DEF),[],[26,90]);
 const kd=kpiData(G,r);add_('KPI',[['KPI','Nilai']].concat([['Sales TY',G.ty],['Sales LY',G.ly],['Growth %',G.gr],['Target Full',G.tf],['Target Berjalan',G.tb],['Achievement %',G.ac],['Gap Target',G.gap],['Productivity',G.pd],['Sisa Target Bulan',kd.rem],['Sisa Hari',kd.ml],['Butuh Sales/Hari',kd.need]].map(x=>[x[0],x[1]==null?null:x[1]])),['t',x=>0],[24,20]);
 const kt=wb.Sheets.KPI;[['B3',3],['B7',7]].forEach(([a])=>{});if(kt['B4'])kt['B4'].z='0.0%';if(kt['B7'])kt['B7'].z='0.0%';
 const cols=perfCols(G),fr=flat(tree(true).concat(totals()),perfMf(r,l,lw),9),lvn=n=>n.cls=='g'?'Grand Total':n.cls=='t'?'Subtotal':({dv:'Divisi',ty:'DP/CV',gr:'Group',br:'Brand'})[n.k];
 add_('Sales Performance',[['Level','Division','DP/CV','Group','Brand'].concat(cols.map(c=>c.h))].concat(fr.map(x=>[lvn(x.n)].concat(x.n.f,cols.map(c=>{const v=c.v(x.m);return v==null?null:v})))),['t','t','t','t','t'].concat(cols.map(c=>c.t)),[12,22,10,24,26].concat(cols.map(()=>17)));
 const bi=biData(G,r,l);add_('Business Indicators',[['KPI','LY','TY','Growth %','O/U']].concat(bi.map(x=>[x.n,x.b,x.a,x.g,x.ccr?null:x.o])),['t','n','n','p','n'],[18,16,16,12,16]);
 const cd=chData(G,r,l);add_('Sales by Channel',[['Channel','Sales LY','Sales TY','Growth %','O/U','Kontri %']].concat(cd.map(x=>[x.n,x.m.ly,x.m.ty,x.m.gr,x.m.ou,dv(x.m.ty,G.ty)]),[['TOTAL CHANNEL',G.ly,G.ty,G.gr,G.ou,G.ty?1:null]]),['t','n','n','p','n','p'],[18,16,16,12,16,12]);
 {const cb=chBiData(G,r,l),cr=chBiRows(cb);if(cr.length){add_('Indikator per Channel',[['Channel','Periode'].concat(cb.cols.map(c=>c.h))].concat(cr.map(x=>[x.first?x.n:null,x.p].concat(x.v.map(v=>v==null?null:v)))),['t','t'].concat(cb.cols.map(()=>'n')),[18,10].concat(cb.cols.map(()=>14)));const ws=wb.Sheets['Indikator per Channel'];cr.forEach((x,i)=>{if(x.g)x.v.forEach((v,j)=>{const c=ws[X.utils.encode_cell({r:i+1,c:j+2})];if(c)c.z='0.0%'})})}}
 const lk=lokData(r,l);if(lk.rows.length)add_('Bazaar per Lokasi',[['Lokasi'].concat(lk.hl?['Sales LY']:[],['Sales TY'],lk.hl?['Growth %','O/U']:[],['Kontri thd Bazaar'])].concat(lk.rows.map(x=>[x.n].concat(lk.hl?[x.ly]:[],[x.ty],lk.hl?[x.gr,x.ou]:[],[dv(x.ty,lk.bt)]))),['t'].concat(lk.hl?['n']:[],['n'],lk.hl?['p','n']:[],['p']),[26,16,16,12,16,16]);
 const B=brandData(G,r,l),bc=bCols(G,true),ar=[['Kategori','Rank','Division','DP/CV','Group','Brand'].concat(bc.map(c=>c.h))];
 [['Top 10 Brands',B.top],['Bottom 10 Brands ('+(B.gb?'Growth vs LY':'Achievement')+')',B.bottom],['Top Growth Contributors',B.gain],['Top Decline Contributors',B.loss]].forEach(([n,a])=>a.forEach((x,i)=>ar.push([n,i+1,x.div,x.type,x.grp,x.brand].concat(bc.map(c=>{const v=c.v(x.m);return v==null?null:v})))));
 add_('Brand Analysis',ar,['t','n','t','t','t','t'].concat(bc.map(c=>c.t)),[34,7,12,8,24,26].concat(bc.map(()=>17)));
 const out=X.write(wb,{bookType:'xlsx',type:'array'});await saveFile('Retail_Dashboard_'+modeName[mode]+'_'+A+'_'+B_(r)+'.xlsx',new Blob([out],{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}))}
/* ---------- Presentation Mode ---------- */
function insights(G,r,l,lw,kd){const o=[],mf=perfMf(r,l,lw),dvs=tree(false).map(n=>[n.label,mf(n.pr,n)]).filter(x=>has(x[1])),dp=mf(typePr('DP')),cv=mf(typePr('CV')),B=brandData(G,r,l);
 o.push(HL?`Sales <b>${rpc(G.ty)}</b> ${G.ou>=0?'naik':'turun'} <b>${sg(G.gr)}</b> (${rpc(Math.abs(G.ou))}) dibanding LY.`:`Sales <b>${rpc(G.ty)}</b>. Data LY belum tersedia untuk perbandingan.`);
 if(G.tb)o.push(`Achievement <b>${pc(G.ac)}</b> terhadap Target Berjalan: ${G.gap>=0?'melampaui':'masih kurang'} <b>${rpc(Math.abs(G.gap))}</b>.`);
 if(HL){const d=dvs.filter(x=>x[1].ly>0&&x[1].gr!=null).sort((a,b)=>b[1].gr-a[1].gr);if(d.length>1)o.push(`Divisi tumbuh terbaik <b>${esc(d[0][0])}</b> (${sg(d[0][1].gr)}), terlemah <b>${esc(d[d.length-1][0])}</b> (${sg(d[d.length-1][1].gr)}).`);
  if(dp.ou!=null&&cv.ou!=null){const w=G.ou<0?(dp.ou<cv.ou?['DP',dp]:['CV',cv]):(dp.ou>cv.ou?['DP',dp]:['CV',cv]);o.push(`${G.ou<0?'Penurunan':'Kenaikan'} terbesar berasal dari <b>${w[0]}</b> (${rpc(w[1].ou)}).`)}
  if(B.gain[0]||B.loss[0])o.push((B.gain[0]?`Kontributor kenaikan terbesar: <b>${esc(B.gain[0].brand)}</b> (${rpc(B.gain[0].m.ou)})`:'')+(B.gain[0]&&B.loss[0]?'; ':'')+(B.loss[0]?`penurunan terbesar: <b>${esc(B.loss[0].brand)}</b> (${rpc(B.loss[0].m.ou)})`:'')+'.')}
 else if(dvs.length>1){const d=dvs.filter(x=>x[1].ac!=null).sort((a,b)=>b[1].ac-a[1].ac);if(d.length>1)o.push(`Achievement tertinggi <b>${esc(d[0][0])}</b> (${pc(d[0][1].ac)}), terendah <b>${esc(d[d.length-1][0])}</b> (${pc(d[d.length-1][1].ac)}).`)}
 const cd=chData(G,r,l).sort((a,b)=>b.m.ty-a.m.ty);if(cd[0])o.push(`Channel terbesar <b>${esc(cd[0].n)}</b> (${pc(dv(cd[0].m.ty,G.ty))} dari total Sales).`);
 if(kd.ml>0&&kd.need!=null)o.push(`Butuh Sales harian <b>${rpc(kd.need)}</b> selama ${kd.ml} hari tersisa untuk mencapai Target Full bulan ini.`);
 return o.slice(0,7)}
function renderPres(G,r,l,lw){const kd=kpiData(G,r);$('ppn').innerHTML=`Periode <b>${fm(r[0])} – ${fm(r[1])}</b> · LY <b>${fm(l[0])} – ${fm(l[1])}</b> · Data terakhir <b>${fm(dt(LAST))}</b>`;
 const cards=[['Sales TY',rpc(G.ty),'',HL?'LY '+rpc(G.ly):'Data LY belum tersedia'],['Growth vs LY',HL?sg(G.gr):'N/A',cl(G.gr),HL?'O/U '+rpc(G.ou):''],['Achievement',pc(G.ac),ac(G.ac),'Target Berjalan '+rpc(G.tb)],['Gap to Target',rpc(G.gap),cl(G.gap),'Target Full '+rpc(G.tf)],['Butuh Sales/Hari',rpc(kd.need),'',kd.ml+' hari tersisa']];
 $('pkk').innerHTML=cards.map(([a,b,c,d])=>`<div class="k"><small>${a}</small><b class="${c}">${b}</b><em>${d}</em></div>`).join('');
 chartSummary(r,l,lw,'P',true);$('pin').innerHTML=insights(G,r,l,lw,kd).map(s=>`<li>${s}</li>`).join('');
 $('pdet').hidden=!PDET;$('pdt').textContent=PDET?'Sembunyikan Detail':'Tampilkan Detail';
 if(PDET){perf(G,r,l,lw,'tpP',false);const B=brandData(G,r,l);brandTable('tbP1',B.top.slice(0,5),G,false);brandTable('tbP2',B.bottom.slice(0,5),G,false)}}
function setPres(on){PRES=on;PDET=false;document.body.classList.toggle('pres',on);$('pP').hidden=!on;try{if(on){const e=document.documentElement;e.requestFullscreen&&e.requestFullscreen().catch(()=>{})}else if(document.fullscreenElement)document.exitFullscreen()}catch(e){}render()}
$('xa4').onclick=()=>exportPDF('A4');$('xa3').onclick=()=>exportPDF('A3');$('xx').onclick=exportXLSX;$('xr').onclick=()=>{if(typeof loadProd==='function')loadProd(true)};$('xp').onclick=()=>setPres(true);$('pex').onclick=()=>setPres(false);$('pdt').onclick=()=>{PDET=!PDET;render()};
document.addEventListener('keydown',e=>{if(e.key=='Escape'&&PRES)setPres(false)});
document.querySelectorAll('.bb').forEach(b=>b.onclick=()=>{BB=b.dataset.b;document.querySelectorAll('.bb').forEach(x=>x.classList.toggle('on',x.dataset.b==BB));render()});
$('bft').onchange=()=>{BF.t=$('bft').value;fillBF();applyF();render()};
document.addEventListener('click',e=>{const t=e.target,c=n=>t.closest&&t.closest(n),b=c('.msb');
 if(b){const k=b.dataset.k,el=$(MSF[k].id),was=el.dataset.open=='1';msClose();if(!was){el.dataset.open='1';el.querySelector('.msp').hidden=false}return}
 const a=c('.msa'),r=c('.msr');if(a){const k=a.dataset.k,q=(a.parentNode.querySelector('.mss').value||'').toLowerCase();MSO[k].filter(x=>!q||x.l.toLowerCase().includes(q)).forEach(x=>{if(!BF[k].includes(x.v))BF[k].push(x.v)});fillBF();applyF();render();return}
 if(r){BF[r.dataset.k]=[];fillBF();applyF();render();return}
 if(!c('.ms'))msClose()});
document.addEventListener('change',e=>{const c=e.target;if(c.matches&&c.matches('.msl input')){msToggle(c.dataset.k,c.value,c.checked)}});
document.addEventListener('input',e=>{const c=e.target;if(c.matches&&c.matches('.mss')){const q=c.value.toLowerCase();c.parentNode.parentNode.querySelectorAll('.mso').forEach(l=>{l.style.display=!q||l.dataset.t.includes(q)?'':'none'})}});

/* ---------- Analisis Data & Action Plan ---------- */
function analysis(G,r,l,lw){const sc=SC(),GS=G;
 if(!(GS.ty)&&!(GS.ly))return null;const Pp=[],Nn=[],Aa=[],mf=pr=>met(pr,r,l);
 const nm3=(a,f)=>a.slice(0,3).map(x=>`<b>${esc(x.brand)}</b> <span class="mu">(${esc(x.type)} · ${esc(x.grp)})</span> ${f(x)}`).join('; ');
 if(GS.ac!=null)(GS.ac>=1?Pp:Nn).push(GS.ac>=1?`Achievement <b>${pc(GS.ac)}</b>: Sales melampaui Target Berjalan sebesar <b>${rpc(GS.gap)}</b>.`:`Achievement <b>${pc(GS.ac)}</b>: Sales masih kurang <b>${rpc(-GS.gap)}</b> dari Target Berjalan.`);
 if(HL&&GS.gr!=null)(GS.ou>=0?Pp:Nn).push(`Sales ${GS.ou>=0?'tumbuh':'turun'} <b>${pc(Math.abs(GS.gr))}</b> (${rpc(Math.abs(GS.ou))}) dibanding LY.`);else if(!HL)Nn.push('Data LY belum tersedia, sehingga Growth dan penyebab perubahan tidak dapat dianalisis.');
 if(mode=='W'&&HLW&&!sc){const v=g(G.ty,G.lw);if(v!=null)(v>=0?Pp:Nn).push(`Dibanding minggu lalu (LW): <b>${sg(v)}</b> (${rpc(G.ty-G.lw)}).`)}
 const dvs=tree(false).map(n=>({n:n.label,m:mf(n.pr)})).filter(x=>has(x.m));
 if(dvs.length>1){if(HL){const up=dvs.filter(x=>x.m.ou>0).sort((a,b)=>b.m.ou-a.m.ou),dn=dvs.filter(x=>x.m.ou<0).sort((a,b)=>a.m.ou-b.m.ou);
   if(up.length)Pp.push('Divisi tumbuh: '+up.slice(0,2).map(x=>`<b>${esc(x.n)}</b> (${sg(x.m.gr)}, ${rpc(x.m.ou)})`).join(', ')+'.');if(dn.length)Nn.push('Divisi turun: '+dn.slice(0,2).map(x=>`<b>${esc(x.n)}</b> (${pc(Math.abs(x.m.gr))}, ${rpc(Math.abs(x.m.ou))})`).join(', ')+'.')}
  else{const ok=dvs.filter(x=>x.m.ac>=1),lo=dvs.filter(x=>x.m.ac!=null&&x.m.ac<1);if(ok.length)Pp.push('Divisi mencapai Target Berjalan: '+ok.map(x=>`<b>${esc(x.n)}</b> (${pc(x.m.ac)})`).join(', ')+'.');if(lo.length)Nn.push('Divisi di bawah Target Berjalan: '+lo.map(x=>`<b>${esc(x.n)}</b> (${pc(x.m.ac)})`).join(', ')+'.')}}
 if(HL&&!BF.t){const dp=mf(typePr('DP')),cv=mf(typePr('CV'));if(dp.ou!=null&&cv.ou!=null&&has(dp)&&has(cv)){const w=GS.ou<0?(dp.ou<cv.ou?['DP',dp]:['CV',cv]):(dp.ou>cv.ou?['DP',dp]:['CV',cv]);(GS.ou<0?Nn:Pp).push(`${GS.ou<0?'Penurunan':'Kenaikan'} terbesar berasal dari <b>${w[0]}</b> (${rpc(w[1].ou)}).`)}}
 const Bd=brandData(G,r,l),all=Bd.all,okb=all.filter(x=>x.m.tb>0&&x.m.ac>=1),wt=all.filter(x=>x.m.tb>0),low=all.filter(x=>x.m.tb>0&&x.m.ac!=null&&x.m.ac<.8&&x.m.ty>=0).sort((a,b)=>a.m.ac-b.m.ac),neg=all.filter(x=>x.m.ty<0),gapNeg=all.filter(x=>x.m.gap!=null&&x.m.gap<0&&x.m.ty>0).sort((a,b)=>a.m.gap-b.m.gap);
 if(Bd.gain.length)Pp.push('Kontributor kenaikan terbesar: '+nm3(Bd.gain,x=>rpc(x.m.ou))+'.');if(Bd.loss.length)Nn.push('Kontributor penurunan terbesar: '+nm3(Bd.loss,x=>rpc(x.m.ou))+'.');
 if(okb.length)Pp.push(`<b>${okb.length}</b> dari ${wt.length} brand sudah mencapai Target Berjalan; tertinggi: ${nm3(okb.sort((a,b)=>b.m.ac-a.m.ac),x=>pc(x.m.ac))}.`);
 if(low.length)Nn.push(`<b>${low.length}</b> brand achievement di bawah 80%; terendah: ${nm3(low,x=>pc(x.m.ac))}.`);
 if(neg.length)Nn.push(`<b>${neg.length}</b> brand bernilai penjualan negatif (retur melebihi penjualan): ${nm3(neg,x=>rpc(x.m.ty))}.`);
 let drv=null;if(HL){const bi=biData(G,r,l),ind={};bi.forEach(x=>ind[x.n]=x);const nmI={TRAFFIC:'Traffic',CCR:'CCR',BAGSIZE:'Bagsize',UPT:'UPT',AUR:'AUR'},ks=Object.keys(nmI).filter(k=>ind[k]&&ind[k].g!=null),up=ks.filter(k=>ind[k].g>0),dn=ks.filter(k=>ind[k].g<0),f=k=>`${nmI[k]} ${sg(ind[k].g)}`;
  if(up.length)Pp.push('Indikator bisnis naik: '+up.map(f).join(', ')+'.');if(dn.length)Nn.push('Indikator bisnis turun: '+dn.map(f).join(', ')+'.');
  if(G.gr<0){const c=['TRAFFIC','CCR','BAGSIZE'].filter(k=>ind[k]&&ind[k].g!=null&&ind[k].g<0).sort((a,b)=>ind[a].g-ind[b].g);if(c.length){drv=c[0];Nn.push(`Penurunan Sales terutama dipicu <b>${nmI[drv]}</b> (turun ${pc(Math.abs(ind[drv].g))}).`)}}
  const cd=chData(G,r,l).filter(x=>x.m.gr!=null).sort((a,b)=>b.m.ou-a.m.ou);if(cd.length){const b=cd[0],w=cd[cd.length-1];if(b.m.ou>0)Pp.push(`Channel <b>${esc(b.n)}</b> tumbuh ${pc(b.m.gr)} (${rpc(b.m.ou)}).`);if(w.m.ou<0)Nn.push(`Channel <b>${esc(w.n)}</b> turun ${pc(Math.abs(w.m.gr))} (${rpc(Math.abs(w.m.ou))}).`)}}
 const kd=kpiData(G,r);
 if(kd&&G.ac!=null&&G.ac<1&&kd.need!=null&&kd.ml>0)Aa.push(`Kejar target bulan ini: butuh Sales <b>${rpc(kd.need)} per hari</b> selama ${kd.ml} hari (sisa target ${rpc(kd.rem)}). Tetapkan target harian per Divisi dan pantau setiap pagi.`);
 if(gapNeg.length&&GS.ac!=null&&GS.ac<1.05)Aa.push('Fokuskan pencapaian target pada brand dengan gap terbesar: '+nm3(gapNeg,x=>rpc(x.m.gap))+'. Tinjau stok, display, dan promo mingguan.');
 if(Bd.loss.length)Aa.push('Telusuri penyebab penurunan '+nm3(Bd.loss,x=>'turun '+pc(Math.abs(x.m.gr||0)))+': cek ketersediaan stok dan size, display, harga atau promo, dan kondisi area. Susun rencana pemulihan 2 minggu bersama pemasok.');
 if(drv=='TRAFFIC')Aa.push('Dorong <b>Traffic</b>: aktivasi event atau Bazaar, promosi kunjungan, dan komunikasi ke member.');
 if(drv=='CCR')Aa.push('Tingkatkan <b>konversi (CCR)</b>: pastikan SPG cukup di jam ramai, kelengkapan size, dan penawaran di titik kasir.');
 if(drv=='BAGSIZE')Aa.push('Naikkan <b>Bagsize</b>: bundling, cross-sell, dan target UPT per SPG.');
 if(low.length)Aa.push('Brand dengan achievement di bawah 80% ('+nm3(low,x=>pc(x.m.ac))+'): jadwalkan review mingguan dan tetapkan target perbaikan yang jelas.');
 if(Bd.gain.length)Aa.push('Pertahankan momentum brand kontributor kenaikan ('+nm3(Bd.gain,x=>rpc(x.m.ou))+'): amankan stok dan perluas display.');
 if(neg.length)Aa.push('Periksa retur atau koreksi transaksi pada brand bernilai negatif sebelum laporan dikirim.');
 if(!HL)Aa.push('Lengkapi data penjualan tahun lalu (LY) di SALES_STORE agar Growth dan analisis penyebab dapat dihitung.');
 if(D.V.some(v=>v[0]=='warn'&&!/LY|TRX per channel|Counter/.test(v[1])))Aa.push('Tindak lanjuti catatan pada <b>Cek Kualitas Data</b> di bawah sebelum laporan dipakai untuk keputusan.');
 if(!Aa.length)Aa.push('Pertahankan kinerja saat ini dan lanjutkan pemantauan mingguan.');
 return{Pp:Pp.slice(0,8),Nn:Nn.slice(0,8),Aa:Aa.slice(0,7),scope:sc?filterText():'Seluruh Store'}}
function bottom(G,r,l,lw){const p={s:'S',b:'B'}[pg],a=analysis(G,r,l,lw),li=(x,e)=>x.length?x.map(s=>`<li>${s}</li>`).join(''):`<li class="mu">${e}</li>`;
 $('an'+p).innerHTML=a?`<div class="note">Cakupan: <b>${esc(a.scope)}</b> · Periode ${fm(r[0])} – ${fm(r[1])}. Dibuat otomatis dari angka yang tampil, tanpa asumsi.</div><div class="an3"><div class="anc pl"><h3>+ Positif</h3><ul>${li(a.Pp,'Belum ada temuan positif pada filter ini.')}</ul></div><div class="anc mn"><h3>− Negatif</h3><ul>${li(a.Nn,'Tidak ada temuan negatif pada filter ini.')}</ul></div><div class="anc ac"><h3>Action Plan</h3><ol>${li(a.Aa,'')}</ol></div></div>`:'<div class="note">Tidak ada penjualan pada filter dan periode ini, sehingga belum ada yang dianalisis.</div>';
 $('vs'+p).textContent='Cek Kualitas Data ('+D.V.filter(x=>x[0]=='warn').length+' catatan)';$('vl'+p).innerHTML=D.V.map(([s,t])=>`<div class="li"><span class="${s}">${s=='ok'?'✔':'⚠'}</span><span>${esc(t)}</span></div>`).join('')}
function buildV(R){const V=[],info=R.meta.d,S=R.S,B=R.B,C=R.C,PCm=R.meta.PC,cnt=o=>Object.keys(o).length,miss={};let outside=0;
 Object.keys(S).forEach(d=>Object.keys(S[d]).forEach(k=>{if(!info[k])miss[k]=1;else if(!/^DIVISI [1-4]$/.test(info[k][0]))outside++}));
 const tot=cnt(miss)+R.meta.missT+R.meta.missSp;
 V.push([tot?'warn':'ok','DEPT tidak ditemukan di MASTER_DEPT: Sales '+cnt(miss)+', Target '+R.meta.missT+', Space '+R.meta.missSp+(cnt(miss)?' (contoh Sales: '+Object.keys(miss).slice(0,6).join(', ')+')':'')]);
 V.push([outside?'warn':'ok','Baris sales di luar Divisi 1-4 (tidak masuk tabel): '+outside]);
 V.push([R.meta.dupT?'warn':'ok','Target bulanan duplikat (TAHUN+BULAN+DEPT): '+R.meta.dupT]);V.push([R.meta.dupS?'warn':'ok','Space duplikat (TAHUN+DEPT): '+R.meta.dupS]);
 const ps={};Object.keys(PCm).forEach(d=>{const m=d.slice(0,7);ps[m]=(ps[m]||0)+PCm[d]});const bad=Object.keys(ps).filter(m=>Math.abs(ps[m]-1)>1e-4);
 V.push([bad.length?'warn':'ok',bad.length?'Bobot target harian tidak 100% pada: '+bad.join(', '):'Bobot target harian = 100% di semua bulan']);
 const cs={};C.forEach(x=>{const id=x[0]+'|'+x[2];cs[id]=(cs[id]||0)+x[3]});let over=0;Object.keys(cs).forEach(id=>{const p=id.split('|'),s=S[p[0]]&&S[p[0]][p[1]];if(!s||cs[id]>s[0]+1)over++});
 V.push([over?'warn':'ok','Sales Channel melebihi Sales Store (tidak seharusnya, karena Sales Store sudah termasuk Bazaar, Shop & Talk, B2B): '+over+' kombinasi tanggal-DEPT']);
 const noBiz=Object.keys(S).filter(d=>!B[d]).length;V.push([noBiz?'warn':'ok','Hari ber-Sales tanpa data Traffic/TRX Store: '+noBiz]);
 const ds=Object.keys(S).sort(),first=ds[0]||'-',last=ds[ds.length-1]||'-',lyY=last!='-'?String(parseInt(last.slice(0,4),10)-1):'',hasLY=ds.some(d=>d.slice(0,4)===lyY);
 V.push([hasLY?'ok':'warn','Data penjualan '+first+' s/d '+last+(hasLY?'':'. Data LY ('+lyY+') belum ada, Growth tampil N/A.')]);
 const yr=last!='-'?last.slice(0,4):'',mT={},mP={},mS={};Object.keys(R.meta.T).forEach(m=>{if(cnt(R.meta.T[m]))mT[m]=1});Object.keys(PCm).forEach(d=>{mP[d.slice(0,7)]=1});ds.forEach(d=>{if(d.slice(0,4)===yr)mS[d.slice(0,7)]=1});
 const tMiss=Object.keys(mS).sort().filter(m=>!mT[m]||!mP[m]);
 V.push([tMiss.length?'warn':'ok',tMiss.length?'Target bulanan atau bobot harian belum lengkap untuk bulan: '+tMiss.join(', ')+'. Periode yang mencakup bulan itu (mis. YTD) menampilkan Target, Achievement, dan Gap sebagai N/A.':'Target bulanan dan bobot harian lengkap untuk semua bulan ber-Sales tahun '+yr]);
 let tb=0,ta=0;Object.keys(B).forEach(d=>{const b=B[d];if(b[2]!==null||b[3]!==null||b[4]!==null||b[5]!==null){ta++;if(Math.abs((b[2]||0)+(b[3]||0)+(b[4]||0)+(b[5]||0)-b[1])>.5)tb++}});
 V.push([ta?(tb?'warn':'ok'):'warn',ta?'TRX per channel tidak sama dengan TRX Store pada '+tb+' hari':'TRX per channel (Counter, Bazaar, Shop & Talk, B2B) belum diisi: TRX, Bagsize, dan UPT per channel tidak ditampilkan.']);
 V.push(['warn','Counter dihitung = Sales Store - Bazaar - Shop & Talk - B2B (Sales Store sudah termasuk semua channel).']);return V}
const LD_HTML=$('ld').innerHTML;
function vis(){['s','b'].forEach(p=>$('p'+p.toUpperCase()).hidden=pg!=p)}
function showLoading(){$('ld').innerHTML=LD_HTML;$('ld').hidden=false;$('pS').hidden=true;$('pB').hidden=true;setProg(0,'Menyiapkan…')}
function setProg(p,m){const x=Math.round(Math.min(100,Math.max(0,p)));$('pf').style.width=x+'%';$('lpc').textContent=x+'%';if(m)$('lm').textContent=m}
function loadSim(ms,cb){if(window.__fast){cb();return}const t0=Date.now(),tm=setInterval(()=>{const p=Math.min(100,(Date.now()-t0)/ms*100);setProg(p,p<100?'Simulasi pemuatan data contoh…':'Menyiapkan tampilan…');if(p>=100){clearInterval(tm);setTimeout(cb,150)}},80)}
function init(d){D=d;S=d.S;T=d.T;PC=d.PC;DI=d.d;ids0=Object.keys(DI).filter(k=>/^DIVISI [1-4]$/.test(DI[k][0]));applyF();TM=new Set(Object.keys(T).filter(m=>Object.keys(T[m]).length));PM=new Set(Object.keys(PC).map(d=>d.slice(0,7)));
 D.CH={BAZAAR:{},SNT:{},B2B:{}};D.CQ={BAZAAR:{},SNT:{},B2B:{}};D.C.forEach(([dd,loc,k,s,c,q])=>{const cc=c||'BAZAAR',m=D.CH[cc]||(D.CH[cc]={}),n=D.CQ[cc]||(D.CQ[cc]={});(m[dd]||(m[dd]={}))[k]=(m[dd][k]||0)+s;(n[dd]||(n[dd]={}))[k]=(n[dd][k]||0)+(q||0)});
 const ks=Object.keys(S).sort();LAST=ks[ks.length-1];const ly=+LAST.slice(0,4);
 const YS=[...new Set([ly-1,ly,ly+1,...Object.keys(T).map(m=>+m.slice(0,4))])].sort();$('sy').innerHTML=YS.map(v=>`<option>${v}</option>`).join('');$('sm').innerHTML=MN.map((n,i)=>`<option value="${i+1}">${n}</option>`).join('');
 y=ly;$('sub').textContent='Data penjualan terakhir: '+fm(dt(LAST))+' · '+ks.length+' hari data'+(d.at?' · Diperbarui '+new Date(d.at).toLocaleString('id-ID',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'})+' ('+(d.src||(d.hit?'dari cache':'baru dibaca'))+')':'');$('ld').hidden=true;
 document.querySelectorAll('.pg').forEach(b=>b.classList.toggle('on',b.dataset.p==pg));fillBF();vis();apply()}
function fail(e){$('ld').innerHTML='<div class="lw"><div class="lt" style="color:var(--dn)">Gagal memuat data</div><div>'+esc((e&&e.message)||e)+'</div><button class="ab" style="background:var(--nv);color:#fff" onclick="loadProd(true)">Coba lagi</button></div>'}
function loadProd(fresh){
 if(fresh){try{const p=window.parent;if(p&&p!==window){p.location.href=p.location.pathname+'?refresh='+Date.now();return}}catch(e){}}
 showLoading();setProg(25,'Membaca data…');
 setTimeout(()=>{try{const emb=document.getElementById('embedded-data');if(!emb)throw new Error('Data tidak tertanam. Jalankan dashboard lewat app.py (Streamlit).');setProg(60,'Memproses data…');const d=JSON.parse(emb.textContent);setProg(95,'Menyiapkan tampilan…');setTimeout(()=>{try{init(d)}catch(e){fail(e)}},30)}catch(e){fail(e)}},40)}
(function(){function fit(){try{const f=window.frameElement;if(f){f.style.height=Math.max(640,document.documentElement.scrollHeight+6)+'px'}}catch(e){}}
 window.addEventListener('load',fit);try{new ResizeObserver(fit).observe(document.body)}catch(e){}setInterval(fit,1200)})();
const hdrB=$('hdrB');function setHdr(on){document.body.classList.toggle('hdr-off',!on);hdrB.textContent=on?'Sembunyikan judul':'Tampilkan judul'}
hdrB.onclick=()=>setHdr(document.body.classList.contains('hdr-off'));setHdr(false);
loadProd(false);
</script></body></html>
'''

if __name__ == '__main__':
    main()
