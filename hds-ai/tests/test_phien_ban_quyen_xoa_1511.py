"""Phiên bản khi tải trùng tên + quyền xoá từng người + bot chỉ dùng bản mới nhất
(yêu cầu chủ dự án 15/11/2026).

  · gỡ tài liệu = bot XOÁ ngay phần đã học (đoạn + vector), không chỉ tắt cờ;
  · tệp bị thay bằng bản khác = đoạn của bản cũ bị bỏ TRƯỚC khi học bản mới;
  · quyền gỡ: admin, hoặc nhân viên nội bộ được cấp can_delete_docs; khách không bao giờ;
  · HDS Work: DELETE kèm username chỉ qua khi nhân viên có delete_access;
  · /files/upload tải lại cùng tên + loại + khách = thay bản cũ.
Không chạm CSDL: phiên CSDL và các hàm đọc ghi đều được vá.
"""
import hashlib
import tempfile
import unittest
import unittest.mock as mock
from pathlib import Path
from urllib.parse import unquote

from app import kho, phien_ban_kho


class ConTroGia:
    """Con trỏ psycopg giả: ghi lại câu lệnh, trả lần lượt các kết quả đặt sẵn."""

    def __init__(self, fetchall=None, rowcount=0):
        self.lenh = []
        self._fetchall = list(fetchall or [])
        self.rowcount = rowcount

    def execute(self, sql, params=None):
        self.lenh.append((" ".join(sql.split()), params))

    def fetchall(self):
        return self._fetchall.pop(0) if self._fetchall else []

    def fetchone(self):
        return None


def _phien(cur):
    s = mock.MagicMock()
    s.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value = cur
    return s


class GoXoaPhanDaHoc(unittest.TestCase):
    def test_bo_doan_da_hoc_xoa_doan_va_tom_tat(self):
        cur = ConTroGia(rowcount=17)
        self.assertEqual(kho.bo_doan_da_hoc(cur, 42), 17)
        self.assertEqual(cur.lenh[0], ("DELETE FROM chunks WHERE document_id=%s", (42,)))
        self.assertIn("summary=NULL", cur.lenh[1][0])

    def test_go_tai_lieu_tat_va_xoa_doan(self):
        da_bo = []
        with tempfile.TemporaryDirectory() as t:
            root = Path(t).resolve() / "kho"
            root.mkdir()
            with mock.patch.object(kho.db, "session", mock.MagicMock()) as s, \
                    mock.patch.object(kho.db, "audit", lambda *a, **k: None), \
                    mock.patch.object(kho, "bo_doan_da_hoc", lambda cur, i: da_bo.append(i) or 9), \
                    mock.patch.object(kho, "allowed_roots", lambda: [root]):
                cur = s.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
                cur.fetchone.return_value = (42, "HĐ", None, "local:a/hd.pdf", True)
                r = kho.go_tai_lieu(42, 1)
        self.assertEqual(da_bo, [42])
        self.assertEqual(r["so_doan_da_xoa"], 9)

    def test_bo_doan_ban_cu_chi_dung_ban_khac_md5(self):
        cur = ConTroGia(fetchall=[[(5,)]], rowcount=3)
        with mock.patch.object(kho.db, "session", _phien(cur)), \
                mock.patch.object(kho.db, "audit", lambda *a, **k: None):
            self.assertEqual(kho.bo_doan_ban_cu("local:a/x.pdf", "md5moi", 1, "thay_ban"), 3)
        sql, ts = cur.lenh[0]
        self.assertIn("checksum IS DISTINCT FROM", sql)
        self.assertIn("coalesce(active,true)", sql)
        self.assertEqual(ts, ("local:a/x.pdf", "md5moi"))
        self.assertEqual(cur.lenh[1], ("DELETE FROM chunks WHERE document_id=%s", (5,)))

    def test_bo_doan_ban_cu_khoa_rong_khong_lam_gi(self):
        with mock.patch.object(kho.db, "session", side_effect=AssertionError("không được mở CSDL")):
            self.assertEqual(kho.bo_doan_ban_cu("", "x"), 0)


class HocFileBanMoi(unittest.TestCase):
    """kho.hoc_file: tệp đã khác bản bot đang dùng → bỏ đoạn bản cũ TRƯỚC khi học,
    để học hỏng thì bot cũng không trả lời theo bản cũ."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        (self.root / "3. HỢP ĐỒNG MẪU").mkdir()
        self.p = self.root / "3. HỢP ĐỒNG MẪU" / "mau.pdf"
        self.p.write_bytes(b"ban moi")
        self.bo = []
        self.patches = [
            mock.patch.object(kho, "library_root", lambda: self.root),
            mock.patch.object(kho.auto_learn, "resolve_labels",
                              lambda parts: ({"doc_type": "contract"}, None)),
            mock.patch.object(kho, "bo_doan_ban_cu",
                              lambda k, md5, uid=None, ly_do="": self.bo.append((k, md5)) or 0),
            mock.patch.object(kho.auto_learn, "_record_failure", lambda *a, **k: None),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def _hoc(self, checksum_cu):
        cu = {"id": 7, "title": "mau", "checksum": checksum_cu, "approved": True,
              "label_verified": True}
        with mock.patch.object(kho, "_tai_lieu_theo_khoa", lambda keys: {keys[0]: cu}), \
                mock.patch.object(kho.auto_learn, "learn_one", lambda *a, **k: False):
            with self.assertRaises(kho.LoiKho):
                kho.hoc_file("3. HỢP ĐỒNG MẪU/mau.pdf", 1, ep_hoc_lai=True)

    def test_noi_dung_khac_bo_doan_cu_truoc_khi_hoc(self):
        self._hoc("md5-ban-cu")
        self.assertEqual(self.bo, [("local:3. HỢP ĐỒNG MẪU/mau.pdf",
                                    hashlib.md5(b"ban moi").hexdigest())])

    def test_hoc_lai_cung_noi_dung_khong_bo_gi(self):
        self._hoc(hashlib.md5(b"ban moi").hexdigest())
        self.assertEqual(self.bo, [])


class QuyenXoa(unittest.TestCase):
    def setUp(self):
        try:
            from app import api
        except Exception as e:  # pragma: no cover — máy dev thiếu thư viện
            raise unittest.SkipTest(f"Không nạp được api: {e}")
        self.api = api

    def test_ai_duoc_go(self):
        co = self.api.co_quyen_xoa
        self.assertTrue(co({"role": "admin"}))
        self.assertTrue(co({"role": "chuyen_vien", "can_delete_docs": True}))
        self.assertFalse(co({"role": "chuyen_vien", "can_delete_docs": False}))
        self.assertFalse(co({"role": "ban_qt"}), "Ban QT không tự động có quyền xoá")
        # Vai khách không bao giờ, kể cả khi cờ lỡ bật.
        self.assertFalse(co({"role": "client_pro", "can_delete_docs": True}))
        self.assertFalse(co({"role": "public", "can_delete_docs": True}))


class DuongHttpGo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from fastapi.testclient import TestClient
            from app import api
        except (ImportError, RuntimeError) as e:  # pragma: no cover
            raise unittest.SkipTest(f"Thiếu fastapi/httpx: {e}")
        cls.api = api
        cls.client = TestClient(api.app)

    def tearDown(self):
        self.api.app.dependency_overrides.pop(self.api.current_user, None)

    def _go(self, user):
        self.api.app.dependency_overrides[self.api.current_user] = lambda: user
        da_go = []
        with mock.patch.object(kho, "go_tai_lieu",
                               lambda i, uid: da_go.append(i) or {"ok": True, "so_doan_da_xoa": 4}):
            r = self.client.post("/kho/go", json={"document_id": 42})
        return r, da_go

    def test_nhan_vien_duoc_cap_quyen_go_duoc(self):
        r, da_go = self._go({"id": 5, "role": "chuyen_vien", "can_review": False,
                             "can_delete_docs": True})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(da_go, [42])

    def test_khong_quyen_thi_403_va_khong_go(self):
        for user in ({"id": 5, "role": "chuyen_vien", "can_review": True, "can_delete_docs": False},
                     {"id": 6, "role": "client_pro", "can_review": False, "can_delete_docs": True}):
            with self.subTest(role=user["role"]):
                r, da_go = self._go(user)
                self.assertEqual(r.status_code, 403)
                self.assertEqual(da_go, [])

    def test_tai_phien_ban_tren_web_ten_kem_so_ban(self):
        self.api.app.dependency_overrides[self.api.current_user] = lambda: {
            "id": 1, "role": "chuyen_vien", "can_review": True}
        with tempfile.TemporaryDirectory() as t:
            q = Path(t) / "002__mau.docx"
            q.write_bytes(b"ban 2")
            with mock.patch.object(phien_ban_kho, "tep", lambda rel, so: (q, "mau.docx")),                     mock.patch.object(self.api.db, "session", mock.MagicMock()),                     mock.patch.object(self.api.db, "audit", lambda *a, **k: None):
                r = self.client.get("/kho/phien-ban/tai",
                                    params={"path": "3. HỢP ĐỒNG MẪU/mau.docx", "so": 2})
        self.assertEqual(r.status_code, 200, r.text)
        # Tên có dấu cách/ngoặc đi qua filename* (RFC 5987); trình duyệt giải mã lại.
        self.assertIn("mau (v2).docx", unquote(r.headers["content-disposition"]))

    def test_tai_phien_ban_can_quyen_duyet(self):
        self.api.app.dependency_overrides[self.api.current_user] = lambda: {
            "id": 5, "role": "chuyen_vien", "can_review": False}
        r = self.client.get("/kho/phien-ban/tai", params={"path": "a/b.pdf", "so": 1})
        self.assertEqual(r.status_code, 403)

    def test_cap_quyen_xoa_cho_khach_bi_tu_choi(self):
        self.api.app.dependency_overrides[self.api.current_user] = lambda: {"id": 1, "role": "admin"}
        cur = mock.MagicMock()
        cur.fetchone.return_value = ("client_pro",)
        with mock.patch.object(self.api.db, "session") as s, \
                mock.patch.object(self.api.db, "audit", lambda *a, **k: None):
            s.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value = cur
            r = self.client.post("/users/9/delete-permission", params={"grant": "true"})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(any("UPDATE users" in str(c) for c in cur.execute.call_args_list))


class PhienBanKho(unittest.TestCase):
    """phien_ban_kho.thay_ban với tệp thật trên đĩa tạm; CSDL được vá."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve() / "raw"
        (self.root / "3. HỢP ĐỒNG MẪU").mkdir(parents=True)
        self.dest = self.root / "3. HỢP ĐỒNG MẪU" / "mau.docx"
        self.dest.write_bytes(b"ban 1")
        self.da_luu, self.da_bo = [], []
        self.ma_hds = []
        self.patches = [
            mock.patch.object(kho, "library_root", lambda: self.root),
            mock.patch.object(phien_ban_kho, "ma_hds_work_dang_giu", lambda k: self.ma_hds),
            mock.patch.object(phien_ban_kho, "luu", self._luu),
            mock.patch.object(kho, "bo_doan_ban_cu",
                              lambda k, md5, uid=None, ly_do="": self.da_bo.append((k, md5, ly_do)) or 6),
            mock.patch.object(phien_ban_kho.db, "session", mock.MagicMock()),
            mock.patch.object(phien_ban_kho.db, "audit", lambda *a, **k: None),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def _luu(self, p, ly_do, uid, md5=None):
        self.da_luu.append((p.read_bytes(), ly_do, md5))
        return {"so": len(self.da_luu), "duong_dan_luu": "x"}

    def _tam(self, noi_dung):
        tam = kho.tep_tam_cho(self.dest)
        tam.write_bytes(noi_dung)
        return tam

    def test_noi_dung_khac_luu_ban_cu_thay_tai_cho_va_bo_doan_cu(self):
        tam = self._tam(b"ban 2")
        r = phien_ban_kho.thay_ban(tam, self.dest, 1)
        self.assertEqual((r["ket_qua"], r["phien_ban_luu"], r["phien_ban_hien_tai"],
                          r["so_doan_ban_cu_da_bo"]), ("phien_ban_moi", 1, 2, 6))
        self.assertEqual(self.dest.read_bytes(), b"ban 2")
        self.assertFalse(tam.exists())
        self.assertEqual(self.da_luu, [(b"ban 1", "thay_ban", hashlib.md5(b"ban 1").hexdigest())])
        self.assertEqual(self.da_bo, [("local:3. HỢP ĐỒNG MẪU/mau.docx",
                                       hashlib.md5(b"ban 2").hexdigest(), "thay_ban")])

    def test_noi_dung_y_het_khong_doi_gi(self):
        tam = self._tam(b"ban 1")
        r = phien_ban_kho.thay_ban(tam, self.dest, 1)
        self.assertEqual(r["ket_qua"], "khong_doi")
        self.assertFalse(tam.exists())
        self.assertEqual((self.da_luu, self.da_bo), ([], []))

    def test_tep_hds_work_quan_ly_tu_choi_va_don_tep_tam(self):
        self.ma_hds = ["HD-1"]
        tam = self._tam(b"ban 2")
        with self.assertRaises(kho.LoiKho) as c:
            phien_ban_kho.thay_ban(tam, self.dest, 1)
        self.assertIn("HDS Work", str(c.exception))
        self.assertFalse(tam.exists())
        self.assertEqual(self.dest.read_bytes(), b"ban 1")
        self.assertEqual((self.da_luu, self.da_bo), ([], []))

    def test_luu_hong_thi_ban_dang_dung_con_nguyen(self):
        def hong(*a, **k):
            raise RuntimeError("đĩa đầy")
        tam = self._tam(b"ban 2")
        with mock.patch.object(phien_ban_kho, "luu", hong):
            with self.assertRaises(RuntimeError):
                phien_ban_kho.thay_ban(tam, self.dest, 1)
        self.assertEqual(self.dest.read_bytes(), b"ban 1")
        self.assertFalse(tam.exists())
        self.assertEqual(self.da_bo, [], "chưa thay được thì không được bỏ đoạn của bản đang dùng")

    def test_ban_luu_nam_ngoai_kho(self):
        with mock.patch.dict("os.environ", {}, clear=False):
            goc = phien_ban_kho.thu_muc_luu()
        self.assertNotIn(self.root, [goc, *goc.parents])
        dich = phien_ban_kho._dich_luu("local:3. HỢP ĐỒNG MẪU/mau.docx", 2, "mau.docx")
        self.assertEqual(dich, goc / "3. HỢP ĐỒNG MẪU" / "mau.docx" / "002__mau.docx")


class ThayBanTaiLenWeb(unittest.TestCase):
    """/files/upload: cùng tên + loại + khách = phiên bản mới, gỡ bản cũ SAU khi bản
    mới nạp xong; tệp chỉ trùng phần đuôi tên thì không đụng."""

    def test_chi_go_dung_ten_goc_trong_thu_muc_uploads(self):
        try:
            from app import api
        except Exception as e:  # pragma: no cover
            raise unittest.SkipTest(str(e))
        rows = [(1, "a", "data/raw/uploads/contract/2026-10/0123abcd_hop dong.pdf"),
                (2, "b", "data/raw/uploads/contract/2026-09/89abcdef_ban hop dong.pdf"),
                (3, "c", "data/raw/khac/0123abcd_hop dong.pdf"),
                (4, "d", "data/raw/uploads/contract/2026-08/hop dong.pdf")]
        cur = ConTroGia(fetchall=[rows])
        da_go = []
        with mock.patch.object(api.db, "session", _phien(cur)), \
                mock.patch.object(api.db, "audit", lambda *a, **k: None), \
                mock.patch.object(kho, "go_tai_lieu", lambda i, uid: da_go.append(i) or {}):
            out = api._thay_ban_cung_ten_tai_len(99, "contract", None, "hop dong.pdf", 1)
        self.assertEqual(da_go, [1])
        self.assertEqual(out, [{"document_id": 1, "title": "a"}])
        sql, ts = cur.lenh[0]
        self.assertIn("client_id IS NOT DISTINCT FROM %s::int", sql)
        self.assertEqual(ts[:3], ("contract", None, 99))
        self.assertEqual(ts[3], r"%\_hop dong.pdf")


class SoPhienBanVaTenTaiVe(unittest.TestCase):
    """15/11/2026: tệp trên máy chủ giữ nguyên tên; số bản nằm trong kết quả trả về
    (`version`) và trong tên tệp TẢI VỀ của một phiên bản ('abc (v1).doc')."""

    def test_ten_tai_ve_kem_so_ban(self):
        from app import tich_hop
        self.assertEqual(tich_hop.ten_kem_phien_ban("abc.doc", 1), "abc (v1).doc")
        self.assertEqual(tich_hop.ten_kem_phien_ban("Hợp đồng thuê.docx", 12),
                         "Hợp đồng thuê (v12).docx")
        self.assertEqual(tich_hop.ten_kem_phien_ban("khong-duoi", 2), "khong-duoi (v2)")
        self.assertEqual(tich_hop.ten_kem_phien_ban("abc.doc", None), "abc.doc")

    def test_so_ban_dang_dung_trong_trang_thai(self):
        from app import tich_hop, tich_hop_api
        ax = {"ma_ngoai": "HD-1", "trang_thai": "da_nhan", "khoa_kho": "local:a/abc.doc"}
        self.assertEqual(tich_hop._dong_trang_thai(ax, None, so_ban_cu=1)["phien_ban_hien_tai"], 2)
        self.assertEqual(tich_hop._dong_trang_thai(ax, None, so_ban_cu=0)["phien_ban_hien_tai"], 1)
        self.assertIsNone(tich_hop._dong_trang_thai(ax, None)["phien_ban_hien_tai"],
                          "không biết số bản thì không đoán")
        go = ax | {"trang_thai": "da_go"}
        self.assertIsNone(tich_hop._dong_trang_thai(go, None, so_ban_cu=3)["phien_ban_hien_tai"])
        en = tich_hop_api.document_en(tich_hop._dong_trang_thai(ax, None, so_ban_cu=1))
        self.assertEqual(en["version"], 2)


class QuyenGoHdsWork(unittest.TestCase):
    def _kiem(self, nv):
        from app import tich_hop, tich_hop_vu_viec
        with mock.patch.object(tich_hop, "nhan_vien_theo_username", lambda u: nv):
            return tich_hop_vu_viec.kiem_quyen_go("Lan.Nguyen")

    def test_chi_nhan_vien_dang_lam_co_delete_access(self):
        from app import tich_hop
        ok = {"username": "lan.nguyen", "active": True, "trang_thai": "active", "delete_access": True}
        self.assertEqual(self._kiem(ok)["username"], "lan.nguyen")
        for nv in (None, ok | {"delete_access": False}, ok | {"active": False},
                   ok | {"trang_thai": "terminated"}):
            with self.subTest(nv=nv):
                with self.assertRaises(tich_hop.LoiTichHop) as c:
                    self._kiem(nv)
                self.assertEqual(c.exception.status, 403)


class DuongHttpXoaHdsWork(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from fastapi import FastAPI
            from fastapi.testclient import TestClient
        except (ImportError, RuntimeError):  # pragma: no cover
            raise unittest.SkipTest("Thiếu fastapi/httpx")
        from app import tich_hop_api
        app = FastAPI()
        app.include_router(tich_hop_api.build_router(
            lambda: {"id": 1, "role": "admin"}, lambda u, r: None, lambda uid: {"id": uid},
            lambda body, user: {}))
        cls.client = TestClient(app)
        cls.api = tich_hop_api

    def setUp(self):
        from app import tich_hop, tich_hop_su_kien
        self.tich_hop = tich_hop
        self.khoa = {"id": 3, "ten": "HDS Work", "nguon": "crm", "user_id": None, "ip_cho_phep": [],
                     "quyen": ["documents:read", "documents:delete", "clients:read"]}
        self.da_go = []
        self.nv = {"username": "lan", "active": True, "trang_thai": "active", "delete_access": False}
        self.patches = [
            mock.patch.object(tich_hop, "xac_thuc_khoa", lambda raw: self.khoa if raw == "hdsi_ok" else None),
            mock.patch.object(tich_hop, "khoi_phuc_hang_doi_mot_lan", lambda: 0),
            mock.patch.object(tich_hop_su_kien, "bao_dam_chay", side_effect=AssertionError("luồng nền")),
            mock.patch.object(self.api, "_GIOI_HAN_API", tich_hop.GioiHanTanSuat()),
            mock.patch.object(tich_hop, "nhan_vien_theo_username", lambda u: self.nv),
            mock.patch.object(tich_hop, "go", lambda n, m, khoa=None, nguoi_go=None:
                              self.da_go.append((m, nguoi_go)) or
                              {"ok": True, "ket_qua": "da_go", "ma_ngoai": m, "trang_thai": "da_go"}),
        ]
        for p in self.patches:
            p.start()
        self.h = {"X-API-Key": "hdsi_ok"}

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_username_khong_co_delete_access_thi_403(self):
        r = self.client.delete("/integration/v1/documents/HD-1", headers=self.h,
                               params={"username": "lan"})
        self.assertEqual(r.status_code, 403, r.text)
        self.assertIn("delete_access", r.json()["detail"])
        self.assertEqual(self.da_go, [])

    def test_username_co_delete_access_thi_go_va_ghi_nguoi_go(self):
        self.nv["delete_access"] = True
        r = self.client.delete("/integration/v1/documents/HD-1", headers=self.h,
                               params={"username": "Lan"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.da_go, [("HD-1", "lan")])
        self.assertEqual((r.json()["result"], r.json()["removed_by"]), ("removed", "lan"))

    def test_tai_phien_ban_ten_kem_so_ban(self):
        with tempfile.TemporaryDirectory() as t:
            q = Path(t) / "001__abc.doc"
            q.write_bytes(b"ban 1")
            with mock.patch.object(self.tich_hop, "tep_phien_ban",
                                   lambda n, m, so, khoa=None: (q, "abc.doc", "md5")):
                r = self.client.get("/integration/v1/documents/HD-1/versions/1/download",
                                    headers=self.h)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.content, b"ban 1")
        # Tên có dấu cách/ngoặc đi qua filename* (RFC 5987); trình duyệt giải mã lại.
        self.assertIn("abc (v1).doc", unquote(r.headers["content-disposition"]))

    def test_khong_kem_username_van_theo_quyen_khoa(self):
        r = self.client.delete("/integration/v1/documents/HD-1", headers=self.h)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.da_go, [("HD-1", None)])


if __name__ == "__main__":
    unittest.main()
