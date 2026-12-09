"""Lấy văn bản mới từ chinhphu.vn + bản tin hiệu lực + nhập Excel vbpl (09/12/2026).

Không chạm mạng, không cần CSDL (update.sh chạy test với HDS_TEST_KHONG_CSDL=1):
trang chinhphu.vn là đoạn HTML chép đúng bố cục thật, phiên HTTP / tải tệp /
đối chiếu kho đều là hàm giả.
"""
import io
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from app import ban_tin_van_ban as btv
from app import lich_chay, local_learn, nguon_chinhphu as ncp, rag, van_ban, web_watch

# Bố cục thật của chinhphu.vn/he-thong-van-ban (rút gọn, 09/12/2026). Dòng 436
# mang chữ "Р" KIRIN đúng như trang đăng.
TRANG = """
<table><tr><th>Số ký hiệu</th><th>Ngày ban hành</th><th>Trích yếu</th></tr>
<tr> <td> <a href='/?pageid=27160&docid=1'> <span class="code">77/CĐ-TTg </span>
 <span class="issue-v2">08/12/2026</span> </a> </td><td> <span class="issued-date">08/12/2026</span> </td>
 <td> <a href='/?pageid=27160&docid=1'> <span class="substract">Về loài ngoại lai</span> </a>
 <div class="bl-doc-files"><div class="bl-doc-file"><a href="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/77-cd.pdf" download>Tài liệu đính kèm</a></div></div></td></tr>
<tr> <td> <a href='/?pageid=27160&docid=2'> <span class="code">436/2026/NĐ-CР</span>
 <span class="issue-v2">05/12/2026</span> </a> </td><td> <span class="issued-date">05/12/2026</span> </td>
 <td> <a href='/?pageid=27160&docid=2'> <span class="substract">Sửa đổi Nghị định 52/2024/NĐ-CP</span> </a>
 <div class="bl-doc-files"><div class="bl-doc-file"><a href="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/436-nd.signed.pdf" download>Tài liệu đính kèm</a></div></div></td></tr>
<tr> <td> <a href='/?pageid=27160&docid=3'> <span class="code">140/VBHN-TT-BCT</span></a></td>
 <td> <span class="issued-date">03/12/2026</span> </td>
 <td> <a href='/?pageid=27160&docid=3'> <span class="substract">Hao hụt xăng dầu</span> </a>
 <div class="bl-doc-files"><div class="bl-doc-file"><a href="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/140-vbhn-bct.signed.pdf" download>Tài liệu đính kèm</a></div></div></td></tr>
<tr> <td> <a href='/?pageid=27160&docid=4'> <span class="code">119/2026/QĐ-UBND</span></a></td>
 <td> <span class="issued-date">01/12/2026</span> </td>
 <td> <span class="substract">Quy định của tỉnh</span>
 <div class="bl-doc-files"><div class="bl-doc-file"><a href="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/119-ubnd.pdf" download>x</a></div></div></td></tr>
<tr> <td> <a href='/?pageid=27160&docid=5'> <span class="code">21/2026/TT-BTP</span></a></td>
 <td> <span class="issued-date">04/12/2026</span> </td>
 <td> <span class="substract">Thời hạn lưu trữ</span>
 <div class="bl-doc-files"><div class="bl-doc-file"><a href="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/21-tt.pdf" download>a</a></div>
 <div class="bl-doc-file"><a href="https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/21-tt-phu-luc.pdf" download>b</a></div></div></td></tr>
</table>"""

CHI_TIET_VBHN = """<table><tr><td class="col1">Số ký hiệu</td><td>
 140/VBHN-TT-BCT</td></tr><tr><td class="col1">Loại văn bản</td>
 <td>
     Văn bản hợp nhất</td></tr></table>"""


class BocTrangTests(unittest.TestCase):
    def test_boc_du_truong(self):
        ds = ncp.boc_danh_sach(TRANG)
        self.assertEqual([v["so_hieu"] for v in ds],
                         ["77/CĐ-TTg", "436/2026/NĐ-CР", "140/VBHN-TT-BCT",
                          "119/2026/QĐ-UBND", "21/2026/TT-BTP"])
        nd = ds[1]
        self.assertEqual(nd["ngay_ban_hanh"], date(2026, 12, 5))
        self.assertEqual(nd["trich_yeu"], "Sửa đổi Nghị định 52/2024/NĐ-CP")
        self.assertEqual(nd["chi_tiet"], "https://chinhphu.vn/?pageid=27160&docid=2")
        self.assertEqual(len(ds[4]["tep"]), 2)          # văn bản + phụ lục

    def test_loai_tu_trang_chi_tiet(self):
        self.assertEqual(ncp.loai_tu_trang_chi_tiet(CHI_TIET_VBHN), "Văn bản hợp nhất")
        self.assertIsNone(ncp.loai_tu_trang_chi_tiet("<p>không có</p>"))


class PhanLoaiTests(unittest.TestCase):
    def test_qppl_vao_dung_ngan(self):
        self.assertEqual(ncp.phan_loai("436/2026/NĐ-CP")[:2], ("Nghị định", "1.2"))
        self.assertEqual(ncp.phan_loai("21/2026/TT-BTP")[:2], ("Thông tư", "1.3"))
        self.assertEqual(ncp.phan_loai("12/2026/TTLT-BTC-BTP")[:2], ("Thông tư liên tịch", "1.3"))
        self.assertEqual(ncp.phan_loai("59/2026/QH15")[:2], ("Luật", "1.1"))
        self.assertEqual(ncp.phan_loai("59/2026/QH15", "Nghị quyết")[:2], ("Nghị quyết", "1.4"))
        self.assertEqual(ncp.phan_loai("140/VBHN-TT-BCT")[:2], ("Văn bản hợp nhất", "1.5"))
        self.assertEqual(ncp.phan_loai("118/2026/VBHN-NĐ-BNNMT", "Nghị định")[:2],
                         ("Văn bản hợp nhất", "1.5"))

    def test_bo_van_ban_khong_phai_qppl(self):
        for so in ("77/CĐ-TTg", "2389/QĐ-TTg", "12449/VPCP-KGVX", "973/BC-BTC",
                   "418/NQ-CP", "119/2026/QĐ-UBND", "154/2026/QĐ-CTUBND", "3/2026/NQ-HĐND"):
            loai, ngan, ly_do = ncp.phan_loai(so)
            self.assertIsNone(ngan, so)
            self.assertTrue(ly_do, so)


class TenTepTests(unittest.TestCase):
    """Tên tệp là nguồn danh tính trong kho — phải đọc ngược ra đúng số hiệu."""

    def _vong(self, so, loai, ngay):
        ten = ncp.ten_tep(so, loai, ngay)
        return ten, van_ban.danh_tinh_tu_ten_file(ten)

    def test_kirin_duoc_doi_ve_latin(self):
        ten, d = self._vong("436/2026/NĐ-CР", "Nghị định", date(2026, 12, 5))
        self.assertEqual(ten, "Nghị-định-436-2026-NĐ-CP_05122026.pdf")
        self.assertEqual(d["so_hieu"], "436/2026/NĐ-CP")
        self.assertEqual(d["loai_van_ban"], "Nghị định")
        self.assertEqual(d["ngay_ban_hanh"], date(2026, 12, 5))

    def test_ky_hieu_chu_thuong_viet_hoa(self):
        # "QĐ-TTg" viết nguyên thì bộ đọc tên tệp cắt thành "QĐ-T".
        _, d = self._vong("25/2026/QĐ-TTg", "Quyết định", None)
        self.assertEqual(van_ban.chuan_hoa_so_hieu(d["so_hieu"]), "25/2026/QĐ-TTG")

    def test_vbhn_khong_nam(self):
        _, d = self._vong("140/VBHN-TT-BCT", "Văn bản hợp nhất", date(2026, 12, 3))
        self.assertEqual(d["so_hieu"], "140/VBHN-TT-BCT")
        self.assertEqual(d["loai_van_ban"], "Văn bản hợp nhất")

    def test_khong_thoat_thu_muc(self):
        ten = ncp.ten_tep("../../etc/passwd", "Luật", None)
        self.assertNotIn("/", ten)
        self.assertNotIn("..", ten)

    def test_chuan_hoa_so_hieu_kirin(self):
        self.assertEqual(van_ban.chuan_hoa_so_hieu("434/2026/NĐ-СР"), "434/2026/NĐ-CP")


class _TraLoi:
    def __init__(self, text, ok=True):
        self.text, self.ok = text, ok

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError("500")


class _Phien:
    def __init__(self, trang=TRANG, loi=False):
        self.goi, self.trang, self.loi = [], trang, loi

    def get(self, url, timeout=None):
        self.goi.append(url)
        if self.loi:
            raise ConnectionError("mất mạng")
        if "docid=" in url:
            return _TraLoi("")
        return _TraLoi(self.trang)


class QuetTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        for ngan in ("1.1 Luật - Bộ luật", "1.2 Nghị định", "1.3 Thông tư",
                     "1.4 Nghị quyết - Quyết định", "1.5 Văn bản hợp nhất"):
            (self.root / ncp.THU_MUC_LUAT / ngan).mkdir(parents=True)
        self.tai = []
        # Sổ "đã tải" ghi vào CSDL — ở test giữ lại ảnh chụp từng lần ghi.
        self.so_da_ghi = []
        p = mock.patch.object(web_watch, "_ghi_da_tai",
                              side_effect=lambda so: self.so_da_ghi.append(dict(so)))
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        self._tmp.cleanup()

    def _tai(self, phien, url, dich, mien):
        self.tai.append((url, dich))
        # Sự cố 09/12/2026: tệp vào kho trước khi có sổ → bộ quét kho tự duyệt.
        # Lúc tệp chạm đĩa, khoá kho của nó PHẢI đã nằm trong sổ đã ghi.
        key = "local:" + str(dich.relative_to(self.root)).replace("\\", "/")
        assert self.so_da_ghi and key in {v["key"] for v in self.so_da_ghi[-1].values()}, key
        dich.write_bytes(b"%PDF-1.7")
        return dich, None

    def test_khong_ghi_duoc_so_thi_khong_tai(self):
        web_watch._ghi_da_tai.side_effect = RuntimeError("CSDL tắt")
        so = {}
        ket = ncp.quet(_Phien(), self.root, so, nghi=0, tai_tep=self._tai,
                       trong_kho=lambda ds: set())
        self.assertEqual(self.tai, [])
        self.assertEqual(ket["moi"], [])
        self.assertEqual(so, {})
        self.assertTrue(all("không ghi được sổ" in b["ly_do"] for b in ket["bo_qua"]
                            if "so_hieu" in b))

    def test_tai_hong_thi_go_khoi_so_de_lan_sau_thu_lai(self):
        def hong(phien, url, dich, mien):
            raise ConnectionError("đứt giữa chừng")
        so = {}
        ket = ncp.quet(_Phien(), self.root, so, nghi=0, tai_tep=hong,
                       trong_kho=lambda ds: set())
        self.assertEqual(so, {})
        self.assertEqual(ket["moi"], [])
        self.assertTrue(any("đứt giữa chừng" in b["ly_do"] for b in ket["bo_qua"]))

    def test_chi_tai_qppl_kho_chua_co_vao_dung_ngan(self):
        so = {}
        ket = ncp.quet(_Phien(), self.root, so, nghi=0, tai_tep=self._tai,
                       trong_kho=lambda ds: {"21/2026/tt-btp"})
        self.assertIsNone(ket["loi"])
        self.assertEqual(ket["da_co"], 1)
        tep = sorted(str(d.relative_to(self.root)).replace("\\", "/") for _, d in self.tai)
        self.assertEqual(tep, [
            "1. VĂN BẢN PHÁP LUẬT/1.2 Nghị định/Nghị-định-436-2026-NĐ-CP_05122026.pdf",
            "1. VĂN BẢN PHÁP LUẬT/1.5 Văn bản hợp nhất/Văn-bản-hợp-nhất-140-VBHN-TT-BCT_03122026.pdf",
        ])
        # Sổ "đã tải" mang khoá kho (cổng duyệt) + số hiệu cho bản tin.
        v = next(x for x in so.values() if x["so_hieu"] == "436/2026/NĐ-CP")
        self.assertTrue(v["key"].startswith("local:1. VĂN BẢN PHÁP LUẬT/1.2 Nghị định/"))
        self.assertEqual(v["loai"], "Nghị định")
        self.assertIn(v["key"], {x["key"] for x in so.values()})

    def test_loi_doi_chieu_kho_thi_khong_tai_gi(self):
        def hong(ds):
            raise RuntimeError("CSDL tắt")
        ket = ncp.quet(_Phien(), self.root, {}, nghi=0, tai_tep=self._tai, trong_kho=hong)
        self.assertIn("không đối chiếu được", ket["loi"])
        self.assertEqual(self.tai, [])

    def test_mat_mang_bao_loi(self):
        ket = ncp.quet(_Phien(loi=True), self.root, {}, nghi=0, tai_tep=self._tai,
                       trong_kho=lambda ds: set())
        self.assertIn("mất mạng", ket["loi"])

    def test_thieu_ngan_thi_bo_qua_co_ly_do(self):
        (self.root / ncp.THU_MUC_LUAT / "1.5 Văn bản hợp nhất").rmdir()
        ket = ncp.quet(_Phien(), self.root, {}, nghi=0, tai_tep=self._tai,
                       trong_kho=lambda ds: set())
        self.assertTrue(any("1.5" in b["ly_do"] for b in ket["bo_qua"]))

    def test_tep_da_nam_tren_dia_khong_tai_lai(self):
        so = {}
        ncp.quet(_Phien(), self.root, so, nghi=0, tai_tep=self._tai, trong_kho=lambda ds: set())
        self.tai.clear()
        so.clear()                     # sổ mất (cắt bớt) — tệp trên đĩa vẫn chặn
        ncp.quet(_Phien(), self.root, so, nghi=0, tai_tep=self._tai, trong_kho=lambda ds: set())
        self.assertEqual(self.tai, [])
        self.assertEqual(len(so), 3)


class CongTacDuyetTests(unittest.TestCase):
    def test_tep_vao_kho_giua_luot_quet_van_cho_duyet(self):
        # Sự cố 09/12/2026: sổ đọc đầu lượt chưa có tệp, tệp tới giữa lượt.
        so = [set(), {"local:moi.pdf"}]
        with mock.patch.object(local_learn, "_keys_tu_web", side_effect=lambda: so.pop(0)):
            tu_mang = local_learn._bo_kiem_tu_web()
            self.assertTrue(tu_mang("local:moi.pdf"))
        with mock.patch.object(local_learn, "_keys_tu_web", return_value=set()):
            self.assertFalse(local_learn._bo_kiem_tu_web()("local:nhan-vien-tha.pdf"))

    def test_can_duyet_hong_theo_huong_dong(self):
        for gia_tri, mong in (("true", True), ("false", False), ("FALSE ", False),
                              ("tat", True), (None, True)):
            with mock.patch.object(web_watch.settings, "get", return_value=gia_tri):
                self.assertEqual(web_watch.can_duyet(), mong, gia_tri)
        with mock.patch.object(web_watch.settings, "get", side_effect=RuntimeError):
            self.assertTrue(web_watch.can_duyet())

    def test_tat_duyet_thi_local_learn_khong_ep_cho(self):
        with mock.patch.object(web_watch, "keys_tu_web", return_value={"local:a.pdf"}):
            with mock.patch.object(web_watch, "can_duyet", return_value=True):
                self.assertEqual(local_learn._keys_tu_web(), {"local:a.pdf"})
            with mock.patch.object(web_watch, "can_duyet", return_value=False):
                self.assertEqual(local_learn._keys_tu_web(), set())


class _Cur:
    def __init__(self, rows=None):
        self.sql, self.args, self.rows, self.rowcount = [], [], rows or [], 0

    def execute(self, sql, args=None):
        self.sql.append(sql)
        self.args.append(args)

    def fetchall(self):
        return self.rows


class HieuLucTheoNgayTests(unittest.TestCase):
    def test_ban_thay_the_chua_hieu_luc_khong_khai_tu(self):
        cur = _Cur()
        van_ban.cap_nhat_hieu_luc(cur, ["1/2020/NĐ-CP"])
        self.assertEqual(len(cur.sql), 2)
        for sql in cur.sql:
            self.assertIn("s.ngay_hieu_luc <= current_date", sql)

    def test_ap_hieu_luc_den_han_goi_cap_nhat(self):
        cur = _Cur(rows=[("1/2020/NĐ-CP",)])
        with mock.patch.object(van_ban, "cap_nhat_hieu_luc", return_value=1) as cn:
            self.assertEqual(van_ban.ap_hieu_luc_den_han(cur, 7), 1)
        cn.assert_called_once_with(cur, ["1/2020/NĐ-CP"])
        self.assertNotIn("%'", cur.sql[0])          # không có % trần

    def test_vbhn_khong_chet_khi_ban_thay_chua_hieu_luc(self):
        mai = date.today() + timedelta(days=30)
        kept = [{"doc_type": "law", "so_hieu": "5/VBHN-VPQH", "trang_thai_hieu_luc": "con_hieu_luc"}]
        moi_hon = [{"loai": "thay_the", "so_hieu": "9/2026/QH15", "so_hieu_cu": "10/2015/QH13",
                    "ngay_ban_hanh": date(2026, 11, 1), "ngay_hieu_luc": mai}]
        with mock.patch.object(rag, "so_hieu_quan_he", return_value="10/2015/QH13"):
            self.assertEqual(rag.danh_dau_vbhn_bi_thay(kept, moi_hon), 0)
            moi_hon[0]["ngay_hieu_luc"] = date.today()
            self.assertEqual(rag.danh_dau_vbhn_bi_thay(kept, moi_hon), 1)


class ExcelVbplTests(unittest.TestCase):
    TIEU_DE = ["STT", "Số ký hiệu", "Tên văn bản", "Ngày ban hành", "Ngày có hiệu lực",
               "Ngày hết hiệu lực", "Tình trạng hiệu lực"]

    def _xlsx(self, hang):
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.append(["CƠ SỞ DỮ LIỆU QUỐC GIA VỀ PHÁP LUẬT"])
        ws.append([])
        for h in hang:
            ws.append(h)
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    def test_tinh_trang(self):
        self.assertEqual(btv.trang_thai_tu_chu("Còn hiệu lực"), "con_hieu_luc")
        self.assertEqual(btv.trang_thai_tu_chu("Hết hiệu lực toàn bộ"), "het_hieu_luc")
        self.assertEqual(btv.trang_thai_tu_chu("Hết hiệu lực một phần"), "het_hieu_luc_mot_phan")
        self.assertEqual(btv.trang_thai_tu_chu("Chưa có hiệu lực"), "chua_co")
        self.assertIsNone(btv.trang_thai_tu_chu("Ngưng hiệu lực một phần"))
        self.assertIsNone(btv.trang_thai_tu_chu(""))

    def test_doc_xlsx_tim_hang_tieu_de(self):
        du_lieu = self._xlsx([self.TIEU_DE,
                              [1, "436/2026/NĐ-CР", "Nghị định X", "05/12/2026", "20/01/2027", None, "Chưa có hiệu lực"],
                              [2, "45/2013/QH13", "Luật Đất đai", "29/11/2013", datetime(2014, 7, 1),
                               "01/08/2024", "Hết hiệu lực toàn bộ"],
                              [3, None, "dòng trống", None, None, None, None]])
        ds = btv.doc_excel_vbpl(du_lieu, "vbpl.xlsx")
        self.assertEqual(len(ds), 2)
        self.assertEqual(ds[0]["so_hieu"], "436/2026/NĐ-CP")
        self.assertEqual(ds[0]["ngay_hieu_luc"], date(2027, 1, 20))
        self.assertEqual(ds[1]["tinh_trang"], "het_hieu_luc")
        self.assertEqual(ds[1]["ngay_hieu_luc"], date(2014, 7, 1))
        self.assertEqual(ds[1]["ngay_het"], date(2024, 8, 1))

    def test_khong_co_tieu_de_thi_bao_loi(self):
        with self.assertRaises(ValueError):
            btv.doc_excel_vbpl(self._xlsx([["a", "b"], ["c", "d"]]), "x.xlsx")
        with self.assertRaises(ValueError):
            btv.doc_excel_vbpl(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 50, "x.xls")

    def test_ke_hoach_chi_xau_di_va_ton_trong_dat_tay(self):
        dong = [
            {"so_hieu": "A/2020/QH14", "tinh_trang": "het_hieu_luc", "chu_tinh_trang": "Hết",
             "ngay_hieu_luc": None, "ngay_het": None, "ten": None},
            {"so_hieu": "B/2020/QH14", "tinh_trang": "con_hieu_luc", "chu_tinh_trang": "Còn",
             "ngay_hieu_luc": date(2021, 1, 1), "ngay_het": None, "ten": None},
            {"so_hieu": "C/2020/QH14", "tinh_trang": "het_hieu_luc", "chu_tinh_trang": "Hết",
             "ngay_hieu_luc": None, "ngay_het": None, "ten": None},
            {"so_hieu": "D/2020/QH14", "tinh_trang": "con_hieu_luc", "chu_tinh_trang": "Còn",
             "ngay_hieu_luc": None, "ngay_het": None, "ten": None},
        ]
        kho = [(1, "a/2020/qh14", "con_hieu_luc", None),
               (2, "B/2020/QH14", "het_hieu_luc", None),       # vbpl nói còn: chỉ báo lệch
               (3, "C/2020/QH14", "chua_ro", date(2020, 1, 1)),  # người đặt tay
               (4, "D/2020/QH14", None, None)]
        kh = btv.ke_hoach(dong, kho, dat_tay={3})
        self.assertEqual([(m["document_id"], m["thanh"]) for m in kh["doi"]],
                         [(1, "het_hieu_luc"), (4, "con_hieu_luc")])
        self.assertEqual([m["document_id"] for m in kh["lech"]], [2])
        self.assertEqual([m["document_id"] for m in kh["ngay"]], [2])
        self.assertEqual(kh["so_khop"], 4)

    def test_tu_choi_tep_doc_nham_cot(self):
        dong = [{"so_hieu": f"{i}/2020/QH14", "tinh_trang": None, "chu_tinh_trang": "?",
                 "ngay_hieu_luc": None, "ngay_het": None, "ten": None} for i in range(10)]
        with self.assertRaises(ValueError):
            btv.doi_chieu_vbpl(dong)


class BanTinTests(unittest.TestCase):
    def test_moi_tu_so_gan_trang_thai(self):
        bay_gio = datetime.now(timezone.utc)
        so = {
            "u1": {"key": "local:a.pdf", "luc": bay_gio.isoformat(), "so_hieu": "1/2026/NĐ-CP"},
            "u2": {"key": "local:b.pdf", "luc": bay_gio.isoformat(), "so_hieu": "2/2026/NĐ-CP"},
            "u3": {"key": "local:c.pdf", "luc": bay_gio.isoformat()},
            "u4": {"key": "local:d.pdf", "luc": (bay_gio - timedelta(days=90)).isoformat()},
        }
        cur = _Cur(rows=[("local:a.pdf", 10, "A", True, True, "1/2026/NĐ-CP", None, "chua_ro"),
                         ("local:b.pdf", 11, "B", False, True, "2/2026/NĐ-CP", None, None)])
        ra = btv._moi_tu_so(cur, so, bay_gio - timedelta(days=30))
        tt = {x["url"]: x["trang_thai"] for x in ra}
        self.assertEqual(tt, {"u1": "da_vao_kho", "u2": "cho_duyet", "u3": "cho_hoc"})
        self.assertIn("'da_go:%%'", cur.sql[0])            # % đã nhân đôi (có tham số)

    def test_het_tu_vbpl_loc_theo_khoang(self):
        hom_nay = date(2026, 12, 9)
        lan = {"ngay_het": [{"so_hieu": "X", "ngay": "2026-12-20"},
                            {"so_hieu": "Y", "ngay": "2026-12-01"},
                            {"so_hieu": "Z", "ngay": "2027-06-01"}]}
        self.assertEqual([x["so_hieu"] for x in btv._het_tu_vbpl(lan, hom_nay, 30, True)], ["X"])
        self.assertEqual([x["so_hieu"] for x in btv._het_tu_vbpl(lan, hom_nay, 30, False)], ["Y"])


class LichChayTests(unittest.TestCase):
    def test_lich_lay_van_ban_moi_hang_ngay(self):
        info = lich_chay.LICH["theo doi nguon web"]
        d = lich_chay.phan_tich_dong(info["cai"].format(repo="/home/pc/hds-ai-full"))
        self.assertEqual(lich_chay.mo_ta_lich(d["bieu_thuc"]), "Hằng ngày lúc 06:30")
        self.assertEqual(lich_chay._thong_tin(d["nhan"])["ma"], "nguon-web")


if __name__ == "__main__":
    unittest.main()
