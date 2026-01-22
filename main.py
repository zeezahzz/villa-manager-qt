import os
import sys
import sqlite3
from dataclasses import dataclass
from datetime import datetime, date

from PySide6.QtCore import Qt, QTimer, QDate
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QDialog,
    QVBoxLayout, QHBoxLayout, QFormLayout,
    QLabel, QLineEdit, QPushButton, QFrame,
    QStackedWidget, QTableWidget, QTableWidgetItem,
    QHeaderView, QMessageBox, QSizePolicy,
    QTextEdit, QComboBox, QDateEdit
)

# ============================================================
# Helpers: Rupiah + Date
# ============================================================

def parse_rupiah(s: str) -> int:
    if s is None:
        return 0
    digits = "".join(ch for ch in str(s) if ch.isdigit())
    return int(digits) if digits else 0

def format_rupiah(n: int) -> str:
    try:
        n = int(n)
    except Exception:
        n = 0
    s = f"{n:,}".replace(",", ".")
    return f"Rp {s}"

def qdate_to_py(d: QDate) -> date:
    return date(d.year(), d.month(), d.day())

def nights_between(checkin: QDate, checkout: QDate) -> int:
    a = qdate_to_py(checkin)
    b = qdate_to_py(checkout)
    return (b - a).days

def iso_to_date(s: str) -> date | None:
    try:
        return date.fromisoformat(s)
    except Exception:
        return None


# ============================================================
# DB (SQLite) - v4 (auto status + overlap check)
# ============================================================

DB_PATH = os.path.join(os.path.dirname(__file__), "villa_manager_v4.db")
SCHEMA_VERSION = 4

class DB:
    def __init__(self, path: str):
        self.path = path
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self._init_meta()
        self._migrate_if_needed()
        self._init_schema()
        self._seed_if_empty()
        self.sync_all_villa_statuses()  # penting

    def _exec(self, sql: str, params=()):
        cur = self.conn.cursor()
        cur.execute(sql, params)
        self.conn.commit()
        return cur

    def _init_meta(self):
        self._exec("""
        CREATE TABLE IF NOT EXISTS meta(
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )""")

    def _get_meta(self, key: str, default: str = "") -> str:
        cur = self._exec("SELECT value FROM meta WHERE key=?", (key,))
        r = cur.fetchone()
        return r["value"] if r else default

    def _set_meta(self, key: str, value: str):
        self._exec("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", (key, value))

    def _drop_all_tables(self):
        for t in ["villa", "tamu", "karyawan", "catering", "member", "reservasi", "pesanan", "pembayaran"]:
            self._exec(f"DROP TABLE IF EXISTS {t}")

    def _migrate_if_needed(self):
        v = int(self._get_meta("schema_version", "0") or "0")
        if v != SCHEMA_VERSION:
            self._drop_all_tables()
            self._set_meta("schema_version", str(SCHEMA_VERSION))

    def _init_schema(self):
        # villa: status_manual = maintenance, status = computed (hari ini)
        self._exec("""
        CREATE TABLE IF NOT EXISTS villa(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            no_villa TEXT NOT NULL,
            jenis TEXT NOT NULL,
            harga TEXT NOT NULL,
            fasilitas TEXT NOT NULL,
            status_manual TEXT NOT NULL,
            status TEXT NOT NULL
        )""")

        self._exec("""
        CREATE TABLE IF NOT EXISTS tamu(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nama TEXT NOT NULL,
            telp TEXT NOT NULL,
            alamat TEXT NOT NULL,
            email TEXT NOT NULL
        )""")

        self._exec("""
        CREATE TABLE IF NOT EXISTS karyawan(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nama TEXT NOT NULL,
            jabatan TEXT NOT NULL,
            telp TEXT NOT NULL,
            alamat TEXT NOT NULL
        )""")

        self._exec("""
        CREATE TABLE IF NOT EXISTS catering(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nama_paket TEXT NOT NULL,
            deskripsi TEXT NOT NULL,
            harga TEXT NOT NULL
        )""")

        self._exec("""
        CREATE TABLE IF NOT EXISTS member(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            id_tamu INTEGER NOT NULL,
            tanggal_daftar TEXT NOT NULL,
            status TEXT NOT NULL,
            benefit TEXT NOT NULL,
            FOREIGN KEY(id_tamu) REFERENCES tamu(id)
        )""")

        self._exec("""
        CREATE TABLE IF NOT EXISTS reservasi(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            id_tamu INTEGER NOT NULL,
            id_villa INTEGER NOT NULL,
            checkin TEXT NOT NULL,
            checkout TEXT NOT NULL,
            malam TEXT NOT NULL,
            total_biaya TEXT NOT NULL,
            status TEXT NOT NULL,
            FOREIGN KEY(id_tamu) REFERENCES tamu(id),
            FOREIGN KEY(id_villa) REFERENCES villa(id)
        )""")

        self._exec("""
        CREATE TABLE IF NOT EXISTS pesanan(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            jumlah TEXT NOT NULL,
            tanggal_pesanan TEXT NOT NULL,
            total_harga TEXT NOT NULL,
            id_tamu INTEGER NOT NULL,
            id_catering INTEGER NOT NULL,
            FOREIGN KEY(id_tamu) REFERENCES tamu(id),
            FOREIGN KEY(id_catering) REFERENCES catering(id)
        )""")

        self._exec("""
        CREATE TABLE IF NOT EXISTS pembayaran(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            id_reservasi INTEGER NOT NULL,
            id_pesanan INTEGER NOT NULL,
            metode TEXT NOT NULL,
            tanggal TEXT NOT NULL,
            jumlah TEXT NOT NULL,
            status TEXT NOT NULL,
            FOREIGN KEY(id_reservasi) REFERENCES reservasi(id),
            FOREIGN KEY(id_pesanan) REFERENCES pesanan(id)
        )""")

    def _count(self, table: str) -> int:
        cur = self._exec(f"SELECT COUNT(*) AS n FROM {table}")
        return int(cur.fetchone()["n"])

    def _seed_if_empty(self):
        if self._count("villa") == 0:
            rows = [
                ("A05", "Honeymoon", format_rupiah(1350000), "Jacuzzi, Wi-Fi, Balkon", "Tersedia", "Tersedia"),
                ("A04", "Family", format_rupiah(950000), "2 Kamar, Dapur, TV", "Tersedia", "Tersedia"),
                ("A03", "Premium", format_rupiah(1200000), "AC, TV, Wi-Fi, Jacuzzi", "Tersedia", "Tersedia"),
                ("A02", "Standard", format_rupiah(550000), "AC, TV", "Tersedia", "Tersedia"),
                ("A01", "Deluxe", format_rupiah(850000), "AC, TV, Wi-Fi, Kolam Pribadi", "Tersedia", "Tersedia"),
            ]
            for r in rows:
                self._exec("INSERT INTO villa(no_villa,jenis,harga,fasilitas,status_manual,status) VALUES(?,?,?,?,?,?)", r)

        if self._count("tamu") == 0:
            rows = [
                ("Caca", "089654326789", "Jalan Seroja", "caca@gmail.com"),
                ("Hendra Saputra", "082234556677", "Jl. Kamboja No. 11, Banjarbaru", "hendra_s@yahoo.com"),
                ("Lia Marlina", "081345667788", "Jl. Angsana No. 2, Banjarbaru", "liam@gmail.com"),
                ("Yoga Prasetyo", "085233344455", "Jl. Cempaka No. 9, Banjarmasin", "yogap@yahoo.com"),
                ("Rika Damayanti", "082199887766", "Jl. Seruni No. 6, Martapura", "rikad@gmail.com"),
                ("Ahmad Fauzi", "081233445566", "Jl. Melati No. 4, Banjarbaru", "ahmadf@gmail.com"),
            ]
            for r in rows:
                self._exec("INSERT INTO tamu(nama,telp,alamat,email) VALUES(?,?,?,?)", r)

        if self._count("karyawan") == 0:
            rows = [
                ("Fitri Anjani", "Admin Keuangan", "085300221122", "Jl. Kenanga No. 7, Banjarmasin"),
                ("Budi Rahman", "Satpam", "081367899900", "Jl. Dahlia No. 22, Banjarbaru"),
                ("Sinta Permata", "Staff Kebersihan", "085200112233", "Jl. Pelita Indah No. 45, Martapura"),
                ("Dwi Haryanto", "Manager Villa", "081298765432", "Jl. Anggrek No. 3, Banjarmasin"),
                ("Rina Ayu Lestari", "Resepsionis", "081234567890", "Jl. Mawar No. 12, Banjarbaru"),
            ]
            for r in rows:
                self._exec("INSERT INTO karyawan(nama,jabatan,telp,alamat) VALUES(?,?,?,?)", r)

        if self._count("catering") == 0:
            rows = [
                ("Paket Vegetarian", "Nasi + Tahu Tempe + Sayur + Jus", format_rupiah(40000)),
                ("Paket Premium", "Steak + Salad + Jus Buah", format_rupiah(85000)),
                ("Paket Keluarga", "4 Porsi Nasi + Lauk + Minuman", format_rupiah(180000)),
                ("Paket Spesial", "Nasi + Ikan Bakar + Jus", format_rupiah(50000)),
                ("Paket Hemat", "Nasi + Ayam Goreng + Air Mineral", format_rupiah(35000)),
            ]
            for r in rows:
                self._exec("INSERT INTO catering(nama_paket,deskripsi,harga) VALUES(?,?,?)", r)

        if self._count("member") == 0:
            rows = [
                (5, "2025-10-13", "Tidak Aktif", "Bonus Upgrade Kamar"),
                (4, "2025-10-14", "Aktif", "Diskon 20% untuk 3x Menginap"),
                (3, "2025-10-10", "Aktif", "Diskon 15%"),
                (2, "2025-10-15", "Tidak Aktif", "Bonus 1 Malam"),
                (1, "2025-10-16", "Aktif", "Diskon 10%"),
            ]
            for r in rows:
                self._exec("INSERT INTO member(id_tamu,tanggal_daftar,status,benefit) VALUES(?,?,?,?)", r)

        # reservasi seed
        if self._count("reservasi") == 0:
            seeds = [
                (2, 3, "2026-01-21", "2026-01-31", "Booking"),
                (5, 5, "2024-10-01", "2024-10-03", "Check-Out"),
                (4, 4, "2024-09-25", "2024-09-26", "Booking"),
                (3, 3, "2024-09-20", "2024-09-23", "Booking"),
                (2, 2, "2024-09-15", "2024-09-17", "Check-Out"),
                (1, 1, "2024-09-10", "2024-09-12", "Check-Out"),
            ]
            for id_tamu, id_villa, cin, cout, status in seeds:
                malam = self._calc_malam(cin, cout)
                total = self._calc_total_biaya(id_villa, malam)
                self._exec(
                    "INSERT INTO reservasi(id_tamu,id_villa,checkin,checkout,malam,total_biaya,status) VALUES(?,?,?,?,?,?,?)",
                    (id_tamu, id_villa, cin, cout, str(malam), format_rupiah(total), status)
                )

        # pesanan seed
        if self._count("pesanan") == 0:
            seeds = [
                (2, "2025-09-10", 5, 5),
                (1, "2025-09-15", 4, 4),
                (3, "2025-09-20", 3, 3),
                (1, "2025-09-25", 2, 2),
                (2, "2024-10-01", 1, 1),
            ]
            for jumlah, tgl, id_tamu, id_cat in seeds:
                total = self._calc_total_pesanan(id_cat, int(jumlah))
                self._exec(
                    "INSERT INTO pesanan(jumlah,tanggal_pesanan,total_harga,id_tamu,id_catering) VALUES(?,?,?,?,?)",
                    (str(jumlah), tgl, format_rupiah(total), id_tamu, id_cat)
                )

        # pembayaran seed
        if self._count("pembayaran") == 0:
            seeds = [
                (5, 5, "Transfer", "2024-10-01", "Lunas"),
                (4, 4, "E-Wallet", "2024-09-25", "Lunas"),
                (3, 3, "Cash", "2024-09-20", "DP"),
                (2, 2, "E-Wallet", "2024-09-15", "Lunas"),
                (1, 1, "Transfer", "2024-09-10", "Lunas"),
            ]
            for id_res, id_pes, metode, tgl, status in seeds:
                tot = self._calc_total_pembayaran(id_res, id_pes)
                self._exec(
                    "INSERT INTO pembayaran(id_reservasi,id_pesanan,metode,tanggal,jumlah,status) VALUES(?,?,?,?,?,?)",
                    (id_res, id_pes, metode, tgl, format_rupiah(tot), status)
                )

    # ---- calculators
    def _calc_malam(self, checkin: str, checkout: str) -> int:
        a = iso_to_date(checkin)
        b = iso_to_date(checkout)
        if not a or not b:
            return 0
        d = (b - a).days
        return max(0, d)

    def _villa_harga_int(self, id_villa: int) -> int:
        cur = self._exec("SELECT harga FROM villa WHERE id=?", (id_villa,))
        r = cur.fetchone()
        return parse_rupiah(r["harga"]) if r else 0

    def _catering_harga_int(self, id_catering: int) -> int:
        cur = self._exec("SELECT harga FROM catering WHERE id=?", (id_catering,))
        r = cur.fetchone()
        return parse_rupiah(r["harga"]) if r else 0

    def _reservasi_total_int(self, id_reservasi: int) -> int:
        cur = self._exec("SELECT total_biaya FROM reservasi WHERE id=?", (id_reservasi,))
        r = cur.fetchone()
        return parse_rupiah(r["total_biaya"]) if r else 0

    def _pesanan_total_int(self, id_pesanan: int) -> int:
        cur = self._exec("SELECT total_harga FROM pesanan WHERE id=?", (id_pesanan,))
        r = cur.fetchone()
        return parse_rupiah(r["total_harga"]) if r else 0

    def _calc_total_biaya(self, id_villa: int, malam: int) -> int:
        return self._villa_harga_int(id_villa) * max(0, int(malam))

    def _calc_total_pesanan(self, id_catering: int, jumlah: int) -> int:
        return self._catering_harga_int(id_catering) * max(0, int(jumlah))

    def _calc_total_pembayaran(self, id_reservasi: int, id_pesanan: int) -> int:
        return self._reservasi_total_int(id_reservasi) + self._pesanan_total_int(id_pesanan)

    # ---- status villa (auto)
    def villa_is_booked_today(self, id_villa: int, today: date | None = None) -> bool:
        today = today or date.today()
        cur = self._exec("""
            SELECT checkin, checkout, status
            FROM reservasi
            WHERE id_villa=? AND status='Booking'
        """, (id_villa,))
        for r in cur.fetchall():
            a = iso_to_date(r["checkin"])
            b = iso_to_date(r["checkout"])
            if not a or not b:
                continue
            # aktif hari ini: a <= today < b
            if a <= today < b:
                return True
        return False

    def sync_villa_status(self, id_villa: int):
        cur = self._exec("SELECT status_manual FROM villa WHERE id=?", (id_villa,))
        r = cur.fetchone()
        if not r:
            return
        manual = (r["status_manual"] or "Tersedia").strip()

        if manual.lower() == "tidak tersedia":
            computed = "Tidak Tersedia"
        else:
            computed = "Tidak Tersedia" if self.villa_is_booked_today(id_villa) else "Tersedia"

        self._exec("UPDATE villa SET status=? WHERE id=?", (computed, id_villa))

    def sync_all_villa_statuses(self):
        cur = self._exec("SELECT id FROM villa")
        for r in cur.fetchall():
            self.sync_villa_status(int(r["id"]))

    # ---- overlap check (booking only)
    def has_overlap_booking(self, id_villa: int, checkin: str, checkout: str, exclude_reservasi_id: int | None = None) -> bool:
        new_a = iso_to_date(checkin)
        new_b = iso_to_date(checkout)
        if not new_a or not new_b:
            return False

        sql = """
            SELECT id, checkin, checkout
            FROM reservasi
            WHERE id_villa=? AND status='Booking'
        """
        params = [id_villa]
        if exclude_reservasi_id is not None:
            sql += " AND id<>?"
            params.append(exclude_reservasi_id)

        cur = self._exec(sql, tuple(params))
        for r in cur.fetchall():
            a = iso_to_date(r["checkin"])
            b = iso_to_date(r["checkout"])
            if not a or not b:
                continue
            # overlap jika: new_a < b AND new_b > a
            if new_a < b and new_b > a:
                return True
        return False

    # ---- CRUD base
    def fetch_one(self, table: str, row_id: int):
        cur = self._exec(f"SELECT * FROM {table} WHERE id=?", (row_id,))
        return cur.fetchone()

    def insert(self, table: str, data: dict):
        cols = ",".join(data.keys())
        qs = ",".join(["?"] * len(data))
        cur = self._exec(f"INSERT INTO {table}({cols}) VALUES({qs})", tuple(data.values()))
        return int(cur.lastrowid)

    def update(self, table: str, row_id: int, data: dict):
        set_sql = ",".join([f"{k}=?" for k in data.keys()])
        self._exec(f"UPDATE {table} SET {set_sql} WHERE id=?", tuple(data.values()) + (row_id,))

    def delete(self, table: str, row_id: int):
        self._exec(f"DELETE FROM {table} WHERE id=?", (row_id,))

    # ---- dropdown sources
    def list_tamu_choices(self):
        cur = self._exec("SELECT id, nama FROM tamu ORDER BY id DESC")
        return [(int(r["id"]), f'{r["id"]} - {r["nama"]}') for r in cur.fetchall()]

    def list_villa_choices(self):
        # tampilkan harga + status computed
        cur = self._exec("SELECT id, no_villa, jenis, harga, status FROM villa ORDER BY id DESC")
        out = []
        for r in cur.fetchall():
            out.append((int(r["id"]), f'{r["id"]} - {r["no_villa"]} ({r["jenis"]}) | {r["harga"]} | {r["status"]}'))
        return out

    def list_catering_choices(self):
        cur = self._exec("SELECT id, nama_paket, harga FROM catering ORDER BY id DESC")
        out = []
        for r in cur.fetchall():
            out.append((int(r["id"]), f'{r["id"]} - {r["nama_paket"]} | {r["harga"]}'))
        return out

    def list_reservasi_choices(self):
        cur = self._exec("""
            SELECT r.id, t.nama AS nama_tamu, v.no_villa, r.checkin, r.checkout, r.total_biaya
            FROM reservasi r
            JOIN tamu t ON t.id=r.id_tamu
            JOIN villa v ON v.id=r.id_villa
            ORDER BY r.id DESC
        """)
        out = []
        for r in cur.fetchall():
            out.append((int(r["id"]), f'{r["id"]} - {r["nama_tamu"]} | {r["no_villa"]} | {r["checkin"]}→{r["checkout"]} | {r["total_biaya"]}'))
        return out

    def list_pesanan_choices(self):
        cur = self._exec("""
            SELECT p.id, t.nama AS nama_tamu, c.nama_paket, p.tanggal_pesanan, p.total_harga
            FROM pesanan p
            JOIN tamu t ON t.id=p.id_tamu
            JOIN catering c ON c.id=p.id_catering
            ORDER BY p.id DESC
        """)
        out = []
        for r in cur.fetchall():
            out.append((int(r["id"]), f'{r["id"]} - {r["nama_tamu"]} | {r["nama_paket"]} | {r["tanggal_pesanan"]} | {r["total_harga"]}'))
        return out

    # ---- listing with join
    def list_member_rows(self, q: str = ""):
        q = (q or "").strip()
        params = []
        where = ""
        if q:
            where = "WHERE CAST(m.id AS TEXT) LIKE ? OR CAST(m.id_tamu AS TEXT) LIKE ? OR t.nama LIKE ? OR m.status LIKE ? OR m.benefit LIKE ?"
            params = [f"%{q}%"] * 5
        cur = self._exec(f"""
            SELECT m.id, m.id_tamu, t.nama AS nama_tamu, m.tanggal_daftar, m.status, m.benefit
            FROM member m
            JOIN tamu t ON t.id=m.id_tamu
            {where}
            ORDER BY m.id DESC
        """, tuple(params))
        return [dict(r) for r in cur.fetchall()]

    def list_reservasi_rows(self, q: str = ""):
        q = (q or "").strip()
        params = []
        where = ""
        if q:
            where = "WHERE CAST(r.id AS TEXT) LIKE ? OR t.nama LIKE ? OR v.no_villa LIKE ? OR r.status LIKE ?"
            params = [f"%{q}%"] * 4
        cur = self._exec(f"""
            SELECT r.id, r.id_tamu, t.nama AS nama_tamu, r.id_villa, v.no_villa,
                   r.checkin, r.checkout, r.malam, r.total_biaya, r.status
            FROM reservasi r
            JOIN tamu t ON t.id=r.id_tamu
            JOIN villa v ON v.id=r.id_villa
            {where}
            ORDER BY r.id DESC
        """, tuple(params))
        return [dict(r) for r in cur.fetchall()]

    def list_pesanan_rows(self, q: str = ""):
        q = (q or "").strip()
        params = []
        where = ""
        if q:
            where = "WHERE CAST(p.id AS TEXT) LIKE ? OR t.nama LIKE ? OR c.nama_paket LIKE ? OR p.tanggal_pesanan LIKE ?"
            params = [f"%{q}%"] * 4
        cur = self._exec(f"""
            SELECT p.id, p.jumlah, p.tanggal_pesanan, p.total_harga,
                   p.id_tamu, t.nama AS nama_tamu,
                   p.id_catering, c.nama_paket
            FROM pesanan p
            JOIN tamu t ON t.id=p.id_tamu
            JOIN catering c ON c.id=p.id_catering
            {where}
            ORDER BY p.id DESC
        """, tuple(params))
        return [dict(r) for r in cur.fetchall()]

    def list_pembayaran_rows(self, q: str = ""):
        q = (q or "").strip()
        params = []
        where = ""
        if q:
            where = "WHERE CAST(b.id AS TEXT) LIKE ? OR CAST(b.id_reservasi AS TEXT) LIKE ? OR CAST(b.id_pesanan AS TEXT) LIKE ? OR b.metode LIKE ? OR b.status LIKE ?"
            params = [f"%{q}%"] * 5
        cur = self._exec(f"""
            SELECT b.id, b.id_reservasi, b.id_pesanan, b.metode, b.tanggal, b.jumlah, b.status
            FROM pembayaran b
            {where}
            ORDER BY b.id DESC
        """, tuple(params))
        return [dict(r) for r in cur.fetchall()]

    # ---- listing simple
    def list_simple_rows(self, table: str, fields: list[str], q: str = ""):
        q = (q or "").strip()
        params = []
        where = ""
        if q:
            parts = []
            for f in fields:
                parts.append(f"{f} LIKE ?")
                params.append(f"%{q}%")
            parts.append("CAST(id AS TEXT) LIKE ?")
            params.append(f"%{q}%")
            where = "WHERE " + " OR ".join(parts)

        cur = self._exec(f"SELECT * FROM {table} {where} ORDER BY id DESC", tuple(params))
        return [dict(r) for r in cur.fetchall()]


# ============================================================
# UI Helpers
# ============================================================

class CardFrame(QFrame):
    def __init__(self, object_name: str = ""):
        super().__init__()
        self.setObjectName(object_name)
        self.setProperty("class", "card")
        self.setFrameShape(QFrame.NoFrame)

class PillLabel(QLabel):
    def __init__(self, text: str, kind: str):
        super().__init__(text)
        self.setAlignment(Qt.AlignCenter)
        self.setProperty("pill", kind)
        self.setMinimumWidth(120)
        self.setMaximumHeight(28)

def status_kind(text: str) -> str:
    t = (text or "").strip().lower()
    if t in {"tersedia", "aktif", "lunas"}:
        return "success"
    if t in {"booking"}:
        return "success"
    return "danger"

def make_action_cell(on_edit, on_delete):
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(8)
    lay.setAlignment(Qt.AlignCenter)

    btn_edit = QPushButton("Edit")
    btn_edit.setProperty("action", "edit")
    btn_edit.setCursor(Qt.PointingHandCursor)
    btn_edit.clicked.connect(on_edit)

    btn_del = QPushButton("Hapus")
    btn_del.setProperty("action", "delete")
    btn_del.setCursor(Qt.PointingHandCursor)
    btn_del.clicked.connect(on_delete)

    lay.addWidget(btn_edit)
    lay.addWidget(btn_del)
    return w

@dataclass
class NavItem:
    key: str
    title: str

from typing import Optional, List, Callable

@dataclass
class Field:
    name: str
    label: str
    ftype: str = "text"              # text | longtext | date | choice | fk
    choices: Optional[List[str]] = None
    fk_provider: Optional[Callable] = None
    readonly: bool = False



# ============================================================
# Dialogs
# ============================================================

class BaseDialog(QDialog):
    def values(self) -> dict:
        return {}

class SimpleRecordDialog(BaseDialog):
    def __init__(self, title: str, fields: list[Field], initial: dict | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.fields = fields
        self.inputs = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)
        outer.setSpacing(12)

        card = CardFrame()
        fl = QFormLayout(card)
        fl.setContentsMargins(18, 16, 18, 16)
        fl.setSpacing(10)

        initial = initial or {}

        for f in fields:
            if f.ftype == "longtext":
                w = QTextEdit()
                w.setFixedHeight(90)
                w.setPlainText(str(initial.get(f.name, "")))
            elif f.ftype == "choice":
                w = QComboBox()
                for ch in (f.choices or []):
                    w.addItem(ch)
                cur = str(initial.get(f.name, ""))
                if cur:
                    idx = w.findText(cur)
                    if idx >= 0:
                        w.setCurrentIndex(idx)
            elif f.ftype == "fk":
                w = QComboBox()
                pairs = f.fk_provider() if f.fk_provider else []
                for val, label in pairs:
                    w.addItem(label, val)
                cur_val = initial.get(f.name, None)
                if cur_val is not None:
                    try:
                        cur_int = int(cur_val)
                        for i in range(w.count()):
                            if int(w.itemData(i)) == cur_int:
                                w.setCurrentIndex(i)
                                break
                    except Exception:
                        pass
            elif f.ftype == "date":
                w = QDateEdit()
                w.setCalendarPopup(True)
                w.setDisplayFormat("yyyy-MM-dd")
                raw = str(initial.get(f.name, ""))
                if raw:
                    try:
                        y, m, d = [int(x) for x in raw.split("-")]
                        w.setDate(QDate(y, m, d))
                    except Exception:
                        w.setDate(QDate.currentDate())
                else:
                    w.setDate(QDate.currentDate())
            else:
                w = QLineEdit()
                w.setText(str(initial.get(f.name, "")))

            if isinstance(w, (QLineEdit, QTextEdit)) and f.readonly:
                w.setReadOnly(True)

            self.inputs[f.name] = w
            fl.addRow(f.label, w)

        outer.addWidget(card)

        btnrow = QHBoxLayout()
        btnrow.addStretch(1)
        self.btnCancel = QPushButton("Batal")
        self.btnCancel.setProperty("class", "soft")
        self.btnOk = QPushButton("Simpan")
        self.btnOk.setProperty("class", "primary")
        btnrow.addWidget(self.btnCancel)
        btnrow.addWidget(self.btnOk)
        outer.addLayout(btnrow)

        self.btnCancel.clicked.connect(self.reject)
        self.btnOk.clicked.connect(self.accept)

    def values(self) -> dict:
        out = {}
        for f in self.fields:
            w = self.inputs[f.name]
            if f.ftype == "longtext":
                out[f.name] = w.toPlainText().strip()
            elif f.ftype == "choice":
                out[f.name] = w.currentText().strip()
            elif f.ftype == "fk":
                out[f.name] = int(w.currentData())
            elif f.ftype == "date":
                out[f.name] = w.date().toString("yyyy-MM-dd")
            else:
                out[f.name] = w.text().strip()
        return out


class ReservasiDialog(BaseDialog):
    """Auto malam + total, plus overlap check booking"""
    def __init__(self, db: DB, title: str, initial: dict | None = None, reservasi_id: int | None = None, parent=None):
        super().__init__(parent)
        self.db = db
        self.reservasi_id = reservasi_id
        self.setWindowTitle(title)
        self.setModal(True)
        initial = initial or {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)
        outer.setSpacing(12)

        card = CardFrame()
        fl = QFormLayout(card)
        fl.setContentsMargins(18, 16, 18, 16)
        fl.setSpacing(10)

        self.cmbTamu = QComboBox()
        for val, label in self.db.list_tamu_choices():
            self.cmbTamu.addItem(label, val)

        self.cmbVilla = QComboBox()
        for val, label in self.db.list_villa_choices():
            self.cmbVilla.addItem(label, val)

        self.dtCheckin = QDateEdit()
        self.dtCheckin.setCalendarPopup(True)
        self.dtCheckin.setDisplayFormat("yyyy-MM-dd")

        self.dtCheckout = QDateEdit()
        self.dtCheckout.setCalendarPopup(True)
        self.dtCheckout.setDisplayFormat("yyyy-MM-dd")

        self.txtMalam = QLineEdit()
        self.txtMalam.setReadOnly(True)

        self.txtTotal = QLineEdit()
        self.txtTotal.setReadOnly(True)

        self.cmbStatus = QComboBox()
        self.cmbStatus.addItems(["Booking", "Check-Out"])

        # initial fk
        if initial.get("id_tamu") is not None:
            cur = int(initial["id_tamu"])
            for i in range(self.cmbTamu.count()):
                if int(self.cmbTamu.itemData(i)) == cur:
                    self.cmbTamu.setCurrentIndex(i)
                    break

        if initial.get("id_villa") is not None:
            cur = int(initial["id_villa"])
            for i in range(self.cmbVilla.count()):
                if int(self.cmbVilla.itemData(i)) == cur:
                    self.cmbVilla.setCurrentIndex(i)
                    break

        def set_date_edit(de: QDateEdit, raw: str):
            try:
                y, m, d = [int(x) for x in raw.split("-")]
                de.setDate(QDate(y, m, d))
            except Exception:
                de.setDate(QDate.currentDate())

        set_date_edit(self.dtCheckin, str(initial.get("checkin", "")) or QDate.currentDate().toString("yyyy-MM-dd"))
        set_date_edit(self.dtCheckout, str(initial.get("checkout", "")) or QDate.currentDate().addDays(1).toString("yyyy-MM-dd"))

        st = str(initial.get("status", "Booking"))
        idx = self.cmbStatus.findText(st)
        if idx >= 0:
            self.cmbStatus.setCurrentIndex(idx)

        fl.addRow("Tamu", self.cmbTamu)
        fl.addRow("Villa", self.cmbVilla)
        fl.addRow("Check-in", self.dtCheckin)
        fl.addRow("Check-out", self.dtCheckout)
        fl.addRow("Malam (auto)", self.txtMalam)
        fl.addRow("Total Biaya (auto)", self.txtTotal)
        fl.addRow("Status", self.cmbStatus)

        outer.addWidget(card)

        btnrow = QHBoxLayout()
        btnrow.addStretch(1)
        self.btnCancel = QPushButton("Batal")
        self.btnCancel.setProperty("class", "soft")
        self.btnOk = QPushButton("Simpan")
        self.btnOk.setProperty("class", "primary")
        btnrow.addWidget(self.btnCancel)
        btnrow.addWidget(self.btnOk)
        outer.addLayout(btnrow)

        self.btnCancel.clicked.connect(self.reject)
        self.btnOk.clicked.connect(self._accept_with_validation)

        self.dtCheckin.dateChanged.connect(self.recalc)
        self.dtCheckout.dateChanged.connect(self.recalc)
        self.cmbVilla.currentIndexChanged.connect(self.recalc)

        self.recalc()

    def recalc(self):
        m = nights_between(self.dtCheckin.date(), self.dtCheckout.date())
        if m < 0:
            m = 0
        id_villa = int(self.cmbVilla.currentData())
        total = self.db._calc_total_biaya(id_villa, m)
        self.txtMalam.setText(str(m))
        self.txtTotal.setText(format_rupiah(total))

    def _accept_with_validation(self):
        m = int(self.txtMalam.text() or "0")
        if m <= 0:
            QMessageBox.warning(self, "Oops", "Check-out harus setelah Check-in (minimal 1 malam).")
            return

        status = self.cmbStatus.currentText().strip()
        id_villa = int(self.cmbVilla.currentData())
        checkin = self.dtCheckin.date().toString("yyyy-MM-dd")
        checkout = self.dtCheckout.date().toString("yyyy-MM-dd")

        # OVERLAP CHECK cuma untuk Booking
        if status == "Booking":
            if self.db.has_overlap_booking(id_villa, checkin, checkout, exclude_reservasi_id=self.reservasi_id):
                QMessageBox.warning(
                    self, "Tanggaldonya tabrakan 😭",
                    "Villa ini sudah ada reservasi Booking di rentang tanggal tersebut.\n"
                    "Silakan pilih tanggal lain atau villa lain."
                )
                return

        self.accept()

    def values(self) -> dict:
        id_tamu = int(self.cmbTamu.currentData())
        id_villa = int(self.cmbVilla.currentData())
        checkin = self.dtCheckin.date().toString("yyyy-MM-dd")
        checkout = self.dtCheckout.date().toString("yyyy-MM-dd")
        malam = self.txtMalam.text().strip()
        total_biaya = self.txtTotal.text().strip()
        status = self.cmbStatus.currentText().strip()
        return {
            "id_tamu": id_tamu,
            "id_villa": id_villa,
            "checkin": checkin,
            "checkout": checkout,
            "malam": malam,
            "total_biaya": total_biaya,
            "status": status,
        }


class PesananDialog(BaseDialog):
    def __init__(self, db: DB, title: str, initial: dict | None = None, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle(title)
        self.setModal(True)
        initial = initial or {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)
        outer.setSpacing(12)

        card = CardFrame()
        fl = QFormLayout(card)
        fl.setContentsMargins(18, 16, 18, 16)
        fl.setSpacing(10)

        self.txtJumlah = QLineEdit(str(initial.get("jumlah", "")))

        self.dtTanggal = QDateEdit()
        self.dtTanggal.setCalendarPopup(True)
        self.dtTanggal.setDisplayFormat("yyyy-MM-dd")
        raw = str(initial.get("tanggal_pesanan", ""))
        if raw:
            try:
                y, m, d = [int(x) for x in raw.split("-")]
                self.dtTanggal.setDate(QDate(y, m, d))
            except Exception:
                self.dtTanggal.setDate(QDate.currentDate())
        else:
            self.dtTanggal.setDate(QDate.currentDate())

        self.cmbTamu = QComboBox()
        for val, label in self.db.list_tamu_choices():
            self.cmbTamu.addItem(label, val)

        self.cmbCatering = QComboBox()
        for val, label in self.db.list_catering_choices():
            self.cmbCatering.addItem(label, val)

        if initial.get("id_tamu") is not None:
            cur = int(initial["id_tamu"])
            for i in range(self.cmbTamu.count()):
                if int(self.cmbTamu.itemData(i)) == cur:
                    self.cmbTamu.setCurrentIndex(i)
                    break

        if initial.get("id_catering") is not None:
            cur = int(initial["id_catering"])
            for i in range(self.cmbCatering.count()):
                if int(self.cmbCatering.itemData(i)) == cur:
                    self.cmbCatering.setCurrentIndex(i)
                    break

        self.txtTotal = QLineEdit(str(initial.get("total_harga", "")))
        self.txtTotal.setReadOnly(True)

        fl.addRow("Jumlah", self.txtJumlah)
        fl.addRow("Tanggal Pesanan", self.dtTanggal)
        fl.addRow("Tamu", self.cmbTamu)
        fl.addRow("Catering", self.cmbCatering)
        fl.addRow("Total Harga (auto)", self.txtTotal)

        outer.addWidget(card)

        btnrow = QHBoxLayout()
        btnrow.addStretch(1)
        self.btnCancel = QPushButton("Batal")
        self.btnCancel.setProperty("class", "soft")
        self.btnOk = QPushButton("Simpan")
        self.btnOk.setProperty("class", "primary")
        btnrow.addWidget(self.btnCancel)
        btnrow.addWidget(self.btnOk)
        outer.addLayout(btnrow)

        self.btnCancel.clicked.connect(self.reject)
        self.btnOk.clicked.connect(self._accept_with_validation)

        self.txtJumlah.textChanged.connect(self.recalc)
        self.cmbCatering.currentIndexChanged.connect(self.recalc)
        self.recalc()

    def recalc(self):
        try:
            jumlah = int("".join(ch for ch in self.txtJumlah.text() if ch.isdigit()) or "0")
        except Exception:
            jumlah = 0
        id_cat = int(self.cmbCatering.currentData())
        total = self.db._calc_total_pesanan(id_cat, jumlah)
        self.txtTotal.setText(format_rupiah(total))

    def _accept_with_validation(self):
        try:
            jumlah = int("".join(ch for ch in self.txtJumlah.text() if ch.isdigit()) or "0")
        except Exception:
            jumlah = 0
        if jumlah <= 0:
            QMessageBox.warning(self, "Oops", "Jumlah harus angka dan minimal 1.")
            return
        self.accept()

    def values(self) -> dict:
        try:
            jumlah = int("".join(ch for ch in self.txtJumlah.text() if ch.isdigit()) or "0")
        except Exception:
            jumlah = 0
        return {
            "jumlah": str(jumlah),
            "tanggal_pesanan": self.dtTanggal.date().toString("yyyy-MM-dd"),
            "total_harga": self.txtTotal.text().strip(),
            "id_tamu": int(self.cmbTamu.currentData()),
            "id_catering": int(self.cmbCatering.currentData()),
        }


class PembayaranDialog(BaseDialog):
    def __init__(self, db: DB, title: str, initial: dict | None = None, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle(title)
        self.setModal(True)
        initial = initial or {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 18, 18, 18)
        outer.setSpacing(12)

        card = CardFrame()
        fl = QFormLayout(card)
        fl.setContentsMargins(18, 16, 18, 16)
        fl.setSpacing(10)

        self.cmbReservasi = QComboBox()
        for val, label in self.db.list_reservasi_choices():
            self.cmbReservasi.addItem(label, val)

        self.cmbPesanan = QComboBox()
        for val, label in self.db.list_pesanan_choices():
            self.cmbPesanan.addItem(label, val)

        self.txtMetode = QLineEdit(str(initial.get("metode", "")))

        self.dtTanggal = QDateEdit()
        self.dtTanggal.setCalendarPopup(True)
        self.dtTanggal.setDisplayFormat("yyyy-MM-dd")
        raw = str(initial.get("tanggal", ""))
        if raw:
            try:
                y, m, d = [int(x) for x in raw.split("-")]
                self.dtTanggal.setDate(QDate(y, m, d))
            except Exception:
                self.dtTanggal.setDate(QDate.currentDate())
        else:
            self.dtTanggal.setDate(QDate.currentDate())

        self.txtJumlah = QLineEdit(str(initial.get("jumlah", "")))

        self.cmbStatus = QComboBox()
        self.cmbStatus.addItems(["Lunas", "DP"])
        st = str(initial.get("status", "Lunas"))
        idx = self.cmbStatus.findText(st)
        if idx >= 0:
            self.cmbStatus.setCurrentIndex(idx)

        if initial.get("id_reservasi") is not None:
            cur = int(initial["id_reservasi"])
            for i in range(self.cmbReservasi.count()):
                if int(self.cmbReservasi.itemData(i)) == cur:
                    self.cmbReservasi.setCurrentIndex(i)
                    break

        if initial.get("id_pesanan") is not None:
            cur = int(initial["id_pesanan"])
            for i in range(self.cmbPesanan.count()):
                if int(self.cmbPesanan.itemData(i)) == cur:
                    self.cmbPesanan.setCurrentIndex(i)
                    break

        fl.addRow("Reservasi", self.cmbReservasi)
        fl.addRow("Pesanan", self.cmbPesanan)
        fl.addRow("Metode", self.txtMetode)
        fl.addRow("Tanggal", self.dtTanggal)
        fl.addRow("Jumlah (auto, bisa edit)", self.txtJumlah)
        fl.addRow("Status", self.cmbStatus)

        outer.addWidget(card)

        btnrow = QHBoxLayout()
        btnrow.addStretch(1)
        self.btnCancel = QPushButton("Batal")
        self.btnCancel.setProperty("class", "soft")
        self.btnOk = QPushButton("Simpan")
        self.btnOk.setProperty("class", "primary")
        btnrow.addWidget(self.btnCancel)
        btnrow.addWidget(self.btnOk)
        outer.addLayout(btnrow)

        self.btnCancel.clicked.connect(self.reject)
        self.btnOk.clicked.connect(self._accept_with_validation)

        self.cmbReservasi.currentIndexChanged.connect(self.recalc)
        self.cmbPesanan.currentIndexChanged.connect(self.recalc)

        if not str(initial.get("jumlah", "")).strip():
            self.recalc()

    def recalc(self):
        id_res = int(self.cmbReservasi.currentData())
        id_pes = int(self.cmbPesanan.currentData())
        total = self.db._calc_total_pembayaran(id_res, id_pes)
        self.txtJumlah.setText(format_rupiah(total))

    def _accept_with_validation(self):
        if not self.txtMetode.text().strip():
            QMessageBox.warning(self, "Oops", "Metode wajib diisi.")
            return
        j = parse_rupiah(self.txtJumlah.text())
        if j <= 0:
            QMessageBox.warning(self, "Oops", "Jumlah pembayaran harus > 0.")
            return
        self.txtJumlah.setText(format_rupiah(j))
        self.accept()

    def values(self) -> dict:
        return {
            "id_reservasi": int(self.cmbReservasi.currentData()),
            "id_pesanan": int(self.cmbPesanan.currentData()),
            "metode": self.txtMetode.text().strip(),
            "tanggal": self.dtTanggal.date().toString("yyyy-MM-dd"),
            "jumlah": format_rupiah(parse_rupiah(self.txtJumlah.text())),
            "status": self.cmbStatus.currentText().strip(),
        }


# ============================================================
# Pages
# ============================================================

class LoginPage(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("pageLogin")

        root = QVBoxLayout(self)
        root.setContentsMargins(40, 40, 40, 40)
        root.addStretch(1)

        card = CardFrame("loginCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(28, 24, 28, 24)
        card_layout.setSpacing(12)

        title = QLabel("Login 💗")
        title.setObjectName("lblLoginTitle")

        subtitle = QLabel("Masuk dulu yaa biar bisa kelola villa.")
        subtitle.setObjectName("lblLoginSubtitle")

        lbl_email = QLabel("Email")
        lbl_email.setProperty("class", "fieldLabel")
        self.txtEmail = QLineEdit()
        self.txtEmail.setObjectName("txtEmail")
        self.txtEmail.setPlaceholderText("Email kamu")

        lbl_pass = QLabel("Password")
        lbl_pass.setProperty("class", "fieldLabel")
        self.txtPassword = QLineEdit()
        self.txtPassword.setObjectName("txtPassword")
        self.txtPassword.setEchoMode(QLineEdit.Password)
        self.txtPassword.setPlaceholderText("Password")

        self.btnLogin = QPushButton("Login")
        self.btnLogin.setObjectName("btnLogin")
        self.btnLogin.setProperty("class", "primary")

        footer = QLabel('Belum punya akun? <a href="#">Register</a>')
        footer.setObjectName("lblRegister")
        footer.setTextFormat(Qt.RichText)
        footer.setTextInteractionFlags(Qt.TextBrowserInteraction)
        footer.setOpenExternalLinks(False)

        card_layout.addWidget(title)
        card_layout.addWidget(subtitle)
        card_layout.addSpacing(6)
        card_layout.addWidget(lbl_email)
        card_layout.addWidget(self.txtEmail)
        card_layout.addWidget(lbl_pass)
        card_layout.addWidget(self.txtPassword)
        card_layout.addWidget(self.btnLogin)
        card_layout.addWidget(footer)

        card.setMaximumWidth(520)
        card.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)

        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(card)
        row.addStretch(1)

        root.addLayout(row)
        root.addStretch(2)


class DashboardPage(QWidget):
    def __init__(self, db: DB):
        super().__init__()
        self.db = db
        self.setObjectName("pageDashboard")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(14)

        self.cards_row = QHBoxLayout()
        self.cards_row.setSpacing(14)

        self.cardTotalVilla = self._metric_card("Total Villa", "0")
        self.cardVillaTersedia = self._metric_card("Villa Tersedia (Hari Ini)", "0")
        self.cardVillaTidak = self._metric_card("Villa Tidak Tersedia (Hari Ini)", "0")
        self.cardTotalTamu = self._metric_card("Total Tamu", "0")
        self.cardReservasi = self._metric_card("Reservasi Bulan Ini", "0")
        self.cardIncome = self._metric_card("Income Bulan Ini", "Rp 0")

        for c in [
            self.cardTotalVilla, self.cardVillaTersedia, self.cardVillaTidak,
            self.cardTotalTamu, self.cardReservasi, self.cardIncome
        ]:
            self.cards_row.addWidget(c)

        outer.addLayout(self.cards_row)

        alert = CardFrame("alertCard")
        alert.setProperty("class", "alert")
        al = QHBoxLayout(alert)
        al.setContentsMargins(18, 12, 18, 12)
        self.lblAlert = QLabel("Ada 0 pembayaran yang belum lunas / masih DP.")
        self.lblAlert.setProperty("class", "alertText")
        al.addWidget(self.lblAlert)
        outer.addWidget(alert)

        chart = CardFrame("chartCard")
        cl = QVBoxLayout(chart)
        cl.setContentsMargins(18, 16, 18, 16)
        cl.setSpacing(10)

        h2 = QLabel("Grafik Income 6 Bulan Terakhir")
        h2.setProperty("class", "sectionTitle")
        cl.addWidget(h2)

        placeholder = QLabel("Chart placeholder (opsional: QtCharts / Matplotlib)")
        placeholder.setAlignment(Qt.AlignCenter)
        placeholder.setMinimumHeight(280)
        placeholder.setProperty("class", "chartPlaceholder")
        cl.addWidget(placeholder)

        outer.addWidget(chart)
        outer.addStretch(1)

        self.refresh_cards()

    def _metric_card(self, title: str, value: str) -> QWidget:
        w = CardFrame()
        w.setProperty("class", "metricCard")
        l = QVBoxLayout(w)
        l.setContentsMargins(16, 14, 16, 14)
        l.setSpacing(6)

        t = QLabel(title)
        t.setProperty("class", "metricTitle")
        v = QLabel(value)
        v.setProperty("class", "metricValue")

        l.addWidget(t)
        l.addWidget(v)
        l.addStretch(1)

        w.setMinimumWidth(200)
        w.setMaximumHeight(110)
        w._value_label = v  # type: ignore
        return w

    def refresh_cards(self):
        self.db.sync_all_villa_statuses()

        villa = self.db._exec("SELECT status FROM villa").fetchall()
        tamu = self.db._exec("SELECT id FROM tamu").fetchall()
        reservasi = self.db._exec("SELECT checkin FROM reservasi").fetchall()
        pembayaran = self.db._exec("SELECT status, jumlah, tanggal FROM pembayaran").fetchall()

        total_villa = len(villa)
        tersedia = sum(1 for r in villa if (r["status"] or "").lower() == "tersedia")
        tidak = total_villa - tersedia
        total_tamu = len(tamu)

        now = datetime.now()
        rb = 0
        for r in reservasi:
            ck = (r["checkin"] or "")
            if len(ck) >= 7 and ck[:7] == now.strftime("%Y-%m"):
                rb += 1

        dp_count = sum(1 for p in pembayaran if (p["status"] or "").lower() == "dp")

        income = 0
        for p in pembayaran:
            if (p["status"] or "").lower() != "lunas":
                continue
            tgl = str(p["tanggal"] or "")
            if len(tgl) >= 7 and tgl[:7] == now.strftime("%Y-%m"):
                income += parse_rupiah(p["jumlah"])

        self.cardTotalVilla._value_label.setText(str(total_villa))  # type: ignore
        self.cardVillaTersedia._value_label.setText(str(tersedia))  # type: ignore
        self.cardVillaTidak._value_label.setText(str(tidak))        # type: ignore
        self.cardTotalTamu._value_label.setText(str(total_tamu))    # type: ignore
        self.cardReservasi._value_label.setText(str(rb))            # type: ignore
        self.cardIncome._value_label.setText(format_rupiah(income)) # type: ignore
        self.lblAlert.setText(f"Ada {dp_count} pembayaran yang belum lunas / masih DP.")


@dataclass
class ColumnDef:
    header: str
    kind: str            # no | id | field | status | aksi
    key: str | None = None


class CrudPage(QWidget):
    def __init__(
        self,
        db: DB,
        title: str,
        table_name: str,
        columns: list[ColumnDef],
        fetcher: callable,
        dialog_factory: callable,
        saver: callable,
        deleter: callable,
        add_button_text: str = "+ Tambah",
        has_search: bool = True
    ):
        super().__init__()
        self.db = db
        self.title = title
        self.table_name = table_name
        self.columns = columns
        self.fetcher = fetcher
        self.dialog_factory = dialog_factory
        self.saver = saver
        self.deleter = deleter
        self.has_search = has_search

        self.setObjectName(f"page_{title.replace(' ', '')}")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(14)

        header_card = CardFrame("contentHeaderCard")
        hl = QHBoxLayout(header_card)
        hl.setContentsMargins(18, 16, 18, 16)
        hl.setSpacing(12)

        lbl = QLabel(title)
        lbl.setProperty("class", "pageTitle")
        hl.addWidget(lbl)
        hl.addStretch(1)

        if has_search:
            self.txtSearch = QLineEdit()
            self.txtSearch.setPlaceholderText("Cari ...")
            self.txtSearch.setFixedWidth(360)
            hl.addWidget(self.txtSearch)

            self.btnCari = QPushButton("Cari")
            self.btnCari.setProperty("class", "soft")
            hl.addWidget(self.btnCari)

            self.btnCari.clicked.connect(self.refresh)
            self.txtSearch.textChanged.connect(lambda _: self.refresh())

        self.btnAdd = QPushButton(add_button_text)
        self.btnAdd.setProperty("class", "primary")
        hl.addWidget(self.btnAdd)
        self.btnAdd.clicked.connect(self.add_record)

        outer.addWidget(header_card)

        table_card = CardFrame("tableCard")
        tl = QVBoxLayout(table_card)
        tl.setContentsMargins(0, 0, 0, 0)

        self.table = QTableWidget(0, len(columns))
        self.table.setHorizontalHeaderLabels([c.header for c in columns])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(52)

        tl.addWidget(self.table)
        outer.addWidget(table_card)
        outer.addStretch(1)

        self.refresh()

    def _q(self) -> str:
        if self.has_search and hasattr(self, "txtSearch"):
            return self.txtSearch.text().strip()
        return ""

    def refresh(self):
        # sync status sebelum render data villa biar real-time
        if self.table_name == "villa":
            self.db.sync_all_villa_statuses()

        rows = self.fetcher(self._q())
        self.table.setRowCount(len(rows))

        for r_idx, row in enumerate(rows):
            for c_idx, col in enumerate(self.columns):
                if col.kind == "no":
                    it = QTableWidgetItem(str(r_idx + 1))
                    it.setTextAlignment(Qt.AlignVCenter | Qt.AlignLeft)
                    self.table.setItem(r_idx, c_idx, it)
                elif col.kind == "id":
                    it = QTableWidgetItem(str(row["id"]))
                    it.setTextAlignment(Qt.AlignVCenter | Qt.AlignLeft)
                    self.table.setItem(r_idx, c_idx, it)
                elif col.kind == "status":
                    val = str(row.get(col.key or "status", ""))
                    self.table.setCellWidget(r_idx, c_idx, PillLabel(val, status_kind(val)))
                elif col.kind == "aksi":
                    rid = int(row["id"])

                    def _edit(_=False, _rid=rid):
                        self.edit_record(_rid)

                    def _del(_=False, _rid=rid):
                        self.delete_record(_rid)

                    self.table.setCellWidget(r_idx, c_idx, make_action_cell(_edit, _del))
                else:
                    val = str(row.get(col.key or "", ""))
                    it = QTableWidgetItem(val)
                    it.setTextAlignment(Qt.AlignVCenter | Qt.AlignLeft)
                    self.table.setItem(r_idx, c_idx, it)

        self.table.resizeRowsToContents()

    def add_record(self):
        dlg = self.dialog_factory(None)
        if dlg.exec() != QDialog.Accepted:
            return
        data = dlg.values()
        self.saver(False, None, data)
        self.refresh()
        self._notify_dashboard()

    def edit_record(self, row_id: int):
        row = self.db.fetch_one(self.table_name, row_id)
        if not row:
            QMessageBox.warning(self, "Oops", "Data tidak ditemukan.")
            return
        initial = dict(row)
        dlg = self.dialog_factory(initial, row_id)
        if dlg.exec() != QDialog.Accepted:
            return
        data = dlg.values()
        self.saver(True, row_id, data, initial=initial)
        self.refresh()
        self._notify_dashboard()

    def delete_record(self, row_id: int):
        msg = QMessageBox.question(
            self, "Konfirmasi",
            f"Yakin mau hapus data ini?\n(ID: {row_id})",
            QMessageBox.Yes | QMessageBox.No
        )
        if msg != QMessageBox.Yes:
            return
        self.deleter(row_id)
        self.refresh()
        self._notify_dashboard()

    def _notify_dashboard(self):
        p = self.parent()
        while p is not None:
            if hasattr(p, "refresh_dashboard_cards"):
                p.refresh_dashboard_cards()
                break
            p = p.parent()


# ============================================================
# Main App (sidebar + header + pages)
# ============================================================

class MainApp(QWidget):
    def __init__(self, db: DB):
        super().__init__()
        self.db = db
        self.setObjectName("pageMain")

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Sidebar
        self.sidebar = QFrame()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setProperty("class", "sidebar")
        self.sidebar.setFixedWidth(260)

        sb = QVBoxLayout(self.sidebar)
        sb.setContentsMargins(18, 18, 18, 18)
        sb.setSpacing(10)

        brand = QLabel("Villa Manager")
        brand.setObjectName("lblBrand")
        brand.setProperty("class", "brand")
        sb.addWidget(brand)
        sb.addSpacing(6)

        self.nav_buttons: dict[str, QPushButton] = {}

        nav = [
            NavItem("dashboard", "Dashboard"),
            NavItem("villa", "Data Villa"),
            NavItem("tamu", "Data Tamu"),
            NavItem("karyawan", "Data Karyawan"),
            NavItem("catering", "Data Catering"),
            NavItem("member", "Data Member"),
            NavItem("pembayaran", "Data Pembayaran"),
            NavItem("pesanan", "Pesanan Catering"),
            NavItem("reservasi", "Data Reservasi"),
        ]

        for item in nav:
            btn = QPushButton(item.title)
            btn.setObjectName(f"nav_{item.key}")
            btn.setProperty("class", "nav")
            btn.setCursor(Qt.PointingHandCursor)
            btn.clicked.connect(lambda _, k=item.key: self.set_page(k))
            sb.addWidget(btn)
            self.nav_buttons[item.key] = btn

        sb.addStretch(1)

        # Content
        content_wrap = QVBoxLayout()
        content_wrap.setContentsMargins(22, 18, 22, 18)
        content_wrap.setSpacing(14)

        header = CardFrame("topHeader")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(18, 14, 18, 14)
        hl.setSpacing(12)

        left_greet = QLabel("Selamat Pagi, Admin!\nHave a great day! 🌷")
        left_greet.setProperty("class", "greeting")
        hl.addWidget(left_greet)

        self.lblClock = QLabel("00:00:00")
        self.lblClock.setObjectName("lblClock")
        self.lblClock.setProperty("class", "clock")
        self.lblClock.setAlignment(Qt.AlignCenter)

        self.lblDate = QLabel("Kamis, 22 Jan 2026")
        self.lblDate.setObjectName("lblDate")
        self.lblDate.setProperty("class", "date")
        self.lblDate.setAlignment(Qt.AlignCenter)

        self.btnLogout = QPushButton("Logout")
        self.btnLogout.setObjectName("btnLogout")
        self.btnLogout.setProperty("class", "soft")

        hl.addStretch(1)
        clock_wrapper = QWidget()
        clock_layout = QVBoxLayout(clock_wrapper)
        clock_layout.setContentsMargins(0, 0, 0, 0)
        clock_layout.setSpacing(0)
        clock_layout.setAlignment(Qt.AlignCenter)
        clock_layout.addWidget(self.lblClock, alignment=Qt.AlignCenter)
        clock_layout.addWidget(self.lblDate, alignment=Qt.AlignCenter)
        hl.addWidget(clock_wrapper)
        hl.addStretch(1)
        hl.addWidget(self.btnLogout)

        content_wrap.addWidget(header)

        self.stack = QStackedWidget()
        self.stack.setObjectName("stackPages")

        self.page_dashboard = DashboardPage(self.db)

        # =========================
        # VILLA (status manual maintenance, status auto hari ini)
        # =========================
        villa_fields = [
            Field("no_villa", "No Villa"),
            Field("jenis", "Jenis"),
            Field("harga", "Harga (angka/Rp)"),
            Field("fasilitas", "Fasilitas", ftype="longtext"),
            Field("status_manual", "Status Maintenance (manual)", ftype="choice", choices=["Tersedia", "Tidak Tersedia"]),
        ]

        def villa_dialog(initial, _rid=None):
            return SimpleRecordDialog("Data Villa", villa_fields, initial=initial, parent=self)

        def villa_saver(is_edit, rid, data, initial=None):
            data["harga"] = format_rupiah(parse_rupiah(data.get("harga", "")))
            # computed status akan di-sync setelah simpan
            if not data.get("status_manual"):
                data["status_manual"] = "Tersedia"

            # set placeholder status dulu, nanti sync
            if is_edit:
                self.db.update("villa", rid, {
                    "no_villa": data["no_villa"],
                    "jenis": data["jenis"],
                    "harga": data["harga"],
                    "fasilitas": data["fasilitas"],
                    "status_manual": data["status_manual"],
                })
                self.db.sync_villa_status(rid)
            else:
                new_id = self.db.insert("villa", {
                    "no_villa": data["no_villa"],
                    "jenis": data["jenis"],
                    "harga": data["harga"],
                    "fasilitas": data["fasilitas"],
                    "status_manual": data["status_manual"],
                    "status": "Tersedia",
                })
                self.db.sync_villa_status(new_id)

        self.page_villa = CrudPage(
            db=self.db,
            title="Data Villa",
            table_name="villa",
            columns=[
                ColumnDef("No", "no"),
                ColumnDef("ID Villa", "id"),
                ColumnDef("No Villa", "field", "no_villa"),
                ColumnDef("Jenis", "field", "jenis"),
                ColumnDef("Harga", "field", "harga"),
                ColumnDef("Fasilitas", "field", "fasilitas"),
                ColumnDef("Status (Auto Hari Ini)", "status", "status"),
                ColumnDef("Maintenance (Manual)", "field", "status_manual"),
                ColumnDef("Aksi", "aksi"),
            ],
            fetcher=lambda q: self.db.list_simple_rows("villa", ["no_villa", "jenis", "harga", "fasilitas", "status", "status_manual"], q),
            dialog_factory=villa_dialog,
            saver=villa_saver,
            deleter=lambda rid: self.db.delete("villa", rid),
            add_button_text="+ Tambah Villa",
            has_search=True
        )

        # =========================
        # TAMU
        # =========================
        tamu_fields = [
            Field("nama", "Nama"),
            Field("telp", "No Telp"),
            Field("alamat", "Alamat", ftype="longtext"),
            Field("email", "Email"),
        ]

        def tamu_dialog(initial, _rid=None):
            return SimpleRecordDialog("Data Tamu", tamu_fields, initial=initial, parent=self)

        def tamu_saver(is_edit, rid, data, initial=None):
            if is_edit:
                self.db.update("tamu", rid, data)
            else:
                self.db.insert("tamu", data)

        self.page_tamu = CrudPage(
            db=self.db,
            title="Data Tamu",
            table_name="tamu",
            columns=[
                ColumnDef("No", "no"),
                ColumnDef("ID Tamu", "id"),
                ColumnDef("Nama", "field", "nama"),
                ColumnDef("No Telp", "field", "telp"),
                ColumnDef("Alamat", "field", "alamat"),
                ColumnDef("Email", "field", "email"),
                ColumnDef("Aksi", "aksi"),
            ],
            fetcher=lambda q: self.db.list_simple_rows("tamu", ["nama", "telp", "alamat", "email"], q),
            dialog_factory=tamu_dialog,
            saver=tamu_saver,
            deleter=lambda rid: self.db.delete("tamu", rid),
            add_button_text="+ Tambah Tamu",
            has_search=True
        )

        # =========================
        # KARYAWAN
        # =========================
        karyawan_fields = [
            Field("nama", "Nama"),
            Field("jabatan", "Jabatan"),
            Field("telp", "No Telp"),
            Field("alamat", "Alamat", ftype="longtext"),
        ]

        def karyawan_dialog(initial, _rid=None):
            return SimpleRecordDialog("Data Karyawan", karyawan_fields, initial=initial, parent=self)

        def karyawan_saver(is_edit, rid, data, initial=None):
            if is_edit:
                self.db.update("karyawan", rid, data)
            else:
                self.db.insert("karyawan", data)

        self.page_karyawan = CrudPage(
            db=self.db,
            title="Data Karyawan",
            table_name="karyawan",
            columns=[
                ColumnDef("No", "no"),
                ColumnDef("ID Karyawan", "id"),
                ColumnDef("Nama", "field", "nama"),
                ColumnDef("Jabatan", "field", "jabatan"),
                ColumnDef("No Telp", "field", "telp"),
                ColumnDef("Alamat", "field", "alamat"),
                ColumnDef("Aksi", "aksi"),
            ],
            fetcher=lambda q: self.db.list_simple_rows("karyawan", ["nama", "jabatan", "telp", "alamat"], q),
            dialog_factory=karyawan_dialog,
            saver=karyawan_saver,
            deleter=lambda rid: self.db.delete("karyawan", rid),
            add_button_text="+ Tambah Karyawan",
            has_search=True
        )

        # =========================
        # CATERING
        # =========================
        catering_fields = [
            Field("nama_paket", "Nama Paket"),
            Field("deskripsi", "Deskripsi", ftype="longtext"),
            Field("harga", "Harga (angka/Rp)"),
        ]

        def catering_dialog(initial, _rid=None):
            return SimpleRecordDialog("Data Catering", catering_fields, initial=initial, parent=self)

        def catering_saver(is_edit, rid, data, initial=None):
            data["harga"] = format_rupiah(parse_rupiah(data.get("harga", "")))
            if is_edit:
                self.db.update("catering", rid, data)
            else:
                self.db.insert("catering", data)

        self.page_catering = CrudPage(
            db=self.db,
            title="Data Catering",
            table_name="catering",
            columns=[
                ColumnDef("No", "no"),
                ColumnDef("ID Catering", "id"),
                ColumnDef("Nama Paket", "field", "nama_paket"),
                ColumnDef("Deskripsi", "field", "deskripsi"),
                ColumnDef("Harga", "field", "harga"),
                ColumnDef("Aksi", "aksi"),
            ],
            fetcher=lambda q: self.db.list_simple_rows("catering", ["nama_paket", "deskripsi", "harga"], q),
            dialog_factory=catering_dialog,
            saver=catering_saver,
            deleter=lambda rid: self.db.delete("catering", rid),
            add_button_text="+ Tambah Catering",
            has_search=True
        )

        # =========================
        # MEMBER
        # =========================
        member_fields = [
            Field("id_tamu", "Tamu", ftype="fk", fk_provider=self.db.list_tamu_choices),
            Field("tanggal_daftar", "Tanggal Daftar", ftype="date"),
            Field("status", "Status", ftype="choice", choices=["Aktif", "Tidak Aktif"]),
            Field("benefit", "Benefit", ftype="longtext"),
        ]

        def member_dialog(initial, _rid=None):
            return SimpleRecordDialog("Data Member", member_fields, initial=initial, parent=self)

        def member_saver(is_edit, rid, data, initial=None):
            if is_edit:
                self.db.update("member", rid, data)
            else:
                self.db.insert("member", data)

        self.page_member = CrudPage(
            db=self.db,
            title="Data Member",
            table_name="member",
            columns=[
                ColumnDef("No", "no"),
                ColumnDef("ID Member", "id"),
                ColumnDef("ID Tamu", "field", "id_tamu"),
                ColumnDef("Nama Tamu", "field", "nama_tamu"),
                ColumnDef("Tanggal Daftar", "field", "tanggal_daftar"),
                ColumnDef("Status", "status", "status"),
                ColumnDef("Benefit", "field", "benefit"),
                ColumnDef("Aksi", "aksi"),
            ],
            fetcher=lambda q: self.db.list_member_rows(q),
            dialog_factory=member_dialog,
            saver=member_saver,
            deleter=lambda rid: self.db.delete("member", rid),
            add_button_text="+ Tambah Member",
            has_search=True
        )

        # =========================
        # RESERVASI (auto hitung + anti overlap + auto status villa)
        # =========================
        def reservasi_dialog(initial, rid=None):
            return ReservasiDialog(self.db, "Data Reservasi", initial=initial, reservasi_id=rid, parent=self)

        def reservasi_saver(is_edit, rid, data, initial=None):
            data["total_biaya"] = format_rupiah(parse_rupiah(data.get("total_biaya", "")))

            old_villa_id = None
            if initial and initial.get("id_villa") is not None:
                try:
                    old_villa_id = int(initial["id_villa"])
                except Exception:
                    old_villa_id = None

            if is_edit:
                self.db.update("reservasi", rid, data)
                # sync status villa lama & baru (kalau pindah villa)
                self.db.sync_villa_status(int(data["id_villa"]))
                if old_villa_id and old_villa_id != int(data["id_villa"]):
                    self.db.sync_villa_status(old_villa_id)
            else:
                new_id = self.db.insert("reservasi", data)
                self.db.sync_villa_status(int(data["id_villa"]))

        def reservasi_deleter(rid):
            r = self.db.fetch_one("reservasi", rid)
            villa_id = int(r["id_villa"]) if r else None
            self.db.delete("reservasi", rid)
            if villa_id:
                self.db.sync_villa_status(villa_id)

        self.page_reservasi = CrudPage(
            db=self.db,
            title="Data Reservasi",
            table_name="reservasi",
            columns=[
                ColumnDef("No", "no"),
                ColumnDef("ID Reservasi", "id"),
                ColumnDef("ID Tamu", "field", "id_tamu"),
                ColumnDef("Nama Tamu", "field", "nama_tamu"),
                ColumnDef("ID Villa", "field", "id_villa"),
                ColumnDef("No Villa", "field", "no_villa"),
                ColumnDef("Check-in", "field", "checkin"),
                ColumnDef("Check-out", "field", "checkout"),
                ColumnDef("Malam", "field", "malam"),
                ColumnDef("Total Biaya", "field", "total_biaya"),
                ColumnDef("Status", "status", "status"),
                ColumnDef("Aksi", "aksi"),
            ],
            fetcher=lambda q: self.db.list_reservasi_rows(q),
            dialog_factory=reservasi_dialog,
            saver=reservasi_saver,
            deleter=reservasi_deleter,
            add_button_text="+ Tambah Reservasi",
            has_search=True
        )

        # =========================
        # PESANAN
        # =========================
        def pesanan_dialog(initial, _rid=None):
            return PesananDialog(self.db, "Pesanan Catering", initial=initial, parent=self)

        def pesanan_saver(is_edit, rid, data, initial=None):
            data["total_harga"] = format_rupiah(parse_rupiah(data.get("total_harga", "")))
            if is_edit:
                self.db.update("pesanan", rid, data)
            else:
                self.db.insert("pesanan", data)

        self.page_pesanan = CrudPage(
            db=self.db,
            title="Pesanan Catering",
            table_name="pesanan",
            columns=[
                ColumnDef("No", "no"),
                ColumnDef("ID Pesanan", "id"),
                ColumnDef("Jumlah", "field", "jumlah"),
                ColumnDef("Tanggal Pesanan", "field", "tanggal_pesanan"),
                ColumnDef("Total Harga", "field", "total_harga"),
                ColumnDef("ID Tamu", "field", "id_tamu"),
                ColumnDef("Nama Tamu", "field", "nama_tamu"),
                ColumnDef("ID Catering", "field", "id_catering"),
                ColumnDef("Nama Paket", "field", "nama_paket"),
                ColumnDef("Aksi", "aksi"),
            ],
            fetcher=lambda q: self.db.list_pesanan_rows(q),
            dialog_factory=pesanan_dialog,
            saver=pesanan_saver,
            deleter=lambda rid: self.db.delete("pesanan", rid),
            add_button_text="+ Tambah Pesanan",
            has_search=True
        )

        # =========================
        # PEMBAYARAN
        # =========================
        def pembayaran_dialog(initial, _rid=None):
            return PembayaranDialog(self.db, "Data Pembayaran", initial=initial, parent=self)

        def pembayaran_saver(is_edit, rid, data, initial=None):
            data["jumlah"] = format_rupiah(parse_rupiah(data.get("jumlah", "")))
            if is_edit:
                self.db.update("pembayaran", rid, data)
            else:
                self.db.insert("pembayaran", data)

        self.page_pembayaran = CrudPage(
            db=self.db,
            title="Data Pembayaran",
            table_name="pembayaran",
            columns=[
                ColumnDef("No", "no"),
                ColumnDef("ID Pembayaran", "id"),
                ColumnDef("ID Reservasi", "field", "id_reservasi"),
                ColumnDef("ID Pesanan", "field", "id_pesanan"),
                ColumnDef("Metode", "field", "metode"),
                ColumnDef("Tanggal", "field", "tanggal"),
                ColumnDef("Jumlah", "field", "jumlah"),
                ColumnDef("Status", "status", "status"),
                ColumnDef("Aksi", "aksi"),
            ],
            fetcher=lambda q: self.db.list_pembayaran_rows(q),
            dialog_factory=pembayaran_dialog,
            saver=pembayaran_saver,
            deleter=lambda rid: self.db.delete("pembayaran", rid),
            add_button_text="+ Tambah Pembayaran",
            has_search=True
        )

        # register pages
        self.pages = {
            "dashboard": self.page_dashboard,
            "villa": self.page_villa,
            "tamu": self.page_tamu,
            "karyawan": self.page_karyawan,
            "catering": self.page_catering,
            "member": self.page_member,
            "pembayaran": self.page_pembayaran,
            "pesanan": self.page_pesanan,
            "reservasi": self.page_reservasi,
        }

        for k in ["dashboard", "villa", "tamu", "karyawan", "catering", "member", "pembayaran", "pesanan", "reservasi"]:
            self.stack.addWidget(self.pages[k])

        footer = QLabel("© 2026 Villa Manager")
        footer.setAlignment(Qt.AlignCenter)
        footer.setProperty("class", "footer")

        content_wrap.addWidget(self.stack)
        content_wrap.addWidget(footer)

        root.addWidget(self.sidebar)
        root.addLayout(content_wrap)

        self.set_page("dashboard")

        self.btnLogout.clicked.connect(self._logout_clicked)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(1000)
        self._tick()

    def _tick(self):
        now = datetime.now()
        self.lblClock.setText(now.strftime("%H:%M:%S"))
        hari_map = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
        bulan_map = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
        hari = hari_map[now.weekday()]
        bulan = bulan_map[now.month - 1]
        self.lblDate.setText(f"{hari}, {now.day:02d} {bulan} {now.year}")

    def refresh_dashboard_cards(self):
        self.page_dashboard.refresh_cards()

    def _logout_clicked(self):
        self.parent().parent().handle_logout()

    def set_page(self, key: str):
        for k, btn in self.nav_buttons.items():
            btn.setProperty("active", k == key)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        self.stack.setCurrentWidget(self.pages[key])

        w = self.pages[key]
        if hasattr(w, "refresh"):
            w.refresh()
        if key == "dashboard":
            self.refresh_dashboard_cards()


# ============================================================
# Main Window
# ============================================================

class Window(QMainWindow):
    def __init__(self, db: DB):
        super().__init__()
        self.db = db
        self.setWindowTitle("Villa Manager (Qt) - Final v4")
        self.resize(1350, 780)

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)

        self.login = LoginPage()
        self.app = MainApp(self.db)

        self.stack.addWidget(self.login)
        self.stack.addWidget(self.app)
        self.stack.setCurrentWidget(self.login)

        self.login.btnLogin.clicked.connect(self.handle_login)

    def handle_login(self):
        email = self.login.txtEmail.text().strip()
        pw = self.login.txtPassword.text().strip()
        if not email or not pw:
            QMessageBox.warning(self, "Oops", "Email & password wajib diisi.")
            return
        self.stack.setCurrentWidget(self.app)
        self.app.refresh_dashboard_cards()

    def handle_logout(self):
        self.login.txtPassword.clear()
        self.stack.setCurrentWidget(self.login)


# ============================================================
# QSS Style
# ============================================================

QSS = r"""
QLabel, QAbstractButton, QTableWidget, QHeaderView, QLineEdit, QTextEdit, QComboBox, QDateEdit {
  color: #4b2b20;
}

QLineEdit, QTextEdit, QComboBox, QDateEdit { background: #ffffff; }

QMainWindow, QWidget#pageLogin, QWidget#pageMain {
  background: #FCEFEA;
  font-family: "Segoe UI", Arial;
  font-size: 12px;
  color: #4b2b20;
}

QFrame[class="card"] { background: #ffffff; border-radius: 18px; }

/* Metric */
QFrame[class="metricCard"] { background: #ffffff; border-radius: 18px; }
QLabel[class="metricTitle"] { color: #8c6b60; font-weight: 600; }
QLabel[class="metricValue"] { color: #ff5f93; font-size: 24px; font-weight: 800; }

/* Sidebar */
QFrame#sidebar { background: #ffffff; }
QLabel[class="brand"] { font-size: 24px; font-weight: 800; color: #ff5f93; }
QPushButton[class="nav"] {
  text-align: left; padding: 12px 14px; border-radius: 14px;
  background: transparent; color: #4b2b20; font-weight: 800;
}
QPushButton[class="nav"][active="true"] {
  background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #ff6ea8, stop:1 #ff9ec0);
  color: #ffffff;
}
QPushButton[class="nav"]:hover { background: #fff1f6; }

/* Header */
QLabel[class="greeting"] { font-weight: 800; color: #8c6b60; }
QLabel[class="clock"] { font-size: 26px; font-weight: 900; color: #4b2b20; }
QLabel[class="date"] { font-weight: 800; color: #8c6b60; }

/* Titles */
QLabel[class="pageTitle"] { font-size: 22px; font-weight: 900; color: #4b2b20; }
QLabel[class="sectionTitle"] { font-size: 20px; font-weight: 900; color: #4b2b20; }

/* Inputs */
QLineEdit, QTextEdit, QComboBox, QDateEdit {
  border: 1px solid #f2c6b8; border-radius: 12px; padding: 9px 12px;
}
QLabel[class="fieldLabel"] { font-weight: 900; color: #4b2b20; margin-top: 6px; }

/* Buttons */
QPushButton[class="primary"] {
  background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #ff6ea8, stop:1 #ffb0c9);
  color: #ffffff; border: none; border-radius: 14px; padding: 10px 14px; font-weight: 900;
}
QPushButton[class="primary"]:hover {
  background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #ff5b9d, stop:1 #ff9fc2);
}
QPushButton[class="soft"] {
  background: #ffe6dc; color: #4b2b20; border: none; border-radius: 14px; padding: 10px 14px; font-weight: 900;
}
QPushButton[class="soft"]:hover { background: #ffd8c9; }

/* Pills */
QLabel[pill="success"] {
  background: #E7F8EC; border: 1px solid #BDE9C6; color: #0F7A2A;
  border-radius: 14px; padding: 4px 10px; font-weight: 900;
}
QLabel[pill="danger"] {
  background: #FDE7F0; border: 1px solid #F5B9D0; color: #C2185B;
  border-radius: 14px; padding: 4px 10px; font-weight: 900;
}

/* Action buttons */
QPushButton[action="edit"] {
  background: #FFB74D; color: #ffffff; border: none; border-radius: 12px; padding: 7px 12px; font-weight: 900;
}
QPushButton[action="delete"] {
  background: #FF5252; color: #ffffff; border: none; border-radius: 12px; padding: 7px 12px; font-weight: 900;
}
QPushButton[action="edit"]:hover { background: #FFA726; }
QPushButton[action="delete"]:hover { background: #FF1744; }

/* Login */
QLabel#lblLoginTitle { font-size: 26px; font-weight: 900; color: #ff5f93; }
QLabel#lblLoginSubtitle { color: #8c6b60; font-weight: 800; }

/* Alert */
QFrame[class="alert"] { background: #fde7f0; border-radius: 16px; }
QLabel[class="alertText"] { color: #d81b60; font-weight: 900; }

/* Table */
QTableWidget { background: #ffffff; border: none; border-radius: 18px; gridline-color: #f2c6b8; }
QHeaderView::section {
  background: #fff0f5; border: none; border-bottom: 1px solid #f2c6b8;
  padding: 10px; font-weight: 900; color: #4b2b20;
}
QTableWidget::item { padding: 8px; }
QTableWidget::item:selected { background: #fff1f6; color: #4b2b20; }

QLabel[class="chartPlaceholder"] {
  color: #8c6b60; background: #fff8fb; border-radius: 16px; border: 1px dashed #f2c6b8;
}

QLabel[class="footer"] { color: #8c6b60; font-weight: 800; }
"""


def main():
    db = DB(DB_PATH)

    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)
    app.setFont(QFont("Segoe UI", 10))

    w = Window(db)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
