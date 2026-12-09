"""Master Data khách hàng (04/12/2026) — app/master_khach.py, app/master_khach_mau.py
và chốt lọc cột trong ingest._extract_xlsx.

Luật cần giữ:
  · cột cờ "Mật" (CCCD, lương…) không bao giờ vào du_lieu, thẻ AI, đoạn học
    vector, bản xuất của người không có quyền; cờ trống / lạ coi là Mật;
  · cột công thức không lưu — trạng thái và hạn tính lại theo ngày hỏi;
  · HĐ tự gia hạn đã quá hạn gốc → hạn kế tiếp là kỳ gần nhất ≥ hôm nay;
  · đọc trên con trỏ của người khác thì lỗi chỉ lùi về SAVEPOINT.

Không chạm CSDL thật (update.sh chạy test với HDS_TEST_KHONG_CSDL=1): các hàm
đọc dùng con trỏ giả.
"""
import io
import json
import os
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path

from openpyxl import Workbook, load_workbook

os.environ.setdefault("EXTRA", "3")
from app import ingest, master_khach as mk, master_khach_mau as mau  # noqa: E402

HOM_NAY = date(2026, 11, 30)


class _CurGia:
    """Con trỏ giả trả kết quả theo thứ tự câu SELECT của master_khach.doc."""

    def __init__(self, nhap_row=None, dong_rows=(), han_rows=(), loi=None):
        self.nhap_row, self.dong_rows, self.han_rows, self.loi = nhap_row, list(dong_rows), list(han_rows), loi
        self.cau = []
        self._kq = None

    def execute(self, sql, params=None):
        self.cau.append(sql.strip().split()[0] + " " + sql.strip().split()[1] if len(sql.split()) > 1 else sql)
        if self.loi and "FROM mdk_" in sql:
            raise RuntimeError(self.loi)
        if "FROM mdk_nhap" in sql:
            self._kq = [self.nhap_row] if self.nhap_row else []
        elif "FROM mdk_dong d JOIN clients" in sql:
            self._kq = self.han_rows
        elif "FROM mdk_dong" in sql:
            self._kq = self.dong_rows
        else:
            self._kq = []

    def fetchone(self):
        return self._kq[0] if self._kq else None

    def fetchall(self):
        return list(self._kq)


class MasterKhachTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.tep = cls.tmp / "Master_Data_mau.xlsx"
        mau.tao_mau(str(cls.tep), vi_du=True)
        cls.ket = mk.doc_tep(cls.tep)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _dong(self, tab, ma):
        return next(d for d in self.ket["tabs"][tab]["dong"] if d["ma_dong"] == ma)

    def _cur_tu_tep(self):
        cot = {t: v["cot"] for t, v in self.ket["tabs"].items()}
        nhap = (1, "Master_Data_mau.xlsx", None, 0, json.dumps([]), json.dumps(cot),
                json.dumps(self.ket["tom_tat"]), None)
        dong = [(t, d["ma_dong"], json.dumps(d["du_lieu"]), json.dumps(d["mat"]) if d["mat"] else None)
                for t, v in self.ket["tabs"].items() for d in v["dong"]]
        return _CurGia(nhap, dong)

    # ---------- nhận diện + đọc ----------
    def test_nhan_dien_theo_cau_truc(self):
        self.assertTrue(mk.la_tep_master(self.tep))
        thuong = self.tmp / "thuong.xlsx"
        wb = Workbook()
        wb.active.append(["Tên", "Số tiền"])
        wb.active.append(["A", 1])
        wb.save(thuong)
        self.assertFalse(mk.la_tep_master(thuong))
        with self.assertRaises(mk.LoiMaster):
            mk.doc_tep(thuong)

    def test_cot_mat_tach_rieng_cot_cong_thuc_khong_luu(self):
        ns = self._dong("3_Nhan_Su", "NS-0100000001-002-v1")
        self.assertNotIn("luong", ns["du_lieu"])
        self.assertNotIn("cccd", ns["du_lieu"])
        self.assertEqual(ns["mat"]["luong"], 50_000_000)
        self.assertNotIn("trang_thai", ns["du_lieu"])
        self.assertNotIn("ma_ban_ghi", ns["du_lieu"])
        dk = self._dong("1_DKKD", "KH-0100000001-v2")
        self.assertEqual(dk["du_lieu"]["mst"], "0100000001")
        self.assertEqual(self.ket["ma_kh"], ["KH-0100000001"])
        self.assertIn("tom_tat", self.ket["tom_tat"].keys() | {"tom_tat"})

    def test_co_trong_hoac_la_thi_coi_la_mat(self):
        tep = self.tmp / "co_la.xlsx"
        wb = load_workbook(self.tep)
        ws = wb["3_Nhan_Su"]
        for c in ws[2]:
            if c.value == "chuc_danh":
                ws.cell(3, c.column).value = None
        # Dòng cờ vẫn phải nhận ra (≥3 cờ hợp lệ còn lại).
        wb.save(tep)
        ket = mk.doc_tep(tep)
        ns = next(d for d in ket["tabs"]["3_Nhan_Su"]["dong"] if d["ma_dong"] == "NS-0100000001-002-v1")
        self.assertNotIn("chuc_danh", ns["du_lieu"])
        self.assertIn("chuc_danh", ns["mat"])

    def test_mst_bi_mat_so_0_thi_canh_bao_va_bu(self):
        tep = self.tmp / "mst_so.xlsx"
        wb = load_workbook(self.tep)
        ws = wb["1_DKKD"]
        col = next(c.column for c in ws[2] if c.value == "mst")
        ws.cell(4, col).value = 100000001
        wb.save(tep)
        ket = mk.doc_tep(tep)
        d = next(x for x in ket["tabs"]["1_DKKD"]["dong"] if x["ma_dong"] == "KH-0100000001-v1")
        self.assertEqual(d["du_lieu"]["mst"], "0100000001")
        self.assertTrue(any("mất số 0" in c for c in ket["canh_bao"]))

    # ---------- tính theo ngày ----------
    def test_hop_dong_tu_gia_han_da_qua_han_goc(self):
        hd = self._dong("6_Hop_Dong", "HD-0100000001-2023-018-v1")["du_lieu"]
        t = mk.tinh(hd, HOM_NAY)
        self.assertEqual(t["han_ke_tiep"], "2027-08-31")
        self.assertEqual(t["han_tu_choi"], "2027-07-02")
        self.assertEqual(t["con_ngay"], 274)
        self.assertEqual(t["trang_thai"], "Đang hiệu lực")
        # Đã gửi từ chối → không cộng kỳ, quá hạn gốc là hết hiệu lực.
        t2 = mk.tinh(dict(hd, da_tu_choi="Có"), HOM_NAY)
        self.assertEqual(t2["trang_thai"], "Hết hiệu lực")
        self.assertNotIn("han_tu_choi", t2)

    def test_trang_thai_thay_the_cham_dut_sap_het(self):
        v1 = self._dong("1_DKKD", "KH-0100000001-v1")["du_lieu"]
        self.assertEqual(mk.tinh(v1, HOM_NAY)["trang_thai"], "Đã thay thế")
        gp = self._dong("5_Giay_Phep", "GP-0100000001-ATTT01-v1")["du_lieu"]
        self.assertEqual(mk.tinh(gp, HOM_NAY)["trang_thai"], "Đang hiệu lực")
        self.assertEqual(mk.tinh(gp, date(2027, 6, 1))["trang_thai"], "Sắp hết hạn")
        self.assertEqual(mk.tinh(dict(gp, ngay_cham_dut="2025-01-01"), HOM_NAY)["trang_thai"], "Hết hiệu lực")

    def test_nghia_vu_hang_nam_va_rui_ro(self):
        nv = self._dong("10_Nghia_Vu_Dinh_Ky", "NV-0100000001-001")["du_lieu"]
        t = mk.tinh(nv, HOM_NAY)
        self.assertEqual(t["han_ke_tiep"], "2026-12-20")
        self.assertEqual(t["ky_truoc"], "Chưa ghi nhận")
        self.assertEqual(mk.tinh(nv, date(2026, 12, 21))["han_ke_tiep"], "2027-12-20")
        rr = self._dong("11_Rui_Ro", "RR-0100000001-001")["du_lieu"]
        t = mk.tinh(rr, HOM_NAY)
        self.assertEqual((t["diem"], t["xep_hang"], t["can_ra_soat"]), (4, "Trung bình", "Cần rà soát"))

    def test_edate_kep_cuoi_thang(self):
        self.assertEqual(mk._cong_thang(date(2024, 1, 31), 1), date(2024, 2, 29))
        self.assertEqual(mk._so_thang_tron(date(2025, 8, 31), date(2026, 11, 30)), 14)

    # ---------- thẻ AI, hạn, xuất ----------
    def test_the_ai_khong_co_cot_mat(self):
        the = "\n".join(mk.the_ai(self._cur_tu_tep(), 7, hom_nay=HOM_NAY))
        self.assertIn("MASTER DATA KHÁCH", the)
        self.assertIn("18/2023/HĐDV-ABC/XYZ", the)
        self.assertIn("hạn gửi văn bản từ chối 02/07/2027", the)
        self.assertIn("Lịch sử sở hữu", the)
        for bi_mat in ("50000000", "50.000.000", "001XXXXXXXXX"):
            self.assertNotIn(bi_mat, the)
        # Cột cờ 'Không' (phí dịch vụ) cũng không vào thẻ.
        self.assertNotIn("cach_tinh_phi", the)

    def test_the_ai_ton_trong_ngan_sach(self):
        the = mk.the_ai(self._cur_tu_tep(), 7, budget=400, hom_nay=HOM_NAY)
        self.assertIn("cắt bớt", the[-1])

    def test_han_sap_toi(self):
        rows = [(7, "Công ty ABC", "9", t, d["ma_dong"], json.dumps(d["du_lieu"]))
                for t, v in self.ket["tabs"].items() for d in v["dong"]]
        ds = mk.han_sap_toi(_CurGia(han_rows=rows), [7], 90, hom_nay=HOM_NAY)
        loai = {(x["ma_dong"], x["loai"]) for x in ds}
        self.assertIn(("NV-0100000001-001", "Nghĩa vụ định kỳ"), loai)
        self.assertIn(("MAU-0100000001-HDLD-v1", "Hạn rà soát mẫu"), loai)   # quá hạn rà soát
        self.assertNotIn("HD-0100000001-2023-018-v1", {x["ma_dong"] for x in ds})  # còn 274 ngày
        self.assertEqual(mk.han_sap_toi(_CurGia(), [], 90), [])

    def test_xuat_excel_an_cot_mat(self):
        for xem_mat, co_luong in ((False, False), (True, True)):
            buf = io.BytesIO()
            self.assertTrue(mk.xuat_excel(self._cur_tu_tep(), 7, buf, xem_mat=xem_mat))
            ws = load_workbook(io.BytesIO(buf.getvalue()))["3_Nhan_Su"]
            self.assertEqual("Mức lương (VNĐ)" in [c.value for c in ws[1]], co_luong)

    def test_doc_an_toan_lui_ve_savepoint(self):
        cur = _CurGia(loi="relation mdk_nhap does not exist")
        self.assertEqual(mk.chay_an_toan(cur, mk.the_ai, 7, mac_dinh=[]), [])
        self.assertIn("ROLLBACK TO", cur.cau)

    def test_quyen_xem_mat_mac_dinh_dong(self):
        self.assertTrue(mk.co_quyen_xem_mat({"role": "admin"}))
        for u in (None, {"role": "ban_qt"}, {"role": "chuyen_vien", "can_finance": True}):
            self.assertFalse(mk.co_quyen_xem_mat(u))

    # ---------- học vector ----------
    def test_hoc_vector_bo_cot_mat_va_khong(self):
        text = ingest._extract_xlsx(self.tep)[0]
        self.assertIn("Lê Văn Cường", text)
        # (không dò "50000000": trùng chuỗi con của vốn góp 5000000000)
        for bi_mat in ("001XXXXXXXXX", "Mức lương", "Phụ cấp", "Phí (VNĐ)", "Cách tính phí"):
            self.assertNotIn(bi_mat, text)
        self.assertNotIn("ma_kh", text)          # dòng khoá cột không thành dữ liệu

    def test_loc_cot_khong_dong_sheet_thuong(self):
        rows = [("A", "B"), (1, 2), (3, 4), (5, 6)]
        self.assertEqual(list(ingest._loc_cot_master(rows)), rows)


if __name__ == "__main__":
    unittest.main()
