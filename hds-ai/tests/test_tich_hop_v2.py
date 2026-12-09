"""API v2 cho HDS Work: vụ việc, quyền theo vụ, kênh riêng, webhook, IP, tần suất.

Test THUẦN: update.sh chạy bộ này ngay trên máy chủ thật, nên mọi lối tới CSDL đều
bị vá (xem hds-ai-test-chay-tren-may-chu-that). RLS của hai mức work / work_khach
không kiểm được ở đây — phần đó chạy bằng deploy/kiem-thu-api-v2.py trên máy chủ.
"""
import contextlib
import hashlib
import hmac
import io
import json
import re
import tempfile
import threading
import unittest
import unittest.mock as mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import auto_learn, company_context, db, kho, rag, tich_hop, tich_hop_hoi, tich_hop_su_kien, tich_hop_vu_viec as vu


class QuyTacVu(unittest.TestCase):
    def test_thanh_vien_dung_duoc_tru_vu_huy(self):
        for tt in ("draft", "in_progress", "on_hold", "completed", "closed"):
            with self.subTest(tt=tt):
                self.assertTrue(vu.duoc_dung_vu("mai.tt", "ngan.nt", tt, True))
        self.assertFalse(vu.duoc_dung_vu("mai.tt", "ngan.nt", "cancelled", True))

    def test_nguoi_phu_trach_luon_dung_duoc_ke_ca_vu_huy(self):
        self.assertTrue(vu.duoc_dung_vu("ngan.nt", "ngan.nt", "cancelled", False))
        self.assertTrue(vu.duoc_dung_vu("ngan.nt", "ngan.nt", "in_progress", False))

    def test_nguoi_ngoai_vu_khong_dung_duoc(self):
        self.assertFalse(vu.duoc_dung_vu("hung.lv", "ngan.nt", "in_progress", False))
        self.assertFalse(vu.duoc_dung_vu("hung.lv", None, "in_progress", False))

    def test_chi_nhan_vien_active_moi_duoc_hoi(self):
        self.assertTrue(vu.nhan_vien_duoc_hoi("active", True))
        for tt, active in (("on_leave", True), ("inactive", False), ("terminated", False),
                           ("active", False), (None, True)):
            with self.subTest(tt=tt, active=active):
                self.assertFalse(vu.nhan_vien_duoc_hoi(tt, active))

    def test_thanh_vien_khu_trung_va_chu_thuong(self):
        self.assertEqual(vu.chuan_hoa_thanh_vien([{"username": "Mai.TT", "role": "member"},
                                                  {"username": "mai.tt", "role": "lead"},
                                                  {"username": "hung"}]),
                         [("mai.tt", "lead"), ("hung", None)])

    def test_mot_thanh_vien_sai_thi_tu_choi_ca_danh_sach(self):
        # Danh sách là THAY THẾ: lặng lẽ bỏ một người là rút quyền người đó.
        for xau in ("a", [{"role": "x"}], ["mai"], [{"username": "có dấu"}]):
            with self.subTest(xau=xau):
                with self.assertRaises(tich_hop.LoiTichHop):
                    vu.chuan_hoa_thanh_vien(xau)

    def test_trang_thai_vu(self):
        self.assertEqual(vu.chuan_hoa_trang_thai_vu(None), "in_progress")
        self.assertEqual(vu.chuan_hoa_trang_thai_vu(" Closed "), "closed")
        with self.assertRaises(tich_hop.LoiTichHop):
            vu.chuan_hoa_trang_thai_vu("Đang xử lý")

    def test_moc_thoi_gian(self):
        t = vu.doc_moc_thoi_gian("2026-12-31T23:59:59+07:00")
        self.assertEqual(t.utcoffset(), timedelta(hours=7))
        self.assertEqual(vu.doc_moc_thoi_gian("2026-12-31T16:59:59Z"), t)
        # Thiếu múi giờ → hiểu là giờ Việt Nam, không phải UTC của máy chủ.
        self.assertEqual(vu.doc_moc_thoi_gian("2026-12-31T23:59:59"), t)
        self.assertIsNone(vu.doc_moc_thoi_gian(""))
        self.assertIsNone(vu.doc_moc_thoi_gian(None))
        with self.assertRaises(tich_hop.LoiTichHop):
            vu.doc_moc_thoi_gian("31/12/2026")

    def test_updated_since_sai_la_loi_ben_goi(self):
        # Rơi xuống Postgres là HTTP 500 (InvalidDatetimeFormat). Phải dừng trước CSDL.
        with mock.patch.object(tich_hop.db, "session", side_effect=AssertionError("chạm CSDL")):
            with self.assertRaises(tich_hop.LoiTichHop):
                vu.danh_sach_vu("crm", tu_luc="abc")
            with self.assertRaises(tich_hop.LoiTichHop):
                tich_hop.danh_sach_tai_lieu("crm", tu_luc="abc")

    def test_doc_bool(self):
        self.assertIs(vu.doc_bool("true"), True)
        self.assertIs(vu.doc_bool("0"), False)
        self.assertIs(vu.doc_bool(False), False)
        self.assertIsNone(vu.doc_bool(""))
        with self.assertRaises(tich_hop.LoiTichHop):
            vu.doc_bool("có")

    def test_ma_ho_so_cu_khong_dung_lai_so_cu(self):
        self.assertEqual(vu.so_lon_nhat_ho_so_cu("1729", ["HS-1729-3", "HS-1729-12", "HS-17-99", "X"]), 12)
        self.assertEqual(vu.so_lon_nhat_ho_so_cu("1729", []), 0)
        self.assertEqual(vu.ma_ho_so_cu("1729", 13), "HS-1729-13")
        self.assertEqual(tich_hop.chuan_hoa_ma_ngoai(vu.ma_ho_so_cu("TEST-1", 1)), "HS-TEST-1-1")


class IpVaTanSuat(unittest.TestCase):
    def test_ds_ip(self):
        self.assertEqual(tich_hop.chuan_hoa_ds_ip("1.2.3.4, 10.0.0.0/24;1.2.3.4"),
                         ["1.2.3.4", "10.0.0.0/24"])
        self.assertEqual(tich_hop.chuan_hoa_ds_ip([]), [])
        with self.assertRaises(tich_hop.LoiTichHop):
            tich_hop.chuan_hoa_ds_ip("may-chu-hds")

    def test_ip_duoc_phep(self):
        self.assertTrue(tich_hop.ip_duoc_phep("9.9.9.9", []))     # chưa cấu hình = không giới hạn
        ds = ["1.2.3.4", "10.0.0.0/24"]
        self.assertTrue(tich_hop.ip_duoc_phep("1.2.3.4", ds))
        self.assertTrue(tich_hop.ip_duoc_phep("10.0.0.77", ds))
        self.assertFalse(tich_hop.ip_duoc_phep("1.2.3.5", ds))
        self.assertFalse(tich_hop.ip_duoc_phep("", ds))
        self.assertFalse(tich_hop.ip_duoc_phep("không phải ip", ds))

    def test_ip_that_khong_tin_phan_tu_dau_cua_x_forwarded_for(self):
        # Kẻ gọi tự điền IP được phép vào đầu XFF; Cloudflare nối IP thật ra sau.
        xff = {"x-forwarded-for": "1.2.3.4, 8.8.8.8, 127.0.0.1"}
        self.assertEqual(tich_hop.ip_that(xff, "127.0.0.1"), "8.8.8.8")

    def test_ip_that_uu_tien_cf_connecting_ip(self):
        h = {"cf-connecting-ip": "8.8.8.8", "x-forwarded-for": "1.2.3.4"}
        self.assertEqual(tich_hop.ip_that(h, "127.0.0.1"), "8.8.8.8")

    def test_ip_that_khong_tin_cf_khi_vao_thang_nginx(self):
        # 11/11/2026: máy LAN/Tailscale vào thẳng nginx tự điền CF-Connecting-IP;
        # nginx đặt X-Real-IP = địa chỉ máy đó nên phải dùng X-Real-IP.
        h = {"cf-connecting-ip": "1.2.3.4", "x-real-ip": "192.168.1.50",
             "x-forwarded-for": "1.2.3.4, 192.168.1.50"}
        self.assertEqual(tich_hop.ip_that(h, "127.0.0.1"), "192.168.1.50")
        h = {"cf-connecting-ip": "1.2.3.4", "x-real-ip": "100.90.1.2"}
        self.assertEqual(tich_hop.ip_that(h, "127.0.0.1"), "100.90.1.2")

    def test_ip_that_tin_cf_khi_qua_cloudflared_cung_may(self):
        h = {"cf-connecting-ip": "8.8.8.8", "x-real-ip": "127.0.0.1"}
        self.assertEqual(tich_hop.ip_that(h, "127.0.0.1"), "8.8.8.8")
        self.assertEqual(tich_hop.ip_that({"cf-connecting-ip": "8.8.8.8", "x-real-ip": "::1"}, "::1"), "8.8.8.8")

    def test_ip_that_ket_noi_khong_phai_loopback_bo_moi_header(self):
        h = {"cf-connecting-ip": "1.2.3.4", "x-real-ip": "1.2.3.4", "x-forwarded-for": "1.2.3.4"}
        self.assertEqual(tich_hop.ip_that(h, "10.0.0.5"), "10.0.0.5")
        # Địa chỉ kết nối không phải IP (TestClient ghi 'testclient') cũng không mở cửa header.
        self.assertEqual(tich_hop.ip_that(h, "testclient"), "testclient")
        self.assertFalse(tich_hop.ip_duoc_phep(tich_hop.ip_that(h, "testclient"), ["1.2.3.4"]))

    def test_ip_that_cf_rac_thi_bo_qua(self):
        h = {"cf-connecting-ip": "không phải ip", "x-real-ip": "127.0.0.1"}
        self.assertEqual(tich_hop.ip_that(h, "127.0.0.1"), "127.0.0.1")

    def test_ip_that_goi_thang_tu_noi_bo(self):
        self.assertEqual(tich_hop.ip_that({}, "127.0.0.1"), "127.0.0.1")
        self.assertEqual(tich_hop.ip_that({"x-forwarded-for": "127.0.0.1"}, "10.0.0.5"), "10.0.0.5")

    def test_gioi_han_tan_suat(self):
        g = tich_hop.GioiHanTanSuat(cua_so_giay=60)
        for i in range(3):
            g.kiem(1, 3, bay_gio=100.0 + i)
        with self.assertRaises(tich_hop.LoiTanSuat) as ctx:
            g.kiem(1, 3, bay_gio=110.0)
        self.assertEqual(ctx.exception.sau_giay, 51)
        g.kiem(2, 3, bay_gio=110.0)                 # khoá khác không ảnh hưởng
        g.kiem(1, 3, bay_gio=161.0)                 # hết cửa sổ
        g.kiem(1, 0, bay_gio=161.0)                 # 0 = tắt

    def test_gioi_han_dong_thoi_theo_nguoi(self):
        g = tich_hop.GioiHanDongThoi(toi_da=2)
        with g.giu("a"), g.giu("a"):
            with self.assertRaises(tich_hop.LoiTanSuat):
                with g.giu("a"):
                    pass
            with g.giu("b"):
                pass
        with g.giu("a"):                            # đã nhả
            pass
        self.assertEqual(g._dang, {})

    def test_loi_trong_luc_giu_van_nha(self):
        g = tich_hop.GioiHanDongThoi(toi_da=1)
        with self.assertRaises(RuntimeError):
            with g.giu("a"):
                raise RuntimeError
        self.assertEqual(g._dang, {})


class LocPhamVi(unittest.TestCase):
    """Lớp chặn thứ hai sau RLS, ngay trước khi đoạn vào prompt."""

    LUAT = {"chunk_id": 1, "document_id": 1, "doc_type": "law", "client_id": None, "access_level": "public"}
    MAU = {"chunk_id": 2, "document_id": 2, "doc_type": "mau_hd", "client_id": None, "access_level": "internal"}
    VU_MINH = {"chunk_id": 3, "document_id": 11, "doc_type": "ho_so_kh", "client_id": 5, "access_level": "client"}
    VU_KHAC = {"chunk_id": 4, "document_id": 99, "doc_type": "ho_so_kh", "client_id": 5, "access_level": "client"}
    NOI_BO = {"chunk_id": 5, "document_id": 50, "doc_type": "quy_trinh", "client_id": None, "access_level": "internal"}
    NHAN_SU = {"chunk_id": 6, "document_id": 60, "doc_type": "ho_so_ns", "client_id": None, "access_level": "internal"}
    MAU_CUA_KHACH = {"chunk_id": 7, "document_id": 70, "doc_type": "mau_hd", "client_id": 5, "access_level": "client"}
    DAN_VAO = {"chunk_id": None, "kind": "user_provided", "document_id": None}

    def _giu(self, kenh, pv):
        ds = [self.LUAT, self.MAU, self.VU_MINH, self.VU_KHAC, self.NOI_BO, self.NHAN_SU,
              self.MAU_CUA_KHACH, self.DAN_VAO]
        giu, bo = rag.loc_pham_vi_hds_work(ds, kenh, pv)
        self.assertEqual(len(giu) + bo, len(ds))
        return [c["chunk_id"] for c in giu]

    def test_nhan_vien_chi_thay_ke_chung_va_tai_lieu_duoc_phep(self):
        self.assertEqual(self._giu("work", {"doc_ids": frozenset({11}), "moi_vu": False}), [1, 2, 3, None])

    def test_nguoi_co_co_moi_vu_thay_moi_ho_so_khach(self):
        self.assertEqual(self._giu("work", {"doc_ids": frozenset(), "moi_vu": True}), [1, 2, 3, 4, 7, None])

    def test_khach_chi_thay_luat_va_tai_lieu_duoc_chia_se(self):
        self.assertEqual(self._giu("work_khach", {"doc_ids": frozenset({11}), "moi_vu": False}), [1, 3, None])

    def test_mat_ngu_canh_thi_khong_con_ho_so_nao(self):
        self.assertEqual(self._giu("work", None), [1, 2, None])
        self.assertEqual(self._giu("work_khach", None), [1, None])


class PhienCoPhamVi(unittest.TestCase):
    """db.session đặt danh sách vào phiên; chỉ hai mức HDS Work mới nhận."""

    def setUp(self):
        self.cau = []
        cur = mock.MagicMock()
        cur.execute.side_effect = lambda sql, ps=None: self.cau.append((sql, ps))
        conn = mock.MagicMock()
        conn.cursor.return_value.__enter__.return_value = cur

        @contextlib.contextmanager
        def _ket_noi(as_app=True):
            yield conn
        self.patch = mock.patch.object(db, "_connection", _ket_noi)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()

    def _gia_tri(self):
        for sql, ps in self.cau:
            if "app.doc_ids" in sql:
                return ps
        self.fail("Phiên không đặt app.doc_ids")

    def test_muc_work_nhan_danh_sach(self):
        with db.pham_vi([12, 11, 11], moi_vu=False):
            with db.session(role="work"):
                pass
        self.assertEqual(self._gia_tri(), ("11,12", "no"))

    def test_co_moi_vu(self):
        with db.pham_vi([], moi_vu=True):
            with db.session(role="work"):
                pass
        self.assertEqual(self._gia_tri(), ("", "yes"))

    def test_muc_noi_bo_khong_nhan_danh_sach(self):
        # Kết nối trong pool còn giá trị của lượt trước phải bị ghi đè về rỗng.
        with db.pham_vi([11], moi_vu=True):
            with db.session(role="internal"):
                pass
        self.assertEqual(self._gia_tri(), ("", "no"))

    def test_het_khoi_thi_mat_danh_sach(self):
        with db.pham_vi([11]):
            pass
        self.assertIsNone(db.pham_vi_hien_tai())
        with db.session(role="work"):
            pass
        self.assertEqual(self._gia_tri(), ("", "no"))

    def test_luong_phu_khong_co_ngu_canh_thi_khong_thay_ho_so(self):
        # Hỏng theo hướng đóng: rag.prepare tìm kệ luật trong ThreadPoolExecutor.
        with db.pham_vi([11], moi_vu=True):
            t = threading.Thread(target=lambda: db.session(role="work").__enter__())
            t.start()
            t.join()
        self.assertEqual(self._gia_tri(), ("", "no"))

    def test_muc_work_khong_bi_doi_thanh_public(self):
        with db.session(role="work_khach", client_id=5):
            pass
        vai = [ps for sql, ps in self.cau if "app.role" in sql]
        self.assertEqual(vai, [("work_khach",)])


class ChinhSachCsdl(unittest.TestCase):
    """Policy nằm trong SQL: kiểm cho khớp với lớp chặn trong Python."""

    @classmethod
    def setUpClass(cls):
        cls.sql = (Path(__file__).resolve().parent.parent / "sql" / "schema.sql").read_text(encoding="utf-8")

    def _policy(self, ten):
        m = re.search(rf"CREATE POLICY {ten} ON \w+ FOR SELECT USING \((.*?)\n\);", self.sql, re.S)
        self.assertIsNotNone(m, ten)
        return m.group(1)

    def test_hai_policy_deu_co_hai_muc_moi(self):
        for ten in ("chunk_access", "doc_access"):
            p = self._policy(ten)
            with self.subTest(ten=ten):
                self.assertIn("WHEN 'work' THEN", p)
                self.assertIn("WHEN 'work_khach' THEN", p)
                self.assertIn("(SELECT app_doc_ids())", p)
                # Mọi mức mới vẫn nằm sau chốt công nợ và trước ELSE false.
                self.assertTrue(p.strip().startswith("(doc_type IS DISTINCT FROM 'cong_no' OR app_can_finance())"))
                self.assertRegex(p, r"ELSE false\s+END\s*$")

    def test_any_truy_van_con_phai_ep_kieu(self):
        # `x = ANY ((SELECT mang))` vẫn bị hiểu là truy vấn con, so INT với INT[]:
        # lỗi này làm migration dừng giữa chừng trên máy chủ thật 04/11/2026.
        self.assertIsNone(re.search(r"ANY\s*\(\(SELECT [^)]*\(\)\)\)", self.sql))

    def test_tham_so_is_null_phai_ep_kieu(self):
        # psycopg 3 gửi tham số phía máy chủ: `%s IS NULL` không suy được kiểu nên
        # Postgres báo IndeterminateDatatype, kể cả khi giá trị không rỗng. Lỗi này chỉ
        # lộ khi chạy thật (POST /employees với nhân viên đã có trả 500 từ 03/10/2026).
        thu_muc = Path(__file__).resolve().parent.parent / "app"
        for tep in sorted(thu_muc.glob("*.py")):
            with self.subTest(tep=tep.name):
                self.assertIsNone(re.search(r"%s\s+IS\s+(NOT\s+)?NULL", tep.read_text(encoding="utf-8")))

    def test_xoa_va_tao_policy_kho_trong_mot_giao_dich(self):
        # Bảng bật RLS mà mất policy thì web trả rỗng, không báo lỗi.
        for ten in ("chunk_access", "doc_access"):
            with self.subTest(ten=ten):
                self.assertRegex(
                    self.sql,
                    rf"(?s)BEGIN;\nDROP POLICY IF EXISTS {ten} ON \w+;\nCREATE POLICY {ten} .*?\n\);\nCOMMIT;",
                )

    def test_ke_chung_khop_voi_python(self):
        for ten in ("chunk_access", "doc_access"):
            ke = re.search(r"doc_type IN \(([^)]*)\)", self._policy(ten)).group(1)
            self.assertEqual({x.strip().strip("'") for x in ke.split(",")}, set(db.KE_CHUNG_HDS_WORK))

    def test_ho_so_nhan_su_khong_nam_trong_ke_chung(self):
        self.assertNotIn("ho_so_ns", db.KE_CHUNG_HDS_WORK)
        self.assertNotIn("ho_so_kh", db.KE_CHUNG_HDS_WORK)
        self.assertNotIn("advisory", db.KE_CHUNG_HDS_WORK)

    def test_kenh_duoc_luu_trong_conversations(self):
        self.assertIn("CHECK (channel IN ('public','internal','portal','work','work_khach'))", self.sql)


class TepBienMatLucDangHoc(unittest.TestCase):
    """Tệp bị đổi tên/xoá vĩnh viễn trong lúc đang học (05/11/2026 trên máy thật:
    tài liệu đã xoá vĩnh viễn sống lại, active + đã duyệt, bot đọc được mãi)."""

    NHAN = {"doc_type": "ho_so_kh", "access_level": "client", "client_id": 1,
            "department_id": None, "matter_id": None}

    def _hoc(self, xoa_khi_embed, source_kind="local"):
        nhat_ky = []

        class Cur:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def execute(self, sql, ps=None):
                nhat_ky.append(sql)

            def fetchone(self):
                return (42,)

        class Conn:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                nhat_ky.append("COMMIT")
                return False

            def cursor(self):
                return Cur()

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.txt"
            p.write_text("Nội dung hợp đồng thuê kho dài đủ để qua bước trích xuất văn bản.", encoding="utf-8")

            def nhung(ds):
                if xoa_khi_embed:
                    p.unlink()
                return [[0.1, 0.2] for _ in ds]

            diag = {}
            with mock.patch.object(auto_learn, "embed", nhung), \
                    mock.patch.object(auto_learn, "summarize", return_value=""), \
                    mock.patch.object(auto_learn.db, "session", return_value=Conn()), \
                    mock.patch.object(auto_learn.db, "audit"), \
                    contextlib.redirect_stdout(io.StringIO()):
                ok = auto_learn.learn_one(p, self.NHAN, "local:a.txt", "md5", diagnostics=diag,
                                          source_kind=source_kind)
        return ok, diag, nhat_ky

    def test_tep_con_thi_giu(self):
        ok, diag, nk = self._hoc(False)
        self.assertTrue(ok)
        self.assertNotIn("tep_bien_mat", diag)
        self.assertFalse([q for q in nk if q.startswith("DELETE FROM documents")])

    def test_tep_mat_thi_xoa_ban_ghi_sau_commit(self):
        ok, diag, nk = self._hoc(True)
        self.assertFalse(ok)
        self.assertTrue(diag["tep_bien_mat"])
        chen = next(i for i, q in enumerate(nk) if "INSERT INTO documents" in q)
        commit = nk.index("COMMIT", chen)
        xoa = next(i for i, q in enumerate(nk) if q.startswith("DELETE FROM documents"))
        # Xoá trước commit thì lệnh xoá vĩnh viễn chạy song song không thấy dòng chưa commit.
        self.assertGreater(xoa, commit)

    def test_duong_drive_khong_doi(self):
        # Đường Drive học từ tệp tạm, tệp tạm mất không nói lên gì về tài liệu.
        ok, _diag, nk = self._hoc(True, source_kind="drive")
        self.assertTrue(ok)
        self.assertFalse([q for q in nk if q.startswith("DELETE FROM documents")])

    def test_hoc_file_khong_ghi_vao_danh_sach_loi(self):
        # Sau khi xoá vĩnh viễn không được để lại cả tên tệp trong ingest_failures.
        def hoc(path, labels, key, fp, replace_id=None, diagnostics=None, **k):
            diagnostics["tep_bien_mat"] = True
            return False

        with tempfile.TemporaryDirectory() as d:
            goc = Path(d)
            (goc / "a.txt").write_text("x", encoding="utf-8")
            with mock.patch.object(kho, "library_root", return_value=goc), \
                    mock.patch.object(kho.auto_learn, "resolve_labels", return_value=(self.NHAN, None)), \
                    mock.patch.object(kho, "_tai_lieu_theo_khoa", return_value={}), \
                    mock.patch.object(kho.auto_learn, "learn_one", hoc), \
                    mock.patch.object(kho.auto_learn, "_record_failure") as ghi_loi:
                with self.assertRaises(kho.LoiKho):
                    kho.hoc_file("a.txt", None)
        ghi_loi.assert_not_called()

    def test_ban_xem_truoc_sinh_muon_duoc_don(self):
        with tempfile.TemporaryDirectory() as d:
            p, pdf = Path(d) / "a.docx", Path(d) / "a.pdf"
            p.write_bytes(b"x")

            def ban_xem(tep):
                pdf.write_bytes(b"%PDF")
                tep.unlink()               # bị xoá trong lúc đang chuyển
                return pdf, "application/pdf", "a.pdf"

            with mock.patch.object(tich_hop.kho, "duong_dan_kho", return_value=p), \
                    mock.patch.object(tich_hop.xem_truoc, "ban_xem", ban_xem), \
                    mock.patch.object(tich_hop.xem_truoc, "don_cache"):
                tich_hop.tao_ban_xem_truoc_nen("a.docx")
            self.assertFalse(pdf.exists())


class KenhHdsWork(unittest.TestCase):
    def test_khoi_du_lieu_cong_ty_khong_chay(self):
        # Khối này đọc bằng mức internal: mọi khách, nhân sự, thời hạn vụ.
        with mock.patch.object(company_context.db, "session", side_effect=AssertionError("chạm CSDL")):
            for kenh in ("work", "work_khach"):
                with self.subTest(kenh=kenh):
                    self.assertEqual(company_context.build("Công ty Đại Hữu có gì?", kenh, client_id=5), "")

    def test_cau_tra_loi_xac_dinh_khong_chay(self):
        for kenh in ("work", "work_khach"):
            self.assertIsNone(company_context.structured_answer("Công ty có bao nhiêu nhân viên?", kenh))

    def test_khong_goi_model_ngoai(self):
        from app import models
        with mock.patch.object(models, "cloud_config",
                               lambda: {"enabled": True, "channels": "internal"}), \
                mock.patch.object(models, "cloud_models", lambda: ["x"]):
            self.assertFalse(models.cloud_enabled_for("work"))
            self.assertFalse(models.cloud_enabled_for("work_khach"))

    def test_loi_chao_khong_nhac_tinh_nang_khong_co(self):
        self.assertNotIn("soạn tài liệu", rag._smalltalk_answer("xin chào", "work"))
        self.assertNotIn("dữ liệu công ty", rag._smalltalk_answer("xin chào", "work_khach"))


class ChuanBiCauTraLoi(unittest.TestCase):
    """rag.prepare thật, với kho giả: hồ sơ ngoài phạm vi không tới được prompt."""

    def _chay(self, kenh, pv, client_id=None, cau="Hợp đồng thuê kho có điều khoản phạt không?"):
        ke = {1: ("law", None, "public"), 11: ("ho_so_kh", 5, "client"), 99: ("ho_so_kh", 6, "client")}
        goi = []

        def tim(question, channel, client_id=None, **kw):
            goi.append(kw)
            ids = kw.get("document_ids")
            nguon = [i for i in ke if ids is None or i in ids]
            return [{"chunk_id": i * 10, "document_id": i, "title": f"T{i}", "content": f"NOI DUNG {i}",
                     "doc_type": ke[i][0], "client_id": ke[i][1], "access_level": ke[i][2],
                     "score": 0.9, "drive_file_id": f"local:{i}", "client_name": None}
                    for i in nguon]

        phien = mock.MagicMock()
        phien.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value \
            .fetchall.return_value = []
        phien.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value \
            .fetchone.return_value = None
        with mock.patch.object(rag, "retrieve", tim), \
                mock.patch.object(rag, "embed", lambda q, stats=None: [0.0]), \
                mock.patch.object(rag.db, "session", phien), \
                mock.patch.object(rag.settings, "get_all", lambda: {}), \
                mock.patch.object(rag, "get_summary", lambda *a, **k: ("", 0)), \
                mock.patch.object(rag, "get_history", lambda *a, **k: []), \
                mock.patch.object(rag, "get_conversation_state", lambda *a, **k: {}), \
                mock.patch.object(rag, "_cum_tra_cuu_luat", lambda q: []), \
                mock.patch.object(rag, "llm", side_effect=OSError("không gọi model trong test")), \
                mock.patch.object(company_context, "staff_person_index",
                                  side_effect=AssertionError("đọc danh sách nhân sự")):
            if pv is None:
                p = rag.prepare(cau, kenh, client_id=client_id)
            else:
                with db.pham_vi(pv):
                    p = rag.prepare(cau, kenh, client_id=client_id)
        return p, goi

    def test_nhan_vien_chi_nhan_ho_so_duoc_phep(self):
        p, goi = self._chay("work", [11])
        self.assertTrue(any(11 in (g.get("document_ids") or ()) for g in goi),
                        "Không có lượt tìm riêng trong hồ sơ được phép")
        ids = {c["document_id"] for c in p["chunks"]}
        self.assertIn(11, ids)
        self.assertNotIn(99, ids)
        self.assertNotIn("NOI DUNG 99", p["prompt"])
        self.assertIn("NOI DUNG 11", p["prompt"])

    def test_luot_tim_ho_so_khong_lan_ho_so_nhan_su(self):
        ke = {}

        def tim(question, channel, client_id=None, **kw):
            ke.setdefault("ids", []).append(kw.get("document_ids"))
            return []
        phien = mock.MagicMock()
        phien.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value \
            .fetchall.return_value = []
        phien.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value \
            .fetchone.return_value = None
        with mock.patch.object(rag, "retrieve", tim), \
                mock.patch.object(rag, "embed", lambda q, stats=None: [0.0]), \
                mock.patch.object(rag.db, "session", phien), \
                mock.patch.object(rag.settings, "get_all", lambda: {}), \
                mock.patch.object(rag, "get_summary", lambda *a, **k: ("", 0)), \
                mock.patch.object(rag, "get_history", lambda *a, **k: []), \
                mock.patch.object(rag, "get_conversation_state", lambda *a, **k: {}), \
                mock.patch.object(rag, "llm", side_effect=OSError("không gọi model trong test")):
            with db.pham_vi([11, 60], ho_so_ids=frozenset({11})):
                rag.prepare("Hợp đồng thuê kho có điều khoản phạt không?", "work")
        self.assertIn(frozenset({11}), ke["ids"])
        self.assertNotIn(frozenset({11, 60}), ke["ids"])

    def test_khach_khong_nhan_tai_lieu_chua_chia_se(self):
        p, _goi = self._chay("work_khach", [], client_id=5)
        ids = {c["document_id"] for c in p["chunks"]}
        self.assertFalse(ids & {11, 99})

    def test_khong_co_ngu_canh_thi_khong_nhan_ho_so(self):
        p, _goi = self._chay("work", None)
        ids = {c["document_id"] for c in p["chunks"]}
        self.assertFalse(ids & {11, 99})


class NguonTraVe(unittest.TestCase):
    def test_nguon_tai_lieu_vu(self):
        e = {"n": 1, "doc_type": "ho_so_kh", "title": "[KH: X] HD", "page_number": 4, "quote": "q",
             "drive_file_id": "local:a", "chunk_id": 7, "document_id": 9}
        out = tich_hop_hoi.nguon_en(e, {"ma_ngoai": "CD-1", "case_id": "LC-1", "ten_file": "a.pdf"}, "work")
        self.assertEqual(out, {"n": 1, "kind": "case_document", "title": "[KH: X] HD", "page": 4,
                               "excerpt": "q", "external_id": "CD-1", "case_id": "LC-1", "file_name": "a.pdf"})

    def test_khong_lo_ma_noi_bo_cua_kho(self):
        out = tich_hop_hoi.nguon_en({"n": 1, "doc_type": "law", "document_id": 9, "chunk_id": 7,
                                     "drive_file_id": "local:9. HO SO/x.pdf", "so_hieu": "36/2005/QH11",
                                     "section_title": "Điều 301"}, None, "work")
        self.assertEqual(out["kind"], "law")
        self.assertEqual((out["doc_number"], out["article"]), ("36/2005/QH11", "Điều 301"))
        for k in ("document_id", "chunk_id", "drive_file_id"):
            self.assertNotIn(k, out)

    def test_loai_nguon(self):
        for ke, loai in (("ban_an", "judgment"), ("an_le", "judgment"), ("mau_hd", "template"),
                         ("thu_mau", "template"), ("ho_so_ns", "employee_document")):
            with self.subTest(ke=ke):
                self.assertEqual(tich_hop_hoi.nguon_en({"n": 1, "doc_type": ke}, None, "work")["kind"], loai)
        self.assertEqual(tich_hop_hoi.nguon_en({"n": 1, "doc_type": "ho_so_kh"}, None, "work_khach")["kind"],
                         "shared_document")
        self.assertEqual(tich_hop_hoi.nguon_en({"n": 1, "kind": "user_provided"}, None, "work")["kind"],
                         "user_provided")
        self.assertEqual(tich_hop_hoi.nguon_en({"n": 2, "da_xoa": True, "title": "x"}, None, "work"),
                         {"n": 2, "kind": "removed", "title": "x"})

    def test_mot_tep_nhieu_vu_chi_ra_ma_o_vu_nguoi_hoi_duoc_dung(self):
        dong = [{"ma_ngoai": "A", "case_id": "VU-BI-MAT"}, {"ma_ngoai": "B", "case_id": "VU-MINH"}]
        self.assertEqual(tich_hop_hoi.chon_anh_xa(dong, ["VU-MINH"])["ma_ngoai"], "B")
        self.assertEqual(tich_hop_hoi.chon_anh_xa(dong)["ma_ngoai"], "A")
        self.assertIsNone(tich_hop_hoi.chon_anh_xa(None))

    def test_cau_hoi(self):
        self.assertEqual(tich_hop_hoi.kiem_cau_hoi("  hỏi "), "hỏi")
        with self.assertRaises(tich_hop.LoiTichHop):
            tich_hop_hoi.kiem_cau_hoi("  ")


class AnNguonLichSu(unittest.TestCase):
    PV = {"khoa_kho": {"local:minh"}, "moi_vu": False}

    def test_tai_lieu_con_quyen(self):
        self.assertTrue(tich_hop_hoi.duoc_xem_nguon({"drive_file_id": "local:minh", "doc_type": "ho_so_kh",
                                                     "client_name": "X"}, self.PV, "work"))

    def test_rut_khoi_vu_thi_an(self):
        self.assertFalse(tich_hop_hoi.duoc_xem_nguon({"drive_file_id": "local:vu-cu", "doc_type": "ho_so_kh",
                                                      "client_name": "X"}, self.PV, "work"))

    def test_luat_van_xem_duoc(self):
        self.assertTrue(tich_hop_hoi.duoc_xem_nguon({"drive_file_id": "local:l", "doc_type": "law"},
                                                    self.PV, "work"))
        self.assertTrue(tich_hop_hoi.duoc_xem_nguon({"drive_file_id": "local:l", "doc_type": "law"},
                                                    self.PV, "work_khach"))

    def test_mau_cua_khach_khong_tinh_la_ke_chung(self):
        self.assertFalse(tich_hop_hoi.duoc_xem_nguon({"drive_file_id": "local:m", "doc_type": "mau_hd",
                                                      "client_name": "X"}, self.PV, "work"))

    def test_khach_khong_xem_ban_an_noi_bo(self):
        self.assertFalse(tich_hop_hoi.duoc_xem_nguon({"drive_file_id": "local:b", "doc_type": "ban_an"},
                                                     self.PV, "work_khach"))

    def test_co_moi_vu(self):
        self.assertTrue(tich_hop_hoi.duoc_xem_nguon({"drive_file_id": "local:k", "doc_type": "ho_so_kh",
                                                     "client_name": "X"},
                                                    {"khoa_kho": set(), "moi_vu": True}, "work"))

    def test_chu_ky_con_dung_doan_da_xoa(self):
        self.assertTrue(tich_hop_hoi.duoc_xem_nguon({"da_xoa": True}, self.PV, "work"))


class Webhook(unittest.TestCase):
    def test_chu_ky_dung_khuon(self):
        than = b'{"a":1}'
        self.assertEqual(tich_hop_su_kien.ky("bi-mat", 100, than),
                         hmac.new(b"bi-mat", b"100." + than, hashlib.sha256).hexdigest())
        self.assertEqual(tich_hop_su_kien.tieu_de_chu_ky("bi-mat", 100, than),
                         "t=100,v1=" + tich_hop_su_kien.ky("bi-mat", 100, than))

    def test_lich_gui_lai(self):
        self.assertEqual([tich_hop_su_kien.lan_sau_giay(i) for i in range(1, 6)],
                         [60, 300, 1800, 7200, 43200])
        self.assertIsNone(tich_hop_su_kien.lan_sau_giay(6))
        self.assertIsNone(tich_hop_su_kien.lan_sau_giay(0))

    def test_ten_su_kien(self):
        self.assertEqual(tich_hop_su_kien.ten_su_kien("da_go"), "document.removed")
        self.assertEqual(tich_hop_su_kien.ten_su_kien("da_hoc"), "document.status_changed")

    def test_goi_tin(self):
        d = json.loads(tich_hop_su_kien.goi_tin("evt_1", "document.purged", "2026-11-20T10:00:00+07:00",
                                                {"external_id": "CD-1", "ten": "Tệp"}))
        self.assertEqual(d, {"event_id": "evt_1", "event": "document.purged",
                             "occurred_at": "2026-11-20T10:00:00+07:00",
                             "data": {"external_id": "CD-1", "ten": "Tệp"}})

    def test_chi_nhan_https(self):
        self.assertEqual(tich_hop_su_kien.chuan_hoa_url(" https://a.vn/h "), "https://a.vn/h")
        for xau in ("http://a.vn", "", "ftp://a", "https://a b"):
            with self.subTest(xau=xau):
                with self.assertRaises(tich_hop.LoiTichHop):
                    tich_hop_su_kien.chuan_hoa_url(xau)

    def _gui(self, post, so_lan=0, nhat_ky=None):
        cur = mock.MagicMock()
        cur.fetchall.return_value = [(5, "evt_1", "document.status_changed", {"external_id": "CD-1"},
                                      datetime(2026, 11, 20, tzinfo=timezone.utc), so_lan,
                                      "https://a.vn/h", "bi-mat")]
        phien = mock.MagicMock()
        phien.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value = cur
        if nhat_ky is not None:
            phien.return_value.__enter__.side_effect = lambda: nhat_ky.append("mo") or phien.return_value.__enter__.return_value
            phien.return_value.__exit__.side_effect = lambda *a: nhat_ky.append("dong") and False
        with mock.patch.object(tich_hop_su_kien.db, "session", phien):
            so = tich_hop_su_kien.gui_mot_luot(post=post)
        self.cur = cur
        return so, cur.execute.call_args_list[-1][0]

    def test_nhan_lo_loc_nguon_tat_va_commit_truoc_khi_post(self):
        nhat_ky = []

        def post(*a, **k):
            nhat_ky.append("post")
            return mock.Mock(status_code=200)
        self._gui(post, nhat_ky=nhat_ky)
        sql_nhan = self.cur.execute.call_args_list[0][0][0]
        self.assertIn("w2.active", sql_nhan)
        self.assertIn("SET lan_sau", sql_nhan)
        self.assertIn("SKIP LOCKED", sql_nhan)
        # Phiên nhận lô đã đóng (commit) trước lần POST; kết quả ghi ở phiên mới.
        self.assertEqual(nhat_ky, ["mo", "dong", "post", "mo", "dong"])

    def test_so_phien_ban_tinh_duoi_khoa_tu_van_cung_giao_dich(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as td:
            goc = Path(td) / "a.pdf"
            goc.write_bytes(b"x")
            cur = mock.MagicMock()
            cur.fetchone.return_value = (3,)
            phien = mock.MagicMock()
            phien.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value = cur
            with mock.patch.object(tich_hop.db, "session", phien), \
                    mock.patch.object(tich_hop, "_tep_hien_tai", lambda ax: goc), \
                    mock.patch.object(tich_hop, "thu_muc_phien_ban", lambda: Path(td) / "pb"):
                r = tich_hop.luu_phien_ban({"nguon": "work", "ma_ngoai": "CD-1", "checksum": "m"}, "ghi_de")
        self.assertEqual(r["so"], 3)
        sqls = [c[0][0] for c in cur.execute.call_args_list]
        self.assertEqual(len(sqls), 3)
        self.assertIn("pg_advisory_xact_lock", sqls[0])
        self.assertIn("max(so)", sqls[1])
        self.assertIn("INSERT INTO tich_hop_phien_ban", sqls[2])
        self.assertEqual(phien.call_count, 1)

    def test_xoa_vinh_vien_che_trich_doan_mot_lenh_cho_moi_khoa(self):
        from app import tich_hop_vu_viec
        cur = mock.MagicMock()
        cur.fetchall.side_effect = [[(1,)], [(7,), (8,)]]
        cur.fetchone.return_value = (5,)
        dem = {"chunks": 0, "chat_excerpts": 0}
        tich_hop_vu_viec._xoa_trong_csdl(cur, ["local:a", "local:b"], dem)
        sua_tin = [c for c in cur.execute.call_args_list if "UPDATE messages m" in c[0][0]]
        self.assertEqual(len(sua_tin), 1)
        sql, ps = sua_tin[0][0]
        self.assertIn("@> ANY(%s::jsonb[])", sql)
        self.assertEqual(ps[0], ["local:a", "local:b"])
        self.assertEqual([json.loads(x) for x in ps[1]],
                         [[{"drive_file_id": "local:a"}], [{"drive_file_id": "local:b"}]])
        self.assertEqual(dem, {"chunks": 5, "chat_excerpts": 2})

    def test_thoi_han_nhan_du_cho_ca_lo(self):
        self.assertGreater(tich_hop_su_kien.thoi_han_nhan_giay(20), 20 * tich_hop_su_kien.CHO_PHAN_HOI_GIAY)

    def test_gui_duoc_thi_danh_dau_xong(self):
        nhan = {}

        def post(url, data, timeout, headers):
            nhan.update(url=url, data=data, headers=headers)
            return mock.Mock(status_code=204)
        so, (sql, ps) = self._gui(post)
        self.assertEqual(so, 1)
        self.assertIn("gui_xong=now()", sql)
        t = int(re.search(r"t=(\d+)", nhan["headers"]["X-HDS-Signature"]).group(1))
        self.assertEqual(nhan["headers"]["X-HDS-Signature"],
                         tich_hop_su_kien.tieu_de_chu_ky("bi-mat", t, nhan["data"]))
        self.assertEqual(nhan["headers"]["X-HDS-Event"], "document.status_changed")

    def test_loi_thi_hen_lan_sau(self):
        so, (sql, ps) = self._gui(lambda *a, **k: mock.Mock(status_code=500))
        self.assertEqual(so, 0)
        self.assertEqual(ps, (1, "HTTP 500", False, 60, 5, 0))

    def test_het_luot_thi_bo_cuoc(self):
        def hong(*a, **k):
            raise OSError("mất mạng")
        so, (sql, ps) = self._gui(hong, so_lan=5)
        self.assertEqual(so, 0)
        self.assertEqual(ps[0], 6)
        self.assertIs(ps[2], True)
        self.assertIn("mất mạng", ps[1])


class XoaTepCuaKhoa(unittest.TestCase):
    """Phần trên đĩa của xoá vĩnh viễn, với kho giả trong thư mục tạm."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve() / "kho"
        self.thung = Path(self.tmp.name).resolve() / "_da_go"
        self.cache = Path(self.tmp.name).resolve() / "cache"
        self.cache.mkdir()
        self.rel = "9. HỒ SƠ/1729. X/hd.docx"
        self.tep = self.root / self.rel
        self.tep.parent.mkdir(parents=True)
        self.tep.write_bytes(b"goc")
        (self.thung / self.rel).parent.mkdir(parents=True)
        (self.thung / self.rel).write_bytes(b"go 1")
        (self.thung / self.rel).with_name("hd__123.docx").write_bytes(b"go 2")
        (self.thung / self.rel).with_name("khac.docx").write_bytes(b"giu")
        self.patches = [
            mock.patch.object(kho, "library_root", lambda: self.root),
            mock.patch.object(kho, "thung_da_go", lambda: self.thung),
            mock.patch.object(kho, "rel_tu_khoa", lambda k: self.rel),
            mock.patch.object(kho, "duong_dan_kho", lambda r: self.root / r),
            mock.patch.object(vu.xem_truoc, "thu_muc_cache", lambda: self.cache),
        ]
        for p in self.patches:
            p.start()
        self.pdf, _ = vu.xem_truoc._cache_pdf(self.tep.resolve(), vu.xem_truoc.khoa_cache(self.tep))
        self.pdf.write_bytes(b"pdf")

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_xoa_du_moi_ban(self):
        dem = {"files": 0, "previews": 0}
        vu._xoa_tep_cua_khoa("local:x", dem)
        self.assertEqual(dem, {"files": 3, "previews": 1})
        self.assertFalse(self.tep.exists())
        self.assertFalse(self.pdf.exists())
        self.assertFalse((self.thung / self.rel).exists())
        self.assertFalse((self.thung / self.rel).with_name("hd__123.docx").exists())

    def test_khong_dung_tep_khac(self):
        vu._xoa_tep_cua_khoa("local:x", {"files": 0, "previews": 0})
        self.assertTrue((self.thung / self.rel).with_name("khac.docx").exists())

    def test_goi_lai_khong_loi(self):
        dem = {"files": 0, "previews": 0}
        vu._xoa_tep_cua_khoa("local:x", dem)
        vu._xoa_tep_cua_khoa("local:x", dem)
        self.assertEqual(dem["files"], 3)


class XoaVinhVienBatBuocLyDo(unittest.TestCase):
    def test_thieu_ly_do_thi_khong_cham_gi(self):
        with mock.patch.object(vu.db, "session", side_effect=AssertionError("chạm CSDL")), \
                mock.patch.object(tich_hop, "_anh_xa", side_effect=AssertionError("đọc ánh xạ")):
            for ai, vi_sao in (("", "x"), ("a", ""), ("  ", "  ")):
                with self.subTest(ai=ai, vi_sao=vi_sao):
                    with self.assertRaises(tich_hop.LoiTichHop):
                        vu.xoa_vinh_vien({"nguon": "crm", "quyen": []}, "CD-1", ai, vi_sao)


class SuaThongTin(unittest.TestCase):
    def setUp(self):
        self.ax = {"nguon": "crm", "ma_ngoai": "CD-1", "khoa_kho": "local:x", "client_id": 7,
                   "loai": "khach", "trang_thai": "da_hoc"}
        self.ghi = []
        self.patches = [
            mock.patch.object(tich_hop, "_anh_xa_hoac_404", lambda n, m, k=None: self.ax),
            mock.patch.object(vu, "ghi_thuoc_tinh", lambda n, m, gt: self.ghi.append(gt)),
            mock.patch.object(tich_hop, "trang_thai", lambda n, m: {"ma_ngoai": m}),
            mock.patch.object(tich_hop, "nhan_tai_lieu_chu", side_effect=AssertionError("ghi tệp")),
        ]
        for p in self.patches:
            p.start()
        self.khoa = {"nguon": "crm", "id": 3}

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_bo_chia_se_khong_dung_toi_tep(self):
        r = vu.sua_thong_tin(self.khoa, "CD-1", {"is_shared": False})
        self.assertEqual(self.ghi, [{"is_shared": False}])
        self.assertEqual(r["da_doi"], ["is_shared"])

    def test_bo_han_chia_se(self):
        vu.sua_thong_tin(self.khoa, "CD-1", {"shared_expire_at": None})
        self.assertEqual(self.ghi, [{"shared_expire_at": None}])

    def test_chuyen_vu_phai_cung_khach(self):
        with mock.patch.object(vu, "kiem_vu_cua_khach",
                               side_effect=tich_hop.LoiTichHop("khác khách", 409)) as kiem:
            with self.assertRaises(tich_hop.LoiTichHop):
                vu.sua_thong_tin(self.khoa, "CD-1", {"case_id": "LC-2"})
        kiem.assert_called_once_with("crm", "LC-2", 7)
        self.assertEqual(self.ghi, [])

    def test_ho_so_nhan_vien_khong_thuoc_vu(self):
        self.ax["loai"] = "nhan_vien"
        with self.assertRaises(tich_hop.LoiTichHop):
            vu.sua_thong_tin(self.khoa, "CD-1", {"case_id": "LC-2"})
        with self.assertRaises(tich_hop.LoiTichHop):
            vu.sua_thong_tin(self.khoa, "CD-1", {"is_shared": True})

    def test_tai_lieu_da_go(self):
        self.ax["trang_thai"] = "da_go"
        with self.assertRaises(tich_hop.LoiTichHop) as ctx:
            vu.sua_thong_tin(self.khoa, "CD-1", {"is_shared": True})
        self.assertEqual(ctx.exception.status, 410)

    def test_truong_la_va_rong(self):
        for x in ({}, {"khoa_kho": "x"}):
            with self.subTest(x=x):
                with self.assertRaises(tich_hop.LoiTichHop):
                    vu.sua_thong_tin(self.khoa, "CD-1", x)


class ApiV2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from fastapi import FastAPI
            from fastapi.testclient import TestClient
        except (ImportError, RuntimeError):  # pragma: no cover
            raise unittest.SkipTest("Thiếu fastapi/httpx")
        from app import tich_hop_api
        cls.api = tich_hop_api
        app = FastAPI()
        app.include_router(tich_hop_api.build_router(
            lambda: {"id": 1, "role": "admin"}, lambda u, r: None, lambda uid: {"id": uid},
            lambda body, user: {}))
        cls.client = TestClient(app)

    def setUp(self):
        self.khoa = {"id": 3, "ten": "HDS Work", "nguon": "crm", "user_id": None, "ip_cho_phep": [],
                     "quyen": ["clients:read", "documents:read", "documents:write", "cases:read",
                               "cases:write", "chat:staff", "chat:customer", "documents:purge"]}
        self.patches = [
            mock.patch.object(tich_hop, "xac_thuc_khoa", lambda raw: self.khoa if raw == "hdsi_ok" else None),
            mock.patch.object(tich_hop, "khoi_phuc_hang_doi_mot_lan", lambda: 0),
            mock.patch.object(tich_hop_su_kien, "bao_dam_chay", side_effect=AssertionError("luồng nền")),
            mock.patch.object(self.api, "_GIOI_HAN_API", tich_hop.GioiHanTanSuat()),
            mock.patch.object(self.api, "_GIOI_HAN_CAU_HOI", tich_hop.GioiHanTanSuat()),
        ]
        for p in self.patches:
            p.start()
        self.h = {"X-API-Key": "hdsi_ok"}

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_thieu_quyen_thi_403_ro_ten_quyen(self):
        self.khoa["quyen"] = ["documents:read"]
        for method, duong in (("get", "/cases"), ("post", "/cases"), ("put", "/cases/LC-1/members"),
                              ("post", "/cases/LC-1/attach-legacy"), ("post", "/chat/staff"),
                              ("post", "/chat/customer"), ("post", "/documents/CD-1/purge"),
                              ("patch", "/documents/CD-1")):
            with self.subTest(duong=duong):
                than = {"case_id": "x", "case_name": "y", "members": [], "username": "a", "question": "b",
                        "customer_id": "c", "portal_user": "d", "requested_by": "e", "reason": "f"}
                r = self.client.request(method.upper(), "/integration/v1" + duong, headers=self.h,
                                        **({} if method == "get" else {"json": than}))
                self.assertEqual(r.status_code, 403, r.text)
                self.assertIn(":", r.json()["detail"])

    def test_lich_su_can_dung_loai_quyen(self):
        self.khoa["quyen"] = ["chat:customer"]
        r = self.client.get("/integration/v1/chat/conversations", headers=self.h, params={"username": "a"})
        self.assertEqual(r.status_code, 403)
        self.khoa["quyen"] = ["chat:staff"]
        r = self.client.get("/integration/v1/chat/conversations/5", headers=self.h,
                            params={"customer_id": "KH", "portal_user": "a"})
        self.assertEqual(r.status_code, 403)

    def test_khoa_cu_khong_co_quyen_moi(self):
        for q in tich_hop.BO_QUYEN_MAU["crm"]["quyen"]:
            self.assertNotIn(q, ("cases:read", "cases:write", "documents:purge", "chat:staff", "chat:customer"))
        self.assertNotIn("documents:purge", tich_hop.BO_QUYEN_MAU["hds_work"]["quyen"])

    def test_ngoai_ip_thi_403_tru_link_xem(self):
        self.khoa["ip_cho_phep"] = ["1.2.3.4"]
        # TestClient ghi địa chỉ kết nối là 'testclient' — giả như đi qua
        # cloudflared cùng máy (loopback) để header CF được tin như trên máy chủ.
        that = tich_hop.ip_that
        with mock.patch.object(tich_hop, "ip_that", side_effect=lambda h, _ip: that(h, "127.0.0.1")):
            r = self.client.get("/integration/v1/me", headers={**self.h, "CF-Connecting-IP": "9.9.9.9"})
            self.assertEqual(r.status_code, 403)
            self.assertIn("9.9.9.9", r.json()["detail"])
            r = self.client.get("/integration/v1/me", headers={**self.h, "CF-Connecting-IP": "1.2.3.4"})
            self.assertEqual(r.status_code, 200)
            # Vào thẳng nginx (X-Real-IP là máy LAN) thì CF tự điền không vượt được.
            r = self.client.get("/integration/v1/me", headers={**self.h, "CF-Connecting-IP": "1.2.3.4",
                                                               "X-Real-IP": "192.168.1.50"})
            self.assertEqual(r.status_code, 403)
            # Đường 30 không qua khoá: link sai là 401 chứ không phải 403 theo IP.
            r = self.client.get("/integration/v1/view/sai", headers={"CF-Connecting-IP": "9.9.9.9"})
            self.assertEqual(r.status_code, 401)

    def test_vuot_tan_suat_thi_429_kem_retry_after(self):
        with mock.patch.object(self.api, "API_MOI_PHUT", 1):
            self.assertEqual(self.client.get("/integration/v1/me", headers=self.h).status_code, 200)
            r = self.client.get("/integration/v1/me", headers=self.h)
        self.assertEqual(r.status_code, 429)
        self.assertGreater(int(r.headers["Retry-After"]), 0)

    def test_tao_vu(self):
        with mock.patch.object(vu, "tao_vu", return_value={
                "case_id": "LC-1", "case_name": "V", "customer_id": "KH", "client_code": "1729",
                "trang_thai": "in_progress", "so_thanh_vien": 0, "so_tai_lieu": 0, "so_tai_lieu_da_hoc": 0,
                "da_co": False, "thanh_vien": []}) as f:
            r = self.client.post("/integration/v1/cases", headers=self.h,
                                 json={"case_id": "LC-1", "case_name": "V", "customer_id": "KH",
                                       "lead_lawyer": "ngan.nt", "status": "in_progress"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["status"], "in_progress")
        self.assertEqual(r.json()["existed"], False)
        self.assertEqual(r.json()["members"], [])
        self.assertEqual(f.call_args.kwargs["lead_lawyer"], "ngan.nt")

    def test_doi_khach_cua_vu_la_409(self):
        with mock.patch.object(vu, "tao_vu", side_effect=tich_hop.LoiTichHop("x", 409)):
            r = self.client.post("/integration/v1/cases", headers=self.h,
                                 json={"case_id": "LC-1", "case_name": "V", "customer_id": "KH"})
        self.assertEqual(r.status_code, 409)

    def test_patch_chi_gui_truong_co_trong_yeu_cau(self):
        with mock.patch.object(vu, "sua_thong_tin", return_value={"ma_ngoai": "CD-1", "da_doi": ["x"]}) as f:
            r = self.client.patch("/integration/v1/documents/CD-1", headers=self.h,
                                  json={"shared_expire_at": None})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(f.call_args.args[2], {"shared_expire_at": None})
        self.assertEqual(r.json()["changed"], ["x"])

    def test_nhan_vien_hoi(self):
        with mock.patch.object(tich_hop_hoi, "hoi_nhan_vien", return_value={
                "cau_tra_loi": "Có.", "nguon_ds": [{"n": 1, "kind": "law"}], "conversation_id": 8,
                "username": "ngan.nt"}) as f:
            r = self.client.post("/integration/v1/chat/staff", headers=self.h,
                                 json={"username": "Ngan.NT", "question": "Hỏi?", "case_id": "LC-1"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json(), {"answer": "Có.", "sources": [{"n": 1, "kind": "law"}],
                                    "conversation_id": 8, "username": "ngan.nt"})
        self.assertEqual(f.call_args.kwargs["case_id"], "LC-1")

    def test_nhan_vien_khong_con_hoat_dong_la_403(self):
        with mock.patch.object(tich_hop_hoi, "hoi_nhan_vien",
                               side_effect=tich_hop.LoiTichHop("không còn hoạt động", 403)):
            r = self.client.post("/integration/v1/chat/staff", headers=self.h,
                                 json={"username": "a", "question": "b"})
        self.assertEqual(r.status_code, 403)

    def test_hoi_qua_nhieu_cau_cho_la_429(self):
        with mock.patch.object(tich_hop_hoi, "hoi_nhan_vien", side_effect=tich_hop.LoiTanSuat("chờ", 15)):
            r = self.client.post("/integration/v1/chat/staff", headers=self.h,
                                 json={"username": "a", "question": "b"})
        self.assertEqual(r.status_code, 429)
        self.assertEqual(r.headers["Retry-After"], "15")

    def test_link_khach_tu_choi_tai_lieu_chua_chia_se(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.pdf"
            p.write_bytes(b"%PDF")
            with mock.patch.object(tich_hop, "tep_theo_dich", return_value=(p, "a.pdf", None)), \
                    mock.patch.object(tich_hop, "kiem_chia_se",
                                      side_effect=tich_hop.LoiTichHop("Không chia sẻ", 403)), \
                    mock.patch.dict("os.environ", {"JWT_SECRET": "x" * 40}):
                r = self.client.post("/integration/v1/documents/CD-1/view-link", headers=self.h,
                                     json={"audience": "customer"})
                self.assertEqual(r.status_code, 403)
                # Nhân viên vẫn xin được link như v1: không gửi audience.
                r = self.client.post("/integration/v1/documents/CD-1/view-link", headers=self.h)
                self.assertEqual(r.status_code, 200, r.text)

    def test_link_khach_khong_song_lau_hon_han_chia_se(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.pdf"
            p.write_bytes(b"%PDF")
            with mock.patch.object(tich_hop, "tep_theo_dich", return_value=(p, "a.pdf", None)), \
                    mock.patch.object(tich_hop, "kiem_chia_se", lambda n, m: self.api.time.time() + 120), \
                    mock.patch.dict("os.environ", {"JWT_SECRET": "x" * 40}):
                r = self.client.post("/integration/v1/documents/CD-1/view-link", headers=self.h,
                                     json={"audience": "customer", "expires_in": 3000})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertLessEqual(r.json()["expires_in"], 120)

    def test_link_khach_chet_khi_bo_chia_se(self):
        with mock.patch.dict("os.environ", {"JWT_SECRET": "x" * 40}), \
                mock.patch.object(tich_hop, "khoa_theo_id", lambda i: self.khoa), \
                mock.patch.object(tich_hop, "tep_theo_dich", return_value=("p", "t", None)):
            l = tich_hop.tao_link(self.khoa, {"x": "CD-1", "a": "customer"})
            with mock.patch.object(tich_hop, "kiem_chia_se",
                                   side_effect=tich_hop.LoiTichHop("Không chia sẻ", 403)):
                with self.assertRaises(tich_hop.LoiTichHop) as ctx:
                    tich_hop.mo_link(l["token"])
            self.assertEqual(ctx.exception.status, 403)
            with mock.patch.object(tich_hop, "kiem_chia_se", lambda n, m, t=None: None):
                self.assertEqual(tich_hop.mo_link(l["token"])[3], "t")

    def test_tai_ve_co_sha256(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.pdf"
            p.write_bytes(b"noi dung")
            with mock.patch.object(tich_hop, "tep_hien_tai", return_value=(p, "a.pdf", "abc")):
                r = self.client.get("/integration/v1/documents/CD-1/download", headers=self.h)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["X-Checksum-MD5"], "abc")
        self.assertEqual(r.headers["X-Checksum-SHA256"], hashlib.sha256(b"noi dung").hexdigest())

    def test_gui_sai_vu_thi_khong_ghi_tep_nao(self):
        with mock.patch.object(tich_hop, "chu_khach", return_value={"client_id": 7}), \
                mock.patch.object(vu, "kiem_vu_cua_khach", side_effect=tich_hop.LoiTichHop("khác khách", 409)), \
                mock.patch.object(tich_hop, "nhan_tai_lieu", side_effect=AssertionError("đã ghi tệp")):
            r = self.client.post("/integration/v1/clients/1729/documents", headers=self.h,
                                 files={"files": ("a.pdf", b"x")}, data={"case_id": "LC-9"})
        self.assertEqual(r.status_code, 409)

    def test_gui_khong_kem_vu_giu_nguyen_hanh_vi_v1(self):
        # Khách chưa có: v1 trả 200 kèm lỗi từng tệp, không phải 404 cả lần gửi.
        with mock.patch.object(tich_hop, "nhan_tai_lieu", side_effect=tich_hop.LoiTichHop("Chưa có khách", 404)):
            r = self.client.post("/integration/v1/clients/9999/documents", headers=self.h,
                                 files={"files": ("a.pdf", b"x")})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertFalse(r.json()["results"][0]["ok"])
        self.assertEqual(r.json()["results"][0]["status_code"], 404)

    def test_trang_thai_tieng_anh(self):
        self.assertEqual(self.api.document_en({"trang_thai": "khong_ho_tro"})["status"], "unsupported")
        d = self.api.document_en({"trang_thai": "da_hoc", "case_id": "LC-1", "is_shared": True})
        self.assertEqual((d["case_id"], d["is_shared"], d["shared_expire_at"]), ("LC-1", True, None))
        self.assertIs(self.api.document_en({"trang_thai": "da_hoc"})["is_shared"], False)

    def test_du_duong_v1_va_duong_moi(self):
        duong = {(m, r.path) for r in self.api.build_router(None, None, None, None).routes
                 for m in r.methods if r.path.startswith("/integration/v1")}
        p = "/integration/v1"
        for x in (("GET", "/cases"), ("POST", "/cases"), ("GET", "/cases/{case_id}"),
                  ("GET", "/cases/{case_id}/documents"), ("PUT", "/cases/{case_id}/members"),
                  ("POST", "/cases/{case_id}/attach-legacy"), ("PATCH", "/documents/{external_id}"),
                  ("POST", "/documents/{external_id}/versions/{version}/restore"),
                  ("POST", "/documents/{external_id}/purge"), ("POST", "/chat/staff"),
                  ("POST", "/chat/customer"), ("GET", "/chat/conversations"),
                  ("GET", "/chat/conversations/{conversation_id}"),
                  ("POST", "/chat"), ("GET", "/me"), ("GET", "/view/{token}"),
                  ("DELETE", "/documents/{external_id}")):
            with self.subTest(x=x):
                self.assertIn((x[0], p + x[1]), duong)
        self.assertIn(("POST", p + "/mcp"), duong)
        self.assertEqual(len(duong), 31 + 13 + 3)   # + MCP: POST, GET (405), DELETE (405)


if __name__ == "__main__":
    unittest.main()
