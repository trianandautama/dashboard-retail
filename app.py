# -*- coding: utf-8 -*-
"""
Retail Executive Intelligence Dashboard 2027 - Streamlit (Optimized for 500k+ Rows)
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
import calendar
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
#  >>> SUMBER DATA <<<
# =====================================================================================================
GSHEET_URL = "https://docs.google.com/spreadsheets/d/1eO9GNMHxHWF9vzyo_OOouoKoaQk8i_T1OdEdoO6LSAo/edit"
GSHEET_MODE = "csv"        # "csv" = parallel per sheet (ringan & cepat) | "xlsx" = seluruh workbook
TAHUN_DIMUAT = 2           # default: 2 tahun terakhir (TY + LY) agar cepat & hemat RAM
CACHE_TTL_DETIK = 3600     # cache 1 jam
# =====================================================================================================

SHEETS = [
    'SALES_STORE', 'MASTER_DEPT', 'MASTER_SPACE', 'TARGET_MONTHLY',
    'TARGET_DAILY_PERCENT', 'DAILY_BUSINESS', 'SALES_CHANNEL'
]
BULAN3 = ['JAN', 'FEB', 'MAR', 'APR', 'MEI', 'JUN', 'JUL', 'AGU', 'SEP', 'OKT', 'NOV', 'DES']
BULAN3_EN = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC']


# -----------------------------------------------------------------------------------------------------
#  Pembersihan nilai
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
#  Build Payload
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

    # TARGET_DAILY_PERCENT (Normalisasi % + fallback proporsional jika tanggal hilang)
    p = fr['TARGET_DAILY_PERCENT'].copy()
    need(p, 'TARGET_DAILY_PERCENT', ['TANGGAL', 'PERSEN_TARGET'])
    p['TGL'] = to_date(p['TANGGAL'])
    p = p[p['TGL'].notna()].drop_duplicates('TGL', keep='last')
    p['VAL'] = to_num(p['PERSEN_TARGET'], is_percent=True).fillna(0)
    p['YM'] = p['TGL'].dt.strftime('%Y-%m')
    ym_sum = p.groupby('YM')['VAL'].transform('sum')
    p['VAL'] = np.where(ym_sum > 2, p['VAL'] / 100.0, p['VAL'])
    for d, v in zip(p['TGL'].dt.strftime('%Y-%m-%d'), p['VAL']):
        PC[d] = round(float(v), 8)

    # Fallback: jika ada bulan di TARGET_MONTHLY yang bobot hariannya kosong, isi rata-rata 1/jumlah_hari
    for ym in T:
        yr, mo = int(ym[:4]), int(ym[5:7])
        nd = calendar.monthrange(yr, mo)[1]
        has_any = any(f'{ym}-{day:02d}' in PC and PC[f'{ym}-{day:02d}'] > 0 for day in range(1, nd + 1))
        if not has_any:
            w = round(1.0 / nd, 8)
            for day in range(1, nd + 1):
                PC[f'{ym}-{day:02d}'] = w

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
#  Parallel Google Sheets Loader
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
    height = sb.slider('Tinggi tampilan (px)', 1400, 4800, 2600, 200)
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
#  TAMPILAN DASHBOARD (HTML/JS LENGKAP + WEEKLY TW vs LW vs LY + TARGET FIXED)
# =====================================================================================================
DASHBOARD_HTML = r'''<!DOCTYPE html>
<html lang="id"><head><title>Retail Executive Intelligence Dashboard 2027</title><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<style>
:root{--hd:#14284b;--c1:#14284b;--c2:#9aa6bd;--c3:#e8890c;--c4:#1f9d8b;--c5:#7b4fc4;--bar:#14284b;--bg:#f3f5f9;--card:#fff;--tx:#1b2438;--mu:#6b768c;--nv:#14284b;--ln:#e3e7ef;--up:#12803c;--dn:#c62828;--tt:#e9eef8;box-sizing:border-box}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--tx);font:14.5px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;padding-bottom:60px}
header{background:linear-gradient(135deg,#14284b,#1d3a6e);color:#fff;padding:14px 20px}.hw{max-width:1360px;margin:0 auto;display:flex;flex-wrap:wrap;gap:10px 20px;align-items:center;justify-content:space-between}header h1{margin:0;font-size:19.5px}header p{margin:2px 0 0;font-size:12px;opacity:.85}
.hr{display:flex;flex-wrap:wrap;gap:8px;align-items:center}.hact{display:flex;flex-wrap:wrap;gap:6px}
.seg{display:inline-flex;border:1px solid var(--ln);border-radius:9px;overflow:hidden}
.seg button{border:0;background:var(--bg);color:var(--tx);padding:7px 12px;font:inherit;cursor:pointer;border-right:1px solid var(--ln)}.seg button:last-child{border:0}.seg button.on{background:var(--nv);color:#fff;font-weight:600}
header .seg{border-color:rgba(255,255,255,.3)}header .seg button{background:transparent;color:#fff;border-color:rgba(255,255,255,.25)}header .seg button.on{background:#fff;color:#14284b}
.ab{border:1px solid var(--ln);background:var(--card);color:var(--tx);padding:6px 11px;border-radius:8px;font:inherit;font-size:12.5px;cursor:pointer}
header .ab{background:rgba(255,255,255,.12);color:#fff;border-color:rgba(255,255,255,.3)}header .ab.pri{background:#fff;color:#14284b;border-color:#fff;font-weight:600}
.cp{background:var(--card);border-bottom:1px solid var(--ln);padding:12px 20px 10px}.cp>div{max-width:1360px;margin:0 auto}
.cg{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px 12px;margin-bottom:8px}
.f label{display:block;font-size:10.5px;color:var(--mu);text-transform:uppercase;letter-spacing:.04em;margin-bottom:3px}.f select,.f input{width:100%;padding:6px 8px;border:1px solid var(--ln);border-radius:8px;font:inherit;background:var(--bg);color:var(--tx)}.f.w2{grid-column:span 2}
.cp .seg{display:flex}.cp .seg button{flex:1;padding:7px 6px}
main{max-width:1360px;margin:0 auto;padding:12px 14px 50px}
h2{font-size:15.5px;margin:26px 0 8px;color:var(--hd);border-left:4px solid var(--bar);padding-left:10px}h3.sub{font-size:14px;margin:16px 0 8px;color:var(--hd)}.note{font-size:12px;color:var(--mu);margin:4px 0 8px}
.tb{display:flex;gap:8px;margin:0 0 8px}.tb button{border:1px solid var(--ln);background:var(--card);color:var(--tx);padding:5px 11px;border-radius:8px;font:inherit;font-size:12.5px;cursor:pointer}
.kp{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:10px;margin-bottom:10px}
.k{background:var(--card);border:1px solid var(--ln);border-radius:11px;padding:11px 13px;border-left:4px solid var(--nv)}.k small{color:var(--mu);font-size:11.5px}.k b{display:block;font-size:19.5px;margin-top:2px}
.st{display:flex;flex-wrap:wrap;gap:8px 26px;background:var(--card);border:1px solid var(--ln);border-radius:10px;padding:9px 14px;margin:0 0 6px;font-size:13px}.st span{color:var(--mu)}
.card{background:var(--card);border:1px solid var(--ln);border-radius:11px;padding:12px;margin-bottom:12px}
.chh{display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px 14px;align-items:center;margin-bottom:6px}.chh b{font-size:14.5px;color:var(--hd)}
.lgs{display:flex;flex-wrap:wrap;gap:4px 12px;font-size:12px;color:var(--mu)}.lgs i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:5px;vertical-align:-1px}.lgs i.ln{height:0;border-top:3px solid;border-radius:0;width:15px;vertical-align:3px}.lgs i.ds{border-top-style:dashed}
.chw{position:relative;width:100%}.chw svg{display:block;max-width:100%}.hit{fill:transparent;cursor:pointer}
.tp{position:absolute;z-index:3;pointer-events:none;background:var(--card);color:var(--tx);border:1px solid var(--ln);border-radius:9px;box-shadow:0 6px 18px rgba(0,0,0,.18);padding:7px 10px;font-size:12px;line-height:1.5;white-space:nowrap}
.w{overflow-x:auto;background:var(--card);border:1px solid var(--ln);border-radius:11px;margin-bottom:10px}
table{border-collapse:collapse;width:100%;font-size:13px;white-space:nowrap;font-variant-numeric:tabular-nums}
th{background:var(--nv);color:#fff;padding:9px 10px;text-align:right;font-weight:600;font-size:11.5px}
td{padding:8px 10px;text-align:right;border-top:1px solid var(--ln)}
th.fc,td:first-child{text-align:left;position:sticky;left:0;background:inherit;z-index:1;min-width:150px}th.fc{background:var(--nv);z-index:2}
.nk th.fc,.nk td:first-child{min-width:0;width:32px;padding:8px 4px 8px 10px}
tr{background:var(--card)}tr.ch,tr.dv,tr.t{background:var(--tt);font-weight:700}tr.ty{font-weight:600}tr.g{background:var(--nv);color:#fff;font-weight:700}
tr.tg{cursor:pointer}.pm{display:inline-flex;width:15px;height:15px;align-items:center;justify-content:center;border:1.5px solid var(--bar);border-radius:3px;color:var(--bar);font-weight:700;font-size:13px;margin-right:6px;background:var(--card)}.pm.e{visibility:hidden}
.i1{padding-left:14px}.i2{padding-left:28px}.i3{padding-left:42px}.i4{padding-left:56px}
.up{color:var(--up)}.dn{color:var(--dn)}tr.g .up{color:#7dffa8}tr.g .dn{color:#ffb0b0}.mu{color:var(--mu)}
.dnw{display:flex;flex-wrap:wrap;gap:14px 28px;align-items:center;justify-content:center;padding:6px 4px 10px}.dnl{flex:1;min-width:240px;max-width:460px}.dnr{display:flex;align-items:center;gap:10px;padding:7px 2px;border-top:1px solid var(--ln);font-size:13.5px}.dnr:first-child{border:0}.dnr i{width:11px;height:11px;border-radius:3px;display:inline-block;flex:none}.dnr .n{flex:1}.dnr .v{color:var(--mu)}.dnr b{min-width:50px;text-align:right}
.ms{position:relative}.msb{width:100%;display:flex;justify-content:space-between;align-items:center;gap:6px;padding:6px 8px;border:1px solid var(--ln);border-radius:8px;background:var(--bg);color:var(--tx);font:inherit;cursor:pointer;text-align:left}.msb span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.msp{position:absolute;left:0;top:calc(100% + 4px);z-index:40;min-width:100%;width:max-content;max-width:min(360px,90vw);background:var(--card);border:1px solid var(--ln);border-radius:10px;box-shadow:0 10px 26px rgba(0,0,0,.22);padding:8px}
.msl{max-height:240px;overflow:auto}.mso{display:flex;gap:8px;align-items:center;padding:4px;font-size:13px;cursor:pointer}.mso:hover{background:var(--tt)}
details{background:var(--card);border:1px solid var(--ln);border-radius:11px;padding:10px 14px;margin-top:18px}summary{cursor:pointer;color:var(--hd);font-weight:600}
.an3{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:12px;margin:10px 0 4px}
.anc{border:1px solid var(--ln);border-radius:10px;background:var(--card);padding:10px 14px;border-top:4px solid var(--nv)}.anc.pl{border-top-color:var(--up)}.anc.mn{border-top-color:var(--dn)}
.anc h3{margin:0 0 6px;font-size:14.5px}.anc ul,.anc ol{margin:0;padding-left:18px}.anc li{margin-bottom:6px;font-size:13px}
.li{display:flex;gap:8px;padding:6px 10px;border-top:1px solid var(--ln)}.li:first-child{border:0}.ok{color:var(--up)}.warn{color:#b26a00}
td.l,th.l{text-align:left}.rk{color:var(--mu);font-weight:600}
.toast{position:fixed;left:50%;bottom:20px;transform:translateX(-50%);background:var(--nv);color:#fff;padding:9px 16px;border-radius:9px;font-size:13px;z-index:20}
</style>
<script src="https://cdnjs.cloudflare.com/ajax/libs/xlsx/0.18.5/xlsx.full.min.js"></script>
</head><body>
<header><div class="hw"><div><h1>Retail Executive Intelligence Dashboard 2027</h1><p id="sub">Memuat data…</p></div>
<div class="hr"><span class="seg"><button class="pg on" data-p="s">Summary</button><button class="pg" data-p="b">Brand Performance</button></span>
<span class="hact"><button class="ab" id="xr">Refresh Data</button><button class="ab" id="xx">Excel</button></span></div></div></header>
<div class="cp"><div>
<div class="cg">
  <div class="f w2"><label>Periode</label><span class="seg" id="sp"><button data-m="D">Daily</button><button data-m="W">Weekly</button><button data-m="MTD">MTD</button><button data-m="YTD">YTD</button></span></div>
  <div class="f"><label>Tahun</label><select id="sy"></select></div>
  <div class="f"><label>Bulan</label><select id="sm"></select></div>
  <div class="f w2"><label>Minggu (Senin–Minggu)</label><select id="sw"></select></div>
  <div class="f"><label>Dari</label><input type="date" id="da"></div>
  <div class="f"><label>Sampai</label><input type="date" id="db"></div>
  <div class="f w2"><label>Kalender</label><span class="seg"><button class="cl on" data-c="G">Gregorian</button><button class="cl" data-c="F">Fiscal</button></span></div>
</div>
<div class="cg">
  <div class="f"><label>Divisi</label><div class="ms" id="msd"></div></div>
  <div class="f"><label>DP / CV</label><select id="bft"><option value="">DP + CV</option><option>DP</option><option>CV</option></select></div>
  <div class="f w2"><label>Group</label><div class="ms" id="msg"></div></div>
  <div class="f w2" id="fb"><label>Brand</label><div class="ms" id="msb"></div></div>
</div>
</div></div>
<main>
<div id="pS">
  <div class="note" id="rn"></div>
  <div class="card"><div class="chh"><b id="ctS"></b><span class="lgs" id="lgS"></span></div><div class="chw" id="cwS"></div></div>
  <div id="kS"></div>
  <h2>Business Indicators</h2><div class="w"><table id="tbi"></table></div>
  <h2>Sales by Channel (Channel / Divisi)</h2>
  <div class="card"><div class="chh"><b>Kontribusi Sales per Channel</b><span class="mu" id="dnt"></span></div><div class="dnw"><div id="dnC"></div><div class="dnl" id="dnL"></div></div></div>
  <div class="tb"><button class="oa" data-t="c">Buka semua</button><button class="ca">Tutup semua</button></div>
  <div class="w"><table id="tch"></table></div>
  <h3 class="sub">Indikator Bisnis per Channel</h3>
  <div class="tb"><button class="oa" data-t="bi">Buka semua</button><button class="ca">Tutup semua</button></div>
  <div class="w"><table id="tcb"></table></div>
  <h2>Sales Performance</h2>
  <div class="tb"><button class="oa" data-t="p">Buka semua</button><button class="ca">Tutup semua</button></div>
  <div class="w"><table id="tp"></table></div>
  <div id="wkd" hidden><h2>Sales per Hari (Senin–Minggu)</h2><div class="w"><table id="td"></table></div></div>
  <div id="lkw"><h2>Bazaar per Lokasi</h2><div class="w"><table id="tlk"></table></div></div>
  <details><summary id="vsS">Cek Kualitas Data</summary><div id="vlS" style="margin-top:8px"></div></details>
</div>
<div id="pB" hidden>
  <div class="note" id="rn4"></div>
  <h2>Top 10 Brands</h2><div class="w"><table id="tb1" class="nk"></table></div>
  <h2>Bottom 10 Brands (Achievement)</h2><div class="w"><table id="tb2" class="nk"></table></div>
</div>
</main>
<div class="toast" id="toast" hidden></div>
<!--EMBED-->
<script>
const $=i=>document.getElementById(i),P=n=>String(n).padStart(2,'0');
const BF={d:[],t:'',g:[],b:[]};let D,S,T,PC,DI,ids0,ids,AP,LAST,mode='W',cal='G',pg='s',y,mo,wk,wky,A,B,HT,HL,HLW;const open=new Set(),CT={};
const MN=['Januari','Februari','Maret','April','Mei','Juni','Juli','Agustus','September','Oktober','November','Desember'],MS=MN.map(m=>m.slice(0,3));
const iso=d=>d.getUTCFullYear()+'-'+P(d.getUTCMonth()+1)+'-'+P(d.getUTCDate()),dt=s=>new Date(s+'T00:00:00Z'),add=(d,n)=>new Date(d.getTime()+n*864e5);
const days=(a,b)=>{const r=[];for(let d=a;d<=b;d=add(d,1))r.push(iso(d));return r};
const L=(v,o)=>v.toLocaleString('id-ID',o),rp=v=>v==null?'N/A':Math.abs(v)>=1e9?L(v/1e9,{maximumFractionDigits:2})+' M':Math.abs(v)>=1e6?L(v/1e6,{maximumFractionDigits:1})+' jt':L(Math.round(v)),rpc=v=>v==null?'N/A':'Rp '+rp(v);
const pc=v=>v==null?'N/A':L(v*100,{maximumFractionDigits:1})+'%',nm=(v,x=1)=>v==null?'N/A':L(v,{maximumFractionDigits:x});
const dv=(a,b)=>a==null||b==null||b===0?null:a/b,sub=(a,b)=>a==null||b==null?null:a-b,cl=v=>v==null?'':v>=0?'up':'dn',sg=v=>v==null?'N/A':(v>=0?'+':'')+pc(v),ac=v=>v==null?'':v>=1?'up':'dn';
const g=(x,y)=>x==null||!y?null:x/y-1,td=(v,c)=>`<td class="${c||''}">${v}</td>`,fm=a=>a.toLocaleDateString('id-ID',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'}),fs=d=>d.getUTCDate()+' '+MS[d.getUTCMonth()];
const isoW=d=>{const t=new Date(Date.UTC(d.getUTCFullYear(),d.getUTCMonth(),d.getUTCDate())),dn=(t.getUTCDay()+6)%7;t.setUTCDate(t.getUTCDate()-dn+3);const Y=t.getUTCFullYear(),f=new Date(Date.UTC(Y,0,4));return[Y,1+Math.round(((t-f)/864e5-3+((f.getUTCDay()+6)%7))/7)]};
const weeksOf=Y=>{const j=new Date(Date.UTC(Y,0,4));let m=add(j,-((j.getUTCDay()+6)%7)),o=[];while(isoW(m)[0]==Y){o.push(m);m=add(m,7)}return o};
const lyd=d=>{const t=dt(d);if(mode=='W'||cal=='F')return iso(add(t,-364));const x=new Date(t);x.setUTCFullYear(x.getUTCFullYear()-1);return iso(x)},lyr=r=>r.map(d=>dt(lyd(iso(d))));
const rng=()=>[dt(A),dt(B<LAST?B:LAST)];
const hasS=a=>days(a[0],a[1]).some(d=>S[d]);
function sl(pr,gg){let s=0,h=0;days(gg[0],gg[1]).forEach(d=>{const x=S[d];if(x){h=1;for(const k in x)if(pr(k))s+=x[k][0]}});return h?s:null}
const tot=d=>{const x=S[d];if(!x)return null;let s=0;for(const k of ids)if(x[k])s+=x[k][0];return s};
const setPr=a=>{const s=new Set(a),f=k=>s.has(k);f.list=a;return f},esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const spr=k=>{const i=DI[k];return(!BF.d.length||BF.d.includes(i[0]))&&(!BF.t||i[1]==BF.t)&&(!BF.g.length||BF.g.includes(i[2]))&&(!BF.b.length||BF.b.includes(i[0]+'|'+i[1]+'|'+i[2]+'|'+i[3]))},SC=()=>!!(BF.d.length||BF.t||BF.g.length||BF.b.length),applyF=()=>{ids=ids0.filter(spr);AP=setPr(ids)},typePr=t=>setPr(ids.filter(k=>DI[k][1]==t));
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
function tree(deep,ch){const o=ch?1:0,out=[];for(let i=1;i<=4;i++){const d='DIVISI '+i,q=ids.filter(k=>DI[k][0]==d),p=(ch||'')+d;if(!q.length)continue;
 out.push({id:p,label:d,lv:o,k:'dv',ch,pr:setPr(q),kids:()=>['DP','CV'].map(t=>{const qq=q.filter(k=>DI[k][1]==t);return qq.length?{id:p+t,label:d+' '+t,lv:o+1,k:'ty',ch,pr:setPr(qq),kids:deep?()=>groupNodes(qq,p+t,o,ch):null}:null}).filter(Boolean)})}return out}
function groupNodes(q,pid,o,ch){const gm=new Map();q.forEach(k=>{const n=DI[k][2];(gm.get(n)||gm.set(n,[]).get(n)).push(k)});return[...gm].map(([gn,a])=>({id:pid+'|'+gn,label:gn,lv:o+2,k:'gr',sort:1,ch,pr:setPr(a),kids:()=>brandNodes(a,pid+'|'+gn,o,ch)}))}
function brandNodes(q,pid,o,ch){const bm=new Map();q.forEach(k=>{const e=DI[k][3];(bm.get(e)||bm.set(e,[]).get(e)).push(k)});return[...bm].map(([e,a])=>({id:pid+'|'+e,label:e,lv:o+3,k:'br',sort:1,ch,pr:setPr(a)}))}
const allOpen=ns=>ns.forEach(n=>{if(n.kids){open.add(n.id);allOpen(n.kids())}});
const has=m=>(m.ty||0)!==0||(m.ly||0)!==0||(m.lw||0)!==0;
function rows(nodes,mf,cf){nodes.forEach(n=>{if(!n.m)n.m=mf(n.pr,n)});nodes=nodes.filter(n=>has(n.m));if(nodes[0]&&nodes[0].sort)nodes.sort((a,b)=>(b.m.ty||0)-(a.m.ty||0));let h='';
 nodes.forEach(n=>{const kids=n.kids?n.kids():null,o=open.has(n.id);
  h+=`<tr class="${n.cls||n.k}${kids?' tg':''}" data-id="${encodeURIComponent(n.id)}"><td><span class="i${n.lv}"><span class="pm${kids?'':' e'}">${kids?(o?'−':'+'):''}</span>${esc(n.label)}</span></td>${cf(n.m,n)}</tr>`;
  if(kids&&o)h+=rows(kids,mf,cf)});return h}
function biData(G,r,l,lw){const bd=a=>{let tr=0,tx=0,ok=0;days(a[0],a[1]).forEach(d=>{const b=D.B[d];if(b){tr+=b[0];tx+=b[1];ok=1}});return ok&&!SC()?[tr,tx]:[null,null]};
 const [tr,tx]=bd(r),[lt,lx]=bd(l),[wt,wx]=mode=='W'&&lw?bd(lw):[null,null];
 const qs=a=>{let s=0;days(a[0],a[1]).forEach(d=>{const x=S[d];if(x)for(const k of ids)if(x[k])s+=x[k][1]});return s};
 const bs=(s,q,t,x)=>({s,tf:t,x,q,bag:dv(s,x),upt:dv(q,x),aur:dv(s,q),ccr:dv(x,t)});
 const T1=bs(G.ty,G.qty,tr,tx),L1=bs(G.ly,G.lq,lt,lx),W1=mode=='W'&&lw?bs(G.lw,qs(lw),wt,wx):null;
 return[['SALES','s',rp],['TRAFFIC','tf',v=>nm(v,0)],['TRX','x',v=>nm(v,0)],['QTY','q',v=>nm(v,0)],['BAGSIZE','bag',rp],['UPT','upt',v=>nm(v,2)],['AUR','aur',rp],['CCR','ccr',pc]].map(([n,k,f])=>{
  return{n,f,a:T1[k],b:L1[k],w:W1?W1[k]:null,g:g(T1[k],L1[k]),gw:W1?g(T1[k],W1[k]):null,o:sub(T1[k],L1[k]),ccr:n=='CCR'}})}
const nice=v=>{if(v<=0)return 1;const e=Math.pow(10,Math.floor(Math.log10(v))),f=v/e;return(f<=1?1:f<=2?2:f<=2.5?2.5:f<=5?5:10)*e},ax=v=>v>=1e9?L(v/1e9,{maximumFractionDigits:1})+' M':v>=1e6?L(v/1e6,{maximumFractionDigits:0})+' jt':String(Math.round(v));
function drawChart(r,l,lw){const el=$('cwS'),ds=days(r[0],r[1]),W=Math.max(300,el.clientWidth||720),H=250,ml=52,mr=10,mt=12,mb=26,w=W-ml-mr,h=H-mt-mb,n=ds.length;
 if(!n){el.innerHTML='';return}
 const tm={};Object.keys(T).forEach(m=>tm[m]=ids.reduce((s,k)=>s+(T[m][k]||0),0));
 const ty=ds.map(d=>tot(d)||0),ly=ds.map(d=>tot(lyd(d))),lwv=ds.map(d=>tot(iso(add(dt(d),-7)))),tg=ds.map(d=>tm[d.slice(0,7)]&&PC[d]?tm[d.slice(0,7)]*PC[d]:null);
 const mx=nice(Math.max(1,...ty,...ly.filter(x=>x!=null),...lwv.filter(x=>x!=null),...tg.filter(x=>x!=null))),X=i=>ml+(i+.5)*w/n,Y=v=>mt+h-v/mx*h,bw=Math.min(44,w/n*.6);
 let s=`<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}">`;
 for(let i=0;i<=4;i++){const v=mx*i/4,yy=Y(v);s+=`<line x1="${ml}" x2="${W-mr}" y1="${yy}" y2="${yy}" stroke="var(--ln)" ${i?'stroke-dasharray="3 4"':''}/><text x="${ml-6}" y="${yy+4}" text-anchor="end" font-size="11" fill="var(--mu)">${ax(v)}</text>`}
 ty.forEach((v,i)=>{if(v>0)s+=`<rect x="${X(i)-bw/2}" y="${Y(v)}" width="${bw}" height="${Math.max(1,v/mx*h)}" rx="2" fill="var(--c1)" opacity=".92"/>`});
 const line=(arr,col,dash)=>{let pts=[];arr.forEach((v,i)=>{if(v!=null)pts.push(X(i)+','+Y(v))});if(pts.length>1)s+=`<polyline fill="none" stroke="${col}" stroke-width="2.2" ${dash?'stroke-dasharray="5 4"':''} points="${pts.join(' ')}"/>`};
 if(HL)line(ly,'var(--c2)');if(HLW)line(lwv,'var(--c4)');if(tg.some(v=>v))line(tg,'var(--c3)',1);
 const step=Math.max(1,Math.ceil(n/12));ds.forEach((d,i)=>{if(i%step==0)s+=`<text x="${X(i)}" y="${H-6}" text-anchor="middle" font-size="11" fill="var(--mu)">${fs(dt(d))}</text>`});
 el.innerHTML=s+'</svg>';
 $('ctS').textContent='Tren Sales '+(mode=='W'?'Mingguan (Senin–Minggu)':'Harian');
 $('lgS').innerHTML=`<span><i style="background:var(--c1)"></i>${mode=='W'?'TW':'TY'}</span>`+(HLW?`<span><i class="ln" style="border-color:var(--c4)"></i>LW</span>`:'')+(HL?`<span><i class="ln" style="border-color:var(--c2)"></i>LY</span>`:'')+`<span><i class="ln ds" style="border-color:var(--c3)"></i>Target</span>`}
function donutChannel(r,l){const col={CT:'--c1',BAZAAR:'--c4',SNT:'--c3',B2B:'--c5'},it=CHS.map(([n,c])=>({n,v:Math.max(0,chv(c,AP,r,HT)||0),c:col[c]})).filter(x=>x.v>0),t=it.reduce((s,x)=>s+x.v,0);
 $('dnt').textContent=fm(r[0])+' – '+fm(r[1]);if(!t){$('dnC').innerHTML='';$('dnL').innerHTML='';return}
 const R=68,C=2*Math.PI*R;let off=0;
 const segs=it.map(x=>{const f=x.v/t,len=f*C,s=`<circle r="${R}" cx="95" cy="95" fill="none" stroke-width="26" style="stroke:var(${x.c})" stroke-dasharray="${len} ${C-len}" stroke-dashoffset="${-off}" transform="rotate(-90 95 95)"/>`;off+=len;return s}).join('');
 $('dnC').innerHTML=`<svg viewBox="0 0 190 190" width="190" height="190">${segs}<text x="95" y="90" text-anchor="middle" font-size="11" fill="var(--mu)">Total</text><text x="95" y="109" text-anchor="middle" font-size="15" font-weight="700" fill="var(--tx)">${rp(t)}</text></svg>`;
 $('dnL').innerHTML=it.map(x=>`<div class="dnr"><i style="background:var(${x.c})"></i><span class="n">${x.n}</span><span class="v">${rpc(x.v)}</span><b>${pc(x.v/t)}</b></div>`).join('')}
function render(){const r=rng(),l=lyr(r),lw=r.map(d=>add(d,-7));HT=hasS(r);HL=hasS(l);HLW=mode=='W'&&hasS(lw);const G=met(AP,r,l,lw),W=mode=='W';
 $('rn').innerHTML=`Periode ${W?'<b>TW</b>':'<b>TY</b>'}: <b>${fm(r[0])} – ${fm(r[1])}</b> · ${W&&HLW?`<b>LW</b>: ${fm(lw[0])} – ${fm(lw[1])} · `:''}<b>LY</b>: ${fm(l[0])} – ${fm(l[1])}`;
 $('rn4').innerHTML=$('rn').innerHTML;
 if(pg=='s'){
  drawChart(r,l,lw);donutChannel(r,l);
  const cards=[[W?'Sales TW':'Sales TY',rpc(G.ty)]];if(W&&HLW)cards.push(['Sales LW',rpc(G.lw)],['vs LW %',sg(g(G.ty,G.lw)),cl(g(G.ty,G.lw))]);if(HL)cards.push(['Sales LY',rpc(G.ly)],['vs LY %',sg(G.gr),cl(G.gr)]);
  cards.push(['Target Full',rpc(G.tf)],['Target Berjalan',rpc(G.tb)],['Achievement',pc(G.ac),ac(G.ac)],['Gap Target',rpc(G.gap),cl(G.gap)]);
  $('kS').innerHTML='<div class="kp">'+cards.map(([a,b,x])=>`<div class="k"><small>${a}</small><b class="${x||''}">${b}</b></div>`).join('')+'</div>';
  const R=biData(G,r,l,lw).filter(x=>!SC()||['SALES','QTY','AUR'].includes(x.n));let bih='';
  if(W&&HLW)bih+=`<tr><td>LW</td>${R.map(x=>td(x.f(x.w))).join('')}</tr>`;
  if(HL)bih+=`<tr><td>LY</td>${R.map(x=>td(x.f(x.b))).join('')}</tr>`;
  bih+=`<tr class="t"><td>${W?'TW':'TY'}</td>${R.map(x=>td(x.f(x.a))).join('')}</tr>`;
  if(W&&HLW)bih+=`<tr><td>vs LW %</td>${R.map(x=>td(x.ccr&&x.a!=null&&x.w!=null?L((x.a-x.w)*100,{maximumFractionDigits:1})+' pp':sg(x.gw),cl(x.gw))).join('')}</tr>`;
  if(HL)bih+=`<tr><td>vs LY %</td>${R.map(x=>td(x.ccr&&x.a!=null&&x.b!=null?L((x.a-x.b)*100,{maximumFractionDigits:1})+' pp':sg(x.g),cl(x.g))).join('')}</tr>`;
  $('tbi').innerHTML=hd(['KPI'].concat(R.map(x=>x.n)))+bih;
  const chRoots=CHS.map(([n,c])=>({id:'C'+c,label:n,lv:0,k:'ch',ch:c,pr:AP,kids:()=>tree(true,c)})).concat([{id:'ctot',label:'TOTAL CHANNEL',lv:0,cls:'g',ch:'ALL',pr:AP}]);
  const chMf=(pr,n)=>n.ch=='ALL'?{ty:G.ty,ly:G.ly,lw:G.lw,gr:G.gr,glw:g(G.ty,G.lw),ou:G.ou}:chm(n.ch,pr,r,l,lw);
  $('tch').innerHTML=hd(['CHANNEL / DIVISI'].concat(W?'TW':'TY',W&&HLW?['LW','vs LW %']:[],HL?['LY','vs LY %','O/U']:[]))+rows(chRoots,chMf,m=>td(rp(m.ty))+(W&&HLW?td(rp(m.lw))+td(sg(m.glw),cl(m.glw)):'')+(HL?td(rp(m.ly))+td(sg(m.gr),cl(m.gr))+td(rp(m.ou),cl(m.ou)):''));
  // Indikator Bisnis per Channel
  const cbRows=CHS.map(([n,c])=>{const s=chv(c,AP,r,HT),sw=W?chv(c,AP,lw,HLW):null,sl_=chv(c,AP,l,HL);if(!s&&!sw&&!sl_)return'';return`<tr><td>${n}</td>${td(rp(s))}${W&&HLW?td(rp(sw))+td(sg(g(s,sw)),cl(g(s,sw))):''}${HL?td(rp(sl_))+td(sg(g(s,sl_)),cl(g(s,sl_))):''}</tr>`}).join('');
  $('tcb').innerHTML=hd(['CHANNEL',W?'SALES TW':'SALES TY'].concat(W&&HLW?['SALES LW','vs LW %']:[],HL?['SALES LY','vs LY %']:[]))+cbRows;
  // Sales Performance
  const pCols=[{h:W?'SALES TW':'SALES TY',v:m=>m.ty,f:rp}].concat(W&&HLW?[{h:'SALES LW',v:m=>m.lw,f:rp},{h:'vs LW %',v:m=>g(m.ty,m.lw),f:sg,c:cl}]:[],HL?[{h:'SALES LY',v:m=>m.ly,f:rp},{h:'vs LY %',v:m=>m.gr,f:sg,c:cl},{h:'O/U',v:m=>m.ou,f:rp,c:cl}]:[],[{h:'TARGET FULL',v:m=>m.tf,f:rp},{h:'TARGET BERJALAN',v:m=>m.tb,f:rp},{h:'ACHV %',v:m=>m.ac,f:pc,c:ac},{h:'GAP TARGET',v:m=>m.gap,f:rp,c:cl},{h:'KONTRI %',v:m=>dv(m.ty,G.ty),f:pc},{h:'PROD.',v:m=>m.pd,f:rp}]);
  const pRoots=tree(true).concat([{id:'gt',label:'GRAND TOTAL STORE',lv:0,cls:'g',pr:AP}]);
  $('tp').innerHTML=hd(['DIVISI / TYPE'].concat(pCols.map(c=>c.h)))+rows(pRoots,pr=>met(pr,r,l,lw),m=>pCols.map(c=>{const v=c.v(m);return td(c.f(v),c.c?c.c(v):'')}).join(''));
  // Sales per Hari Senin-Minggu
  $('wkd').hidden=!W;
  if(W){const a=dt(A),hr=['Senin','Selasa','Rabu','Kamis','Jumat','Sabtu','Minggu'];let dh='';
   for(let i=0;i<7;i++){const d=add(a,i),twv=tot(iso(d)),lwv=tot(iso(add(d,-7))),lyv=tot(lyd(iso(d)));
    dh+=`<tr><td>${hr[i]} ${fs(d)}</td>${td(rp(twv))}${HLW?td(rp(lwv))+td(sg(g(twv,lwv)),cl(g(twv,lwv))):''}${HL?td(rp(lyv))+td(sg(g(twv,lyv)),cl(g(twv,lyv))):''}</tr>`}
   $('td').innerHTML=hd(['HARI','TW'].concat(HLW?['LW','vs LW %']:[],HL?['LY','vs LY %']:[]))+dh}
  $('lkw').hidden=true;
  $('vsS').textContent='Cek Kualitas Data ('+D.V.filter(x=>x[0]=='warn').length+' catatan)';
  $('vlS').innerHTML=D.V.map(([s,t])=>`<div class="li"><span class="${s}">${s=='ok'?'✔':'⚠'}</span><span>${esc(t)}</span></div>`).join('');
 } else {
  const bm=new Map();ids.forEach(k=>{const i=DI[k],e=i[0]+'|'+i[1]+'|'+i[2]+'|'+i[3];(bm.get(e)||bm.set(e,[]).get(e)).push(k)});
  const list=[...bm].map(([e,a])=>{const f=e.split('|');return{div:f[0],type:f[1],grp:f[2],brand:f[3],m:met(setPr(a),r,l,lw)}}).filter(x=>has(x.m));
  const bt=(id,arr)=>$(id).innerHTML=hd(['#','DIVISI','DP/CV','GROUP','BRAND','SALES','ACHV %','GAP'])+arr.map((x,i)=>`<tr><td>${i+1}</td><td class="l">${x.div}</td><td class="l">${x.type}</td><td class="l">${x.grp}</td><td class="l"><b>${x.brand}</b></td>${td(rp(x.m.ty))}${td(pc(x.m.ac),ac(x.m.ac))}${td(rp(x.m.gap),cl(x.m.gap))}</tr>`).join('');
  bt('tb1',[...list].sort((a,b)=>b.m.ty-a.m.ty).slice(0,10));
  bt('tb2',list.filter(x=>x.m.tb>0).sort((a,b)=>a.m.ac-b.m.ac).slice(0,10));
 }}
function fillWeeks(){$('sw').innerHTML=weeksOf(y).map((m,i)=>`<option value="${i+1}">Week-${P(i+1)} · ${fs(m)} – ${fs(add(m,6))}</option>`).join('')}
function apply(){const Lt=dt(LAST);
 if(mode=='D'){A=B=LAST}else if(mode=='MTD'){A=iso(new Date(Date.UTC(Lt.getUTCFullYear(),Lt.getUTCMonth(),1)));B=LAST}
 else if(mode=='YTD'){A=y+'-01-01';B=y==Lt.getUTCFullYear()?LAST:y+'-12-31'}
 else if(mode=='M'){A=y+'-'+P(mo)+'-01';B=iso(new Date(Date.UTC(y,mo,0)))}
 else if(mode=='W'){const w=weeksOf(y),m=w[Math.min(wk,w.length)-1];A=iso(m);B=iso(add(m,6))}
 $('sy').value=y;$('sm').value=mo;fillWeeks();$('sw').value=Math.min(wk,weeksOf(y).length);$('da').value=A;$('db').value=B;
 document.querySelectorAll('#sp button').forEach(b=>b.classList.toggle('on',b.dataset.m==mode));render()}
document.querySelectorAll('.pg').forEach(b=>b.onclick=()=>{pg=b.dataset.p;$('pS').hidden=pg!='s';$('pB').hidden=pg!='b';document.querySelectorAll('.pg').forEach(x=>x.classList.toggle('on',x.dataset.p==pg));render()});
document.querySelectorAll('#sp button').forEach(b=>b.onclick=()=>{mode=b.dataset.m;if(mode=='W')y=wky;apply()});
document.querySelectorAll('.cl').forEach(b=>b.onclick=()=>{cal=b.dataset.c;document.querySelectorAll('.cl').forEach(x=>x.classList.toggle('on',x.dataset.c==cal));render()});
$('sy').onchange=()=>{y=+$('sy').value;apply()};$('sm').onchange=()=>{mo=+$('sm').value;mode='M';apply()};$('sw').onchange=()=>{wk=+$('sw').value;mode='W';apply()};
$('da').onchange=()=>{let a=$('da').value,b=$('db').value;if(a&&b){if(a>b)[a,b]=[b,a];mode='C';A=a;B=b;render()}};$('db').onchange=$('da').onchange;
$('bft').onchange=()=>{BF.t=$('bft').value;applyF();render()};
document.querySelectorAll('.oa').forEach(b=>b.onclick=()=>{allOpen(b.dataset.t=='c'?CHS.map(([n,c])=>({id:'C'+c,kids:()=>tree(true,c)})):tree(true));render()});
document.querySelectorAll('.ca').forEach(b=>b.onclick=()=>{open.clear();render()});
document.addEventListener('click',e=>{const tr=e.target.closest&&e.target.closest('tr.tg');if(!tr)return;const id=decodeURIComponent(tr.dataset.id);open.has(id)?open.delete(id):open.add(id);render()});
$('xr').onclick=()=>{try{window.parent.location.href=window.parent.location.pathname+'?refresh='+Date.now()}catch(e){}};
$('xx').onclick=()=>{if(!window.XLSX)return;const wb=XLSX.utils.book_new();XLSX.utils.book_append_sheet(wb,XLSX.utils.table_to_sheet($('tp')),'Sales Performance');XLSX.writeFile(wb,'Retail_Dashboard_'+mode+'.xlsx')};
(function(){const emb=document.getElementById('embedded-data');if(!emb)return;D=JSON.parse(emb.textContent);S=D.S;T=D.T;PC=D.PC;DI=D.d;ids0=Object.keys(DI).filter(k=>/^DIVISI [1-4]$/.test(DI[k][0]));applyF();
 D.CH={BAZAAR:{},SNT:{},B2B:{}};D.C.forEach(([dd,loc,k,s,c])=>{const cc=c||'BAZAAR',m=D.CH[cc]||(D.CH[cc]={});(m[dd]||(m[dd]={}))[k]=(m[dd][k]||0)+s});
 const ks=Object.keys(S).sort();LAST=ks[ks.length-1];const lt=dt(LAST);y=lt.getUTCFullYear();mo=lt.getUTCMonth()+1;[wky,wk]=isoW(lt);
 $('sy').innerHTML=[...new Set([y-1,y,y+1])].sort().map(v=>`<option>${v}</option>`).join('');
 $('sm').innerHTML=MN.map((n,i)=>`<option value="${i+1}">${n}</option>`).join('');
 $('sub').textContent='Data terakhir: '+fm(lt)+' · '+ks.length+' hari ('+D.src+')';apply()})();
</script></body></html>'''

if __name__ == '__main__':
    main()