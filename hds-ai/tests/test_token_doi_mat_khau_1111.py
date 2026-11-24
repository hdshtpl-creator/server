"""Token cấp trước lần đổi/đặt lại mật khẩu phải hết hiệu lực (A13, 11/11/2026).

Thuần: không chạm CSDL — get_user được thay bằng hàm giả.
"""
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

os.environ.setdefault("JWT_SECRET", "x" * 48)

from app import api, auth  # noqa: E402


class TokenConHieuLuc(unittest.TestCase):
    def test_chua_tung_doi_thi_con_hieu_luc(self):
        self.assertTrue(api._token_con_hieu_luc({"iat": 100}, None))

    def test_cap_truoc_moc_doi_thi_het(self):
        moc = datetime(2026, 11, 11, 8, 0, 0, tzinfo=timezone.utc)
        iat = int((moc - timedelta(minutes=5)).timestamp())
        self.assertFalse(api._token_con_hieu_luc({"iat": iat}, moc))

    def test_cap_cung_giay_hoac_sau_thi_con(self):
        moc = datetime(2026, 11, 11, 8, 0, 0, 700000, tzinfo=timezone.utc)
        self.assertTrue(api._token_con_hieu_luc({"iat": int(moc.timestamp())}, moc))
        self.assertTrue(api._token_con_hieu_luc({"iat": int(moc.timestamp()) + 3}, moc))

    def test_iat_hong_thi_chan(self):
        moc = datetime(2026, 11, 11, tzinfo=timezone.utc)
        self.assertFalse(api._token_con_hieu_luc({"iat": "abc"}, moc))
        self.assertFalse(api._token_con_hieu_luc({}, moc))


class CurrentUserChanTokenCu(unittest.TestCase):
    def _goi(self, token, doi_luc):
        nguoi = {"id": 7, "role": "chuyen_vien", "must_change_password": False,
                 "password_changed_at": doi_luc}
        req = mock.Mock()
        req.url.path = "/api/conversations"
        cred = mock.Mock(credentials=token)
        with mock.patch.object(api, "get_user", return_value=nguoi):
            return api.current_user(req, cred, None)

    def test_token_moi_qua(self):
        token = auth.make_token(7, "chuyen_vien")
        cu = datetime.now(timezone.utc) - timedelta(hours=1)
        self.assertEqual(self._goi(token, cu)["id"], 7)

    def test_token_cu_sau_khi_doi_bi_401(self):
        token = auth.make_token(7, "chuyen_vien")
        sau = datetime.now(timezone.utc) + timedelta(minutes=2)
        with self.assertRaises(api.HTTPException) as ctx:
            self._goi(token, sau)
        self.assertEqual(ctx.exception.status_code, 401)


if __name__ == "__main__":
    unittest.main()


class CoCamCsdlKhiTest(unittest.TestCase):
    """update.sh đặt HDS_TEST_KHONG_CSDL=1: db không được mở kết nối thật."""

    def test_co_bat_thi_khong_dung_chuoi_ket_noi(self):
        import psycopg
        from app import db
        with mock.patch.dict(os.environ, {"HDS_TEST_KHONG_CSDL": "1",
                                          "DB_PASSWORD": "gia"}):
            with self.assertRaises(psycopg.OperationalError):
                db._conn_str(as_app=False)
