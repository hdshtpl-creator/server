"""Chốt tĩnh cho schema.sql và script triển khai (rà soát 11/11/2026).

Không chạy SQL hay bash: chỉ đọc tệp. Máy phát triển không có Postgres, còn
update.sh chạy bộ test này ngay trên máy production — test không được chạm CSDL.
Những gì kiểm ở đây là các lỗi đã từng làm hỏng máy thật hoặc suýt làm:
policy mất giữa hai lệnh (05/11), migration chạy trước test, con dấu duyệt bị
DROP khi chạy lại, sao lưu nuốt lỗi.
"""
import ipaddress
import re
import unittest
from pathlib import Path

GOC = Path(__file__).resolve().parent.parent
DEPLOY = GOC.parent / "deploy"


def _doc(p: Path) -> str:
    return p.read_text(encoding="utf-8")


class SchemaGiaoDich(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sql = _doc(GOC / "sql" / "schema.sql")

    def test_moi_cap_drop_create_policy_trong_giao_dich(self):
        # Bảng FORCE RLS mất policy = hds_app thấy rỗng, không báo lỗi.
        ten = re.findall(r"DROP POLICY IF EXISTS (\w+) ON \w+;", self.sql)
        self.assertGreaterEqual(len(ten), 11)
        for t in ten:
            with self.subTest(policy=t):
                self.assertRegex(
                    self.sql,
                    rf"(?s)BEGIN;\nDROP POLICY IF EXISTS {t} ON \w+;\nCREATE POLICY {t} [^;]*;\nCOMMIT;")

    def test_chen_tai_lieu_chi_o_muc_noi_bo(self):
        m = re.search(r"CREATE POLICY doc_ins ON documents FOR INSERT\s+WITH CHECK \(([^;]*)\);", self.sql)
        self.assertIsNotNone(m)
        self.assertNotEqual(m.group(1).strip(), "true")
        self.assertIn("current_setting('app.role', true)='internal'", m.group(1))

    def test_rang_buoc_check_khong_drop_add_moi_lan(self):
        # DROP rồi ADD mỗi lần deploy: quét cả bảng dưới khoá độc quyền, ADD hỏng
        # là mất ràng buộc. Nay chỉ đi qua hàm so định nghĩa.
        self.assertIsNone(re.search(r"^ALTER TABLE \w+ DROP CONSTRAINT IF EXISTS \w+_check;", self.sql, re.M))
        for ten in ("documents_source_kind_check", "documents_doc_type_check",
                    "documents_trang_thai_hieu_luc_check", "conversations_channel_check"):
            with self.subTest(rang_buoc=ten):
                self.assertIn(f"pg_temp.hds_dam_bao_check('", self.sql)
                self.assertRegex(self.sql, rf"hds_dam_bao_check\('\w+', '{ten}'")
                self.assertRegex(self.sql, rf"hds_xac_nhan_check\('\w+', '{ten}'\)")

    def test_ham_doi_rang_buoc_them_not_valid(self):
        m = re.search(r"(?s)FUNCTION pg_temp\.hds_dam_bao_check.*?\$f\$ LANGUAGE plpgsql;", self.sql)
        self.assertIsNotNone(m)
        than = m.group(0)
        self.assertIn("NOT VALID", than)
        self.assertIn("pg_get_constraintdef", than)
        # VALIDATE ở hàm riêng (giao dịch sau, khoá nhẹ), không cùng lệnh ADD.
        self.assertNotIn("VALIDATE CONSTRAINT", than)

    def test_khong_tao_chi_muc_concurrently(self):
        # CONCURRENTLY lỗi giữa chừng để lại chỉ mục INVALID mà IF NOT EXISTS bỏ qua mãi.
        self.assertNotRegex(self.sql, r"(?i)CREATE (UNIQUE )?INDEX CONCURRENTLY")


class UpdateSh(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sh = _doc(DEPLOY / "update.sh")

    def test_test_chay_truoc_migration(self):
        self.assertLess(self.sh.index("unittest discover"), self.sh.index("sql/schema.sql\" >/dev/null"))

    def test_khong_nap_ca_env_duoi_root(self):
        self.assertNotRegex(self.sh, r'(?m)^\s*(set -a;\s*)?\.\s+"\$BACKEND_DIR/\.env"')
        self.assertIn('_env APP_DB_PASSWORD', self.sh)


class SetupSh(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sh = _doc(DEPLOY / "setup.sh")

    def test_khong_source_tep_cau_hinh(self):
        self.assertNotRegex(self.sh, r'(?m)^\s*(set -a;\s*)?\.\s+"\$(DEPLOY_ENV|BACKEND_ENV)"')

    def test_seed_quyen_chi_khi_bang_rong(self):
        i_dem = self.sh.index("SELECT count(*) FROM access_rules")
        i_seed = self.sh.index("python -m app.seed_departments\" >/dev/null")
        self.assertLess(i_dem, i_seed)
        self.assertIn('if [ "$SO_QUY_TAC" = "0" ]; then', self.sh)

    def test_nginx_da_co_thi_khong_ghi_de(self):
        self.assertIn("--ghi-de-nginx", self.sh)
        self.assertLess(self.sh.index('[ -f "$NGINX_SITE" ] && [ "$GHI_DE_NGINX" -ne 1 ]'),
                        self.sh.index("cat > \"$NGINX_SITE\" <<'NGINX'"))

    def test_co_tunnel_thi_khong_certbot(self):
        self.assertLess(self.sh.index("pgrep -x cloudflared"), self.sh.index("certbot --nginx -d"))


class GoPublicSh(unittest.TestCase):
    def test_dung_khi_co_cloudflared(self):
        sh = _doc(DEPLOY / "go-public.sh")
        self.assertLess(sh.index("pgrep -x cloudflared"), sh.index("upnpc -a"))
        self.assertLess(sh.index("pgrep -x cloudflared"), sh.index("certbot --nginx"))
        # Không ghi địa chỉ máy chủ vào kho, kể cả trong test này (kho có thể công khai):
        # bắt mọi IPv4 công khai thay vì so với một địa chỉ cụ thể. 1.1.1.1 chỉ dùng để
        # hỏi bảng định tuyến; dải nội bộ và dải tài liệu (203.0.113.x) không tính.
        ip = re.findall(r"(?:[0-9]{1,3}[.]){3}[0-9]{1,3}", sh)
        self.assertEqual([x for x in ip if x != "1.1.1.1" and ipaddress.ip_address(x).is_global], [])


class HocLai(unittest.TestCase):
    def test_khong_drop_con_dau_vo_dieu_kien(self):
        for ten in ("hoc-lai-tu-dau.sh", "hoc-lai-file.sh"):
            sh = _doc(DEPLOY / ten)
            with self.subTest(tep=ten):
                self.assertNotRegex(sh, r"(?m)^DROP TABLE IF EXISTS relearn_approvals;")
                self.assertIn("--chi-tra-dau", sh)
                self.assertIn("RAISE EXCEPTION 'relearn_approvals con dong", sh)
                # Bộ học Drive đã bỏ 27/08: không còn nhánh chọn theo DRIVE_FOLDER_ID.
                self.assertNotIn('LEARNER="app.auto_learn"', sh)
                self.assertNotIn('LEARNER_CHECK="app.auto_learn"', sh)
                self.assertNotRegex(sh, r"grep -qE '\^DRIVE_FOLDER_ID")

    def test_hoc_lai_tu_dau_giu_tai_lieu_khong_nguon(self):
        sh = _doc(DEPLOY / "hoc-lai-tu-dau.sh")
        self.assertNotRegex(sh, r"(?m)^DELETE FROM documents;")
        self.assertIn("DELETE FROM documents WHERE drive_file_id LIKE 'local:%';", sh)
        self.assertIn("--toi-hieu-se-xoa-het", sh)
        self.assertNotIn("/opt/hds-ai}", sh)


class SaoLuuSh(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sh = _doc(DEPLOY / "sao-luu.sh")

    def test_cron_khong_nuot_loi(self):
        self.assertNotRegex(self.sh, r"sao_luu all > \"\$LOG\" 2>&1 \|\| true")
        self.assertIn('ghi_trang_thai "$rc" cron', self.sh)

    def test_nguon_rong_khong_rsync_delete(self):
        i_chot = self.sh.index('"$n_nguon" -eq 0')
        self.assertLess(i_chot, self.sh.index("rsync -a --delete"))

    def test_restore_test_don_csdl_tam(self):
        self.assertRegex(self.sh, r"trap \"docker exec .*DROP DATABASE IF EXISTS")


class TestSecurityKhongChayTrenKhoThat(unittest.TestCase):
    def test_co_chot_csdl_that_va_khong_like_gach_duoi(self):
        src = _doc(GOC / "tests" / "test_security.py")
        self.assertIn("def chot_csdl_that", src)
        self.assertNotIn("LIKE 'TEST_%%'", src)


if __name__ == "__main__":
    unittest.main()
