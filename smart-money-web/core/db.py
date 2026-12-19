"""Basis data SQLite lokal: data/smart_money.db"""
import os
import sqlite3

import pandas as pd

from .settings import DATA_DIR

DB_PATH = os.environ.get("SMW_DB", os.path.join(DATA_DIR, "smart_money.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS ringkasan (
    tanggal TEXT NOT NULL,
    kode TEXT NOT NULL,
    nama TEXT,
    sebelumnya REAL, open REAL, high REAL, low REAL, close REAL,
    volume REAL, nilai REAL, frekuensi REAL,
    listed REAL,
    foreign_buy REAL, foreign_sell REAL,
    nonreg_volume REAL, nonreg_nilai REAL, nonreg_frek REAL,
    PRIMARY KEY (tanggal, kode)
);
CREATE INDEX IF NOT EXISTS ix_ringkasan_kode ON ringkasan(kode, tanggal);

CREATE TABLE IF NOT EXISTS broker (
    tanggal TEXT NOT NULL,
    kode TEXT NOT NULL,
    broker TEXT NOT NULL,
    beli_lot REAL DEFAULT 0, beli_nilai REAL DEFAULT 0, beli_frek REAL,
    jual_lot REAL DEFAULT 0, jual_nilai REAL DEFAULT 0, jual_frek REAL,
    PRIMARY KEY (tanggal, kode, broker)
);

CREATE TABLE IF NOT EXISTS berita (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tanggal TEXT, sektor TEXT, kode TEXT, judul TEXT, sumber TEXT, url TEXT,
    dampak TEXT,   -- positif / negatif / netral
    status TEXT,   -- Fakta / Wacana / Analisis / Rumor
    catatan TEXT
);

CREATE TABLE IF NOT EXISTS watchlist (
    kode TEXT PRIMARY KEY, ditambah TEXT, alasan TEXT, titik_batal REAL
);

CREATE TABLE IF NOT EXISTS jurnal (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kode TEXT, tgl_masuk TEXT, harga_masuk REAL, lot INTEGER, stop REAL,
    target1 REAL, target2 REAL, tgl_keluar TEXT, harga_keluar REAL,
    patuh_stop INTEGER, dari_alarm INTEGER, catatan TEXT
);
"""


def connect():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def query_df(sql, params=()):
    with connect() as con:
        return pd.read_sql_query(sql, con, params=params)


def execute(sql, params=()):
    with connect() as con:
        cur = con.execute(sql, params)
        con.commit()
        return cur.lastrowid


def upsert_df(table, df):
    if df.empty:
        return 0
    cols = list(df.columns)
    sql = f"INSERT OR REPLACE INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})"
    rows = [tuple(None if pd.isna(v) else v for v in r) for r in df.itertuples(index=False, name=None)]
    with connect() as con:
        con.executemany(sql, rows)
        con.commit()
    return len(rows)
