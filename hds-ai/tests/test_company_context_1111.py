"""company_context — các mục rà soát 11/11/2026 (A2, E5, G1, H1, H3, I5, I8).

Hỏng ở đây phần lớn KHÔNG có triệu chứng: bot vẫn trả lời, chỉ là trả lời bằng
CCCD/lương của nhân viên cho vai không được xem (A2), không nhận ra khách gọi
bằng tên có dấu (H1), hay báo "không có file" cho một tệp hỏng đang nằm trong
kho (H3).

Test thuần: con trỏ CSDL là đồ giả, không chạm CSDL thật, không gọi mạng
(update.sh chạy bộ test ngay trên máy chủ production).
"""
import unittest
from unittest import mock

from app import company_context as cc
from app import rag, van_ban


class _Cur:
    """Con trỏ giả: `tra(sql, params)` trả danh sách dòng cho từng câu SQL."""

    def __init__(self, tra):
        self.tra = tra
        self.goi = []
        self._rows = []

    def execute(self, sql, params=None):
        self.goi.append((sql, params))
        self._rows = list(self.tra(sql, params))

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


# id, title, summary, person_folder, access_level, department_id, client_id
HO_SO = [
    (1, "Ngân — CCCD", "CCCD số 001190012345", "Ngân", "internal", None, None),
    (2, "Ngân — HĐLĐ", "Lương 30 triệu", "Ngân", "internal", None, None),
    (3, "Mai — CV", "Sinh 1995", "Mai", "internal", None, None),
]
DOAN = [(1, "Số CCCD 001190012345"), (2, "Mức lương 30.000.000"), (3, "Ngày sinh 1995")]


def _tra_hr(sql, params):
    if "FROM documents d" in sql and "ho_so_ns" in sql:
        return HO_SO
    if "FROM chunks" in sql:
        ids = set(params[0])
        return [r for r in DOAN if r[0] in ids]
    return []


class QuyenHoSoNhanSuTests(unittest.TestCase):
    """A2: khối DỮ LIỆU CÔNG TY từng đưa nguyên văn hồ sơ nhân sự cho mọi vai."""

    def test_khong_mo_duoc_thi_chi_con_con_so(self):
        cur = _Cur(_tra_hr)
        text = "\n".join(cc._hr_block(cur, mo=lambda doc: False))
        for bi_mat in ("Ngân", "Mai", "001190012345", "30 triệu", "CCCD", "Lương"):
            self.assertNotIn(bi_mat, text, bi_mat)
        self.assertIn("2 bộ hồ sơ = 2 nhân sự", text)
        self.assertIn("3 giấy tờ", text)
        self.assertNotIn("NỘI DUNG TRÍCH", text)
        self.assertFalse(any("FROM chunks" in s for s, _ in cur.goi),
                         "không mở được thì không đọc cả đoạn nội dung")

    def test_mo_duoc_thi_doc_bang_mot_truy_van(self):
        cur = _Cur(_tra_hr)
        text = "\n".join(cc._hr_block(cur, mo=lambda doc: True))
        self.assertIn("Ngân (2 giấy tờ)", text)
        self.assertIn("Mức lương 30.000.000", text)
        self.assertIn("DANH MỤC ĐẦY ĐỦ", text)
        lay_doan = [p for s, p in cur.goi if "FROM chunks" in s]
        self.assertEqual(len(lay_doan), 1, "E5: một truy vấn ANY cho mọi hồ sơ")
        self.assertEqual(sorted(lay_doan[0][0]), [1, 2, 3])

    def test_mo_duoc_mot_phan(self):
        cur = _Cur(_tra_hr)
        text = "\n".join(cc._hr_block(cur, mo=lambda doc: doc["id"] == 3))
        self.assertIn("Mai", text)
        self.assertIn("Ngày sinh 1995", text)
        self.assertNotIn("Ngân", text)
        self.assertNotIn("001190012345", text)
        self.assertIn("1 bộ khác", text)
        self.assertIn("2 giấy tờ khác", text)

    def test_mac_dinh_la_dong(self):
        text = "\n".join(cc._hr_block(_Cur(_tra_hr)))
        self.assertNotIn("Ngân", text)

    def test_quyen_mo_khi_chua_truyen_vai(self):
        self.assertTrue(cc._quyen_mo_ho_so_ns(None, [], True)({"id": 1}))
        self.assertFalse(cc._quyen_mo_ho_so_ns(None, [1], False)({"id": 1}))

    def test_khong_doc_duoc_ma_tran_thi_khoa(self):
        with mock.patch.object(rag, "load_access_rules", return_value=None):
            mo = cc._quyen_mo_ho_so_ns("chuyen_vien", [1], False, dept_codes=["DN"])
        self.assertFalse(mo(cc._doc_quyen(1, "internal", None, None)))

    def test_theo_ma_tran(self):
        luat = {("tro_ly", "*", "ho_so_ns"): False, ("ban_qt", "*", "ho_so_ns"): True,
                ("chuyen_vien", "NS", "ho_so_ns"): True}
        doc = cc._doc_quyen(1, "internal", None, None)
        with mock.patch.object(rag, "load_access_rules", return_value=luat), \
                mock.patch.object(rag, "tai_lieu_cong_khai_ids", return_value=frozenset()):
            self.assertFalse(cc._quyen_mo_ho_so_ns("tro_ly", [1], False,
                                                   dept_codes=["NS"])(doc))
            self.assertTrue(cc._quyen_mo_ho_so_ns("chuyen_vien", [1], False,
                                                  dept_codes=["NS"])(doc))
            self.assertFalse(cc._quyen_mo_ho_so_ns("chuyen_vien", [2], False,
                                                   dept_codes=["DN"])(doc))

    def test_can_open_doc_loi_thi_khoa(self):
        with mock.patch.object(rag, "load_access_rules", return_value={("x", "*", "y"): 1}), \
                mock.patch.object(rag, "can_open_doc", side_effect=RuntimeError("hỏng")):
            mo = cc._quyen_mo_ho_so_ns("chuyen_vien", [1], False)
        with mock.patch.object(rag, "can_open_doc", side_effect=RuntimeError("hỏng")):
            self.assertFalse(mo({"id": 1}))

    def test_staff_person_index_loc_theo_quyen(self):
        rows = [("Ngân", 1, "Ngân — CCCD", "internal", None, None),
                ("Mai", 3, "Mai — CV", "internal", None, None)]

        class _Phien:
            def __init__(self, cur):
                self.cur = cur

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def cursor(self):
                return self

        cur = _Cur(lambda s, p: rows)
        phien = _Phien(cur)
        phien.execute, phien.fetchall = cur.execute, cur.fetchall
        with mock.patch.object(cc.db, "session", return_value=phien):
            self.assertEqual(cc.staff_person_index([1], False), {},
                             "chưa truyền vai thì vai thường không nhận tên bộ nào")
            self.assertEqual(set(cc.staff_person_index([1], True)), {"Ngân", "Mai"})
            with mock.patch.object(cc, "_quyen_mo_ho_so_ns",
                                   return_value=lambda d: d["id"] == 3):
                self.assertEqual(cc.staff_person_index([1], False, role="tro_ly"),
                                 {"Mai": [(3, "Mai — CV")]})

    def test_ban_do_kho_che_ten_bo(self):
        text = "\n".join(cc._warehouse_lines(
            [("ho_so_ns", False, 3)], staff_folders=[("Mai", 1)], client_count=2,
            staff_hidden=1))
        self.assertIn("2 BỘ hồ sơ = 2 nhân sự (Mai, 1 bộ khác", text)


class DemBanDoKhoTests(unittest.TestCase):
    """G1: bản đồ kho nạp mọi câu nội bộ — không quét documents mỗi lượt."""

    def setUp(self):
        cc._xoa_dem()
        self.addCleanup(cc._xoa_dem)

    @staticmethod
    def _tra(sql, params):
        if "GROUP BY 1, 2" in sql:
            return [("law", False, 10), ("ho_so_ns", False, 2)]
        if "person_folder, id" in sql:
            return [("Mai", 3, "internal", None, None), ("Ngân", 1, "internal", None, None)]
        if "count(*) FROM clients" in sql:
            return [(5,)]
        return []

    def test_dem_theo_pham_vi_va_che_theo_vai(self):
        cur = _Cur(self._tra)
        a = cc._warehouse_block(cur, dept_ids=[2, 1], is_banqt=False)
        n = len(cur.goi)
        self.assertEqual(n, 3)
        b = cc._warehouse_block(cur, dept_ids=[1, 2], is_banqt=False)
        self.assertEqual(len(cur.goi), n, "lượt 2 cùng phạm vi phải lấy từ đệm")
        self.assertEqual(a, b)
        self.assertNotIn("Mai", "\n".join(a), "chưa truyền vai → che tên bộ")
        # Ban QT là khoá đệm khác: phiên RLS khác thì không dùng chung số.
        c = cc._warehouse_block(cur, dept_ids=[1, 2], is_banqt=True)
        self.assertEqual(len(cur.goi), n + 3)
        self.assertIn("Mai, Ngân", "\n".join(c))

    def test_loi_khong_dem(self):
        def hong(sql, params):
            raise RuntimeError("mất kết nối")
        self.assertEqual(cc._warehouse_block(_Cur(hong), dept_ids=[1]), [])
        cur = _Cur(self._tra)
        self.assertTrue(cc._warehouse_block(cur, dept_ids=[1]))
        self.assertEqual(len(cur.goi), 3, "lỗi lượt trước không được đệm lại")


class NhanKhachTheoTenTests(unittest.TestCase):
    """H1: token câu hỏi đã bỏ dấu, tên trong CSDL còn dấu."""

    KHACH = [(1, "Công ty TNHH Thành Đạt", "TD01", None),
             (2, "Công ty CP Vinapharma", None, 7),
             (3, "Công ty Đông Á", "DA", None)]

    def setUp(self):
        cc._xoa_dem()
        self.addCleanup(cc._xoa_dem)

    def _cur(self):
        return _Cur(lambda s, p: self.KHACH if "FROM clients" in s else [])

    def test_ten_co_dau_duoc_nhan(self):
        hits = cc.detect_clients(self._cur(), "Hồ sơ của Thành Đạt đến đâu rồi?", [], True)
        self.assertEqual([h[0] for h in hits], [1])
        hits = cc.detect_clients(self._cur(), "khach thanh dat co may vu", [], True)
        self.assertEqual([h[0] for h in hits], [1])

    def test_ma_khach_va_loc_phong(self):
        self.assertEqual([h[0] for h in cc.detect_clients(
            self._cur(), "tình hình vinapharma", [1], False)], [],
            "khách phòng 7 không hiện cho người phòng 1")
        self.assertEqual([h[0] for h in cc.detect_clients(
            self._cur(), "tình hình vinapharma", [7], False)], [2])
        self.assertEqual([h[0] for h in cc.detect_clients(
            self._cur(), "khách TD01 có mấy vụ", [], False)], [1])

    def test_cau_thuong_khong_khop_nham(self):
        self.assertEqual(cc.detect_clients(
            self._cur(), "thủ tục thành lập doanh nghiệp", [], True), [])

    def test_danh_muc_duoc_dem(self):
        cur = self._cur()
        cc.detect_clients(cur, "Thành Đạt", [], True)
        cc.detect_clients(cur, "Vinapharma", [], True)
        self.assertEqual(len(cur.goi), 1)


class FileChuaDocDuocTests(unittest.TestCase):
    """H3: lọc theo token câu hỏi trong SQL trước khi LIMIT."""

    def test_loc_trong_sql_bang_tham_so(self):
        cur = _Cur(lambda s, p: [("CV.pdf", "8. HỒ SƠ NHÂN SỰ/Ngân", "Hỏng", "")])
        out = cc._unreadable_block(cur, "sơ yếu lý lịch của Ngân")
        self.assertTrue(out)
        sql, params = cur.goi[0]
        self.assertIn("LIKE ANY(%s)", sql)
        self.assertLess(sql.index("LIKE ANY"), sql.index("LIMIT"))
        self.assertNotIn("'%", sql, "không viết % trần trong chuỗi SQL psycopg")
        self.assertIn("%ngan%", params[2])
        self.assertNotIn("Drive", "\n".join(out))

    def test_cau_khong_co_token_thi_khong_hoi_csdl(self):
        cur = _Cur(lambda s, p: [])
        self.assertEqual(cc._unreadable_block(cur, "cho tôi file pdf"), [])
        self.assertEqual(cur.goi, [])

    def test_bang_bo_dau_cho_translate(self):
        self.assertEqual(len(cc._CHU_CO_DAU), len(cc._BO_DAU_THANH))
        self.assertTrue(len(cc._BO_DAU_TU) > len(cc._BO_DAU_THANH))
        bang = dict(zip(cc._CHU_CO_DAU, cc._BO_DAU_THANH))
        self.assertEqual("".join(bang.get(c, c) for c in "hồ sơ nhân sự đặng"),
                         "ho so nhan su dang")

    def test_thoat_ky_tu_like(self):
        self.assertEqual(cc._like_chua("a%b_c\\"), "%a\\%b\\_c\\\\%")


class TranVaMaChetTests(unittest.TestCase):
    def test_tran_duong(self):
        """E5: 0 = vô hạn từng bung 333 khách và ~290 nghìn ký tự nhân sự."""
        for ten in ("MAX_CLIENTS", "MAX_MATTERS", "MAX_NOTE_CHARS", "MAX_SUMMARY_CHARS",
                    "MAX_FINANCE_CHARS", "MAX_WORK_CHARS", "MAX_HR_CHARS",
                    "ROSTER_DETAIL_MAX"):
            self.assertGreater(getattr(cc, ten), 0, ten)

    def test_fold_giong_ban_cu(self):
        for s in ("Công ty  TNHH_Thành Đạt ", "ĐỒNG Á", "", None, "Nguyễn\tVăn\nAn"):
            self.assertEqual(cc._fold(s), " ".join(van_ban._fold(s or "")
                                                   .replace("_", " ").split()))

    def test_ma_chet_da_go(self):
        for ten in ("_DOC_TOPIC_WORDS", "is_directory_query", "_tree_staff"):
            self.assertFalse(hasattr(cc, ten), ten)


if __name__ == "__main__":
    unittest.main()
