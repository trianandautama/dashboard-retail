# -*- coding: utf-8 -*-
"""
Retail Executive Intelligence Dashboard 2027 - Streamlit (Optimized for 500k+ Rows)
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import io
import json
import re
import time
from datetime import date, datetime, timedelta
from urllib.parse import quote

import numpy as np
import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components

try:
    import duckdb
except Exception:
    duckdb = None

# =====================================================================================================
#  >>> SUMBER DATA - GANTI DI SINI ATAU DI STREAMLIT SECRETS <<<
# =====================================================================================================
GSHEET_URL = "https://docs.google.com/spreadsheets/d/1eO9GNMHxHWF9vzyo_OOouoKoaQk8i_T1OdEdoO6LSAo/edit"
GSHEET_MODE = "csv"        # "csv" = parallel per sheet (sangat cepat & ringan) | "xlsx" = seluruh workbook
TAHUN_DIMUAT = 2           # default: 2 tahun terakhir (TY + LY) agar cepat & hemat RAM
CACHE_TTL_DETIK = 3600     # cache 1 jam; tombol "Muat ulang data" akan bypass cache
# =====================================================================================================

SHEETS = [
    'SALES_STORE', 'MASTER_DEPT', 'MASTER_SPACE', 'TARGET_MONTHLY',
    'TARGET_DAILY_PERCENT', 'DAILY_BUSINESS', 'SALES_CHANNEL'
]
BULAN3 = ['JAN', 'FEB', 'MAR', 'APR', 'MEI', 'JUN', 'JUL', 'AGU', 'SEP', 'OKT', 'NOV', 'DES']
BULAN3_EN = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC']


# -----------------------------------------------------------------------------------------------------
#  Pembersihan nilai (diperkuat untuk format Indonesia & persen)
# -----------------------------------------------------------------------------------------------------
def to_date(s):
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
            out.loc[st_.index[oth]] = (
                pd.to_datetime(st_[oth], format='%d/%m/%Y', errors='coerce')
                .fillna(pd.to_datetime(st_[oth], format='%d-%m-%Y', errors='coerce'))
                .fillna(pd.to_datetime(st_[oth], errors='coerce'))
            )
    return out.dt.normalize()


def to_num(s, is_percent=False):
    """Angka biasa, 'Rp 1.234.567,89', atau '3,5%' -> float. Kosong -> NaN."""
    if pd.api.types.is_numeric_dtype(s):
        return s.astype(float)
    raw = s.astype(str).str.strip()
    has_pct = raw.str.contains('%', na=False)
    t = raw.str.replace(r'[Rr][Pp]\.?|%|\s', '', regex=True)
    id_fmt = t.str.match(r'^-?\d{1,3}(\.\d{3})+(,\d+)?$')
    t = t.where(~id_fmt, t.str.replace('.', '', regex=False).str.replace(',', '.', regex=False))
    dec = t.str.match(r'^-?\d+,\d+$')
    t = t.where(~dec, t.str.replace(',', '.', regex=False))
    t = t.str.replace(',', '', regex=False)
    res = pd.to_numeric(t, errors='coerce')
    if is_percent:
        # Jika ada tanda % bagi 100, atau jika rata-rata nilai > 1.5 (misal ditulis 3.5 bukan 0.035)
        res = np.where(has_pct, res / 100.0, res)
        res = pd.Series(res, index=s.index, dtype=float)
    return res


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
    if x is None or (isinstance(x, float) and x != x):
        return None
    r = round(float(x), 2)
    return int(r) if r == int(r) else r


def need(df, name, cols):
    miss = [c for c in cols if c not in df.columns]
    if miss:
        raise ValueError('Sheet %s kekurangan kolom: %s (kolom yang ada: %s)' % (
            name, ', '.join(miss), ', '.join(df.columns)))


def aggregate(df, keys, sums):
    if duckdb is not None and len(df) > 10000:
        con = duckdb.connect()
        con.register('t', df)
        sel = ', '.join(keys + ['SUM(%s) AS %s' % (c, c) for c in sums])
        out = con.execute('SELECT %s FROM t GROUP BY %s ORDER BY %s' % (
            sel, ', '.join(keys), ', '.join(keys))).fetchdf()
        con.close()
        return out
    return df.groupby(keys, as_index=False, sort=True)[sums].sum()


# -----------------------------------------------------------------------------------------------------
#  Build Payload (Ringkas & Cepat untuk Browser)
# -----------------------------------------------------------------------------------------------------
def build_payload(fr, tahun_dimuat=0):
    info, S, T, PC, B, C, SP, stt = {}, {}, {}, {}, {}, [], {}, {}

    # MASTER_DEPT
    m = fr['MASTER_DEPT'].copy()
    need(m, 'MASTER_DEPT', ['DEPT', 'DIVISI', 'PURCHASE_TYPE', 'GROUP_NAME', 'DEPT_NAME'])
    m['K'] = dept_no(m['DEPT'])
    m = m[m['K'] > 0].drop_duplicates('K', keep='first')
    for r in m.itertuples(index=False):
        info[str(r.K)] = [
            clean_div(r.DIVISI),
            str(r.PURCHASE_TYPE).strip().upper(),
            str(r.GROUP_NAME).strip(),
            str(r.DEPT_NAME).strip()
        ]

    # SALES_STORE
    s = fr['SALES_STORE'].copy()
    need(s, 'SALES_STORE', ['TANGGAL', 'DEPT', 'NET_SALES', 'QTY'])
    s['TGL'] = to_date(s['TANGGAL'])
    s['K'] = dept_no(s['DEPT'])
    s['SALES'] = to_num(s['NET_SALES']).fillna(0)
    s['QTY2'] = to_num(s['QTY']).fillna(0)
    s = s[s['TGL'].notna() & (s['K'] > 0)]
    if s.empty:
        raise ValueError('Tidak ada data penjualan yang terbaca di SALES_STORE.')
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
    t = t[(t['K'] > 0) & (t['M'] > 0) & (t['Y'] > 0)]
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
    p = p[p['TGL'].notna()].drop_duplicates('TGL', keep='last')
    pct_vals = to_num(p['PERSEN_TARGET'], is_percent=True).fillna(0)
    # Normalisasi jika user input angka persen langsung (misal total per bulan ~100 bukan ~1)
    p['YM'] = p['TGL'].dt.strftime('%Y-%m')
    p['VAL'] = pct_vals
    ym_sum = p.groupby('YM')['VAL'].transform('sum')
    p['VAL'] = np.where(ym_sum > 5, p['VAL'] / 100.0, p['VAL'])
    for d, v in zip(p['TGL'].dt.strftime('%Y-%m-%d'), p['VAL']):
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

    # DAILY_BUSINESS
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

    # SALES_CHANNEL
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
    V, miss, outside = [], set(), 0
    for d in S:
        for k in S[d]:
            if k not in info:
                miss.add(k)
            elif not re.fullmatch(r'DIVISI [1-4]', info[k][0]):
                outside += 1
    tot = len(miss) + st_['missT'] + st_['missSp']
    V.append(['warn' if tot else 'ok', 'DEPT tidak ditemukan di MASTER_DEPT: Sales %d, Target %d, Space %d' % (
        len(miss), st_['missT'], st_['missSp'])])
    V.append(['warn' if outside else 'ok', 'Baris sales di luar Divisi 1-4: %d' % outside])
    V.append(['warn' if st_['dupT'] else 'ok', 'Target bulanan duplikat: %d' % st_['dupT']])
    V.append(['warn' if st_['dupS'] else 'ok', 'Space duplikat: %d' % st_['dupS']])
    ps = {}
    for d, v in PC.items():
        ps[d[:7]] = ps.get(d[:7], 0) + v
    bad = sorted(mm for mm in ps if abs(ps[mm] - 1) > 1e-3)
    V.append(['warn' if bad else 'ok', ('Bobot target harian tidak 100%% pada: %s' % ', '.join(bad)) if bad else 'Bobot target harian = 100% di semua bulan'])
    ds = sorted(S)
    first, last = (ds[0], ds[-1]) if ds else ('-', '-')
    V.append(['ok', 'Data penjualan %s s/d %s' % (first, last)])
    V.append(['warn', 'Counter dihitung = Sales Store - Bazaar - Shop & Talk - B2B.'])
    return V


# -----------------------------------------------------------------------------------------------------
#  Parallel Google Sheets Loader (Jauh lebih cepat untuk 500rb baris)
# -----------------------------------------------------------------------------------------------------
def _norm(df):
    df.columns = [str(c).strip().upper() for c in df.columns]
    return df


def _fetch_one_csv(sid, sheet_name):
    u = 'https://docs.google.com/spreadsheets/d/%s/gviz/tq?tqx=out:csv&sheet=%s' % (sid, quote(sheet_name))
    r = requests.get(u, timeout=180)
    r.raise_for_status()
    return sheet_name, _norm(pd.read_csv(io.BytesIO(r.content), dtype=object, low_memory=False))


def load_gsheet(url, mode='csv'):
    mid = re.search(r'/d/([a-zA-Z0-9_-]+)', url or '')
    if not mid:
        raise ValueError('Link Google Sheets tidak valid.')
    sid = mid.group(1)
    fr = {}
    if mode == 'xlsx':
        r = requests.get('https://docs.google.com/spreadsheets/d/%s/export?format=xlsx' % sid, timeout=300)
        r.raise_for_status()
        xl = pd.ExcelFile(io.BytesIO(r.content))
        names = {n.upper(): n for n in xl.sheet_names}
        for n in SHEETS:
            if n not in names:
                raise ValueError('Sheet %s tidak ada.' % n)
            fr[n] = _norm(xl.parse(names[n]))
        return fr
    # Parallel download
    with ThreadPoolExecutor(max_workers=7) as ex:
        futs = {ex.submit(_fetch_one_csv, sid, n): n for n in SHEETS}
        for fut in as_completed(futs):
            n = futs[fut]
            try:
                name, df = fut.result()
                fr[name] = df
            except Exception as e:
                raise ValueError('Gagal membaca sheet %s. Pastikan file dibagikan "Siapa saja yang memiliki link". (%s)' % (n, e))
    return fr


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


def simulate_frames(seed=2027):
    rng = np.random.default_rng(seed)
    last = date.today() - timedelta(days=1)
    days = pd.date_range(date(last.year - 1, 1, 1), last, freq='D')
    N = len(days)
    structure = {
        'DIVISI 1': ['LADIES CONTEMP', 'LADIES CASUAL'],
        'DIVISI 2': ['MEN CASUAL', 'MEN FORMAL'],
        'DIVISI 3': ['KIDS BOYS', 'KIDS GIRLS'],
        'DIVISI 4': ['HOME LIVING', 'SHOES'],
    }
    depts, code = [], 3201
    for div, groups in structure.items():
        for g in groups:
            for i in range(5):
                depts.append((code, div, 'DP' if i % 2 == 0 else 'CV', g, f'BRAND_{code}'))
                code += 1
    D = len(depts)
    codes = np.array([d[0] for d in depts])
    master = pd.DataFrame([{'DEPT': d[0], 'DIVISI': d[1], 'PURCHASE_TYPE': d[2], 'GROUP_NAME': d[3], 'DEPT_NAME': d[4]} for d in depts])
    base = rng.lognormal(np.log(2e6), 0.6, D)
    dow = np.array([0.85, 0.85, 0.9, 0.95, 1.1, 1.25, 1.3])[days.dayofweek.values]
    Sm = np.round(base[None, :] * dow[:, None] * rng.lognormal(0, 0.25, (N, D)), -2)
    Qm = np.maximum(1, np.round(Sm / 200000))
    ii, jj = np.nonzero(Sm > 0)
    sales_store = pd.DataFrame({'TANGGAL': days.strftime('%Y-%m-%d').values[ii], 'DEPT': codes[jj], 'NET_SALES': Sm[ii, jj], 'QTY': Qm[ii, jj]})
    tm, sp, pc = [], [], []
    for Y in (last.year - 1, last.year):
        ydays = pd.date_range(date(Y, 1, 1), date(Y, 12, 31), freq='D')
        for mth in range(1, 13):
            mm = ydays.month.values == mth
            nd = int(mm.sum())
            for d_ in ydays[mm]:
                pc.append({'TANGGAL': d_.strftime('%Y-%m-%d'), 'PERSEN_TARGET': round(1.0 / nd, 8)})
            for j in range(D):
                tm.append({'TAHUN': Y, 'BULAN_ANGKA': mth, 'DEPT': codes[j], 'TARGET_BULANAN': float(round(base[j] * nd * 1.05, -3))})
        for j in range(D):
            sp.append({'TAHUN': Y, 'DEPT': codes[j], 'SPACE_M2': int(rng.integers(15, 150))})
    tot = Sm.sum(axis=1)
    trx = np.round(tot / 350000)
    biz = pd.DataFrame({'TANGGAL': days.strftime('%Y-%m-%d'), 'TRAFFIC_STORE': np.round(trx / 0.8), 'TRX_STORE': trx, 'TRX_COUNTER': trx, 'TRX_BAZAAR': 0, 'TRX_SHOP_TALK': 0, 'TRX_B2B': 0})
    chn = pd.DataFrame({'TANGGAL': [], 'CHANNEL': [], 'LOKASI': [], 'DEPT': [], 'NET_SALES': [], 'QTY': []})
    return {'SALES_STORE': sales_store, 'MASTER_DEPT': master, 'MASTER_SPACE': pd.DataFrame(sp), 'TARGET_MONTHLY': pd.DataFrame(tm), 'TARGET_DAILY_PERCENT': pd.DataFrame(pc), 'DAILY_BUSINESS': biz, 'SALES_CHANNEL': chn}


@st.cache_data(ttl=CACHE_TTL_DETIK, show_spinner=False)
def get_payload(source, gs_url, gs_mode, upl_key, tahun, _upl):
    if source == 'sim':
        fr = simulate_frames()
    elif source == 'gsheet':
        fr = load_gsheet(gs_url, gs_mode)
    else:
        fr = load_uploaded(_upl)
    data, raw_rows = build_payload(fr, tahun)
    now = datetime.now()
    data['at'] = int(now.timestamp() * 1000)
    data['src'] = {'sim': 'Simulasi', 'gsheet': 'Google Sheets', 'upload': 'Upload'}[source]
    raw = json.dumps(data, separators=(',', ':'), ensure_ascii=False)
    ds = sorted(data['S'])
    meta = {'rows': raw_rows, 'first': ds[0], 'last': ds[-1], 'days': len(ds), 'depts': len(data['d']), 'mb': len(raw.encode('utf-8')) / 1048576}
    return raw, meta


def main():
    st.set_page_config(page_title='Retail Executive Intelligence Dashboard 2027', page_icon='📊',
                       layout='wide', initial_sidebar_state='collapsed')
    st.markdown('''<style>
        footer,#MainMenu{visibility:hidden}
        .block-container{padding:0.4rem 0 1rem 0!important;max-width:100%!important}
        iframe{border:0!important;width:100%!important}
    </style>''', unsafe_allow_html=True)

    if 'refresh' in st.query_params:
        st.cache_data.clear()
        st.query_params.clear()

    try:
        secret_url = st.secrets.get('GSHEET_URL', '')
    except Exception:
        secret_url = ''
    gs_default = GSHEET_URL or secret_url

    sb = st.sidebar
    sb.header('Sumber data')
    opts = ['Data simulasi', 'Google Sheets (link)', 'Upload Excel / CSV']
    source = {0: 'sim', 1: 'gsheet', 2: 'upload'}[sb.radio('Pilih sumber', range(3), format_func=lambda i: opts[i], index=1 if gs_default else 0)]
    gs_url, gs_mode, upl, upl_key = '', GSHEET_MODE, [], ''
    if source == 'gsheet':
        gs_url = sb.text_input('Link Google Sheets', value=gs_default)
        gs_mode = sb.selectbox('Cara baca', ['csv', 'xlsx'], index=0 if GSHEET_MODE == 'csv' else 1)
        if not gs_url:
            st.info('Isi link Google Sheets di sidebar.')
            return
    elif source == 'upload':
        files = sb.file_uploader('Excel (.xlsx) atau 7 file CSV', type=['xlsx', 'xlsm', 'csv'], accept_multiple_files=True)
        if not files:
            st.info('Unggah file Excel atau CSV di sidebar.')
            return
        upl = [(f.name, f.getvalue()) for f in files]
        upl_key = hashlib.sha1(b'|'.join(n.encode() + hashlib.sha1(c).digest() for n, c in upl)).hexdigest()
    tahun = sb.selectbox('Tahun data dimuat', [2, 3, 5, 0], index=0, format_func=lambda v: 'Semua tahun' if v == 0 else '%d tahun terakhir' % v)
    height = sb.slider('Tinggi tampilan (px)', 1200, 4500, 2400, 200)
    if sb.button('Muat ulang data (abaikan cache)', use_container_width=True):
        st.cache_data.clear()
        st.rerun()

    t0 = time.time()
    try:
        with st.spinner('Mengunduh & merangkum data secara paralel...'):
            raw, meta = get_payload(source, gs_url, gs_mode, upl_key, tahun, upl)
    except Exception as e:
        st.error('Gagal memuat data: %s' % e)
        return

    sb.caption('%s baris → %s hari, %d DEPT, %.1f MB (%.1f detik)' % (format(meta['rows'], ','), meta['days'], meta['depts'], meta['mb'], time.time() - t0))
    emb = '<script id="embedded-data" type="application/json">' + raw.replace('</', '<\\/') + '</script>'
    components.html(DASHBOARD_HTML.replace('<!--EMBED-->', emb), height=height, scrolling=True)


# =====================================================================================================
#  TAMPILAN DASHBOARD (HTML/JS) - Weekly TW vs LW vs LY di semua tabel & Target diperbaiki
# =====================================================================================================
DASHBOARD_HTML = r'''<!DOCTYPE html>
<html lang="id"><head><title>Retail Executive Intelligence Dashboard 2027</title><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--hd:#14284b;--c1:#14284b;--c2:#9aa6bd;--c3:#e8890c;--c4:#1f9d8b;--c5:#7b4fc4;--bar:#14284b;--bg:#f3f5f9;--card:#fff;--tx:#1b2438;--mu:#6b768c;--nv:#14284b;--ln:#e3e7ef;--up:#12803c;--dn:#c62828;--tt:#e9eef8}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--tx);font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;padding-bottom:60px}
header{background:linear-gradient(135deg,#14284b,#1d3a6e);color:#fff;padding:14px 20px}.hw{max-width:1350px;margin:0 auto;display:flex;flex-wrap:wrap;gap:10px 20px;align-items:center;justify-content:space-between}header h1{margin:0;font-size:19px}header p{margin:2px 0 0;font-size:12px;opacity:.85}
.hr{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.seg{display:inline-flex;border:1px solid var(--ln);border-radius:8px;overflow:hidden}
.seg button{border:0;background:var(--bg);color:var(--tx);padding:6px 12px;font:inherit;cursor:pointer;border-right:1px solid var(--ln)}.seg button:last-child{border:0}.seg button.on{background:var(--nv);color:#fff;font-weight:600}
header .seg{border-color:rgba(255,255,255,.3)}header .seg button{background:transparent;color:#fff;border-color:rgba(255,255,255,.25)}header .seg button.on{background:#fff;color:#14284b}
.ab{border:1px solid rgba(255,255,255,.3);background:rgba(255,255,255,.12);color:#fff;padding:6px 11px;border-radius:8px;font:inherit;font-size:12.5px;cursor:pointer}
.cp{background:var(--card);border-bottom:1px solid var(--ln);padding:12px 20px}.cp>div{max-width:1350px;margin:0 auto}
.cg{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;margin-bottom:8px}
.f label{display:block;font-size:10.5px;color:var(--mu);text-transform:uppercase;margin-bottom:2px}.f select,.f input{width:100%;padding:6px 8px;border:1px solid var(--ln);border-radius:6px;background:var(--bg);color:var(--tx);font:inherit}.f.w2{grid-column:span 2}
main{max-width:1350px;margin:0 auto;padding:12px 14px 40px}
h2{font-size:15.5px;margin:24px 0 8px;color:var(--hd);border-left:4px solid var(--bar);padding-left:10px}
.note{font-size:12px;color:var(--mu);margin:4px 0 8px}
.kp{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin-bottom:10px}
.k{background:var(--card);border:1px solid var(--ln);border-radius:10px;padding:10px 12px;border-left:4px solid var(--nv)}.k small{color:var(--mu);font-size:11.5px}.k b{display:block;font-size:19px;margin-top:2px}
.card{background:var(--card);border:1px solid var(--ln);border-radius:10px;padding:12px;margin-bottom:12px}
.w{overflow-x:auto;background:var(--card);border:1px solid var(--ln);border-radius:10px;margin-bottom:12px}
table{border-collapse:collapse;width:100%;font-size:13px;white-space:nowrap;font-variant-numeric:tabular-nums}
th{background:var(--nv);color:#fff;padding:8px 10px;text-align:right;font-weight:600;font-size:11.5px}
td{padding:7px 10px;text-align:right;border-top:1px solid var(--ln)}
th.fc,td:first-child{text-align:left;position:sticky;left:0;background:inherit;z-index:1;min-width:155px}th.fc{background:var(--nv);z-index:2}
tr{background:var(--card)}tr.ch,tr.dv,tr.t{background:var(--tt);font-weight:700}tr.g{background:var(--nv);color:#fff;font-weight:700}
tr.tg{cursor:pointer}.pm{display:inline-flex;width:15px;height:15px;align-items:center;justify-content:center;border:1.5px solid var(--bar);border-radius:3px;color:var(--bar);font-weight:700;font-size:13px;margin-right:6px;background:var(--card)}.pm.e{visibility:hidden}
.i1{padding-left:14px}.i2{padding-left:28px}.i3{padding-left:42px}.i4{padding-left:56px}
.up{color:var(--up)}.dn{color:var(--dn)}tr.g .up{color:#7dffa8}tr.g .dn{color:#ffb0b0}.mu{color:var(--mu)}
</style>
</head><body>
<header><div class="hw"><div><h1>Retail Executive Intelligence Dashboard 2027</h1><p id="sub">Memuat data…</p></div>
<div class="hr"><button class="ab" id="xr">Refresh Data</button></div></div></header>
<div class="cp"><div>
<div class="cg">
  <div class="f w2"><label>Periode</label><span class="seg" id="sp"><button data-m="D">Daily</button><button data-m="W">Weekly</button><button data-m="MTD">MTD</button><button data-m="YTD">YTD</button></span></div>
  <div class="f"><label>Tahun</label><select id="sy"></select></div>
  <div class="f"><label>Bulan</label><select id="sm"></select></div>
  <div class="f w2"><label>Minggu (Senin–Minggu)</label><select id="sw"></select></div>
  <div class="f"><label>Dari</label><input type="date" id="da"></div>
  <div class="f"><label>Sampai</label><input type="date" id="db"></div>
</div>
</div></div>
<main>
  <div class="note" id="rn"></div>
  <div id="kS"></div>
  <h2>Business Indicators</h2><div class="w"><table id="tbi"></table></div>
  <h2>Sales by Channel (Channel / Divisi)</h2><div class="w"><table id="tch"></table></div>
  <h2>Sales Performance</h2><div class="w"><table id="tp"></table></div>
  <div id="wkd" hidden><h2>Sales per Hari (Senin–Minggu)</h2><div class="w"><table id="td"></table></div></div>
</main>
<!--EMBED-->
<script>
const $=i=>document.getElementById(i),P=n=>String(n).padStart(2,'0');
let D,S,T,PC,DI,ids,LAST,mode='W',y,mo,wk,wky,A,B,HT,HL,HLW;const open=new Set();
const MN=['Januari','Februari','Maret','April','Mei','Juni','Juli','Agustus','September','Oktober','November','Desember'],MS=MN.map(m=>m.slice(0,3));
const iso=d=>d.getUTCFullYear()+'-'+P(d.getUTCMonth()+1)+'-'+P(d.getUTCDate()),dt=s=>new Date(s+'T00:00:00Z'),add=(d,n)=>new Date(d.getTime()+n*864e5);
const days=(a,b)=>{const r=[];for(let d=a;d<=b;d=add(d,1))r.push(iso(d));return r};
const L=(v,o)=>v.toLocaleString('id-ID',o),rp=v=>v==null?'N/A':Math.abs(v)>=1e9?L(v/1e9,{maximumFractionDigits:2})+' M':Math.abs(v)>=1e6?L(v/1e6,{maximumFractionDigits:1})+' jt':L(Math.round(v)),rpc=v=>v==null?'N/A':'Rp '+rp(v);
const pc=v=>v==null?'N/A':L(v*100,{maximumFractionDigits:1})+'%',nm=(v,x=1)=>v==null?'N/A':L(v,{maximumFractionDigits:x});
const dv=(a,b)=>a==null||b==null||b===0?null:a/b,sub=(a,b)=>a==null||b==null?null:a-b,cl=v=>v==null?'':v>=0?'up':'dn',sg=v=>v==null?'N/A':(v>=0?'+':'')+pc(v),ac=v=>v==null?'':v>=1?'up':'dn';
const g=(x,y)=>x==null||!y?null:x/y-1,td=(v,c)=>`<td class="${c||''}">${v}</td>`,fm=a=>a.toLocaleDateString('id-ID',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'}),fs=d=>d.getUTCDate()+' '+MS[d.getUTCMonth()];
const isoW=d=>{const t=new Date(Date.UTC(d.getUTCFullYear(),d.getUTCMonth(),d.getUTCDate())),dn=(t.getUTCDay()+6)%7;t.setUTCDate(t.getUTCDate()-dn+3);const Y=t.getUTCFullYear(),f=new Date(Date.UTC(Y,0,4));return[Y,1+Math.round(((t-f)/864e5-3+((f.getUTCDay()+6)%7))/7)]};
const weeksOf=Y=>{const j=new Date(Date.UTC(Y,0,4));let m=add(j,-((j.getUTCDay()+6)%7)),o=[];while(isoW(m)[0]==Y){o.push(m);m=add(m,7)}return o};
const lyd=d=>{const t=dt(d);if(mode=='W')return iso(add(t,-364));const x=new Date(t);x.setUTCFullYear(x.getUTCFullYear()-1);return iso(x)},lyr=r=>r.map(d=>dt(lyd(iso(d))));
const rng=()=>[dt(A),dt(B<LAST?B:LAST)];
const hasS=a=>days(a[0],a[1]).some(d=>S[d]);
function sl(pr,gg){let s=0,h=0;days(gg[0],gg[1]).forEach(d=>{const x=S[d];if(x){h=1;for(const k in x)if(pr(k))s+=x[k][0]}});return h?s:null}
const tot=d=>{const x=S[d];if(!x)return null;let s=0;for(const k of ids)if(x[k])s+=x[k][0];return s};
const setPr=a=>{const s=new Set(a),f=k=>s.has(k);f.list=a;return f},esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const hd=a=>'<tr>'+a.map((h,i)=>`<th${i?'':' class="fc"'}>${h}</th>`).join('')+'</tr>';
function chS(c,pr,a){let s=0;const m=D.CH[c]||{};days(a[0],a[1]).forEach(d=>{const x=m[d];if(x)for(const k in x)if(pr(k))s+=x[k]});return s}
function chv(c,pr,a,has){if(!has)return null;if(c=='CT')return (sl(pr,a)||0)-['BAZAAR','SNT','B2B'].reduce((z,q)=>z+(chv(q,pr,a,has)||0),0);return D.CH[c]&&Object.keys(D.CH[c]).length?chS(c,pr,a):0}
const chm=(c,pr,r,l,lw)=>{const ty=chv(c,pr,r,HT),ly=chv(c,pr,l,HL),lwv=mode=='W'?chv(c,pr,lw,HLW):null;return{ty,ly,lw:lwv,gr:g(ty,ly),glw:g(ty,lwv),ou:sub(ty,ly)}};
const CHS=[['COUNTER','CT'],['BAZAAR','BAZAAR'],['SHOP & TALK','SNT'],['B2B','B2B']];
function met(pr,r,l,lw){const o={ty:0,qty:0,tb:0,tf:0,ly:null,lq:null,lw:null},ds=days(r[0],r[1]),ls=pr.list,ea=(ob,f)=>{if(ls){for(const k of ls){const v=ob[k];if(v!==undefined)f(k,v)}}else for(const k in ob)if(pr(k))f(k,ob[k])};
 for(const d of ds){const s=S[d];if(s)ea(s,(k,v)=>{o.ty+=v[0];o.qty+=v[1]});const t=T[d.slice(0,7)],q=PC[d];if(t&&q!=null)ea(t,(k,v)=>{o.tb+=v*q})}
 const ms=new Set(mode=='YTD'?Object.keys(T).filter(m=>m.slice(0,4)==String(r[0].getUTCFullYear())):ds.map(d=>d.slice(0,7)));
 ms.forEach(m=>{const t=T[m];if(t)ea(t,(k,v)=>{o.tf+=v})});
 const ld=days(l[0],l[1]);if(ld.some(d=>S[d])){o.ly=0;o.lq=0;ld.forEach(d=>{const s=S[d];if(s)ea(s,(k,v)=>{o.ly+=v[0];o.lq+=v[1]})})}
 if(mode=='W'&&lw){o.lw=sl(pr,lw)}
 const sp=D.SP[r[1].getUTCFullYear()]||{};let space=0;ea(sp,(k,v)=>{space+=v});
 o.pd=space?o.ty/space/(mode=='YTD'?r[1].getUTCMonth()+1:1):null;o.gr=g(o.ty,o.ly);o.ou=sub(o.ty,o.ly);o.ac=o.tb>0?dv(o.ty,o.tb):null;o.gap=o.tb>0?o.ty-o.tb:null;return o}
function tree(ch){const o=ch?1:0,out=[];for(let i=1;i<=4;i++){const d='DIVISI '+i,q=ids.filter(k=>DI[k][0]==d),p=(ch||'')+d;if(!q.length)continue;
 out.push({id:p,label:d,lv:o,k:'dv',ch,pr:setPr(q),kids:()=>['DP','CV'].map(t=>{const qq=q.filter(k=>DI[k][1]==t);return qq.length?{id:p+t,label:d+' '+t,lv:o+1,k:'ty',ch,pr:setPr(qq)}:null}).filter(Boolean)})}return out}
const has=m=>(m.ty||0)!==0||(m.ly||0)!==0||(m.lw||0)!==0;
function rows(nodes,mf,cf){nodes.forEach(n=>{if(!n.m)n.m=mf(n.pr,n)});nodes=nodes.filter(n=>has(n.m));let h='';
 nodes.forEach(n=>{const kids=n.kids?n.kids():null,o=open.has(n.id);
  h+=`<tr class="${n.cls||n.k}${kids?' tg':''}" data-id="${encodeURIComponent(n.id)}"><td><span class="i${n.lv}"><span class="pm${kids?'':' e'}">${kids?(o?'−':'+'):''}</span>${esc(n.label)}</span></td>${cf(n.m,n)}</tr>`;
  if(kids&&o)h+=rows(kids,mf,cf)});return h}
function biData(G,r,l,lw){const bd=a=>{let tr=0,tx=0,ok=0;days(a[0],a[1]).forEach(d=>{const b=D.B[d];if(b){tr+=b[0];tx+=b[1];ok=1}});return ok?[tr,tx]:[null,null]};
 const [tr,tx]=bd(r),[lt,lx]=bd(l),[wt,wx]=mode=='W'&&lw?bd(lw):[null,null];
 const qs=a=>{let s=0;days(a[0],a[1]).forEach(d=>{const x=S[d];if(x)for(const k of ids)if(x[k])s+=x[k][1]});return s};
 const bs=(s,q,t,x)=>({s,tf:t,x,q,bag:dv(s,x),upt:dv(q,x),aur:dv(s,q),ccr:dv(x,t)});
 const T1=bs(G.ty,G.qty,tr,tx),L1=bs(G.ly,G.lq,lt,lx),W1=mode=='W'&&lw?bs(G.lw,qs(lw),wt,wx):null;
 return[['SALES','s',rp],['TRAFFIC','tf',v=>nm(v,0)],['TRX','x',v=>nm(v,0)],['QTY','q',v=>nm(v,0)],['BAGSIZE','bag',rp],['UPT','upt',v=>nm(v,2)],['AUR','aur',rp],['CCR','ccr',pc]].map(([n,k,f])=>{
  return{n,f,a:T1[k],b:L1[k],w:W1?W1[k]:null,g:g(T1[k],L1[k]),gw:W1?g(T1[k],W1[k]):null,ccr:n=='CCR'}})}
function render(){const r=rng(),l=lyr(r),lw=r.map(d=>add(d,-7));HT=hasS(r);HL=hasS(l);HLW=mode=='W'&&hasS(lw);const AP=setPr(ids),G=met(AP,r,l,lw);const W=mode=='W';
 $('rn').innerHTML=`Periode ${W?'<b>TW</b>':'<b>TY</b>'}: <b>${fm(r[0])} – ${fm(r[1])}</b> · ${W&&HLW?`<b>LW</b>: ${fm(lw[0])} – ${fm(lw[1])} · `:''}<b>LY</b>: ${fm(l[0])} – ${fm(l[1])}`;
 // KPI
 const cards=[[W?'Sales TW':'Sales TY',rpc(G.ty)]];if(W&&HLW)cards.push(['Sales LW',rpc(G.lw)],['vs LW %',sg(g(G.ty,G.lw)),cl(g(G.ty,G.lw))]);if(HL)cards.push(['Sales LY',rpc(G.ly)],['vs LY %',sg(G.gr),cl(G.gr)]);
 cards.push(['Target Full',rpc(G.tf)],['Target Berjalan',rpc(G.tb)],['Achievement',pc(G.ac),ac(G.ac)],['Gap Target',rpc(G.gap),cl(G.gap)]);
 $('kS').innerHTML='<div class="kp">'+cards.map(([a,b,x])=>`<div class="k"><small>${a}</small><b class="${x||''}">${b}</b></div>`).join('')+'</div>';
 // Business Indicators (TW vs LW vs LY)
 const R=biData(G,r,l,lw);let bih='';
 if(W&&HLW){bih+=`<tr><td>LW</td>${R.map(x=>td(x.f(x.w))).join('')}</tr>`}
 if(HL){bih+=`<tr><td>LY</td>${R.map(x=>td(x.f(x.b))).join('')}</tr>`}
 bih+=`<tr class="t"><td>${W?'TW':'TY'}</td>${R.map(x=>td(x.f(x.a))).join('')}</tr>`;
 if(W&&HLW){bih+=`<tr><td>vs LW %</td>${R.map(x=>td(x.ccr&&x.a!=null&&x.w!=null?L((x.a-x.w)*100,{maximumFractionDigits:1})+' pp':sg(x.gw),cl(x.gw))).join('')}</tr>`}
 if(HL){bih+=`<tr><td>vs LY %</td>${R.map(x=>td(x.ccr&&x.a!=null&&x.b!=null?L((x.a-x.b)*100,{maximumFractionDigits:1})+' pp':sg(x.g),cl(x.g))).join('')}</tr>`}
 $('tbi').innerHTML=hd(['KPI'].concat(R.map(x=>x.n)))+bih;
 // Channel / Divisi (TW vs LW vs LY)
 const roots=CHS.map(([n,c])=>({id:'C'+c,label:n,lv:0,k:'ch',ch:c,pr:AP,kids:()=>tree(c)})).concat([{id:'ctot',label:'TOTAL CHANNEL',lv:0,cls:'g',ch:'ALL',pr:AP}]);
 const chMf=(pr,n)=>n.ch=='ALL'?{ty:G.ty,ly:G.ly,lw:G.lw,gr:G.gr,glw:g(G.ty,G.lw),ou:G.ou}:chm(n.ch,pr,r,l,lw);
 const chCols=[W?'TW':'TY'].concat(W&&HLW?['LW','vs LW %']:[],HL?['LY','vs LY %','O/U']:[]);
 $('tch').innerHTML=hd(['CHANNEL / DIVISI'].concat(chCols))+rows(roots,chMf,m=>td(rp(m.ty))+(W&&HLW?td(rp(m.lw))+td(sg(m.glw),cl(m.glw)):'')+(HL?td(rp(m.ly))+td(sg(m.gr),cl(m.gr))+td(rp(m.ou),cl(m.ou)):''));
 // Sales Performance (TW vs LW vs LY)
 const pCols=[{h:W?'SALES TW':'SALES TY',v:m=>m.ty,f:rp}].concat(W&&HLW?[{h:'SALES LW',v:m=>m.lw,f:rp},{h:'vs LW %',v:m=>g(m.ty,m.lw),f:sg,c:cl}]:[],HL?[{h:'SALES LY',v:m=>m.ly,f:rp},{h:'vs LY %',v:m=>m.gr,f:sg,c:cl},{h:'O/U',v:m=>m.ou,f:rp,c:cl}]:[],[{h:'TARGET FULL',v:m=>m.tf,f:rp},{h:'TARGET BERJALAN',v:m=>m.tb,f:rp},{h:'ACHV %',v:m=>m.ac,f:pc,c:ac},{h:'GAP TARGET',v:m=>m.gap,f:rp,c:cl},{h:'KONTRI %',v:m=>dv(m.ty,G.ty),f:pc},{h:'PROD.',v:m=>m.pd,f:rp}]);
 const pRoots=tree().concat([{id:'gt',label:'GRAND TOTAL STORE',lv:0,cls:'g',pr:AP}]);
 $('tp').innerHTML=hd(['DIVISI / TYPE'].concat(pCols.map(c=>c.h)))+rows(pRoots,pr=>met(pr,r,l,lw),m=>pCols.map(c=>{const v=c.v(m);return td(c.f(v),c.c?c.c(v):'')}).join(''));
 // Sales per Hari (Senin-Minggu)
 $('wkd').hidden=!W;
 if(W){const a=dt(A),hr=['Senin','Selasa','Rabu','Kamis','Jumat','Sabtu','Minggu'];let dh='';
  for(let i=0;i<7;i++){const d=add(a,i),twv=tot(iso(d)),lwv=tot(iso(add(d,-7))),lyv=tot(lyd(iso(d)));
   dh+=`<tr><td>${hr[i]} ${fs(d)}</td>${td(rp(twv))}${HLW?td(rp(lwv))+td(sg(g(twv,lwv)),cl(g(twv,lwv))):''}${HL?td(rp(lyv))+td(sg(g(twv,lyv)),cl(g(twv,lyv))):''}</tr>`}
  $('td').innerHTML=hd(['HARI','TW'].concat(HLW?['LW','vs LW %']:[],HL?['LY','vs LY %']:[]))+dh}}
function fillWeeks(){$('sw').innerHTML=weeksOf(y).map((m,i)=>`<option value="${i+1}">Week-${P(i+1)} · ${fs(m)} – ${fs(add(m,6))}</option>`).join('')}
function apply(){const Lt=dt(LAST);
 if(mode=='D'){A=B=LAST}else if(mode=='MTD'){A=iso(new Date(Date.UTC(Lt.getUTCFullYear(),Lt.getUTCMonth(),1)));B=LAST}
 else if(mode=='YTD'){A=y+'-01-01';B=y==Lt.getUTCFullYear()?LAST:y+'-12-31'}
 else if(mode=='M'){A=y+'-'+P(mo)+'-01';B=iso(new Date(Date.UTC(y,mo,0)))}
 else if(mode=='W'){const w=weeksOf(y),m=w[Math.min(wk,w.length)-1];A=iso(m);B=iso(add(m,6))}
 $('sy').value=y;$('sm').value=mo;fillWeeks();$('sw').value=Math.min(wk,weeksOf(y).length);$('da').value=A;$('db').value=B;
 document.querySelectorAll('#sp button').forEach(b=>b.classList.toggle('on',b.dataset.m==mode));render()}
document.querySelectorAll('#sp button').forEach(b=>b.onclick=()=>{mode=b.dataset.m;if(mode=='W')y=wky;apply()});
$('sy').onchange=()=>{y=+$('sy').value;apply()};$('sm').onchange=()=>{mo=+$('sm').value;mode='M';apply()};$('sw').onchange=()=>{wk=+$('sw').value;mode='W';apply()};
document.addEventListener('click',e=>{const tr=e.target.closest&&e.target.closest('tr.tg');if(!tr)return;const id=decodeURIComponent(tr.dataset.id);open.has(id)?open.delete(id):open.add(id);render()});
$('xr').onclick=()=>{try{window.parent.location.href=window.parent.location.pathname+'?refresh='+Date.now()}catch(e){}};
(function(){const emb=document.getElementById('embedded-data');if(!emb)return;D=JSON.parse(emb.textContent);S=D.S;T=D.T;PC=D.PC;DI=D.d;ids=Object.keys(DI).filter(k=>/^DIVISI [1-4]$/.test(DI[k][0]));
 D.CH={BAZAAR:{},SNT:{},B2B:{}};D.C.forEach(([dd,loc,k,s,c])=>{const cc=c||'BAZAAR',m=D.CH[cc]||(D.CH[cc]={});(m[dd]||(m[dd]={}))[k]=(m[dd][k]||0)+s});
 const ks=Object.keys(S).sort();LAST=ks[ks.length-1];const lt=dt(LAST);y=lt.getUTCFullYear();mo=lt.getUTCMonth()+1;[wky,wk]=isoW(lt);
 $('sy').innerHTML=[...new Set([y-1,y,y+1])].sort().map(v=>`<option>${v}</option>`).join('');
 $('sm').innerHTML=MN.map((n,i)=>`<option value="${i+1}">${n}</option>`).join('');
 $('sub').textContent='Data terakhir: '+fm(lt)+' · '+ks.length+' hari ('+D.src+')';apply()})();
</script></body></html>'''

if __name__ == '__main__':
    main()