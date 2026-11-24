"""Thư mục tên người dưới ngăn hồ sơ nhân sự (auto_learn.resolve_labels) —
bản đồ nhãn giả, không chạm CSDL.

Trước 11/11/2026 lấy đoạn SÂU NHẤT không phải nhãn: 'HỒ SƠ NHÂN SỰ/Ngân/Bằng
cấp/x.pdf' ra người = 'Bằng cấp', nhân viên hỏi qua HDS Work không thấy hồ sơ
của chính mình (tich_hop_vu_viec so person_folder với thư mục tên của họ)."""
import unittest
from unittest import mock

from app import auto_learn

CATS = {"ho so nhan su": {"doc_type": "ho_so_ns", "access_level": "internal"},
        "van ban phap luat": {"doc_type": "law", "access_level": "public"}}
SUBS = {"hop dong": "hop_dong"}


class ThuMucNhanSu(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(auto_learn, "_load_map",
                              lambda: (CATS, SUBS, {"ho so khach hang"}))
        p.start()
        self.addCleanup(p.stop)

    def _nguoi(self, parts):
        labels, ly_do = auto_learn.resolve_labels(parts)
        self.assertIsNone(ly_do)
        return labels.get("title_context")

    def test_thu_muc_con_sau_ten_nguoi_khong_thay_ten(self):
        self.assertEqual(self._nguoi(["8. HỒ SƠ NHÂN SỰ", "Ngân", "Bằng cấp"]), "Ngân")
        self.assertEqual(self._nguoi(["8. HỒ SƠ NHÂN SỰ", "Ngân", "Bằng cấp", "2024"]), "Ngân")

    def test_tep_ngay_trong_thu_muc_nguoi(self):
        self.assertEqual(self._nguoi(["8. HỒ SƠ NHÂN SỰ", "Mai"]), "Mai")

    def test_tep_nam_thang_trong_ngan_khong_co_nguoi(self):
        self.assertIsNone(self._nguoi(["8. HỒ SƠ NHÂN SỰ"]))

    def test_bo_qua_doan_la_nhan_duoi_ngan(self):
        self.assertEqual(self._nguoi(["8. HỒ SƠ NHÂN SỰ", "Hợp đồng", "Ngân"]), "Ngân")

    def test_ngan_nhan_su_long_trong_thu_muc_khac(self):
        self.assertEqual(self._nguoi(["Công ty", "8. HỒ SƠ NHÂN SỰ", "Ngân", "CCCD"]), "Ngân")


if __name__ == "__main__":
    unittest.main()
