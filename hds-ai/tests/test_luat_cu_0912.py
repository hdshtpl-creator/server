"""Loại văn bản đã bị thay thế / bãi bỏ khỏi căn cứ (rag.loc_van_ban_cu, 09/12/2026).

Quy tắc chủ dự án chốt: chỉ bỏ văn bản mà kho có văn bản sau thay thế/bãi bỏ
(nhãn het_hieu_luc). Không lọc theo tuổi.
"""
import os
import unittest

os.environ.setdefault("HDS_TEST_KHONG_CSDL", "1")

from app import rag  # noqa: E402


def doan(so_hieu, hl="con_hieu_luc", loai=None, doc_type="law", ngay=None):
    return {"doc_type": doc_type, "so_hieu": so_hieu, "trang_thai_hieu_luc": hl,
            "loai_van_ban": loai, "ngay_ban_hanh": ngay, "section_title": None,
            "document_id": hash(so_hieu) % 10000}


BLLD = doan("45/2019/QH14", "het_hieu_luc_mot_phan", "Bộ luật")
ND145 = doan("145/2020/NĐ-CP", "het_hieu_luc_mot_phan", "Nghị định")
ND27 = doan("27/2014/NĐ-CP", "het_hieu_luc", "Nghị định")
ND02 = doan("02/2000/NĐ-CP", "con_hieu_luc", "Nghị định")
TT03 = doan("03/2005/TT-BKH", "chua_ro", "Thông tư")
BAN_AN = doan("196/2025/KDTM", None, doc_type="ban_an")


def so(ds):
    return [c["so_hieu"] for c in ds]


class LocVanBanCu(unittest.TestCase):
    def test_chi_bo_van_ban_da_bi_thay_the(self):
        giu, n = rag.loc_van_ban_cu([BLLD, ND145, ND27, ND02, TT03, BAN_AN],
                                    "phạt 3 tháng lương có đúng không", nam_nay=2026)
        self.assertEqual(n, 1)
        self.assertNotIn("27/2014/NĐ-CP", so(giu))

    def test_van_ban_cu_khong_ai_thay_thi_con_hieu_luc(self):
        """Văn bản 20+ năm không có văn bản sau thay/bỏ → giữ (chủ dự án, 09/12)."""
        giu, n = rag.loc_van_ban_cu([ND02, TT03], "x", nam_nay=2026)
        self.assertEqual(n, 0)

    def test_het_hieu_luc_mot_phan_van_giu(self):
        self.assertEqual(rag.loc_van_ban_cu([BLLD, ND145], "x", nam_nay=2026)[1], 0)

    def test_neu_dich_danh_thi_giu(self):
        for cau in ("Nghị định 27/2014 quy định gì", "theo NĐ 27/2014/NĐ-CP thì sao"):
            giu, _ = rag.loc_van_ban_cu([BLLD, ND27], cau, nam_nay=2026)
            self.assertIn("27/2014/NĐ-CP", so(giu), cau)

    def test_hoi_ve_nam_da_qua_thi_khong_loc(self):
        for cau in ("trước năm 2019 quy định thế nào", "thời điểm 2012 áp dụng gì", "vào 2015"):
            self.assertEqual(rag.loc_van_ban_cu([BLLD, ND27], cau, nam_nay=2026)[1], 0, cau)

    def test_nam_trong_ten_bo_luat_khong_tat_loc(self):
        """Câu 885: "Căn cứ Bộ luật Lao động 2019" không phải hỏi lịch sử."""
        for cau in ("Căn cứ Bộ luật Lao động 2019 (điều 35, 40)", "theo BLDS 2015 thì sao"):
            self.assertEqual(rag.loc_van_ban_cu([BLLD, ND27], cau, nam_nay=2026)[1], 1, cau)

    def test_khong_bao_gio_bo_het_doan_luat(self):
        giu, n = rag.loc_van_ban_cu([ND27, BAN_AN], "x", nam_nay=2026)
        self.assertEqual((so(giu), n), (["27/2014/NĐ-CP", "196/2025/KDTM"], 0))


if __name__ == "__main__":
    unittest.main()
