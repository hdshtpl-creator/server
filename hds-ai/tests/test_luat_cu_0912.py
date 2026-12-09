"""Loại luật cũ khỏi căn cứ (rag.loc_van_ban_cu, 09/12/2026).

Ca thật qua Javis: câu lao động dẫn NĐ 27/2014 (hết hiệu lực), câu đăng ký
doanh nghiệp dẫn NĐ 02/2000 + TT 03/2005 mang nhãn "còn hiệu lực" sai.
"""
import os
import unittest

os.environ.setdefault("HDS_TEST_KHONG_CSDL", "1")

from app import rag  # noqa: E402


def doan(so_hieu, hl="con_hieu_luc", loai=None, doc_type="law", ngay=None, section=None):
    return {"doc_type": doc_type, "so_hieu": so_hieu, "trang_thai_hieu_luc": hl,
            "loai_van_ban": loai, "ngay_ban_hanh": ngay, "section_title": section,
            "document_id": hash(so_hieu) % 10000}


BLLD = doan("45/2019/QH14", "het_hieu_luc_mot_phan", "Bộ luật")
ND145 = doan("145/2020/NĐ-CP", "het_hieu_luc_mot_phan", "Nghị định")
ND27 = doan("27/2014/NĐ-CP", "het_hieu_luc", "Nghị định")
ND02 = doan("02/2000/NĐ-CP", "con_hieu_luc", "Nghị định")
TT03 = doan("03/2005/TT-BKH", "con_hieu_luc", "Thông tư")
LTM = doan("36/2005/QH11", "chua_ro", "Luật")
BAN_AN = doan("196/2025/KDTM", None, doc_type="ban_an")


def so(ds):
    return [c["so_hieu"] for c in ds]


class LocVanBanCu(unittest.TestCase):
    def test_bo_het_hieu_luc_va_duoi_luat_qua_cu(self):
        giu, n = rag.loc_van_ban_cu([BLLD, ND145, ND27, ND02, TT03, BAN_AN],
                                    "phạt 3 tháng lương có đúng không", nam_nay=2026)
        self.assertEqual(so(giu), ["45/2019/QH14", "145/2020/NĐ-CP", "196/2025/KDTM"])
        self.assertEqual(n, 3)

    def test_luat_cu_khong_bi_bo_vi_tuoi(self):
        """Luật Thương mại 2005 vẫn là luật nền — chỉ văn bản DƯỚI luật bị bỏ vì tuổi."""
        giu, n = rag.loc_van_ban_cu([LTM, TT03], "thời hiệu thương mại", nam_nay=2026)
        self.assertEqual(so(giu), ["36/2005/QH11"])

    def test_het_hieu_luc_mot_phan_van_giu(self):
        giu, n = rag.loc_van_ban_cu([ND145], "x", nam_nay=2026)
        self.assertEqual(n, 0)

    def test_neu_dich_danh_thi_giu(self):
        for cau in ("Nghị định 27/2014 quy định gì", "theo NĐ 27/2014/NĐ-CP thì sao"):
            giu, _ = rag.loc_van_ban_cu([BLLD, ND27], cau, nam_nay=2026)
            self.assertIn("27/2014/NĐ-CP", so(giu), cau)

    def test_hoi_ve_nam_da_qua_thi_khong_loc(self):
        giu, n = rag.loc_van_ban_cu([BLLD, ND27, ND02], "năm 2012 quy định thế nào", nam_nay=2026)
        self.assertEqual(n, 0)

    def test_khong_bao_gio_bo_het_doan_luat(self):
        giu, n = rag.loc_van_ban_cu([ND27, BAN_AN], "x", nam_nay=2026)
        self.assertEqual((so(giu), n), (["27/2014/NĐ-CP", "196/2025/KDTM"], 0))

    def test_tat_bang_cai_dat(self):
        giu, n = rag.loc_van_ban_cu([BLLD, ND02], "x", nam_nay=2026, tuoi=0)
        self.assertEqual(n, 0)
        giu, n = rag.loc_van_ban_cu([BLLD, ND27], "x", nam_nay=2026, tuoi=0)
        self.assertEqual(n, 1)          # hết hiệu lực vẫn bỏ

    def test_vbhn_nam_theo_ngay_ban_hanh_ban_hop_nhat(self):
        """VBHN 2018 của NĐ 05/2015 không bị bỏ vì tuổi (ban hành 2018)."""
        vbhn = doan("4753/VBHN-BLĐTBXH", "chua_ro", "Nghị định", ngay="2018-11-12")
        giu, n = rag.loc_van_ban_cu([BLLD, vbhn], "x", nam_nay=2026)
        self.assertEqual(n, 0)


if __name__ == "__main__":
    unittest.main()
