"""Aturan khusus IDX untuk menandai hari yang reaksinya terpotong.

Batas auto rejection (ARA/ARB) berubah dari waktu ke waktu; nilai di bawah adalah
bawaan yang bisa diganti. Cek ketentuan BEI terbaru sebelum dipakai untuk riset.
"""
from __future__ import annotations

# (batas atas harga, batas persentase) untuk harga penutupan hari sebelumnya
ARA_BANDS = ((200, 0.35), (5000, 0.25), (float("inf"), 0.20))
ARB_BANDS = ((200, 0.35), (5000, 0.25), (float("inf"), 0.20))
TOLERANCE = 0.98  # dianggap menyentuh batas bila |return| >= 98% batas


def limit_for(prev_close: float, bands) -> float:
    for upper, pct in bands:
        if prev_close <= upper:
            return pct
    return bands[-1][1]


def day_flags(prev_close: float, ret: float, volume: float) -> list[str]:
    flags = []
    if prev_close and ret == ret:  # bukan NaN
        if ret >= TOLERANCE * limit_for(prev_close, ARA_BANDS):
            flags.append("ARA")
        if ret <= -TOLERANCE * limit_for(prev_close, ARB_BANDS):
            flags.append("ARB")
    if volume == 0:
        flags.append("tanpa transaksi")
    return flags
