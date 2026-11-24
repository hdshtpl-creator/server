"""Khoá quét kho dùng chung (app/khoa_quet.py) — không chạm CSDL, không chạm
/tmp/hds-ai-quet-kho.lock thật (update.sh chạy bộ test này trên máy chủ đang
quét: vá TEP_KHOA sang tệp tạm)."""
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

try:
    import fcntl
except ImportError:      # Windows: không có flock
    fcntl = None

from app import khoa_quet, local_learn


class KhoaQuet(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        p = mock.patch.object(khoa_quet, "TEP_KHOA", Path(self.td.name) / "quet.lock")
        p.start()
        self.addCleanup(p.stop)

    def test_tai_nhap_cung_luong_khong_tu_chan(self):
        # Học ngay giữ khoá rồi gọi hàm học cũng giữ khoá: không được treo.
        with khoa_quet.giu() as a:
            with khoa_quet.giu(cho=False) as b:
                self.assertTrue(a and b)
            self.assertFalse(khoa_quet.dang_bi_giu())   # chính mình giữ thì không tính

    def test_khong_co_tep_thi_khong_ai_giu(self):
        self.assertFalse(khoa_quet.dang_bi_giu())

    @unittest.skipUnless(fcntl, "cần fcntl (Linux) — máy chủ chạy test này")
    def test_luong_khac_dang_giu_thi_khong_cho(self):
        da_giu, tha = threading.Event(), threading.Event()

        def giu_ho():
            with khoa_quet.giu():
                da_giu.set()
                tha.wait(5)
        t = threading.Thread(target=giu_ho)
        t.start()
        try:
            self.assertTrue(da_giu.wait(5))
            with khoa_quet.giu(cho=False) as co:
                self.assertFalse(co)
            self.assertTrue(khoa_quet.dang_bi_giu())
        finally:
            tha.set()
            t.join(5)
        with khoa_quet.giu(cho=False) as co:
            self.assertTrue(co)
        self.assertFalse(khoa_quet.dang_bi_giu())

    @unittest.skipUnless(fcntl, "cần fcntl (Linux) — máy chủ chạy test này")
    def test_tien_trinh_khac_giu_thi_khong_cho(self):
        with open(khoa_quet.TEP_KHOA, "a") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                with khoa_quet.giu(cho=False) as co:
                    self.assertFalse(co)
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)


class BoQuetTuKhoa(unittest.TestCase):
    """local_learn.run() tự giữ khoá: nút Quét ngay, timer systemd, chạy tay
    --thu-lai-loi đều đi qua đây — không còn lượt nào chạy chồng."""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        p = mock.patch.object(khoa_quet, "TEP_KHOA", Path(self.td.name) / "quet.lock")
        p.start()
        self.addCleanup(p.stop)

    def test_nguoi_khac_dang_giu_thi_thoat_ma_0_khong_quet(self):
        import contextlib
        import io

        @contextlib.contextmanager
        def ban(cho=True):
            yield False
        with mock.patch.object(local_learn.khoa_quet, "giu", ban), \
                mock.patch.object(local_learn, "_run_co_khoa",
                                  side_effect=AssertionError("không được quét")), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            with self.assertRaises(SystemExit) as ctx:
                local_learn.run()
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("đang giữ khoá", out.getvalue())

    def test_dry_run_khong_lay_khoa(self):
        def cam(*a, **k):
            raise AssertionError("--dry-run không được lấy khoá")
        with mock.patch.object(local_learn.khoa_quet, "giu", cam), \
                mock.patch.object(local_learn, "_run_co_khoa") as chay:
            local_learn.run(dry_run=True)
        chay.assert_called_once_with(dry_run=True, thu_lai_loi=False)

    def test_lay_duoc_khoa_thi_quet(self):
        with mock.patch.object(local_learn, "_run_co_khoa") as chay:
            local_learn.run(thu_lai_loi=True)
        chay.assert_called_once_with(dry_run=False, thu_lai_loi=True)


class ScriptQuetKho(unittest.TestCase):
    """deploy/hoc-tu-thu-muc.sh không được flock giữ khoá rồi mới gọi bộ quét:
    tiến trình con mở lại tệp sẽ thấy 'người khác giữ' và không bao giờ quét."""

    def test_nhanh_cron_chi_thu_khoa_roi_nha(self):
        sh = (Path(__file__).resolve().parents[2] / "deploy" / "hoc-tu-thu-muc.sh")
        if not sh.exists():
            self.skipTest("không có deploy/ cạnh hds-ai/")
        nd = sh.read_text(encoding="utf-8")
        self.assertNotIn("exec 9>", nd)
        self.assertNotIn("flock -n 9", nd)
        self.assertIn("python -m app\\.local_learn( |$)", nd)


if __name__ == "__main__":
    unittest.main()
