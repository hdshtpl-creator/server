"""Sửa đổi THEO ĐIỀU + ngày tự hết hiệu lực (app/sua_dieu.py, 09/12/2026).

Quy tắc chủ dự án chốt 09/12/2026: văn bản vào kho đầu tiên là gốc; văn bản sau
sửa đổi thì nội dung cập nhật được ưu tiên thay bản gốc; không có văn bản
thay/bỏ/sửa thì coi như còn hiệu lực, trừ khi chính nội dung ghi ngày hết.

Test thuần: không CSDL, không mạng (update.sh chạy bộ này trên máy chủ).
"""
import os
import unittest
from contextlib import contextmanager
from datetime import date
from unittest import mock

os.environ.setdefault("HDS_TEST_KHONG_CSDL", "1")

from app import rag, sua_dieu, van_ban  # noqa: E402

HOM_NAY = date(2026, 12, 9)


def boc(text, so="76/2025/QH15"):
    return sua_dieu.boc_sua_dieu(text, so_hieu_minh=so)


def gon(ds):
    return [(d["loai"], d["dieu"], d.get("khoan"), d.get("diem")) for d in ds]


MO_DAU = ("LUẬT SỬA ĐỔI, BỔ SUNG MỘT SỐ ĐIỀU CỦA LUẬT DOANH NGHIỆP\n"
          "Căn cứ Hiến pháp nước Cộng hòa xã hội chủ nghĩa Việt Nam;\n"
          "Quốc hội ban hành Luật sửa đổi, bổ sung một số điều của Luật Doanh nghiệp "
          "số 59/2020/QH14 đã được sửa đổi, bổ sung một số điều theo Luật số 03/2022/QH15.\n")


def luat_sua(*muc, hieu_luc="Luật này có hiệu lực thi hành từ ngày 01 tháng 7 năm 2025."):
    than = "\n".join(muc)
    return (MO_DAU + "Điều 1. Sửa đổi, bổ sung một số điều của Luật Doanh nghiệp\n"
            + than + "\nĐiều 2. Hiệu lực thi hành\n" + hieu_luc + "\n")


# ---------------------------------------------------------------------------
# 1. Bộ bóc lệnh sửa đổi
# ---------------------------------------------------------------------------
class BocSuaDieu(unittest.TestCase):
    def test_sua_khoan_chu_dong(self):
        ds = boc(luat_sua("1. Sửa đổi, bổ sung khoản 2 Điều 13 như sau:\n"
                          "“2. Người đại diện theo pháp luật phải cư trú tại Việt Nam.”"))
        self.assertEqual(gon(ds), [("sua_khoan", "13", "2", None)])
        self.assertEqual(ds[0]["so_hieu_goc"], "59/2020/QH14")
        self.assertTrue(ds[0]["noi_dung"].startswith("2. Người đại diện"))

    def test_khong_nhat_luat_tung_sua_truoc_do_lam_dich(self):
        """'đã được sửa đổi … theo Luật số 03/2022/QH15' chỉ là lịch sử."""
        ds = boc(luat_sua("1. Sửa đổi, bổ sung khoản 2 Điều 13 như sau: “2. Nội dung.”"))
        self.assertEqual({d["so_hieu_goc"] for d in ds}, {"59/2020/QH14"})

    def test_bi_dong(self):
        ds = boc(luat_sua("1. Khoản 3 Điều 5 được sửa đổi, bổ sung như sau:\n“3. Nội dung mới.”"))
        self.assertEqual(gon(ds), [("sua_khoan", "5", "3", None)])

    def test_long_nhau_diem_cua_khoan(self):
        ds = boc(luat_sua(
            "17. Sửa đổi, bổ sung một số điểm của khoản 5 Điều 112 như sau:\n"
            "a) Sửa đổi, bổ sung điểm a như sau:\n“a) Theo quyết định của Đại hội đồng cổ đông;”;\n"
            "b) Bổ sung điểm d vào sau điểm c như sau:\n“d) Công ty hoàn lại vốn góp.”."))
        self.assertEqual(gon(ds), [("sua_diem", "112", "5", "a"), ("bo_sung_diem", "112", "5", "d")])
        self.assertEqual(ds[1]["sau"], "c")

    def test_khoan_ngu_canh_tu_dieu_cha(self):
        ds = boc(luat_sua(
            "6. Sửa đổi, bổ sung một số điểm, khoản của Điều 17 như sau:\n"
            "a) Sửa đổi, bổ sung điểm b khoản 2 như sau:\n“b) Cán bộ, công chức.”;\n"
            "b) Sửa đổi, bổ sung điểm b khoản 3 như sau:\n“b) Đối tượng không được góp vốn.”."))
        self.assertEqual(gon(ds), [("sua_diem", "17", "2", "b"), ("sua_diem", "17", "3", "b")])

    def test_thay_ca_dieu_khong_tach_theo_so_khoan_ben_trong(self):
        ds = boc(luat_sua(
            "1. Sửa đổi, bổ sung Điều 17 như sau:\n“Điều 17. Quyền thành lập doanh nghiệp\n"
            "1. Tổ chức, cá nhân có quyền thành lập.\n2. Tổ chức, cá nhân sau đây không có quyền.”"))
        self.assertEqual(gon(ds), [("sua_dieu", "17", None, None)])
        self.assertIn("2. Tổ chức, cá nhân sau đây", ds[0]["noi_dung"])

    def test_bo_sung_dieu_co_va_khong_co_vao_sau(self):
        ds = boc(luat_sua("1. Bổ sung Điều 30a vào sau Điều 30 như sau: “Điều 30a. Điều mới.”",
                          "2. Bổ sung Điều 41a như sau: “Điều 41a. Điều mới khác.”"))
        self.assertEqual([(d["loai"], d["dieu"], d["sau"]) for d in ds],
                         [("bo_sung_dieu", "30a", "30"), ("bo_sung_dieu", "41a", "41")])

    def test_bo_sung_khoan_khong_co_vao_sau(self):
        ds = boc(luat_sua("1. Bổ sung khoản 5a Điều 8 như sau: “5a. Thu thập thông tin.”"))
        self.assertEqual(gon(ds), [("bo_sung_khoan", "8", "5a", None)])

    def test_bai_bo_danh_sach(self):
        ds = boc(luat_sua("1. Bãi bỏ khoản 3 và khoản 4 Điều 26.",
                          "2. Bãi bỏ các Điều 104, 105 và 106."))
        self.assertEqual(gon(ds), [("bai_bo_khoan", "26", "3", None), ("bai_bo_khoan", "26", "4", None),
                                   ("bai_bo_dieu", "104", None, None), ("bai_bo_dieu", "105", None, None),
                                   ("bai_bo_dieu", "106", None, None)])

    def test_thay_tu_co_pham_vi(self):
        ds = boc(luat_sua("28. Thay thế từ “sách nhiễu” bằng từ “nhũng nhiễu” tại khoản 1 Điều 16."))
        self.assertEqual(len(ds), 1)
        d = ds[0]
        self.assertEqual((d["loai"], d["dieu"], d["khoan"], d["cum_tu_cu"], d["cum_tu_moi"]),
                         ("thay_cum_tu", "16", "1", "sách nhiễu", "nhũng nhiễu"))

    def test_hieu_luc_rieng_tung_khoan(self):
        ds = boc(luat_sua("1. Sửa đổi, bổ sung khoản 2 Điều 13 như sau: “2. A.”",
                          "2. Sửa đổi, bổ sung khoản 1 Điều 31 như sau: “1. B.”",
                          hieu_luc="1. Luật này có hiệu lực thi hành từ ngày 01 tháng 7 năm 2025.\n"
                                   "2. Khoản 2 Điều 1 của Luật này có hiệu lực thi hành từ ngày "
                                   "01 tháng 01 năm 2027."))
        hl = {d["dieu"]: d["ngay_hieu_luc"] for d in ds}
        self.assertIsNone(hl["13"])
        self.assertEqual(hl["31"], date(2027, 1, 1))

    def test_van_ban_dan_mot_dong_van_boc_duoc(self):
        """Chữ trích từ PDF hay bị dồn một dòng."""
        t = luat_sua("1. Sửa đổi, bổ sung khoản 2 Điều 13 như sau: “2. A.”",
                     "2. Bãi bỏ khoản 3 Điều 26.").replace("\n", " ")
        self.assertEqual(gon(boc(t)), [("sua_khoan", "13", "2", None), ("bai_bo_khoan", "26", "3", None)])

    def test_ngoac_kep_thang(self):
        ds = boc(luat_sua('1. Sửa đổi, bổ sung khoản 2 Điều 13 như sau: "2. Nội dung mới."'))
        self.assertEqual(gon(ds), [("sua_khoan", "13", "2", None)])

    def test_luat_thuong_khong_ra_dong_nao(self):
        t = ("LUẬT DOANH NGHIỆP\nĐiều 4. Giải thích từ ngữ\nTrong Luật này, các từ ngữ dưới đây "
             "được hiểu như sau:\n1. Bảo đảm an toàn là việc ...\nĐiều 5. Bảo đảm của Nhà nước\n"
             "1. Nhà nước công nhận sự tồn tại.\nĐiều 6. Hiệu lực thi hành\nLuật này có hiệu lực "
             "từ ngày 01 tháng 01 năm 2021. Luật Doanh nghiệp số 68/2014/QH13 hết hiệu lực.")
        self.assertEqual(boc(t, "59/2020/QH14"), [])

    def test_luat_sua_nhieu_luat_chon_dung_dich(self):
        t = ("LUẬT SỬA ĐỔI, BỔ SUNG MỘT SỐ ĐIỀU CỦA LUẬT ĐẦU TƯ CÔNG, LUẬT ĐẦU TƯ\n"
             "Quốc hội ban hành Luật sửa đổi, bổ sung một số điều của Luật Đầu tư công số "
             "39/2019/QH14, Luật Đầu tư số 61/2020/QH14, Luật Đầu tư theo phương thức đối tác "
             "công tư số 64/2020/QH14.\n"
             "Điều 1. Sửa đổi, bổ sung một số điều của Luật Đầu tư công\n"
             "1. Sửa đổi, bổ sung khoản 4 Điều 82 như sau: “4. A.”\n"
             "Điều 2. Sửa đổi, bổ sung điểm b khoản 2 Điều 12 của Luật Đầu tư theo phương thức "
             "đối tác công tư như sau: “b) B.”\n"
             "Điều 3. Sửa đổi, bổ sung một số điều của Luật Đầu tư\n"
             "1. Bãi bỏ điểm c khoản 1 Điều 75.\n"
             "Điều 4. Hiệu lực thi hành\nLuật này có hiệu lực thi hành từ ngày 01 tháng 3 năm 2022.")
        ds = boc(t, "03/2022/QH15")
        self.assertEqual([(d["so_hieu_goc"], d["loai"], d["dieu"]) for d in ds],
                         [("39/2019/QH14", "sua_khoan", "82"),
                          ("64/2020/QH14", "sua_diem", "12"),
                          ("61/2020/QH14", "bai_bo_diem", "75")])

    def test_dau_cach_cung_cua_ban_html(self):
        """24/2026/QH16: "của\\xa0Điều 6\\xa0như sau"."""
        ds = boc(luat_sua("1. Bổ sung một số điểm, khoản của\xa0Điều 6\xa0như sau:\n"
                          "a) Bổ sung điểm m vào sau điểm l khoản 1 như sau:\n“m) Kinh doanh khí N2O;”;\n"
                          "b) Bổ sung khoản 2a vào sau khoản 2 như sau:\n“2a. Chính phủ quy định.”."))
        self.assertEqual(gon(ds), [("bo_sung_diem", "6", "1", "m"), ("bo_sung_khoan", "6", "2a", None)])

    def test_tieu_de_dieu_dau_hai_cham_va_ngu_canh_tu_tieu_de(self):
        """44/2016/QĐ-UBND ("Điều 1:") và 22/2024/NQ-HĐND (khoản/Điều nằm ở tiêu đề)."""
        t = ("QUYẾT ĐỊNH\nĐiều 1: Sửa đổi Khoản 2 Điều 4 Quy định ban hành kèm theo Quyết định số "
             "16/2015/QĐ-UBND ngày 30/7/2015, như sau:\n“2. Các phòng chuyên môn.”\n"
             "Điều 2: Quyết định này có hiệu lực thi hành từ ngày 20/8/2016.")
        ds = boc(t, "44/2016/QĐ-UBND")
        self.assertEqual([(d["so_hieu_goc"],) + gon([d])[0] for d in ds],
                         [("16/2015/QĐ-UBND", "sua_khoan", "4", "2", None)])
        t = ("NGHỊ QUYẾT\nĐiều 1. Sửa đổi, bổ sung một số điểm tại khoản 1 Điều 6 của Quy định ban hành "
             "kèm theo Nghị quyết số 15/2021/NQ-HĐND như sau: 1. Sửa đổi, bổ sung điểm b như sau: "
             "“b) Phân bổ chi.”\n2. Sửa đổi, bổ sung điểm c như sau: “c) Định mức chi.”.\n"
             "Điều 2. Tổ chức thực hiện\n1. Giao Ủy ban nhân dân tỉnh.")
        ds = boc(t, "22/2024/NQ-HĐND")
        self.assertEqual(gon(ds), [("sua_diem", "6", "1", "b"), ("sua_diem", "6", "1", "c")])
        self.assertEqual({d["so_hieu_goc"] for d in ds}, {"15/2021/NQ-HĐND"})

    def test_noi_dung_khong_ngoac_kep(self):
        t = ("NGHỊ ĐỊNH\nĐiều 1. Sửa đổi khoản 1 Điều 7 Nghị định số 79/2013/NĐ-CP như sau:\n"
             "1. Nhà xuất bản do cơ quan trung ương trực tiếp phụ trách.\n"
             "Điều 2. Nghị định này có hiệu lực thi hành từ ngày 01 tháng 3 năm 2014.")
        ds = boc(t, "06/2014/NĐ-CP")
        self.assertEqual([(d["so_hieu_goc"],) + gon([d])[0] for d in ds],
                         [("79/2013/NĐ-CP", "sua_khoan", "7", "1", None)])
        self.assertTrue(ds[0]["noi_dung"].startswith("1. Nhà xuất bản"))

    def test_khong_ngoac_kep_ma_con_lenh_ben_trong_thi_bo(self):
        """"… như sau: I. Điều 4 được sửa đổi …" — không đoán ranh giới nội dung."""
        t = ("QUYẾT ĐỊNH\nĐiều 1. Sửa đổi, bổ sung một số Điều của Quy định ban hành kèm theo Quyết "
             "định số 28/2007/QĐ-UBND như sau: I. Điều 4 được sửa đổi, bổ sung như sau: Cấp lại bản "
             "chính giấy khai sinh.\nĐiều 2. Quyết định này có hiệu lực sau 10 ngày.")
        for d in boc(t, "105/2008/QĐ-UBND"):
            self.assertNotIn("Điều 4 được sửa đổi", d.get("noi_dung") or "")

    def test_menh_de_tu_neu_so_hieu_khac_thang_dich(self):
        t = ("NGHỊ ĐỊNH SỬA ĐỔI MỘT SỐ ĐIỀU CỦA NGHỊ ĐỊNH SỐ 63/2011/NĐ-CP\n"
             "Điều 1. Sửa đổi, bổ sung một số điều của Nghị định số 63/2011/NĐ-CP\n"
             "1. Sửa đổi, bổ sung khoản 1 Điều 8 như sau: “1. A.”\n"
             "2. Bãi bỏ khoản 3 Điều 5 Nghị định số 01/2021/NĐ-CP.\n"
             "Điều 2. Hiệu lực thi hành\nNghị định này có hiệu lực từ ngày 01 tháng 7 năm 2025.")
        ds = boc(t, "112/2025/NĐ-CP")
        self.assertEqual([(d["so_hieu_goc"], d["loai"], d["dieu"]) for d in ds],
                         [("63/2011/NĐ-CP", "sua_khoan", "8"), ("01/2021/NĐ-CP", "bai_bo_khoan", "5")])


# ---------------------------------------------------------------------------
# 2. Ngày tự hết hiệu lực
# ---------------------------------------------------------------------------
class NgayHetHieuLuc(unittest.TestCase):
    def kt(self, text, mong, ngay_hl=None):
        self.assertEqual(sua_dieu.boc_ngay_het_hieu_luc(text, ngay_hl), mong, text[:80])

    def test_co_ngay_het(self):
        self.kt("Điều 6. Quyết định này có hiệu lực thi hành kể từ ngày 01 tháng 01 năm 2020 "
                "đến hết ngày 31 tháng 12 năm 2024. Giao Chủ tịch", date(2025, 1, 1))
        self.kt("2. Quyết định này có hiệu lực thi hành kể từ ngày 01/01/2020 đến hết ngày "
                "31/12/2024./.", date(2025, 1, 1))
        self.kt("3. Thời gian thực hiện: Kể từ ngày Nghị quyết này có hiệu lực thi hành đến hết "
                "ngày 31/12/2027.", date(2028, 1, 1))
        self.kt("Nghị quyết này hết hiệu lực kể từ ngày 01 tháng 01 năm 2026.", date(2026, 1, 1))
        self.kt("Nghị định này có hiệu lực thi hành trong thời hạn 05 năm kể từ ngày 15 tháng 3 "
                "năm 2021.", date(2026, 3, 15))

    def test_thoi_han_tinh_tu_ngay_co_hieu_luc(self):
        self.kt("Nghị quyết này có hiệu lực trong thời hạn 02 năm kể từ ngày Nghị quyết này có "
                "hiệu lực thi hành.", date(2027, 7, 1), ngay_hl=date(2025, 7, 1))
        self.kt("Nghị quyết này có hiệu lực trong thời hạn 02 năm kể từ ngày Nghị quyết này có "
                "hiệu lực thi hành.", date(2027, 7, 1), ngay_hl="2025-07-01")

    def test_khong_phai_ngay_het_cua_ca_van_ban(self):
        for t in (
            "2. Quy định tại điểm c.4 khoản 1; khoản 4 Điều 19 Thông tư này thực hiện đến hết "
            "ngày 31 tháng 12 năm 2026.",
            "Nội dung tại khoản này chỉ áp dụng đến hết ngày 31 tháng 12 năm 2020.",
            "4. Kể từ ngày nghị quyết này có hiệu lực thi hành đến hết ngày 31 tháng 12 năm "
            "2025: Mức thu lệ phí",
            "Điều lệ được ban hành trước ngày Luật này có hiệu lực thi hành được tiếp tục thực "
            "hiện đến hết ngày 31 tháng 12 năm 2015.",
            "Nghị định này có hiệu lực thi hành kể từ ngày 01 tháng 7 năm 2025.",
            "Kể từ ngày Nghị định này có hiệu lực, Thông tư số 01/2010/TT-BTC hết hiệu lực.",
            # Lời văn trong ngoặc kép là nội dung SỬA văn bản khác, không phải hạn của chính nó.
            "Điều 1. Sửa đổi khoản 2 Điều 5 như sau: “2. Nghị định này có hiệu lực đến hết ngày "
            "31/12/2025.” Điều 2. Nghị định này có hiệu lực từ ngày 01/7/2025.",
        ):
            self.kt(t, None)

    def test_ca_sai_tu_chay_thu_kho_that(self):
        """Lượt chạy thử 09/12/2026 trên kho thật (sua-dieu-40.txt)."""
        # 52/2010/TT-BTC: giai đoạn trong biểu phí, không phải hạn của văn bản.
        self.kt("BIỂU MỨC THU PHÍ I. Từ khi Thông tư này có hiệu lực thi hành đến hết ngày "
                "31/12/2015 TT Phương tiện chịu phí", None)
        # 57/VBHN-VPQH: chỉ hết hạn một phần (xuống dòng giữa câu như bản PDF).
        self.kt("2. Nghị quyết này được thực hiện đến hết ngày 28 tháng 02 năm 2027, trừ quy\n"
                "định tại khoản 1 Điều 3, khoản 3 Điều 4.", None)
        # Năm OCR sai: hết trước cả ngày có hiệu lực.
        self.kt("2. Nghị quyết này được thực hiện đến hết ngày 28 tháng 02 năm 2021.", None,
                ngay_hl=date(2025, 2, 19))
        self.kt("2. Nghị quyết này được thực hiện đến hết ngày 28 tháng 02 năm 2027.", date(2027, 3, 1),
                ngay_hl=date(2025, 2, 19))

    def test_van_ban_sua_gia_han(self):
        rows = [{"loai": "sua_khoan", "hieu_luc": date(2025, 12, 1), "ngay_ban_hanh_sua": date(2025, 11, 1),
                 "noi_dung": "2. Nghị quyết này có hiệu lực đến hết ngày 31 tháng 12 năm 2027."}]
        self.assertEqual(sua_dieu.ngay_het_sau_sua(date(2026, 1, 1), rows, HOM_NAY), date(2028, 1, 1))

    def test_van_ban_gia_han_chua_toi_ngay_khong_tinh(self):
        rows = [{"loai": "sua_khoan", "hieu_luc": date(2027, 6, 1),
                 "noi_dung": "2. Nghị quyết này có hiệu lực đến hết ngày 31 tháng 12 năm 2027."}]
        self.assertEqual(sua_dieu.ngay_het_sau_sua(date(2026, 1, 1), rows, HOM_NAY), date(2026, 1, 1))


# ---------------------------------------------------------------------------
# 3. Áp dụng lúc trả lời
# ---------------------------------------------------------------------------
GOC = "59/2020/QH14"


def doan(dieu, than, so=GOC, did=1, ngay=date(2020, 6, 17), **kw):
    c = {"doc_type": "law", "so_hieu": so, "document_id": did, "ngay_ban_hanh": ngay,
         "source_locator": f"dieu:{dieu}", "trang_thai_hieu_luc": "het_hieu_luc_mot_phan",
         "content": f"[Luật Doanh nghiệp — Điều {dieu}]\n{than}", "section_title": None}
    c.update(kw)
    return c


def dong(loai, dieu, khoan=None, diem=None, noi_dung=None, hl=date(2025, 7, 1),
         sua="76/2025/QH15", bh=date(2025, 6, 17), **kw):
    r = {"so_hieu_goc": GOC, "so_hieu_sua": sua, "ten_sua": f"Luật số {sua}", "loai": loai,
         "dieu": dieu, "khoan": khoan, "diem": diem, "sau": None, "noi_dung": noi_dung,
         "cum_tu_cu": None, "cum_tu_moi": None, "mot_phan": False, "hieu_luc": hl,
         "ngay_ban_hanh_sua": bh}
    r.update(kw)
    return r


D13 = ("Điều 13. Người đại diện theo pháp luật\n1. Khoản một giữ nguyên.\n"
       "2. Khoản hai bản CŨ.\n3. Khoản ba giữ nguyên.")


def ap(items, rows, **kw):
    kw.setdefault("hom_nay", HOM_NAY)
    return sua_dieu.ap_dung_sua_dieu(items, rows, **kw)


class ApDungSuaDieu(unittest.TestCase):
    def test_thay_khoan_tai_cho(self):
        ra, tk = ap([doan("13", D13)], [dong("sua_khoan", "13", "2", noi_dung="2. Khoản hai bản MỚI.")])
        c = ra[0]["content"]
        self.assertIn("2. Khoản hai bản MỚI.", c)
        self.assertNotIn("bản CŨ", c)
        self.assertIn("1. Khoản một giữ nguyên.", c)
        self.assertIn("3. Khoản ba giữ nguyên.", c)
        self.assertNotIn("⟶ CẬP NHẬT", c)
        self.assertTrue(ra[0]["cap_nhat_sua_doi"])
        self.assertEqual(tk["doan_cap_nhat"], 1)

    def test_thay_diem_tai_cho(self):
        than = "Điều 17. Quyền góp vốn\n2. Không được:\na) Cơ quan nhà nước;\nb) Cán bộ CŨ;\nc) Người chưa thành niên."
        ra, _ = ap([doan("17", than)], [dong("sua_diem", "17", "2", "b", noi_dung="b) Cán bộ MỚI;")])
        c = ra[0]["content"]
        self.assertIn("b) Cán bộ MỚI;", c)
        self.assertNotIn("Cán bộ CŨ", c)
        self.assertIn("c) Người chưa thành niên.", c)

    def test_khong_thay_duoc_tai_cho_thi_ghep_kem(self):
        """Đoạn chỉ chứa nửa đầu Điều (khoản 2 nằm đoạn sau): ghép, không đoán."""
        ra, _ = ap([doan("13", "Điều 13. Người đại diện\n1. Khoản một.")],
                   [dong("sua_khoan", "13", "2", noi_dung="2. Khoản hai MỚI.")])
        c = ra[0]["content"]
        self.assertIn("1. Khoản một.", c)
        self.assertIn("⟶ CẬP NHẬT SỬA ĐỔI", c)
        self.assertIn("Khoản hai MỚI", c)

    def test_mot_phan_thi_ghep_khong_thay(self):
        ra, _ = ap([doan("13", D13)], [dong("sua_khoan", "13", "2", noi_dung="2. Bổ sung một câu.",
                                            mot_phan=True)])
        self.assertIn("bản CŨ", ra[0]["content"])
        self.assertIn("⟶ CẬP NHẬT SỬA ĐỔI", ra[0]["content"])

    def test_thay_ca_dieu_va_bo_phan_sau_cua_dieu(self):
        a = doan("13", "Điều 13. Cũ phần 1\n1. A cũ.")
        b = doan("13", "2. B cũ.\n3. C cũ.")
        ra, tk = ap([a, b], [dong("sua_dieu", "13", noi_dung="Điều 13. Người đại diện MỚI\n1. A mới.")])
        self.assertEqual(len(ra), 1)
        self.assertIn("A mới", ra[0]["content"])
        self.assertNotIn("A cũ", ra[0]["content"])
        self.assertTrue(ra[0]["content"].startswith("[Luật Doanh nghiệp — Điều 13]"))
        self.assertEqual(tk["doan_bo_trung"], 1)

    def test_bai_bo_dieu(self):
        ra, _ = ap([doan("26", "Điều 26. Hồ sơ cũ")], [dong("bai_bo_dieu", "26")])
        self.assertTrue(ra[0]["dieu_bi_bai_bo"])
        self.assertIn("ĐÃ BỊ BÃI BỎ", ra[0]["content"])
        self.assertNotIn("Hồ sơ cũ", ra[0]["content"])

    def test_bai_bo_khoan_tai_cho(self):
        ra, _ = ap([doan("13", D13)], [dong("bai_bo_khoan", "13", "2")])
        c = ra[0]["content"]
        self.assertNotIn("bản CŨ", c)
        self.assertIn("đã bị bãi bỏ", c)
        self.assertIn("3. Khoản ba giữ nguyên.", c)

    def test_sua_doi_chua_toi_hieu_luc(self):
        ra, tk = ap([doan("13", D13)], [dong("sua_khoan", "13", "2", noi_dung="2. Sắp tới.",
                                             hl=date(2027, 1, 1))])
        c = ra[0]["content"]
        self.assertIn("bản CŨ", c)              # hiện hành vẫn là bản cũ
        self.assertIn("SẮP THAY ĐỔI", c)
        self.assertTrue(ra[0]["sap_sua_doi"])
        self.assertNotIn("cap_nhat_sua_doi", ra[0])
        self.assertEqual(tk["doan_sap_sua"], 1)

    def test_ban_hop_nhat_da_gom_khong_ap_lai(self):
        c = doan("13", D13, so="67/VBHN-VPQH", did=7)
        ra, _ = ap([c], [dong("sua_khoan", "13", "2", noi_dung="2. Mới.")],
                   da_gom={(7, "76/2025/qh15")}, so_hieu_goc=lambda c: GOC.lower())
        self.assertEqual(ra[0]["content"], c["content"])

    def test_ban_goc_moi_hon_van_ban_sua_khong_ap(self):
        """Văn bản gốc nạp lại bản đã cập nhật (ban hành sau văn bản sửa)."""
        c = doan("13", D13, ngay=date(2025, 8, 1))
        ra, _ = ap([c], [dong("sua_khoan", "13", "2", noi_dung="2. Mới.")])
        self.assertEqual(ra[0]["content"], c["content"])

    def test_sua_nhieu_lan_lay_ban_moi_nhat(self):
        ra, _ = ap([doan("13", D13)], [
            dong("sua_khoan", "13", "2", noi_dung="2. Lần HAI.", hl=date(2026, 7, 1),
                 sua="10/2026/QH15", bh=date(2026, 3, 1)),
            dong("sua_khoan", "13", "2", noi_dung="2. Lần MỘT.")])
        c = ra[0]["content"]
        self.assertIn("2. Lần HAI.", c)
        self.assertNotIn("Lần MỘT", c)
        self.assertNotIn("bản CŨ", c)

    def test_thay_cum_tu(self):
        ra, _ = ap([doan("16", "Điều 16. Hành vi bị cấm\n1. Sách nhiễu, gây khó khăn; sách nhiễu.")],
                   [dong("thay_cum_tu", "16", "1", cum_tu_cu="sách nhiễu", cum_tu_moi="nhũng nhiễu")])
        self.assertIn("nhũng nhiễu", ra[0]["content"])
        self.assertTrue(ra[0]["cap_nhat_sua_doi"])

    def test_bo_sung_khoan_va_dieu_moi(self):
        ra, _ = ap([doan("8", "Điều 8. Nghĩa vụ\n5. Khoản năm."), doan("30", "Điều 30. Đăng ký")],
                   [dong("bo_sung_khoan", "8", "5a", noi_dung="5a. Thu thập thông tin.", sau="5"),
                    dong("bo_sung_dieu", "30a", noi_dung="Điều 30a. Điều mới.", sau="30")])
        self.assertIn("5a. Thu thập thông tin.", ra[0]["content"])
        self.assertIn("Điều 30a. Điều mới.", ra[1]["content"])

    def test_dieu_khong_bi_sua_khi_da_doi_chieu_du(self):
        ra, _ = ap([doan("5", "Điều 5. Bảo đảm của Nhà nước")],
                   [dong("sua_khoan", "13", "2", noi_dung="2. X.")], goc_da_doi_chieu={GOC})
        self.assertTrue(ra[0]["dieu_khong_bi_sua"])

    def test_chua_doi_chieu_du_thi_khong_khang_dinh(self):
        ra, _ = ap([doan("5", "Điều 5. Bảo đảm của Nhà nước")],
                   [dong("sua_khoan", "13", "2", noi_dung="2. X.")])
        self.assertNotIn("dieu_khong_bi_sua", ra[0])

    def test_khong_dung_van_ban_khac_va_tai_lieu_khong_phai_luat(self):
        khac = doan("13", D13, so="45/2019/QH14", did=2)
        hd = {"doc_type": "contract", "content": "2. Khoản hai bản CŨ.", "source_locator": "dieu:13",
              "so_hieu": GOC}
        ra, _ = ap([khac, hd], [dong("sua_khoan", "13", "2", noi_dung="2. Mới.")])
        self.assertEqual(ra[0]["content"], khac["content"])
        self.assertEqual(ra[1], hd)


# ---------------------------------------------------------------------------
# 4. Tầng trả lời (rag)
# ---------------------------------------------------------------------------
class TangTraLoi(unittest.TestCase):
    def test_goc_da_doi_chieu(self):
        moi_hon = [{"so_hieu_cu": GOC, "so_hieu": "76/2025/QH15", "loai": "sua_doi_bo_sung"},
                   {"so_hieu_cu": GOC, "so_hieu": "03/2022/QH15", "loai": "sua_doi_bo_sung"},
                   {"so_hieu_cu": "45/2019/QH14", "so_hieu": "85/2025/QH15", "loai": "sua_doi_bo_sung"}]
        rows = [{"so_hieu_goc": GOC, "so_hieu_sua": "76/2025/QH15"},
                {"so_hieu_goc": GOC, "so_hieu_sua": "03/2022/QH15"}]
        self.assertEqual(rag.goc_da_doi_chieu(moi_hon, rows), {GOC.lower()})
        # Thiếu dòng của một văn bản sửa → không khẳng định.
        self.assertEqual(rag.goc_da_doi_chieu(moi_hon, rows[:1]), set())
        # Bị thay thế/bãi bỏ (dù một phần) → không khẳng định.
        self.assertEqual(rag.goc_da_doi_chieu(
            moi_hon + [{"so_hieu_cu": GOC, "so_hieu": "99/2026/QH15", "loai": "bai_bo"}], rows), set())

    def test_loi_csdl_thi_tra_nguyen_nguon(self):
        @contextmanager
        def hong():
            raise RuntimeError("CSDL tắt")
            yield  # noqa: unreachable
        kept = [doan("13", D13)]
        ra, tk = rag.ap_sua_doi_luc_tra_loi(kept, [], hong)
        self.assertEqual(ra, kept)
        self.assertEqual(tk, {})

    def test_van_ban_tu_het_han_bi_gat(self):
        c = doan("3", "Điều 3. Mức thu", trang_thai_hieu_luc="het_hieu_luc", tu_het_han=date(2026, 1, 1))
        giu, n = rag.loc_van_ban_cu([c, doan("5", "Điều 5. Khác", so="45/2019/QH14", did=2)],
                                    "mức thu lệ phí", nam_nay=2026)
        self.assertEqual(n, 1)

    def _prompt(self, chunks):
        from app import settings
        with mock.patch.object(settings, "get_all", side_effect=lambda: dict(settings.DEFAULTS)), \
                mock.patch.object(rag.db, "session"):
            return rag.build_prompt("người đại diện theo pháp luật", chunks)

    def test_prompt_dieu_da_cap_nhat_khong_bao_co_the_da_doi(self):
        ra, _ = ap([doan("13", D13)], [dong("sua_khoan", "13", "2", noi_dung="2. Bản MỚI.")])
        p = self._prompt(ra)
        self.assertIn("ĐÃ CẬP NHẬT SỬA ĐỔI", p)
        self.assertNotIn("có thể đã đổi", p)

    def test_prompt_dieu_khong_bi_sua(self):
        ra, _ = ap([doan("5", "Điều 5. Bảo đảm")], [dong("sua_khoan", "13", "2", noi_dung="2. X.")],
                   goc_da_doi_chieu={GOC})
        p = self._prompt(ra)
        self.assertIn("KHÔNG nằm trong phần bị sửa", p)
        self.assertNotIn("có thể đã đổi", p)

    def test_prompt_tu_het_han_neu_ngay(self):
        c = doan("3", "Điều 3. Mức thu", trang_thai_hieu_luc="het_hieu_luc", tu_het_han=date(2026, 1, 1))
        self.assertIn("tự hết hiệu lực từ ngày 01/01/2026", self._prompt([c]))

    def test_chan_trang(self):
        ra, _ = ap([doan("13", D13), doan("5", "Điều 5. X"), doan("26", "Điều 26. Y")],
                   [dong("sua_khoan", "13", "2", noi_dung="2. Mới."), dong("bai_bo_dieu", "26")],
                   goc_da_doi_chieu={GOC})
        t = rag._canh_bao_hieu_luc("Theo [Nguồn 1].", ra)
        self.assertIn("đã cập nhật theo", t)
        self.assertNotIn("kiểm tra điều được dẫn", t)
        self.assertEqual(rag._canh_bao_hieu_luc("Theo [Nguồn 2].", ra), "Theo [Nguồn 2].")
        self.assertIn("ĐÃ BỊ BÃI BỎ", rag._canh_bao_hieu_luc("Theo [Nguồn 3].", ra))


# ---------------------------------------------------------------------------
# 5. Móc lúc học
# ---------------------------------------------------------------------------
class MocLucHoc(unittest.TestCase):
    def test_loi_bo_boc_khong_lam_hong_viec_hoc(self):
        cur = mock.MagicMock()
        with mock.patch.object(sua_dieu, "boc_sua_dieu", side_effect=ValueError("lạ")):
            van_ban._sau_hoc_sua_dieu(cur, "văn bản", {"so_hieu": "76/2025/QH15"}, doc_id=5)
        lenh = [c.args[0] for c in cur.execute.call_args_list]
        self.assertIn("ROLLBACK TO SAVEPOINT sau_hoc_sua_dieu", lenh)

    def test_ban_hop_nhat_khong_ghi_lenh_sua(self):
        cur = mock.MagicMock()
        with mock.patch.object(sua_dieu, "ghi_sua_dieu") as ghi, \
                mock.patch.object(sua_dieu, "ghi_ngay_het_hieu_luc"):
            van_ban._sau_hoc_sua_dieu(cur, luat_sua("1. Sửa đổi khoản 2 Điều 13 như sau: “2. A.”"),
                                      {"so_hieu": "67/VBHN-VPQH"}, doc_id=5)
        ghi.assert_not_called()


if __name__ == "__main__":
    unittest.main()
