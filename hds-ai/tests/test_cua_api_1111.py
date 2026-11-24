"""Các cửa API sửa theo rà soát 10/11/2026 (sửa 11/11/2026) — nhóm P.

Mọi lời gọi CSDL đi qua kết nối GIẢ: deploy/update.sh chạy bộ test này ngay
trên máy chủ đang phục vụ, chạm db.session thật là ghi vào kho thật mà vẫn OK.

  · A7  kênh public không nối tiếp hội thoại theo id khách gửi
  · A8  cửa mở tệp đòi tài liệu đã duyệt (trừ người duyệt), bỏ tài liệu đã gỡ
  · A13 sửa hồ sơ 360° kiểm phòng; /dkkd/status không lộ chi tiết ra Internet
  · H4  /learn và nạp từ báo cáo giành quyền bằng UPDATE … RETURNING; hạn mức
        khách trừ trước bằng một lệnh UPDATE có điều kiện
  · H6  limit kẹp; tổng nhật ký theo bộ lọc; thu hồi khoá id ma → 404
  · H7  /auth/me trả email
"""
import contextlib
import types
import unittest
import unittest.mock

from fastapi import HTTPException

from app import api


class _Cur:
    """Con trỏ giả: trả kết quả theo kịch bản (chuỗi con của câu SQL → hàng)."""

    def __init__(self, kich_ban=None):
        self.kich_ban = list(kich_ban or [])
        self.lenh = []
        self._kq = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.lenh.append((" ".join(sql.split()), params))
        self._kq = None
        for i, (khoa, kq) in enumerate(self.kich_ban):
            if khoa in sql:
                self._kq = kq
                self.kich_ban.pop(i)
                break

    def fetchone(self):
        kq = self._kq
        return kq[0] if isinstance(kq, list) else kq

    def fetchall(self):
        kq = self._kq
        return kq if isinstance(kq, list) else ([] if kq is None else [kq])


class _Conn:
    def __init__(self, cur):
        self._cur = cur

    def cursor(self):
        return self._cur

    @contextlib.contextmanager
    def transaction(self):
        yield


@contextlib.contextmanager
def _vá_db(cur):
    @contextlib.contextmanager
    def session(**_kw):
        yield _Conn(cur)
    with unittest.mock.patch.object(api.db, "session", session), \
            unittest.mock.patch.object(api.db, "audit", lambda *a, **k: None):
        yield


def _chan_csdl(*_a, **_k):
    raise AssertionError("không được chạm CSDL")


REVIEWER = {"id": 1, "role": "chuyen_vien", "can_review": True, "is_banqt": False,
            "can_finance": False, "dept_ids": [3], "dept_codes": ["DN"]}
STAFF = {**REVIEWER, "id": 2, "can_review": False}
KHACH = {"id": 9, "role": "client_plus", "can_review": False, "is_banqt": False,
         "can_finance": False, "dept_ids": [], "dept_codes": [], "client_id": 5,
         "monthly_quota": 10, "used_this_month": 10,
         "features": {"chat": True}}


# ---------------------------------------------------------------- A7
class KenhPublicKhongNoiHoiThoai(unittest.TestCase):
    def test_conversation_id_khach_gui_bi_bo_qua(self):
        """Đoán id hội thoại public của người khác không còn kéo lịch sử của họ."""
        ghi = {}

        def start(user_id, channel, *a, **k):
            ghi["start"] = (user_id, channel)
            return 501

        def answer(question, channel, conversation_id=None, **k):
            ghi["conv"] = conversation_id
            return {"answer": "ok"}

        api._public_hits.clear()
        req = types.SimpleNamespace(headers={}, client=types.SimpleNamespace(host="198.51.100.1"))
        with unittest.mock.patch.object(api.rag, "start_conversation", start), \
                unittest.mock.patch.object(api.rag, "answer", answer), \
                unittest.mock.patch.object(api, "check_conversation", _chan_csdl), \
                unittest.mock.patch.object(api.db, "session", _chan_csdl):
            res = api.chat_public(api.ChatIn(question="Thủ tục ly hôn?", conversation_id=7), req)
        api._public_hits.clear()
        self.assertEqual(ghi["start"], (None, "public"))
        self.assertEqual(ghi["conv"], 501)
        self.assertEqual(res["conversation_id"], 501)


# ---------------------------------------------------------------- A8
class MoTepTheoTrangThaiDuyet(unittest.TestCase):
    def test_nguoi_khong_duyet_chi_mo_tai_lieu_da_duyet(self):
        f = api._mo_duoc_theo_trang_thai_duyet
        self.assertTrue(f(STAFF, True, True))
        self.assertFalse(f(STAFF, True, False))
        self.assertFalse(f(STAFF, False, True))
        self.assertFalse(f(KHACH, False, False))

    def test_nguoi_duyet_va_admin_mo_duoc_tai_lieu_cho_duyet(self):
        f = api._mo_duoc_theo_trang_thai_duyet
        self.assertTrue(f(REVIEWER, False, False))
        self.assertTrue(f({"role": "admin", "can_review": False}, False, False))

    def test_khach_mang_co_can_review_van_khong_mo(self):
        self.assertFalse(api._mo_duoc_theo_trang_thai_duyet(
            {**KHACH, "can_review": True}, False, False))

    def test_cua_mo_tep_loc_da_go_va_tra_404_khi_cho_duyet(self):
        cur = _Cur([("FROM documents d", ("T", "/x", "public", None, "law", None, None,
                                          False, False))])
        khach = {**KHACH, "features": {"tai_lieu": True}}
        with _vá_db(cur), \
                unittest.mock.patch.object(api.quyen_tinh_nang, "co_quyen", lambda *a: True):
            with self.assertRaises(HTTPException) as ctx:
                api._original_file(42, khach)
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertIn("coalesce(d.active, true)", cur.lenh[0][0])


class RaSoatKhachTraKhoTheoVai(unittest.TestCase):
    def test_khach_tra_kenh_portal_va_loc_quyen_mo(self):
        goi = {}

        def retrieve(q, channel, client_id=None, **k):
            goi["kenh"], goi["client_id"] = channel, client_id
            return [{"document_id": 1, "access_level": "internal", "doc_type": "law",
                     "content": "Điều 1"},
                    {"document_id": 2, "access_level": "public", "doc_type": "law",
                     "content": "Điều 2", "title": "Luật"}]

        muc = [{"trang_thai": "thieu", "ten": "Phạt vi phạm"}]
        with unittest.mock.patch.object(api.rag, "retrieve", retrieve), \
                unittest.mock.patch.object(api.rag, "load_access_rules", lambda: []), \
                unittest.mock.patch.object(api.ra_soat_rui_ro, "cau_hoi_tra_luat",
                                           lambda m: "phạt vi phạm"):
            api._kem_can_cu_kho(muc, KHACH)
        self.assertEqual(goi["kenh"], "portal")
        self.assertEqual(goi["client_id"], 5)
        self.assertEqual([c["document_id"] for c in muc[0]["can_cu_kho"]], [2])

    def test_loi_tra_kho_duoc_ghi_log(self):
        def hong(*a, **k):
            raise RuntimeError("SQL hỏng")

        muc = [{"trang_thai": "thieu"}]
        with unittest.mock.patch.object(api.rag, "retrieve", hong), \
                unittest.mock.patch.object(api.rag, "load_access_rules", lambda: []), \
                unittest.mock.patch.object(api.ra_soat_rui_ro, "cau_hoi_tra_luat",
                                           lambda m: "x"), \
                self.assertLogs("app.api", level="ERROR"):
            api._kem_can_cu_kho(muc, STAFF)
        self.assertEqual(muc[0]["can_cu_kho"], [])


# ---------------------------------------------------------------- A13
class SuaHoSo360KiemPhong(unittest.TestCase):
    def test_khach_phong_khac_bi_403_khong_ghi(self):
        cur = _Cur([("FROM clients", (8,))])
        with _vá_db(cur):
            with self.assertRaises(HTTPException) as ctx:
                api.update_client_profile(5, api.ProfileIn(warnings="x"), user=REVIEWER)
        self.assertEqual(ctx.exception.status_code, 403)
        self.assertFalse(any("client_profiles" in s for s, _ in cur.lenh))

    def test_khach_khong_ton_tai_404(self):
        cur = _Cur([("FROM clients", None)])
        with _vá_db(cur):
            with self.assertRaises(HTTPException) as ctx:
                api.update_client_profile(5, api.ProfileIn(warnings="x"), user=REVIEWER)
        self.assertEqual(ctx.exception.status_code, 404)

    def test_cung_phong_thi_ghi(self):
        cur = _Cur([("FROM clients", (3,))])
        with _vá_db(cur):
            res = api.update_client_profile(5, api.ProfileIn(warnings="x"), user=REVIEWER)
        self.assertTrue(res["ok"])
        self.assertTrue(any("client_profiles" in s for s, _ in cur.lenh))


class DkkdStatusKhongLoChiTiet(unittest.TestCase):
    ST = {"model": "qwen-vl", "keep_alive": "0", "allowed_origins": 1, "enabled": True,
          "ollama": False, "pulled": False, "loaded": False,
          "error": "HTTPConnectionPool(host='127.0.0.1', port=11434)"}

    def _goi(self, headers, host):
        req = types.SimpleNamespace(headers=headers, client=types.SimpleNamespace(host=host))
        with unittest.mock.patch.object(api.dkkd_extract, "status", lambda: dict(self.ST)):
            return api.dkkd_status(req)

    def test_tu_internet_chi_con_co(self):
        out = self._goi({"x-forwarded-for": "8.8.8.8"}, "127.0.0.1")
        self.assertEqual(set(out), {"enabled", "ollama", "pulled", "loaded"})
        self.assertNotIn("qwen", str(out))

    def test_goi_thang_tren_may_chu_thi_du(self):
        self.assertIn("error", self._goi({}, "127.0.0.1"))


class TrangAdminCuDaGo(unittest.TestCase):
    def test_khong_con_route_admin(self):
        self.assertFalse(any(getattr(r, "path", None) == "/admin" for r in api.app.routes))

    def test_khong_con_post_upload_cu(self):
        self.assertFalse(any(getattr(r, "path", None) == "/upload"
                             and "POST" in (getattr(r, "methods", None) or ())
                             for r in api.app.routes))


# ---------------------------------------------------------------- H4
class NoiDungHoiDap(unittest.TestCase):
    def test_khong_co_cau_hoi_khong_thanh_chu_None(self):
        self.assertNotIn("None", api._noi_dung_hoi_dap(None, "Trả lời"))
        self.assertTrue(api._noi_dung_hoi_dap("Hỏi?", "Đáp").startswith("HỎI: Hỏi?"))

    def test_tieu_de_lui_ve_cau_tra_loi(self):
        self.assertEqual(api._tieu_de_hoi_dap(None, "Đáp án  dài"), "Hỏi đáp: Đáp án dài")


class LearnGianhQuyen(unittest.TestCase):
    def test_tin_cua_nguoi_dung_khong_nap_duoc(self):
        cur = _Cur([("FROM messages m", ("câu hỏi", None, "user", "pending"))])
        with _vá_db(cur):
            with self.assertRaises(HTTPException) as ctx:
                api.learn_review(3, api.LearnIn(action="approve"), user=REVIEWER)
        self.assertEqual(ctx.exception.status_code, 404)

    def test_tin_da_xu_ly_bi_409(self):
        cur = _Cur([("FROM messages m", ("đáp", "hỏi", "assistant", "approved"))])
        with _vá_db(cur):
            with self.assertRaises(HTTPException) as ctx:
                api.learn_review(3, api.LearnIn(action="approve"), user=REVIEWER)
        self.assertEqual(ctx.exception.status_code, 409)

    def test_bam_hai_lan_lan_sau_khong_insert(self):
        """Lượt đọc thấy 'pending' nhưng lượt khác đã giành trước: UPDATE …
        RETURNING trả rỗng → 409, KHÔNG có INSERT documents nào."""
        cur = _Cur([("FROM messages m", ("đáp", "hỏi", "assistant", "pending")),
                    ("UPDATE messages", None)])
        with _vá_db(cur), unittest.mock.patch("app.models.embed", lambda t: [0.0]):
            with self.assertRaises(HTTPException) as ctx:
                api.learn_review(3, api.LearnIn(action="approve"), user=REVIEWER)
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertFalse(any("INSERT INTO documents" in s for s, _ in cur.lenh))
        upd = [s for s, _ in cur.lenh if s.startswith("UPDATE messages")][0]
        self.assertIn("review_status='pending'", upd)
        self.assertIn("RETURNING", upd)


class BaoCaoGianhQuyen(unittest.TestCase):
    def test_bao_cao_da_xu_ly_khong_nap_trung(self):
        cur = _Cur([("FROM answer_feedback f", (3, "đáp", "hỏi")),
                    ("UPDATE answer_feedback", None)])
        with _vá_db(cur), unittest.mock.patch("app.models.embed", lambda t: [0.0]):
            with self.assertRaises(HTTPException) as ctx:
                api.feedback_review(7, api.FeedbackReviewIn(action="apply"), user=REVIEWER)
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertFalse(any("INSERT INTO documents" in s for s, _ in cur.lenh))

    def test_nap_binh_thuong_giu_dung_thu_tu(self):
        cur = _Cur([("FROM answer_feedback f", (3, "đáp", None)),
                    ("UPDATE answer_feedback", (7,)),
                    ("INSERT INTO documents", (99,))])
        with _vá_db(cur), unittest.mock.patch("app.models.embed", lambda t: [0.0]):
            res = api.feedback_review(7, api.FeedbackReviewIn(action="apply"), user=REVIEWER)
        self.assertEqual(res["document_id"], 99)
        lenh = [s for s, _ in cur.lenh]
        i_upd = next(i for i, s in enumerate(lenh) if s.startswith("UPDATE answer_feedback"))
        i_ins = next(i for i, s in enumerate(lenh) if s.startswith("INSERT INTO documents"))
        self.assertLess(i_upd, i_ins)
        chunk = next(p for s, p in cur.lenh if s.startswith("INSERT INTO chunks"))
        self.assertNotIn("None", chunk[1])


class HanMucKhachTruTruoc(unittest.TestCase):
    def test_het_luot_thi_429(self):
        cur = _Cur([("UPDATE users SET used_this_month", None)])
        with _vá_db(cur):
            with self.assertRaises(HTTPException) as ctx:
                api._tru_luot_khach(KHACH)
        self.assertEqual(ctx.exception.status_code, 429)
        self.assertIn("used_this_month < monthly_quota", cur.lenh[0][0])

    def test_con_luot_tra_so_moi(self):
        cur = _Cur([("UPDATE users SET used_this_month", (4, 10))])
        with _vá_db(cur):
            self.assertEqual(api._tru_luot_khach(KHACH), (4, 10))

    def test_portal_loi_may_chu_thi_hoan_luot_va_chi_tru_mot_lan(self):
        cur = _Cur([("UPDATE users SET used_this_month = used_this_month + 1", (3, 10))])

        def hong(*a, **k):
            raise RuntimeError("model hỏng")

        with _vá_db(cur), \
                unittest.mock.patch.object(api, "_can_tinh_nang", lambda *a: None), \
                unittest.mock.patch.object(api, "_resolve_conv", lambda *a: 1), \
                unittest.mock.patch.object(api.rag, "answer", hong):
            with self.assertRaises(RuntimeError):
                api._tra_loi_portal(api.ChatIn(question="hỏi"), KHACH)
        cong = [s for s, _ in cur.lenh if "used_this_month + 1" in s]
        hoan = [s for s, _ in cur.lenh if "used_this_month - 1" in s]
        self.assertEqual((len(cong), len(hoan)), (1, 1))


# ---------------------------------------------------------------- H6
class KepLimit(unittest.TestCase):
    def test_am_va_qua_tran(self):
        self.assertEqual(api._kep_limit(-1, 500), 1)
        self.assertEqual(api._kep_limit(10**9, 500), 500)
        self.assertEqual(api._kep_limit("x", 50), 50)
        self.assertEqual(api._kep_limit(30, 500), 30)

    def test_cac_cua_danh_sach_khong_con_nhan_limit_am(self):
        cur = _Cur()
        with _vá_db(cur):
            api.notes_list(user=REVIEWER, limit=-1)
            api.learn_pending(user=REVIEWER, limit=-1)
            api.feedback_pending(user=REVIEWER, limit=-1)
            api.alerts_list(user=REVIEWER, limit=-1)
            api.conversations_list(user=REVIEWER, limit=-1)
        for sql, params in cur.lenh:
            if "LIMIT %s" in sql:
                self.assertGreaterEqual(params[-1], 1, sql)


class NhatKyTongTheoBoLoc(unittest.TestCase):
    def test_dem_tong_dung_cung_dieu_kien(self):
        cur = _Cur([("FROM audit_log a LEFT JOIN", []), ("count(*)", (3,))])
        with _vá_db(cur):
            res = api.audit_list(user={**REVIEWER, "role": "admin"}, action="kho_go",
                                 limit=50, offset=0, user_id=None, q="")
        self.assertEqual(res["total"], 3)
        dem = next((s, p) for s, p in cur.lenh if "count(*)" in s)
        self.assertIn("a.action=%s", dem[0])
        self.assertEqual(dem[1], ["kho_go"])

    def test_nhan_hanh_dong_khop_ten_that(self):
        self.assertTrue(api.tom_tat_audit("promote_to_kb", None, None, None)
                        .startswith("Duyệt câu trả lời"))
        self.assertTrue(api.tom_tat_audit("review_feedback", None, None, None)
                        .startswith("Xử lý phản hồi"))


class ThuHoiKhoaIdMa(unittest.TestCase):
    def test_404(self):
        cur = _Cur([("UPDATE users SET api_key_hash=NULL", None)])
        with _vá_db(cur):
            with self.assertRaises(HTTPException) as ctx:
                api.users_revoke_api_key(999, user={"id": 1, "role": "admin"})
        self.assertEqual(ctx.exception.status_code, 404)


class TaoTaiKhoanHanMucAm(unittest.TestCase):
    def test_han_muc_am_bi_422_truoc_csdl(self):
        body = api.UserIn(email="a@b.vn", full_name="A", role="client_free",
                          client_id=1, monthly_quota=-5)
        with unittest.mock.patch.object(api.db, "session", _chan_csdl):
            with self.assertRaises(HTTPException) as ctx:
                api.users_add(body, user={"id": 1, "role": "admin"})
        self.assertEqual(ctx.exception.status_code, 422)


class DinhDangDinhKemChoKhach(unittest.TestCase):
    def test_khach_co_tick_dinh_kem_lay_duoc(self):
        khach = {**KHACH}
        with unittest.mock.patch.object(api.quyen_tinh_nang, "co_quyen",
                                        lambda u, ten: ten == "dinh_kem"):
            res = api.upload_formats(user=khach)
        self.assertIn(".pdf", res["extensions"])

    def test_khach_khong_tick_bi_403(self):
        with unittest.mock.patch.object(api.quyen_tinh_nang, "co_quyen", lambda u, ten: False):
            with self.assertRaises(HTTPException) as ctx:
                api.upload_formats(user=KHACH)
        self.assertEqual(ctx.exception.status_code, 403)


# ---------------------------------------------------------------- H7
class AuthMeCoEmail(unittest.TestCase):
    def test_tra_email(self):
        u = {"id": 1, "role": "admin", "name": "A", "email": "a@hds.vn",
             "can_review": True, "is_banqt": True, "can_finance": True, "dept_ids": []}
        self.assertEqual(api.whoami(user=u)["email"], "a@hds.vn")


# ---------------------------------------------------------------- I8
class DanhSachDuoiThamChieuMotNoi(unittest.TestCase):
    def test_khong_chep_tay(self):
        from app import ingest, xem_truoc
        self.assertIs(api.ALLOWED_UPLOAD_EXT, ingest.SUPPORTED_EXTENSIONS)
        self.assertIs(api._CONVERT_SUFFIXES, xem_truoc.DOI_SANG_PDF)
        self.assertIs(api._INLINE_SUFFIXES, xem_truoc.HIEN_THANG)


if __name__ == "__main__":
    unittest.main()
