-- =============================================================
-- SCHEMA CSDL — HỆ THỐNG TRỢ LÝ AI HDS (bản Lớp 1 + Lớp 2)
-- Chạy: bash scripts/10_init_db.sh
--
-- NGUYÊN TẮC: Phân quyền dữ liệu ở TẦNG CSDL (Row-Level Security),
--   KHÔNG ở prompt, KHÔNG ở if trong Python.
--
-- Thêm ở bản này:
--   - departments + user_departments (1 người nhiều phòng)
--   - cấp: admin | ban_qt | truong_bph | chuyen_vien | tro_ly | client_*
--   - access_rules: ma trận quyền loại tài liệu × cấp × phòng
--   - matters (vụ việc) + tài liệu gắn vụ việc
--   - client_profiles: hồ sơ 360° (admin train)
--   - cơ chế "hiện tên che / khóa mở" (Cách B)
-- =============================================================

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- TÌM TỪ KHOÁ DƯỚI RLS (04/10/2026): toán tử tsvector @@ tsquery (hàm
-- ts_match_vq) mặc định KHÔNG leakproof, nên với tài khoản ứng dụng (có RLS)
-- Postgres không được dùng nó làm điều kiện chỉ mục — mọi lượt tìm từ khoá
-- QUÉT TUẦN TỰ 2 triệu đoạn (3–15 giây, đọc ~8 GB, đẩy chỉ mục vector ra khỏi
-- bộ nhớ đệm). Hàm chỉ trả đúng/sai, không có hiệu ứng phụ: đánh dấu leakproof
-- để chỉ mục GIN idx_chunks_fts được dùng. Cần superuser (tài khoản hds của
-- container là superuser); không có quyền thì bỏ qua, không làm hỏng lượt cập nhật.
DO $$
BEGIN
  ALTER FUNCTION ts_match_vq(tsvector, tsquery) LEAKPROOF;
EXCEPTION WHEN insufficient_privilege THEN
  RAISE NOTICE 'Bo qua LEAKPROOF ts_match_vq: can superuser';
END $$;

CREATE TABLE IF NOT EXISTS departments (
  id    SERIAL PRIMARY KEY,
  code  TEXT UNIQUE NOT NULL,
  name  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS clients (
  id            SERIAL PRIMARY KEY,
  name          TEXT NOT NULL,
  code          TEXT UNIQUE,
  department_id INT REFERENCES departments(id),
  note          TEXT,
  created_at    TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_clients_name_trgm ON clients USING gin(lower(name) gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_clients_code_lower ON clients(lower(code));

CREATE TABLE IF NOT EXISTS users (
  id            SERIAL PRIMARY KEY,
  email         TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  full_name     TEXT,
  role          TEXT NOT NULL CHECK (role IN
                  ('admin','ban_qt','truong_bph','chuyen_vien','tro_ly',
                   'client_free','client_plus','client_pro')),
  can_review    BOOLEAN DEFAULT false,
  -- Quyền xem số liệu tài chính/công nợ của khách. Mặc định KHÔNG ai có,
  -- admin cấp từng người. Chặn thật ở RLS bên dưới (app.can_finance), không
  -- phải chỉ ẩn trên giao diện.
  can_view_finance BOOLEAN DEFAULT false,
  client_id     INT REFERENCES clients(id),
  -- Băm SHA-256 của khoá API, KHÔNG phải khoá thật. Khoá thật chỉ hiện một lần
  -- lúc cấp. Xem app/auth.py: new_api_key().
  api_key_hash  TEXT UNIQUE,
  api_key_at    TIMESTAMPTZ,
  monthly_quota INT DEFAULT 0,
  used_this_month INT DEFAULT 0,
  quota_reset_at  DATE DEFAULT date_trunc('month', now()) + interval '1 month',
  active        BOOLEAN DEFAULT true,
  created_at    TIMESTAMPTZ DEFAULT now(),
  CONSTRAINT client_role_needs_client_id
    CHECK (role NOT IN ('client_free','client_plus','client_pro')
           OR client_id IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS idx_users_active_role ON users(active, role);
-- CSDL tạo từ bản trước có cột 'api_key' (chưa bao giờ được ghi vào, nên đổi
-- tên là an toàn tuyệt đối). Đổi tên thay vì thêm cột mới để không để lại một
-- cột tên 'api_key' mà thực chất chứa bản băm — dễ khiến người sau tưởng là
-- khoá thật rồi đem hiển thị ra ngoài.
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.columns
              WHERE table_name='users' AND column_name='api_key')
     AND NOT EXISTS (SELECT 1 FROM information_schema.columns
              WHERE table_name='users' AND column_name='api_key_hash') THEN
    ALTER TABLE users RENAME COLUMN api_key TO api_key_hash;
  END IF;
END $$;
ALTER TABLE users ADD COLUMN IF NOT EXISTS api_key_hash TEXT UNIQUE;
ALTER TABLE users ADD COLUMN IF NOT EXISTS api_key_at TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS idx_users_apikey ON users(api_key_hash)
  WHERE api_key_hash IS NOT NULL;

CREATE TABLE IF NOT EXISTS user_departments (
  user_id       INT REFERENCES users(id) ON DELETE CASCADE,
  department_id INT REFERENCES departments(id) ON DELETE CASCADE,
  is_head       BOOLEAN DEFAULT false,
  PRIMARY KEY (user_id, department_id)
);
CREATE INDEX IF NOT EXISTS idx_user_departments_department_user
  ON user_departments(department_id, user_id);

CREATE TABLE IF NOT EXISTS matters (
  id            SERIAL PRIMARY KEY,
  code          TEXT UNIQUE,
  title         TEXT NOT NULL,
  client_id     INT NOT NULL REFERENCES clients(id),
  department_id INT REFERENCES departments(id),
  matter_type   TEXT,
  status        TEXT DEFAULT 'dang_xu_ly'
                CHECK (status IN ('tiep_nhan','dang_xu_ly','tam_dung','hoan_thanh')),
  deadline      DATE,
  opened_at     DATE DEFAULT now(),
  created_at    TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_matter_client ON matters(client_id);

CREATE TABLE IF NOT EXISTS documents (
  id             SERIAL PRIMARY KEY,
  title          TEXT,
  source_path    TEXT,
  source_kind    TEXT DEFAULT 'manual'
                 CHECK (source_kind IN ('drive','manual','chat','web')),
  drive_file_id  TEXT UNIQUE,
  checksum       TEXT,
  doc_type       TEXT CHECK (doc_type IN
                  ('law','ban_an','an_le','mau_hd','nhan_hieu','thu_mau',
                   'quy_trinh','ho_so_ns','ho_so_kh','advisory','filing','contract',
                   'cong_no','other')),
  access_level   TEXT NOT NULL DEFAULT 'internal'
                 CHECK (access_level IN ('public','internal','client')),
  client_id      INT REFERENCES clients(id),
  department_id  INT REFERENCES departments(id),
  matter_id      INT REFERENCES matters(id),
  approved       BOOLEAN DEFAULT false,
  label_verified BOOLEAN DEFAULT false,
  confidence     REAL,
  summary        TEXT,
  uploaded_by    INT REFERENCES users(id),
  created_at     TIMESTAMPTZ DEFAULT now(),
  updated_at     TIMESTAMPTZ DEFAULT now(),
  CONSTRAINT client_doc_must_have_owner
    CHECK (access_level <> 'client' OR client_id IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS idx_doc_access ON documents(access_level, client_id, department_id);
CREATE INDEX IF NOT EXISTS idx_doc_pending ON documents(label_verified) WHERE label_verified = false;

-- Trạng thái trích xuất/version phải nằm ngay trên tài liệu để bộ tra cứu có thể
-- loại file lỗi và không vô tình dùng bản Drive cũ. Các ALTER này giữ schema
-- tương thích với CSDL đã chạy từ những bản trước.
ALTER TABLE documents ADD COLUMN IF NOT EXISTS extraction_status TEXT DEFAULT 'ready';
ALTER TABLE documents ADD COLUMN IF NOT EXISTS extraction_error TEXT;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS source_version INT DEFAULT 1;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS active BOOLEAN DEFAULT true;
-- Tên THƯ MỤC CON trong "8. HỒ SƠ NHÂN SỰ" mà file thuộc về ("Ngân", "Mai").
-- Nguyên tắc 21/08/2026: CÂY THƯ MỤC là nguồn sự thật về số lượng — bao nhiêu
-- bộ (thư mục con) là bấy nhiêu nhân sự, chi tiết nằm trong từng bộ; giống
-- cách mỗi thư mục [MÃ] trong ngăn 9 là một khách hàng (bảng clients).
ALTER TABLE documents ADD COLUMN IF NOT EXISTS person_folder TEXT;
-- Danh tính nguồn CŨ trước khi chuyển kho từ Drive về máy chủ (27/08/2026).
-- Giữ lại để `python -m app.local_learn --chuyen-doi --nguoc` còn đường lùi.
ALTER TABLE documents ADD COLUMN IF NOT EXISTS prev_source_key TEXT;
-- Tỉ lệ token KHÔNG đọc được trong nội dung đã trích xuất (app/chat_luong.py),
-- do `python -m app.duyet_hang_loat` chấm. Dùng để duyệt nhãn hàng loạt mà vẫn
-- giữ file OCR hỏng lại cho mắt người, và để tab Duyệt nhãn xếp cái tệ lên
-- trước. NULL = chưa chấm bao giờ.
ALTER TABLE documents ADD COLUMN IF NOT EXISTS ty_le_rac REAL;
CREATE INDEX IF NOT EXISTS idx_doc_ready_active
  ON documents(active, extraction_status, approved, label_verified);
-- Bộ quét thư mục dò file ĐỔI TÊN / CHUYỂN THƯ MỤC bằng md5 nội dung: không có
-- chỉ mục này thì mỗi file lạ phải quét toàn bảng documents.
CREATE INDEX IF NOT EXISTS idx_doc_checksum ON documents(checksum);

-- -------------------------------------------------------------
-- NÂNG CẤP CSDL TẠO TỪ BẢN TRƯỚC
-- CREATE TABLE IF NOT EXISTS ở trên không chạm vào bảng đã tồn tại, nên cột và
-- ràng buộc mới phải thêm bằng ALTER. deploy/update.sh nạp lại đúng file này
-- mỗi lần cập nhật, nên khai ở đây là máy chủ tự lên phiên bản mới.
-- -------------------------------------------------------------
ALTER TABLE users ADD COLUMN IF NOT EXISTS can_view_finance BOOLEAN DEFAULT false;

-- RÀNG BUỘC CHECK CHỈ ĐỔI KHI ĐỊNH NGHĨA KHÁC (11/11/2026). Trước đây mỗi lần
-- deploy là DROP rồi ADD lại: ADD quét hơn 90 nghìn dòng dưới khoá ACCESS
-- EXCLUSIVE (web đứng chờ), và ADD hỏng sau khi DROP đã chạy là bảng mất ràng
-- buộc. Nay:
--   · so pg_get_constraintdef của ràng buộc đang có với định nghĩa mong muốn,
--     dịch qua một bảng tạm LIKE bảng thật để hai bên cùng một cách in (viết
--     tay chuỗi "= ANY (ARRAY[...])" sẽ lệch theo bản Postgres);
--   · khác thì DROP + ADD ... NOT VALID trong CÙNG một lệnh (một giao dịch) —
--     không có lúc nào bảng trống ràng buộc, khoá chỉ giữ trong tích tắc;
--   · VALIDATE ở lệnh sau, giao dịch riêng, khoá nhẹ (SHARE UPDATE EXCLUSIVE):
--     dòng cũ vi phạm thì psql dừng (ON_ERROR_STOP) mà ràng buộc vẫn chặn
--     dòng mới.
-- Hàm nằm trong pg_temp: chỉ sống trong phiên nạp schema này.
CREATE OR REPLACE FUNCTION pg_temp.hds_dam_bao_check(bang TEXT, ten TEXT, dinh_nghia TEXT)
RETURNS TEXT AS $f$
DECLARE
  mong_muon TEXT;
  hien_tai  TEXT;
  hop_le    BOOLEAN;
BEGIN
  EXECUTE format('CREATE TEMP TABLE hds_rb_mau (LIKE %I)', bang);
  EXECUTE format('ALTER TABLE hds_rb_mau ADD CONSTRAINT hds_rb_mau_ck %s', dinh_nghia);
  SELECT pg_get_constraintdef(oid) INTO mong_muon FROM pg_constraint
   WHERE conrelid = 'pg_temp.hds_rb_mau'::regclass AND conname = 'hds_rb_mau_ck';
  DROP TABLE pg_temp.hds_rb_mau;

  SELECT pg_get_constraintdef(oid), convalidated INTO hien_tai, hop_le FROM pg_constraint
   WHERE conrelid = bang::regclass AND conname = ten;
  IF hien_tai IS NOT NULL
     AND regexp_replace(hien_tai, ' NOT VALID$', '') = mong_muon THEN
    RETURN 'giu nguyen';
  END IF;
  EXECUTE format('ALTER TABLE %I DROP CONSTRAINT IF EXISTS %I', bang, ten);
  EXECUTE format('ALTER TABLE %I ADD CONSTRAINT %I %s NOT VALID', bang, ten, dinh_nghia);
  RETURN 'da doi';
END $f$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION pg_temp.hds_xac_nhan_check(bang TEXT, ten TEXT)
RETURNS TEXT AS $f$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_constraint
              WHERE conrelid = bang::regclass AND conname = ten AND NOT convalidated) THEN
    EXECUTE format('ALTER TABLE %I VALIDATE CONSTRAINT %I', bang, ten);
    RETURN 'da xac nhan';
  END IF;
  RETURN 'san hop le';
END $f$ LANGUAGE plpgsql;

-- 27/08/2026: bỏ Google Drive, kho tài liệu chuyển hẳn về thư mục trên máy chủ.
-- Thêm nguồn 'local' cho tài liệu do bộ quét thư mục nội bộ (app/local_learn.py)
-- nạp vào. Giữ 'drive' để tài liệu học từ Drive trước đây vẫn hợp lệ.
SELECT pg_temp.hds_dam_bao_check('documents', 'documents_source_kind_check',
  $c$CHECK (source_kind IN ('drive','local','manual','chat','web'))$c$);
SELECT pg_temp.hds_xac_nhan_check('documents', 'documents_source_kind_check');
SELECT pg_temp.hds_dam_bao_check('documents', 'documents_doc_type_check',
  $c$CHECK (doc_type IN
  ('law','ban_an','an_le','mau_hd','nhan_hieu','thu_mau','quy_trinh','ho_so_ns',
   'ho_so_kh','advisory','filing','contract','cong_no','other'))$c$);
SELECT pg_temp.hds_xac_nhan_check('documents', 'documents_doc_type_check');

-- 31/08/2026: DANH TÍNH VĂN BẢN PHÁP LUẬT. Trước đây kho chỉ biết tên file —
-- không số hiệu, không ngày, không trạng thái hiệu lực: luật 2012 đã bị thay
-- và luật 2019 thay nó nằm cạnh nhau mà bộ tra cứu không phân biệt được.
-- Bóc tự động lúc học (app/van_ban.py), người duyệt sửa được khi duyệt nhãn.
-- Tất cả nullable: văn bản không phải luật không có các trường này — bình thường.
ALTER TABLE documents ADD COLUMN IF NOT EXISTS so_hieu TEXT;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS loai_van_ban TEXT;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS trich_yeu TEXT;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS ngay_ban_hanh DATE;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS ngay_hieu_luc DATE;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS trang_thai_hieu_luc TEXT DEFAULT 'chua_ro';
SELECT pg_temp.hds_dam_bao_check('documents', 'documents_trang_thai_hieu_luc_check',
  $c$CHECK
  (trang_thai_hieu_luc IN ('chua_ro','con_hieu_luc','het_hieu_luc_mot_phan','het_hieu_luc'))$c$);
SELECT pg_temp.hds_xac_nhan_check('documents', 'documents_trang_thai_hieu_luc_check');
-- Khoá đối chiếu giữa các văn bản: JOIN theo lower(so_hieu) ở bảng quan hệ.
CREATE INDEX IF NOT EXISTS idx_doc_so_hieu ON documents(lower(so_hieu))
  WHERE so_hieu IS NOT NULL;

-- QUAN HỆ GIỮA CÁC VĂN BẢN: A thay_the B, A sua_doi_bo_sung B, A huong_dan B…
-- Khoá theo SỐ HIỆU chứ KHÔNG theo documents.id — mỗi lần file được học lại,
-- learn_one XOÁ bản ghi documents cũ và INSERT bản mới với id MỚI (chunks
-- CASCADE theo); quan hệ khoá theo id sẽ bốc hơi im lặng sau mỗi lần sửa file.
-- Văn bản đích có thể CHƯA có trong kho: giữ so_hieu_dich/ten_dich để hiển thị,
-- tự nối khi văn bản đó được học về sau.
-- KHÔNG bật RLS — có chủ ý: quan hệ chỉ tồn tại giữa văn bản luật (kệ public,
-- xem drive_map), và cảnh báo hết hiệu lực phải chạy được cả trên kênh public.
-- Tiêu đề tài liệu đối ứng khi hiển thị vẫn đi qua can_open_doc/mask_title ở
-- tầng API.
CREATE TABLE IF NOT EXISTS van_ban_quan_he (
  id             SERIAL PRIMARY KEY,
  so_hieu_nguon  TEXT NOT NULL,
  ten_nguon      TEXT,
  loai           TEXT NOT NULL CHECK (loai IN
                   ('thay_the','bai_bo','sua_doi_bo_sung','huong_dan',
                    'hop_nhat','can_cu','lien_quan')),
  so_hieu_dich   TEXT,
  ten_dich       TEXT,
  nguon          TEXT NOT NULL DEFAULT 'auto' CHECK (nguon IN ('auto','manual')),
  ghi_chu        TEXT,
  created_by     INT REFERENCES users(id),
  created_at     TIMESTAMPTZ DEFAULT now(),
  CONSTRAINT quan_he_phai_co_dich CHECK (so_hieu_dich IS NOT NULL OR ten_dich IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS idx_vbqh_nguon ON van_ban_quan_he(lower(so_hieu_nguon));
CREATE INDEX IF NOT EXISTS idx_vbqh_dich ON van_ban_quan_he(lower(so_hieu_dich))
  WHERE so_hieu_dich IS NOT NULL;
-- Chặn trùng khi học lại chạy song song; app tự khử trùng trước bằng NOT EXISTS.
CREATE UNIQUE INDEX IF NOT EXISTS idx_vbqh_duy_nhat ON van_ban_quan_he
  (lower(so_hieu_nguon), loai, lower(coalesce(so_hieu_dich,'')), lower(coalesce(ten_dich,'')));
-- GRANT cho hds_app nằm DƯỚI khối tạo role (sau dòng \quit) — đặt ở đây thì
-- CSDL dựng mới chết vì role chưa tồn tại. Tìm "van_ban_quan_he TO hds_app".

-- Ngày ĐẦU TIÊN văn bản không còn hiệu lực theo CHÍNH lời văn của nó ("Nghị
-- quyết này có hiệu lực … đến hết ngày 31/12/2025" → 2026-01-01). Chủ dự án chốt
-- 09/12/2026: không có văn bản thay/bỏ thì coi như còn hiệu lực, TRỪ khi nội
-- dung tự ghi ngày hết. app/sua_dieu.py bóc; lượt định kỳ hạ nhãn khi tới ngày.
ALTER TABLE documents ADD COLUMN IF NOT EXISTS ngay_het_hieu_luc DATE;

-- Sửa đổi THEO TỪNG ĐIỀU: văn bản sửa đổi nói "Sửa đổi, bổ sung khoản 2 Điều 13
-- như sau: “…”" → một dòng (gốc, Điều 13, khoản 2, nội dung mới NGUYÊN VĂN).
-- Lúc trả lời, đoạn "Điều 13" của văn bản gốc được thay/ghép nội dung đã sửa
-- (ưu tiên bản cập nhật — chủ dự án 09/12/2026). Khoá theo SỐ HIỆU như
-- van_ban_quan_he; không RLS cùng lý do (chỉ giữa văn bản luật, kệ public).
CREATE TABLE IF NOT EXISTS van_ban_sua_dieu (
  id             BIGSERIAL PRIMARY KEY,
  so_hieu_goc    TEXT NOT NULL,
  so_hieu_sua    TEXT NOT NULL,
  ten_sua        TEXT,
  dieu_sua       TEXT,           -- Điều của văn bản SỬA chứa lệnh (để tra hiệu lực riêng)
  muc_sua        TEXT,           -- khoản của văn bản sửa
  loai           TEXT NOT NULL CHECK (loai IN
                   ('sua_dieu','sua_khoan','sua_diem',
                    'bo_sung_dieu','bo_sung_khoan','bo_sung_diem',
                    'bai_bo_dieu','bai_bo_khoan','bai_bo_diem',
                    'thay_cum_tu','bo_cum_tu')),
  dieu           TEXT NOT NULL,  -- '13', '30a', '*' (thay cụm từ toàn văn bản)
  khoan          TEXT,
  diem           TEXT,
  sau            TEXT,           -- mốc chèn của "Bổ sung … vào sau …"
  noi_dung       TEXT,
  cum_tu_cu      TEXT,
  cum_tu_moi     TEXT,
  mot_phan       BOOLEAN NOT NULL DEFAULT false,  -- chỉ sửa một phần khoản: ghép, không thay tại chỗ
  ngay_hieu_luc  DATE,           -- hiệu lực RIÊNG của lệnh này (nếu khác văn bản sửa)
  nguon          TEXT NOT NULL DEFAULT 'auto' CHECK (nguon IN ('auto','manual')),
  created_at     TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_vbsd_goc ON van_ban_sua_dieu(lower(so_hieu_goc), dieu);
CREATE INDEX IF NOT EXISTS idx_vbsd_sua ON van_ban_sua_dieu(lower(so_hieu_sua));
-- GRANT: tìm "van_ban_sua_dieu TO hds_app" ở cuối tệp.

CREATE TABLE IF NOT EXISTS access_rules (
  role_level      TEXT NOT NULL,
  department_code TEXT DEFAULT '*',
  doc_type        TEXT NOT NULL,
  can_view        BOOLEAN DEFAULT true,
  can_open        BOOLEAN DEFAULT true,
  PRIMARY KEY (role_level, department_code, doc_type)
);

CREATE TABLE IF NOT EXISTS client_profiles (
  client_id    INT PRIMARY KEY REFERENCES clients(id) ON DELETE CASCADE,
  history_note TEXT,
  issues_note  TEXT,
  warnings     TEXT,
  suggestions  TEXT,
  updated_by   INT REFERENCES users(id),
  updated_at   TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS document_versions (
  id           SERIAL PRIMARY KEY,
  document_id  INT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  version_no   INT NOT NULL,
  content      TEXT NOT NULL,
  edited_by    INT REFERENCES users(id),
  edit_note    TEXT,
  created_at   TIMESTAMPTZ DEFAULT now(),
  UNIQUE (document_id, version_no)
);

CREATE TABLE IF NOT EXISTS chunks (
  id            BIGSERIAL PRIMARY KEY,
  document_id   INT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  chunk_index   INT NOT NULL,
  content       TEXT NOT NULL,
  page_number   INT,
  section_title TEXT,
  source_locator TEXT,
  access_level  TEXT NOT NULL,
  client_id     INT,
  department_id INT,
  doc_type      TEXT,
  embedding     vector(1024),
  created_at    TIMESTAMPTZ DEFAULT now()
);
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS page_number INT;
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS section_title TEXT;
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS source_locator TEXT;
-- Chỉ mục từ khóa cho hybrid retrieval. Cấu hình 'simple' không làm mất mã hồ
-- sơ, số điều/khoản và vẫn hoạt động tốt với tiếng Việt không có stemmer riêng.
ALTER TABLE chunks ADD COLUMN IF NOT EXISTS search_vector tsvector
  GENERATED ALWAYS AS (to_tsvector('simple', coalesce(content, ''))) STORED;
CREATE INDEX IF NOT EXISTS idx_chunks_vec ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS idx_chunks_access ON chunks(access_level, client_id, department_id);
CREATE INDEX IF NOT EXISTS idx_chunks_fts ON chunks USING gin(search_vector);
CREATE INDEX IF NOT EXISTS idx_chunks_content_trgm ON chunks USING gin(lower(content) gin_trgm_ops);
-- Tìm trong MỘT văn bản (câu hỏi nêu đích danh luật, hồ sơ một người, đoạn
-- liền kề): không có chỉ mục này là quét tuần tự cả kho 540.000 đoạn cho
-- mỗi lượt (08/09/2026).
CREATE INDEX IF NOT EXISTS idx_chunks_doc_idx ON chunks(document_id, chunk_index);
-- Lọc theo kệ (doc_type=ANY) trước khi so từ khoá: không có thì lượt OR trên
-- kệ luật 4.000 đoạn vẫn quét cả 540.000 đoạn (11/09/2026).
CREATE INDEX IF NOT EXISTS idx_chunks_doc_type ON chunks(doc_type);
CREATE INDEX IF NOT EXISTS idx_documents_title_trgm ON documents USING gin(lower(title) gin_trgm_ops);

CREATE OR REPLACE FUNCTION sync_chunk_labels() RETURNS TRIGGER AS $$
BEGIN
  UPDATE chunks SET access_level=NEW.access_level, client_id=NEW.client_id,
         department_id=NEW.department_id, doc_type=NEW.doc_type
   WHERE document_id=NEW.id;
  RETURN NEW;
END; $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS trg_sync_chunk_labels ON documents;
CREATE TRIGGER trg_sync_chunk_labels
  AFTER UPDATE OF access_level, client_id, department_id, doc_type ON documents
  FOR EACH ROW EXECUTE FUNCTION sync_chunk_labels();

CREATE TABLE IF NOT EXISTS conversations (
  id          SERIAL PRIMARY KEY,
  user_id     INT REFERENCES users(id),
  channel     TEXT NOT NULL CHECK (channel IN ('public','internal','portal')),
  client_id   INT REFERENCES clients(id),
  title       TEXT,
  context_state JSONB DEFAULT '{}'::jsonb,
  started_at  TIMESTAMPTZ DEFAULT now()
);
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS context_state JSONB DEFAULT '{}'::jsonb;
-- Loại hội thoại: 'chat' = tab Hội thoại AI; 'legal' = tab Kiểm tra pháp lý.
-- Tách ra để hai tab có lịch sử riêng — phiên kiểm tra hồ sơ không lẫn vào cột
-- hội thoại thường và ngược lại.
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'chat';
-- BỘ NHỚ DÀI (kiểu Claude/ChatGPT): hội thoại vượt cửa sổ nhớ nguyên văn thì
-- phần cũ được LLM cô đọng vào `summary`; `summary_upto` là id tin nhắn cuối
-- cùng đã gộp — các tin sau mốc này vẫn đưa vào prompt nguyên văn.
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS summary TEXT;
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS summary_upto BIGINT NOT NULL DEFAULT 0;
-- Chuyển các phiên tab Kiểm tra pháp lý tạo TRƯỚC khi có cột kind. File này
-- được update.sh chạy lại MỖI lần nâng cấp, nên mẫu so khớp phải chặt đúng
-- title máy đóng dấu ("Kiểm tra pháp lý 28/08 12:33") — so LIKE 'Kiểm tra
-- pháp lý%' là vơ luôn hội thoại thường mà CÂU HỎI ĐẦU của người dùng mở đầu
-- bằng mấy chữ đó (title chat đặt theo câu hỏi đầu), âm thầm giấu nó khỏi cột
-- chat ở lần deploy kế tiếp.
UPDATE conversations SET kind='legal'
 WHERE kind='chat'
   AND title ~ '^Kiểm tra pháp lý [0-9]{2}/[0-9]{2} [0-9]{2}:[0-9]{2}$';

CREATE TABLE IF NOT EXISTS messages (
  id              BIGSERIAL PRIMARY KEY,
  conversation_id INT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  role            TEXT NOT NULL CHECK (role IN ('user','assistant')),
  content         TEXT NOT NULL,
  sources         JSONB,
  answer_mode     TEXT,
  grounding_status TEXT,
  evidence        JSONB,
  model_used      TEXT,
  latency_ms      INT,
  review_status   TEXT DEFAULT 'pending'
                  CHECK (review_status IN ('pending','approved','edited','rejected')),
  reviewed_by     INT REFERENCES users(id),
  reviewed_at     TIMESTAMPTZ,
  edited_content  TEXT,
  edit_reason     TEXT,
  promoted_doc_id INT REFERENCES documents(id),
  created_at      TIMESTAMPTZ DEFAULT now()
);
ALTER TABLE messages ADD COLUMN IF NOT EXISTS answer_mode TEXT;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS grounding_status TEXT;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS evidence JSONB;
-- 04/10/2026 — ChatGPT làm việc song song (app/ai_ngoai.py):
--   tham_so : tham số của lượt hỏi (chế độ, đính kèm, tài liệu ghim) để "Xem
--             câu trả lời khác" hỏi lại ĐÚNG như lượt gốc;
--   ai_soat : kết quả model ngoài soát câu trả lời (kết luận, ghi chú, chi phí);
--   ai_khac : câu trả lời khác của model ngoài + nguồn của nó.
ALTER TABLE messages ADD COLUMN IF NOT EXISTS tham_so JSONB;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS ai_soat JSONB;
ALTER TABLE messages ADD COLUMN IF NOT EXISTS ai_khac JSONB;
CREATE INDEX IF NOT EXISTS idx_msg_review ON messages(review_status) WHERE review_status='pending';
CREATE INDEX IF NOT EXISTS idx_msg_conv ON messages(conversation_id);
CREATE INDEX IF NOT EXISTS idx_msg_conv_desc ON messages(conversation_id, id DESC);

-- =============================================================
-- DỮ LIỆU NHÂN SỰ CÓ CẤU TRÚC
-- Không dùng users.active làm quân số: users là tài khoản đăng nhập, còn hai
-- bảng này mới là nguồn sự thật cho nhân sự và hợp đồng lao động.
-- =============================================================
CREATE TABLE IF NOT EXISTS employees (
  id                 SERIAL PRIMARY KEY,
  employee_code      TEXT UNIQUE NOT NULL,
  full_name          TEXT NOT NULL,
  title              TEXT,
  department_id      INT REFERENCES departments(id),
  employment_status  TEXT DEFAULT 'active',
  active             BOOLEAN DEFAULT true,
  source_document_id INT REFERENCES documents(id) ON DELETE SET NULL,
  created_at         TIMESTAMPTZ DEFAULT now(),
  updated_at         TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_employees_active ON employees(active, employment_status);
CREATE INDEX IF NOT EXISTS idx_employees_department ON employees(department_id);

CREATE TABLE IF NOT EXISTS employment_contracts (
  id                 SERIAL PRIMARY KEY,
  employee_id        INT NOT NULL REFERENCES employees(id) ON DELETE CASCADE,
  contract_no        TEXT,
  start_date         DATE,
  end_date           DATE,
  status             TEXT DEFAULT 'active',
  source_document_id INT REFERENCES documents(id) ON DELETE SET NULL,
  created_at         TIMESTAMPTZ DEFAULT now(),
  updated_at         TIMESTAMPTZ DEFAULT now(),
  UNIQUE (employee_id, contract_no)
);
CREATE INDEX IF NOT EXISTS idx_contract_employee ON employment_contracts(employee_id);
CREATE INDEX IF NOT EXISTS idx_contract_active_dates
  ON employment_contracts(status, start_date, end_date);

-- =============================================================
-- SOẠN THẢO CÓ NGUỒN, VERSION VÀ DUYỆT
-- Nội dung phiên bản và bằng chứng là snapshot bất biến; sửa bản nháp luôn tạo
-- version mới để có thể kiểm toán chính xác tài liệu đã được duyệt.
-- =============================================================
CREATE TABLE IF NOT EXISTS document_templates (
  id                  SERIAL PRIMARY KEY,
  code                TEXT UNIQUE NOT NULL,
  name                TEXT NOT NULL,
  document_type       TEXT NOT NULL DEFAULT 'other',
  description         TEXT,
  system_instructions TEXT,
  body_template       TEXT NOT NULL,
  required_fields     JSONB DEFAULT '[]'::jsonb,
  active              BOOLEAN DEFAULT true,
  created_by          INT REFERENCES users(id),
  created_at          TIMESTAMPTZ DEFAULT now(),
  updated_at          TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS document_drafts (
  id                SERIAL PRIMARY KEY,
  title             TEXT NOT NULL,
  document_type     TEXT NOT NULL DEFAULT 'other',
  template_id       INT REFERENCES document_templates(id) ON DELETE SET NULL,
  client_id         INT REFERENCES clients(id) ON DELETE SET NULL,
  matter_id         INT REFERENCES matters(id) ON DELETE SET NULL,
  department_id     INT REFERENCES departments(id) ON DELETE SET NULL,
  instructions      TEXT,
  input_data        JSONB DEFAULT '{}'::jsonb,
  status            TEXT NOT NULL DEFAULT 'draft',
  current_version   INT NOT NULL DEFAULT 0,
  created_by        INT NOT NULL REFERENCES users(id),
  approved_by       INT REFERENCES users(id),
  approved_at       TIMESTAMPTZ,
  approval_note     TEXT,
  created_at        TIMESTAMPTZ DEFAULT now(),
  updated_at        TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_drafts_owner_time ON document_drafts(created_by, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_drafts_review ON document_drafts(status, department_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS document_draft_sources (
  draft_id     INT NOT NULL REFERENCES document_drafts(id) ON DELETE CASCADE,
  document_id  INT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  added_by     INT REFERENCES users(id),
  created_at   TIMESTAMPTZ DEFAULT now(),
  PRIMARY KEY (draft_id, document_id)
);
CREATE INDEX IF NOT EXISTS idx_draft_sources_document ON document_draft_sources(document_id);

CREATE TABLE IF NOT EXISTS document_draft_versions (
  id                 SERIAL PRIMARY KEY,
  draft_id           INT NOT NULL REFERENCES document_drafts(id) ON DELETE CASCADE,
  version_no         INT NOT NULL,
  content_markdown   TEXT NOT NULL,
  change_note        TEXT,
  model_used         TEXT,
  grounding_status   TEXT NOT NULL DEFAULT 'needs_review',
  placeholder_count  INT NOT NULL DEFAULT 0,
  evidence_snapshot  JSONB DEFAULT '[]'::jsonb,
  created_by         INT NOT NULL REFERENCES users(id),
  created_at         TIMESTAMPTZ DEFAULT now(),
  UNIQUE (draft_id, version_no)
);
CREATE INDEX IF NOT EXISTS idx_draft_versions_draft ON document_draft_versions(draft_id, version_no DESC);

CREATE TABLE IF NOT EXISTS document_draft_evidence (
  id                SERIAL PRIMARY KEY,
  draft_version_id  INT NOT NULL REFERENCES document_draft_versions(id) ON DELETE CASCADE,
  document_id       INT REFERENCES documents(id) ON DELETE SET NULL,
  document_title    TEXT NOT NULL DEFAULT '',
  source_version    INT,
  chunk_id          BIGINT REFERENCES chunks(id) ON DELETE SET NULL,
  citation_key      TEXT NOT NULL,
  excerpt           TEXT NOT NULL,
  page_number       INT,
  section_title     TEXT,
  source_locator    TEXT,
  created_at        TIMESTAMPTZ DEFAULT now(),
  UNIQUE (draft_version_id, citation_key)
);
ALTER TABLE document_draft_evidence ADD COLUMN IF NOT EXISTS document_title TEXT NOT NULL DEFAULT '';
ALTER TABLE document_draft_evidence ADD COLUMN IF NOT EXISTS source_version INT;
-- Bản Drive cũ có thể được thay thế. Nguồn đang chọn tự rời bản nháp, còn bằng
-- chứng của version cũ giữ title/excerpt snapshot và chỉ mất liên kết tới row cũ.
ALTER TABLE document_draft_sources
  DROP CONSTRAINT IF EXISTS document_draft_sources_document_id_fkey;
ALTER TABLE document_draft_sources
  ADD CONSTRAINT document_draft_sources_document_id_fkey
  FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE;
ALTER TABLE document_draft_evidence
  DROP CONSTRAINT IF EXISTS document_draft_evidence_document_id_fkey;
ALTER TABLE document_draft_evidence ALTER COLUMN document_id DROP NOT NULL;
ALTER TABLE document_draft_evidence
  ADD CONSTRAINT document_draft_evidence_document_id_fkey
  FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS idx_draft_evidence_version ON document_draft_evidence(draft_version_id);

INSERT INTO document_templates
  (code, name, document_type, description, system_instructions, body_template, required_fields)
VALUES
  ('legal_advice', 'Thư tư vấn pháp lý', 'advisory',
   'Bản tư vấn có vấn đề, căn cứ, phân tích, rủi ro và kiến nghị.',
   'Chỉ kết luận từ dữ liệu đầu vào và bằng chứng được cung cấp. Mọi dữ kiện thiếu phải để placeholder.',
   E'# THƯ TƯ VẤN PHÁP LÝ\n\n## 1. Thông tin và yêu cầu\n[CẦN BỔ SUNG: thông tin khách hàng và yêu cầu tư vấn]\n\n## 2. Căn cứ\n[CẦN BỔ SUNG: căn cứ có nguồn]\n\n## 3. Phân tích\n[CẦN BỔ SUNG: phân tích bám nguồn]\n\n## 4. Rủi ro và kiến nghị\n[CẦN BỔ SUNG: rủi ro và kiến nghị]\n',
   '["client_name", "request"]'::jsonb),
  ('matter_report', 'Báo cáo vụ việc', 'filing',
   'Báo cáo tiến độ, sự kiện, tài liệu và công việc tiếp theo.',
   'Không tự tạo ngày, số hồ sơ, cơ quan, tên người hoặc trạng thái vụ việc.',
   E'# BÁO CÁO VỤ VIỆC\n\n## 1. Thông tin chung\n[CẦN BỔ SUNG: mã và tên vụ việc]\n\n## 2. Diễn biến\n[CẦN BỔ SUNG: diễn biến có nguồn]\n\n## 3. Tình trạng hiện tại\n[CẦN BỔ SUNG: tình trạng đã xác minh]\n\n## 4. Công việc tiếp theo\n[CẦN BỔ SUNG: đầu việc, người phụ trách và hạn]\n',
   '["matter_code", "report_date"]'::jsonb),
  ('generic_grounded', 'Tài liệu có căn cứ', 'other',
   'Mẫu chung để soạn nội dung từ bộ nguồn đã chọn.',
   'Giữ cấu trúc rõ ràng, đánh dấu mọi thông tin còn thiếu và gắn trích dẫn vào từng nhận định.',
   E'# [CẦN BỔ SUNG: tên tài liệu]\n\n## Mục đích\n[CẦN BỔ SUNG: mục đích]\n\n## Nội dung\n[CẦN BỔ SUNG: nội dung có nguồn]\n\n## Việc cần xác minh\n[CẦN BỔ SUNG: danh sách dữ liệu còn thiếu]\n',
   '[]'::jsonb)
ON CONFLICT (code) DO NOTHING;

CREATE TABLE IF NOT EXISTS analysis_methods (
  id          SERIAL PRIMARY KEY,
  case_type   TEXT NOT NULL,
  steps       TEXT NOT NULL,
  created_by  INT REFERENCES users(id),
  approved    BOOLEAN DEFAULT false,
  embedding   vector(1024),
  created_at  TIMESTAMPTZ DEFAULT now(),
  updated_at  TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_method_vec ON analysis_methods USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS temp_files (
  id              BIGSERIAL PRIMARY KEY,
  conversation_id INT REFERENCES conversations(id) ON DELETE CASCADE,
  user_id         INT REFERENCES users(id),
  filename        TEXT,
  content         TEXT,
  embedding_json  JSONB,
  -- Bản .docx GỐC của file đính kèm (data/work/chat_uploads/…): luồng "tạo bộ
  -- file" dùng nó làm khuôn giữ định dạng. NULL với định dạng khác.
  source_path     TEXT,
  expires_at      TIMESTAMPTZ DEFAULT (now() + interval '6 hours'),
  created_at      TIMESTAMPTZ DEFAULT now()
);
ALTER TABLE temp_files ADD COLUMN IF NOT EXISTS source_path TEXT;
-- Bản tóm tắt của TỪNG file đính kèm, LLM sinh ở luồng nền sau khi tải lên.
-- Đây là cách đọc "10 file cùng lúc": cửa sổ model chỉ ~85 nghìn ký tự nên
-- không nhét trọn 10 file vào một lượt được — thay vào đó mỗi file được đọc
-- riêng thành một bản tóm tắt, và câu hỏi khái quát ("tóm tắt", "so sánh")
-- nhận đủ 10 bản tóm tắt + các đoạn chi tiết liên quan nhất.
ALTER TABLE temp_files ADD COLUMN IF NOT EXISTS summary TEXT;
CREATE INDEX IF NOT EXISTS idx_temp_expire ON temp_files(expires_at);

CREATE TABLE IF NOT EXISTS leads (
  id INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  name TEXT, phone TEXT, email TEXT, need TEXT,
  conversation_id INT REFERENCES conversations(id),
  created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS audit_log (
  id BIGSERIAL PRIMARY KEY,
  user_id INT, action TEXT NOT NULL, entity TEXT, entity_id INT,
  detail JSONB, created_at TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_audit_time ON audit_log(created_at DESC);
CREATE OR REPLACE FUNCTION block_audit_change() RETURNS TRIGGER AS $$
BEGIN RAISE EXCEPTION 'audit_log chi duoc ghi them'; END; $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS trg_audit_immutable ON audit_log;
CREATE TRIGGER trg_audit_immutable BEFORE UPDATE OR DELETE ON audit_log
  FOR EACH ROW EXECUTE FUNCTION block_audit_change();

-- =============================================================
-- ROW-LEVEL SECURITY
-- App set trước mỗi truy vấn:
--   app.role      = 'internal' | 'client' | 'public'
--   app.client_id = id khách (khi client)
--   app.dept_ids  = CSV phòng user thuộc (khi internal), VD '1,3'
--   app.is_banqt  = 'yes' nếu Ban QT/admin (thấy mọi phòng)
-- =============================================================
-- Mật khẩu vai hds_app truyền từ ngoài vào, không nằm trong mã nguồn:
--   psql -v app_pass="$APP_DB_PASSWORD" -v ON_ERROR_STOP=1 -f sql/schema.sql
-- (scripts/10_init_db.sh đã làm sẵn việc này.)
\if :{?app_pass}
\else
\set app_pass ''
\endif

SELECT (:'app_pass' <> '') AS hds_app_pass_ok \gset

\if :hds_app_pass_ok
\else
\echo ''
\echo '!! DỪNG: thiếu APP_DB_PASSWORD. Sửa .env rồi chạy lại scripts/10_init_db.sh'
\echo ''
\quit
\endif

-- format(%L) trích dẫn an toàn; \gexec vì psql không nội suy biến trong khối $$.
SELECT format('CREATE ROLE hds_app LOGIN PASSWORD %L', :'app_pass')
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hds_app')
\gexec
GRANT USAGE ON SCHEMA public TO hds_app;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO hds_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO hds_app;
REVOKE UPDATE, DELETE ON audit_log FROM hds_app;

CREATE OR REPLACE FUNCTION app_in_dept(dept INT) RETURNS BOOLEAN AS $$
  SELECT CASE
    WHEN current_setting('app.is_banqt', true) = 'yes' THEN true
    WHEN dept IS NULL THEN true
    ELSE dept = ANY (string_to_array(
                 NULLIF(current_setting('app.dept_ids', true),''), ',')::INT[])
  END;
$$ LANGUAGE sql STABLE;

-- Tài liệu công nợ/tài chính: chỉ người được admin cấp quyền mới đọc được.
-- Chặn ở đây thì bộ tìm kiếm vector cũng không lôi ra được đoạn công nợ cho
-- người không có quyền — bịt ở tầng Python là bịt hờ, câu hỏi khéo vẫn lọt.
CREATE OR REPLACE FUNCTION app_can_finance() RETURNS BOOLEAN AS $$
  SELECT coalesce(current_setting('app.can_finance', true) = 'yes', false);
$$ LANGUAGE sql STABLE;

-- KÊNH HDS WORK (04/11/2026, API v2): hai mức riêng `work` (nhân viên) và
-- `work_khach` (khách trên cổng). Mức `internal` đọc được mọi hồ sơ khách, nên
-- HDS Work không đi qua nó: hai mức này chỉ thấy kệ dùng chung + đúng danh sách
-- tài liệu tính cho lượt hỏi đó (app.doc_ids, do db.pham_vi đặt). Mất danh sách
-- (luồng phụ không nhận ngữ cảnh) là không thấy hồ sơ nào — hỏng theo hướng đóng.
-- Viết (SELECT app_doc_ids())::INT[] trong policy để danh sách chỉ được tách MỘT
-- lần mỗi truy vấn thay vì mỗi dòng. Ép kiểu là BẮT BUỘC: `= ANY ((SELECT ...))`
-- dù hai lớp ngoặc vẫn bị hiểu là truy vấn con, so INT với INT[] nên báo lỗi.
CREATE OR REPLACE FUNCTION app_doc_ids() RETURNS INT[] AS $$
  SELECT coalesce(string_to_array(NULLIF(current_setting('app.doc_ids', true),''), ',')::INT[],
                  '{}'::INT[]);
$$ LANGUAGE sql STABLE;

ALTER TABLE chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE chunks FORCE ROW LEVEL SECURITY;
-- Xoá + tạo policy phải trong MỘT giao dịch: bảng bật RLS mà mất policy thì mọi
-- truy vấn của ứng dụng trả rỗng, không báo lỗi (04/11/2026: tạo lỗi sau khi đã
-- xoá, cả kho biến mất với web tới khi khôi phục tay).
BEGIN;
DROP POLICY IF EXISTS chunk_access ON chunks;
CREATE POLICY chunk_access ON chunks FOR SELECT USING (
  (doc_type IS DISTINCT FROM 'cong_no' OR app_can_finance())
  AND CASE current_setting('app.role', true)
    WHEN 'internal' THEN
      access_level IN ('public','internal')
      OR (access_level='client' AND app_in_dept(department_id))
    WHEN 'client' THEN
      access_level='public'
      OR (access_level='client'
          AND client_id = NULLIF(current_setting('app.client_id', true),'')::INT)
    WHEN 'public' THEN access_level='public'
    WHEN 'work' THEN
      (client_id IS NULL AND access_level IN ('public','internal')
       AND doc_type IN ('law','ban_an','an_le','mau_hd','thu_mau'))
      OR document_id = ANY ((SELECT app_doc_ids())::INT[])
      OR (access_level='client' AND current_setting('app.moi_vu', true)='yes')
    WHEN 'work_khach' THEN
      (doc_type='law' AND access_level='public')
      OR document_id = ANY ((SELECT app_doc_ids())::INT[])
    ELSE false
  END
);
COMMIT;

ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE documents FORCE ROW LEVEL SECURITY;
BEGIN;
DROP POLICY IF EXISTS doc_access ON documents;
CREATE POLICY doc_access ON documents FOR SELECT USING (
  (doc_type IS DISTINCT FROM 'cong_no' OR app_can_finance())
  AND CASE current_setting('app.role', true)
    WHEN 'internal' THEN true
    WHEN 'client'   THEN access_level='public'
                      OR (access_level='client'
                          AND client_id = NULLIF(current_setting('app.client_id', true),'')::INT)
    WHEN 'public'   THEN access_level='public'
    WHEN 'work' THEN
      (client_id IS NULL AND access_level IN ('public','internal')
       AND doc_type IN ('law','ban_an','an_le','mau_hd','thu_mau'))
      OR id = ANY ((SELECT app_doc_ids())::INT[])
      OR (access_level='client' AND current_setting('app.moi_vu', true)='yes')
    WHEN 'work_khach' THEN
      (doc_type='law' AND access_level='public')
      OR id = ANY ((SELECT app_doc_ids())::INT[])
    ELSE false
  END
);
COMMIT;
-- Chèn tài liệu chỉ ở mức nội bộ. Trước 11/11/2026 là WITH CHECK (true): phiên
-- khách/public/HDS Work chèn được tài liệu, chỉ mã ứng dụng chặn. Mọi đường
-- INSERT documents trong app/ đều đi kết nối chủ (admin=True, bỏ qua RLS) nên
-- siết ở đây không chặn luồng nào đang chạy; đường mới qua hds_app thì phải là
-- nội bộ. Từng cặp DROP/CREATE trong giao dịch riêng như chunk_access ở trên.
BEGIN;
DROP POLICY IF EXISTS doc_ins ON documents;
CREATE POLICY doc_ins ON documents FOR INSERT
  WITH CHECK (current_setting('app.role', true)='internal');
COMMIT;
BEGIN;
DROP POLICY IF EXISTS doc_upd ON documents;
CREATE POLICY doc_upd ON documents FOR UPDATE USING (current_setting('app.role', true)='internal');
COMMIT;

-- Dữ liệu nhân sự và khu vực soạn thảo không bao giờ lộ sang kênh khách/public.
-- Quyền sở hữu/phòng ban của từng bản nháp còn được kiểm tra chặt tại API vì
-- app.user_id không phải session setting của các bản triển khai cũ.
-- Mỗi cặp DROP/CREATE POLICY nằm trong giao dịch riêng (11/11/2026): bảng đã
-- bật FORCE RLS mà mất policy thì mọi truy vấn của hds_app trả rỗng, không báo
-- lỗi — đúng sự cố kho 05/11, ở đây sẽ là hồ sơ nhân sự và bản nháp biến mất.
ALTER TABLE employees ENABLE ROW LEVEL SECURITY;
ALTER TABLE employees FORCE ROW LEVEL SECURITY;
BEGIN;
DROP POLICY IF EXISTS employee_internal ON employees;
CREATE POLICY employee_internal ON employees FOR ALL
  USING (current_setting('app.role', true)='internal')
  WITH CHECK (current_setting('app.role', true)='internal');
COMMIT;

ALTER TABLE employment_contracts ENABLE ROW LEVEL SECURITY;
ALTER TABLE employment_contracts FORCE ROW LEVEL SECURITY;
BEGIN;
DROP POLICY IF EXISTS employment_contract_internal ON employment_contracts;
CREATE POLICY employment_contract_internal ON employment_contracts FOR ALL
  USING (current_setting('app.role', true)='internal')
  WITH CHECK (current_setting('app.role', true)='internal');
COMMIT;

ALTER TABLE document_templates ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_templates FORCE ROW LEVEL SECURITY;
BEGIN;
DROP POLICY IF EXISTS document_template_internal ON document_templates;
CREATE POLICY document_template_internal ON document_templates FOR ALL
  USING (current_setting('app.role', true)='internal')
  WITH CHECK (current_setting('app.role', true)='internal');
COMMIT;

ALTER TABLE document_drafts ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_drafts FORCE ROW LEVEL SECURITY;
BEGIN;
DROP POLICY IF EXISTS document_draft_internal ON document_drafts;
CREATE POLICY document_draft_internal ON document_drafts FOR ALL
  USING (current_setting('app.role', true)='internal')
  WITH CHECK (current_setting('app.role', true)='internal');
COMMIT;

ALTER TABLE document_draft_sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_draft_sources FORCE ROW LEVEL SECURITY;
BEGIN;
DROP POLICY IF EXISTS document_draft_source_internal ON document_draft_sources;
CREATE POLICY document_draft_source_internal ON document_draft_sources FOR ALL
  USING (current_setting('app.role', true)='internal')
  WITH CHECK (current_setting('app.role', true)='internal');
COMMIT;

ALTER TABLE document_draft_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_draft_versions FORCE ROW LEVEL SECURITY;
BEGIN;
DROP POLICY IF EXISTS document_draft_version_internal ON document_draft_versions;
CREATE POLICY document_draft_version_internal ON document_draft_versions FOR ALL
  USING (current_setting('app.role', true)='internal')
  WITH CHECK (current_setting('app.role', true)='internal');
COMMIT;

ALTER TABLE document_draft_evidence ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_draft_evidence FORCE ROW LEVEL SECURITY;
BEGIN;
DROP POLICY IF EXISTS document_draft_evidence_internal ON document_draft_evidence;
CREATE POLICY document_draft_evidence_internal ON document_draft_evidence FOR ALL
  USING (current_setting('app.role', true)='internal')
  WITH CHECK (current_setting('app.role', true)='internal');
COMMIT;

-- =============================================================
-- CẢNH BÁO VỤ VIỆC — tính trực tiếp, không lưu sẵn
--
-- Cố tình làm VIEW thay vì bảng + tiến trình quét định kỳ:
--   · luôn đúng tại thời điểm hỏi, không có cảnh báo cũ còn treo lại;
--   · sửa hạn hoặc đóng vụ là cảnh báo tự mất, không cần ai bấm "đã xử lý";
--   · không thêm tiến trình nền nào để mà hỏng.
-- Ngưỡng: gấp = quá hạn hoặc còn ≤7 ngày; lưu ý = còn ≤30 ngày, thiếu hạn,
-- hoặc treo quá 60 ngày không có tài liệu mới.
--
-- Bảng matters KHÔNG có RLS nên tầng API phải tự lọc theo phòng ban.
-- =============================================================
CREATE OR REPLACE VIEW v_matter_alerts AS
SELECT
  mt.id                        AS matter_id,
  mt.code                      AS matter_code,
  mt.title                     AS matter_title,
  mt.matter_type,
  mt.status,
  mt.deadline,
  mt.department_id,
  mt.client_id,
  cl.name                      AS client_name,
  cl.code                      AS client_code,
  (mt.deadline - current_date) AS days_left,
  agg.last_doc_at,
  CASE
    WHEN mt.deadline <  current_date      THEN 'qua_han'
    WHEN mt.deadline <= current_date + 7  THEN 'den_han_gap'
    WHEN mt.deadline <= current_date + 30 THEN 'den_han_gan'
    WHEN mt.deadline IS NULL              THEN 'thieu_han'
    ELSE 'treo_lau'
  END AS kind,
  CASE
    WHEN mt.deadline < current_date OR mt.deadline <= current_date + 7 THEN 'gap'
    ELSE 'luu_y'
  END AS severity
FROM matters mt
JOIN clients cl ON cl.id = mt.client_id
LEFT JOIN LATERAL (
  SELECT max(d.created_at) AS last_doc_at FROM documents d WHERE d.matter_id = mt.id
) agg ON true
WHERE mt.status IN ('tiep_nhan','dang_xu_ly','tam_dung')
  AND (
    mt.deadline <= current_date + 30
    OR (mt.deadline IS NULL AND mt.status = 'dang_xu_ly')
    OR (mt.status = 'dang_xu_ly'
        AND coalesce(agg.last_doc_at, mt.created_at) < now() - interval '60 days')
  );

CREATE OR REPLACE VIEW v_kb_stats AS
SELECT d.access_level, d.doc_type,
       count(DISTINCT d.id) AS so_tai_lieu, count(c.id) AS so_doan,
       count(DISTINCT d.id) FILTER (WHERE NOT d.label_verified) AS chua_duyet
FROM documents d LEFT JOIN chunks c ON c.document_id=d.id
GROUP BY 1,2 ORDER BY 1,2;

-- GRANT ở phần trên chạy TRƯỚC khi các view này tồn tại nên không với tới
-- chúng. Cấp lại ở đây để vai ứng dụng đọc được mà không phải mở phiên admin.
GRANT SELECT ON v_matter_alerts, v_kb_stats TO hds_app;

-- =============================================================
-- CÀI ĐẶT ỨNG DỤNG (admin sửa trên web, không cần sửa code)
-- Chứa: phong cách tư vấn / system prompt cho từng kênh,
--        bản đồ thư mục Drive → nhãn tài liệu, tham số sinh câu trả lời.
-- =============================================================
CREATE TABLE IF NOT EXISTS app_settings (
  key        TEXT PRIMARY KEY,
  value      TEXT NOT NULL,
  updated_by INT REFERENCES users(id),
  updated_at TIMESTAMPTZ DEFAULT now()
);

-- =============================================================
-- BÁO CÁO CHẤT LƯỢNG CÂU TRẢ LỜI
-- Mọi vai đều gửi được (nút nhỏ cạnh câu trả lời của AI).
-- Chỉ admin/người có quyền duyệt được xem và xử lý.
-- =============================================================
CREATE TABLE IF NOT EXISTS answer_feedback (
  id          BIGSERIAL PRIMARY KEY,
  message_id  BIGINT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
  user_id     INT REFERENCES users(id),
  rating      TEXT NOT NULL CHECK (rating IN ('good','bad')),
  note        TEXT,
  status      TEXT NOT NULL DEFAULT 'pending'
              CHECK (status IN ('pending','applied','rejected')),
  admin_note  TEXT,
  reviewed_by INT REFERENCES users(id),
  reviewed_at TIMESTAMPTZ,
  created_at  TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_feedback_pending ON answer_feedback(status) WHERE status='pending';
CREATE INDEX IF NOT EXISTS idx_feedback_msg ON answer_feedback(message_id);

-- =============================================================
-- GHI CHÚ CÁ NHÂN (mỗi người tự ghi lại điều quan trọng trong khung chat)
-- Có thể gắn với một câu trả lời của AI (source_message_id) để "lưu note" nhanh.
-- =============================================================
CREATE TABLE IF NOT EXISTS notes (
  id                BIGSERIAL PRIMARY KEY,
  user_id           INT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  content           TEXT NOT NULL,
  source_message_id BIGINT REFERENCES messages(id) ON DELETE SET NULL,
  created_at        TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_notes_user ON notes(user_id, created_at DESC);
GRANT SELECT, INSERT, UPDATE, DELETE ON notes TO hds_app;
GRANT USAGE, SELECT ON SEQUENCE notes_id_seq TO hds_app;

-- temp_files: file "dùng xong bỏ" phải XOÁ THẬT được bằng tài khoản ứng dụng —
-- nút × trong chat (DELETE /temp-files/{id}) và lượt dọn quá hạn 6 giờ đều
-- chạy trên kết nối hds_app. GRANT chung ở trên KHÔNG có DELETE, nên trước
-- bản vá này nút × trả 500 "Internal Server Error", còn lượt dọn quá hạn chết
-- im lặng trong try/except — hồ sơ khách nằm lại vô hạn (ca thật 29/08/2026).
GRANT SELECT, INSERT, UPDATE, DELETE ON temp_files TO hds_app;

-- van_ban_quan_he: khai ở khối nâng cấp phía trên (trước khi role hds_app chắc
-- chắn tồn tại) nên GRANT nằm đây. Cần DELETE thật: gỡ một dòng quan hệ sai là
-- thao tác thường ngày của người duyệt, thiếu DELETE thì nút gỡ trả 500 im lặng
-- (đúng vết xe temp_files 29/08/2026).
GRANT SELECT, INSERT, UPDATE, DELETE ON van_ban_quan_he TO hds_app;
GRANT USAGE, SELECT ON SEQUENCE van_ban_quan_he_id_seq TO hds_app;
-- van_ban_sua_dieu: học lại một văn bản sửa đổi là DELETE dòng auto cũ rồi ghi lại.
GRANT SELECT, INSERT, UPDATE, DELETE ON van_ban_sua_dieu TO hds_app;
GRANT USAGE, SELECT ON SEQUENCE van_ban_sua_dieu_id_seq TO hds_app;

-- ============================================================
-- TÀI LIỆU CÓ TRONG DRIVE NHƯNG KHÔNG HỌC ĐƯỢC
-- ------------------------------------------------------------
-- Trước đây lỗi đọc file chỉ nằm trong JSON của LẦN QUÉT GẦN NHẤT. File hỏng
-- từ ba lần quét trước sẽ biến mất khỏi báo cáo (lần sau nó không đổi nên
-- không được quét lại), nên không ai biết mà đi sửa — tài liệu cứ thiếu âm
-- thầm trong kho. Bảng này giữ lỗi cho tới khi file được học thành công.
CREATE TABLE IF NOT EXISTS ingest_failures (
  id            SERIAL PRIMARY KEY,
  drive_file_id TEXT UNIQUE,
  file_name     TEXT NOT NULL,
  location      TEXT,                    -- đường dẫn thư mục trong Drive
  error_code    TEXT NOT NULL,           -- mã ổn định: pdf_no_text, unsupported…
  error_message TEXT,
  hint          TEXT,                    -- cách sửa, hiện thẳng cho admin
  attempts      INT DEFAULT 1,
  first_seen_at TIMESTAMPTZ DEFAULT now(),
  last_seen_at  TIMESTAMPTZ DEFAULT now(),
  resolved_at   TIMESTAMPTZ              -- có giá trị = đã học được, chỉ để đối chiếu
);
CREATE INDEX IF NOT EXISTS idx_ingest_failures_open
  ON ingest_failures(resolved_at, last_seen_at DESC);

-- ============================================================
-- BỘ MẪU HỒ SƠ (15/09/2026)
-- ------------------------------------------------------------
-- Một "bộ mẫu" = nhóm file .docx mẫu đi cùng nhau (hợp đồng + phụ lục + biên
-- bản bàn giao…), tải lên từ Quản trị → Bộ mẫu hồ sơ. Trong chat, chọn bộ
-- (hoặc gọi tên bộ trong câu lệnh) là AI điền dữ liệu khách vào TỪNG file
-- của bộ trong một lượt — dữ liệu lấy từ file đính kèm, lịch sử hội thoại và
-- câu lệnh. Tệp gốc nằm ở data/work/bo_mau/<id>/ (ngoài kho tri thức: mẫu
-- không cần học/duyệt nhãn, chỉ cần điền).
-- department_id NULL = cả công ty dùng được; có giá trị = chỉ phòng đó
-- (và Ban quản trị/admin).
CREATE TABLE IF NOT EXISTS bo_mau (
  id            SERIAL PRIMARY KEY,
  ten           TEXT NOT NULL,
  mo_ta         TEXT,
  department_id INT REFERENCES departments(id),
  created_by    INT REFERENCES users(id),
  active        BOOLEAN NOT NULL DEFAULT true,
  created_at    TIMESTAMPTZ DEFAULT now(),
  updated_at    TIMESTAMPTZ DEFAULT now()
);
CREATE TABLE IF NOT EXISTS bo_mau_file (
  id            SERIAL PRIMARY KEY,
  bo_mau_id     INT NOT NULL REFERENCES bo_mau(id) ON DELETE CASCADE,
  ten_file      TEXT NOT NULL,          -- tên hiển thị (tên file gốc)
  duong_dan     TEXT NOT NULL,          -- data/work/bo_mau/<bo>/<uuid>_<tên>.docx
  thu_tu        INT NOT NULL DEFAULT 0,
  placeholders  JSONB,                  -- {{…}} quét sẵn lúc tải lên
  so_ky_tu      INT,
  created_at    TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_bo_mau_file_bo ON bo_mau_file(bo_mau_id, thu_tu, id);
-- Tài khoản ứng dụng cần DELETE thật (gỡ bộ / gỡ file là thao tác thường ngày
-- của người duyệt) — GRANT chung phía trên không có DELETE, đúng vết xe
-- temp_files 29/08/2026.
GRANT SELECT, INSERT, UPDATE, DELETE ON bo_mau, bo_mau_file TO hds_app;
GRANT USAGE, SELECT ON SEQUENCE bo_mau_id_seq, bo_mau_file_id_seq TO hds_app;

-- ============================================================
-- HOÀN THIỆN GIAI ĐOẠN 1 (15/09/2026)
-- ------------------------------------------------------------
-- (a) Lý do sửa nội dung tài liệu kho — kế hoạch ngày 3: "mỗi lần chỉnh sửa
--     ghi nhận lý do (Luật thay đổi / Rủi ro / Yêu cầu khách hàng)". Bảng
--     document_versions có từ đầu nhưng chưa ai ghi vào; nay PUT
--     /review/{id}/content lưu bản cũ + bản mới kèm lý do.
ALTER TABLE document_versions ADD COLUMN IF NOT EXISTS edit_reason TEXT;
GRANT SELECT, INSERT ON document_versions TO hds_app;
GRANT USAGE, SELECT ON SEQUENCE document_versions_id_seq TO hds_app;

-- (b) Kiểm tra mâu thuẫn pháp lý CHẠY NỀN sau mỗi lần lưu bản thảo (kế hoạch
--     ngày 9). Một dòng cho mỗi (bản nháp, phiên bản); items là bảng từng
--     cam kết/thời hạn/con số với kết luận hop_le / canh_bao / khong_ro.
CREATE TABLE IF NOT EXISTS draft_checks (
  id            SERIAL PRIMARY KEY,
  draft_id      INT NOT NULL REFERENCES document_drafts(id) ON DELETE CASCADE,
  version_no    INT NOT NULL,
  status        TEXT NOT NULL DEFAULT 'running',   -- running | done | error
  ket_luan      TEXT,                              -- hop_le | canh_bao | khong_ro
  so_canh_bao   INT DEFAULT 0,
  so_muc        INT DEFAULT 0,
  phuong_phap   TEXT,
  items         JSONB DEFAULT '[]'::jsonb,
  error         TEXT,
  started_at    TIMESTAMPTZ DEFAULT now(),
  finished_at   TIMESTAMPTZ,
  UNIQUE (draft_id, version_no)
);
GRANT SELECT, INSERT, UPDATE, DELETE ON draft_checks TO hds_app;
GRANT USAGE, SELECT ON SEQUENCE draft_checks_id_seq TO hds_app;

-- (c) Khách quan tâm từ khung chat nhúng website (kế hoạch ngày 4–5). Bảng
--     leads có sẵn nhưng chưa có cột xử lý; nay thêm trạng thái để Ban QT
--     theo dõi đã liên hệ chưa.
ALTER TABLE leads ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'moi';  -- moi | da_lien_he | bo_qua
ALTER TABLE leads ADD COLUMN IF NOT EXISTS handled_by INT REFERENCES users(id);
ALTER TABLE leads ADD COLUMN IF NOT EXISTS handled_at TIMESTAMPTZ;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS note TEXT;
ALTER TABLE leads ADD COLUMN IF NOT EXISTS source TEXT DEFAULT 'website';
ALTER TABLE leads ADD COLUMN IF NOT EXISTS ip TEXT;
CREATE INDEX IF NOT EXISTS idx_leads_status_time ON leads(status, created_at DESC);
GRANT SELECT, INSERT, UPDATE ON leads TO hds_app;
GRANT USAGE, SELECT ON SEQUENCE leads_id_seq TO hds_app;

-- ============================================================
-- BỘ QUÉT KHO: KHÔNG THỬ LẠI TỆP HỎNG MỖI LƯỢT (16/09/2026)
-- ------------------------------------------------------------
-- Đo 16/09: một lượt quét mất 5 phút 32 giây, trong khi đi hết 42.103 tệp và
-- so md5 chỉ tốn 8 giây. Hơn 5 phút còn lại là 65 tệp KHÔNG ĐỌC ĐƯỢC bị thử
-- lại mỗi lượt — 54 tệp trong đó là PDF không có lớp chữ nên lần nào cũng
-- chạy OCR từ đầu rồi lại hỏng (một tệp đã thử 924 lần từ 19/08).
-- Nhớ md5 của tệp lúc hỏng: lượt sau tệp còn nguyên md5 thì bỏ qua, chỉ thử
-- lại khi NỘI DUNG đổi (người sửa/quét lại) hoặc khi chạy tay --thu-lai-loi.
ALTER TABLE ingest_failures ADD COLUMN IF NOT EXISTS checksum TEXT;

-- ============================================================
-- BẬT/TẮT TỪNG CHỨC NĂNG CHO MỘT TÀI KHOẢN (20/09/2026)
-- ------------------------------------------------------------
-- Yêu cầu chủ dự án: tài khoản khách phải gắn với hồ sơ khách VÀ tick được
-- từng chức năng (hỏi đáp, đính kèm tệp, tải tài liệu, kiểm tra pháp lý,
-- soạn thảo) kèm hạn mức câu hỏi.
--
-- NULL = theo mặc định của vai (khách: chỉ hỏi đáp; nội bộ: mở hết) — tài
-- khoản đã có từ trước không đổi hành vi sau khi nâng cấp. Xem
-- app/quyen_tinh_nang.py; đây là lớp THỨ HAI, không thay cho khoá dòng RLS:
-- bật hết chức năng thì khách vẫn chỉ thấy hồ sơ của chính mình.
ALTER TABLE users ADD COLUMN IF NOT EXISTS features JSONB;

-- ============================================================
-- ĐƯA VÀO VẬN HÀNH CHÍNH THỨC: MẬT KHẨU TẠM + MỐC ĐĂNG NHẬP (22/09/2026)
-- ------------------------------------------------------------
-- must_change_password: tài khoản vừa tạo / vừa được quản trị đặt lại mật
-- khẩu đang dùng mật khẩu tạm mà quản trị viên cũng biết. Giao diện bắt đổi
-- trước khi cho làm việc; đổi xong (POST /auth/change-password) thì cờ tắt.
-- last_login_at: để rà tài khoản chưa từng đăng nhập / lâu không dùng
-- (app/ra_soat_tai_khoan.py) trước khi quyết định khoá.
ALTER TABLE users ADD COLUMN IF NOT EXISTS must_change_password BOOLEAN DEFAULT false;
ALTER TABLE users ADD COLUMN IF NOT EXISTS last_login_at TIMESTAMPTZ;
-- password_changed_at (11/11/2026): mốc đổi/đặt lại mật khẩu gần nhất. Token JWT
-- cấp trước mốc này bị từ chối (api.current_user). NULL = chưa từng đổi, không backfill.
ALTER TABLE users ADD COLUMN IF NOT EXISTS password_changed_at TIMESTAMPTZ;

-- ============================================================
-- KHOÁ API TÍCH HỢP CÓ QUYỀN + TÀI LIỆU NHẬN TỪ HỆ THỐNG NGOÀI (28/09/2026)
-- ------------------------------------------------------------
-- Bối cảnh: CRM của công ty sẽ là nơi DUY NHẤT lưu/sửa hồ sơ khách và hợp
-- đồng; kho của trợ lý AI chỉ giữ bản sao để trả lời, nhận qua API
-- (app/tich_hop.py, deploy/API_TICH_HOP.md). Sau này bên thứ ba gắn chatbot
-- cũng đi cửa này với khoá chỉ có quyền 'chat'.
--
-- khoa_tich_hop: khoá `hdsi_…` gắn với MỘT HỆ THỐNG (không phải người dùng),
-- mang danh sách quyền admin tick lúc cấp. CSDL chỉ giữ bản băm SHA-256;
-- key_dau (12 ký tự đầu) để nhận diện khoá trong danh sách. `nguon` là tên
-- không gian mã ngoài ('crm'): thu hồi rồi cấp khoá mới cùng nguồn thì dữ
-- liệu đã gửi vẫn nhận ra. user_id: tài khoản KHÁCH đại diện khi khoá có
-- quyền 'chat' (phạm vi dữ liệu = của khách đó, đúng lằn ranh RLS).
CREATE TABLE IF NOT EXISTS khoa_tich_hop (
  id            SERIAL PRIMARY KEY,
  ten           TEXT NOT NULL,
  nguon         TEXT NOT NULL,
  key_hash      TEXT UNIQUE NOT NULL,
  key_dau       TEXT NOT NULL,
  quyen         JSONB NOT NULL DEFAULT '[]'::jsonb,
  user_id       INT REFERENCES users(id),
  ghi_chu       TEXT,
  created_by    INT REFERENCES users(id),
  created_at    TIMESTAMPTZ DEFAULT now(),
  last_used_at  TIMESTAMPTZ,
  so_lan_goi    BIGINT NOT NULL DEFAULT 0,
  revoked_at    TIMESTAMPTZ,
  revoked_by    INT REFERENCES users(id)
);
CREATE INDEX IF NOT EXISTS idx_khoa_tich_hop_nguon ON khoa_tich_hop(nguon);

-- tich_hop_tai_lieu: ánh xạ (nguồn, mã ngoài của CRM) ↔ tệp trong kho.
-- khoa_kho = documents.drive_file_id dạng 'local:<đường dẫn>' — cố ý KHÔNG
-- lưu documents.id vì id đổi mỗi lần học lại (learn_one DELETE + INSERT).
-- trang_thai chỉ là mốc của hàng đợi (da_nhan/dang_hoc/loi/da_go); "đã học
-- hay chờ duyệt" luôn suy từ documents lúc đọc để không lệch với việc người
-- duyệt tay trên web.
CREATE TABLE IF NOT EXISTS tich_hop_tai_lieu (
  nguon         TEXT NOT NULL,
  ma_ngoai      TEXT NOT NULL,
  khoa_kho      TEXT NOT NULL,
  checksum      TEXT,
  client_id     INT REFERENCES clients(id),
  ten_file      TEXT,
  trang_thai    TEXT NOT NULL DEFAULT 'da_nhan',
  loi           TEXT,
  meta          JSONB,
  khoa_id       INT REFERENCES khoa_tich_hop(id),
  created_at    TIMESTAMPTZ DEFAULT now(),
  updated_at    TIMESTAMPTZ DEFAULT now(),
  PRIMARY KEY (nguon, ma_ngoai)
);
CREATE INDEX IF NOT EXISTS idx_tich_hop_tai_lieu_kho ON tich_hop_tai_lieu(khoa_kho);
CREATE INDEX IF NOT EXISTS idx_tich_hop_tai_lieu_khach ON tich_hop_tai_lieu(nguon, client_id);

-- Mã của khách bên hệ thống ngoài (id khách trong CRM) để CRM tra lại khách
-- theo id của họ; mã HDS vẫn là clients.code (số trong tên thư mục).
ALTER TABLE clients ADD COLUMN IF NOT EXISTS ma_ngoai TEXT;
ALTER TABLE clients ADD COLUMN IF NOT EXISTS nguon_ngoai TEXT;
CREATE INDEX IF NOT EXISTS idx_clients_ma_ngoai ON clients(nguon_ngoai, ma_ngoai)
  WHERE ma_ngoai IS NOT NULL;

GRANT SELECT, INSERT, UPDATE ON khoa_tich_hop, tich_hop_tai_lieu TO hds_app;
GRANT USAGE, SELECT ON SEQUENCE khoa_tich_hop_id_seq TO hds_app;

-- ============================================================
-- MÁY CHỦ LÀ NƠI GIỮ BẢN GỐC DUY NHẤT — CRM CHỈ LÀ ĐẦU CẦU (29/09/2026)
-- ------------------------------------------------------------
-- Chủ dự án chốt 29/09: CRM không giữ tệp, chỉ gọi API; toàn bộ dữ liệu gốc
-- (hồ sơ khách + hồ sơ nhân viên) nằm trên máy chủ. Hệ quả:
--  · CRM tải về được MỌI tệp của một khách / nhân viên, kể cả tệp cũ không
--    do CRM gửi (gắn mã ngoài cho tệp cũ bằng /tep/gan-ma);
--  · bản cũ không được mất khi CRM gửi bản sửa / đổi tên / gỡ — chép sang
--    data/_phien_ban/<nguồn>/<mã ngoài>/ và ghi một dòng ở bảng dưới;
--  · nhân viên có bộ API riêng như khách (ngăn "8. HỒ SƠ NHÂN SỰ/<tên>").
CREATE TABLE IF NOT EXISTS tich_hop_phien_ban (
  id            SERIAL PRIMARY KEY,
  nguon         TEXT NOT NULL,
  ma_ngoai      TEXT NOT NULL,
  so            INT NOT NULL,
  ten_file      TEXT,
  checksum      TEXT,
  kich_thuoc    BIGINT,
  duong_dan_luu TEXT NOT NULL,
  ly_do         TEXT,                       -- thay_ban | doi_ten | go
  created_at    TIMESTAMPTZ DEFAULT now(),
  UNIQUE (nguon, ma_ngoai, so)
);
GRANT SELECT, INSERT ON tich_hop_phien_ban TO hds_app;
GRANT USAGE, SELECT ON SEQUENCE tich_hop_phien_ban_id_seq TO hds_app;

-- Ánh xạ tài liệu giờ thuộc KHÁCH hoặc NHÂN VIÊN.
ALTER TABLE tich_hop_tai_lieu ADD COLUMN IF NOT EXISTS loai TEXT NOT NULL DEFAULT 'khach';
ALTER TABLE tich_hop_tai_lieu ADD COLUMN IF NOT EXISTS employee_id INT REFERENCES employees(id);
CREATE INDEX IF NOT EXISTS idx_tich_hop_tai_lieu_nv ON tich_hop_tai_lieu(nguon, employee_id);

-- Nhân viên: thư mục hồ sơ trong ngăn nhân sự + mã bên hệ thống ngoài.
-- thu_muc = TÊN thư mục con dưới "8. HỒ SƠ NHÂN SỰ" (vd "Ngân"): kho đang có
-- thư mục theo tên người, chưa có mã nhân viên, nên phải ghi rõ gắn với nhau.
ALTER TABLE employees ADD COLUMN IF NOT EXISTS thu_muc TEXT;
ALTER TABLE employees ADD COLUMN IF NOT EXISTS ma_ngoai TEXT;
ALTER TABLE employees ADD COLUMN IF NOT EXISTS nguon_ngoai TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS idx_employees_thu_muc ON employees(thu_muc)
  WHERE thu_muc IS NOT NULL;

-- ============================================================
-- API TÍCH HỢP ĐỔI SANG TIẾNG ANH (29/09/2026)
-- ------------------------------------------------------------
-- Đường dẫn /tich-hop/v1 → /integration/v1, tên trường JSON tiếng Anh, mã
-- quyền tiếng Anh. Đổi mã quyền của các khoá ĐÃ cấp (khoá thử của chủ dự án);
-- chạy lại vô hại vì chỉ đụng dòng còn mã cũ. Mã nguồn vẫn hiểu mã cũ
-- (tich_hop.QUYEN_CU) phòng khi CSDL chưa chạy tới đây.
UPDATE khoa_tich_hop k
   SET quyen = (SELECT coalesce(jsonb_agg(DISTINCT CASE x
                   WHEN 'khach:doc' THEN 'clients:read'
                   WHEN 'khach:ghi' THEN 'clients:write'
                   WHEN 'nhan_vien:doc' THEN 'employees:read'
                   WHEN 'nhan_vien:ghi' THEN 'employees:write'
                   WHEN 'tai_lieu:doc' THEN 'documents:read'
                   WHEN 'tai_lieu:ghi' THEN 'documents:write'
                   WHEN 'tai_lieu:xoa' THEN 'documents:delete'
                   ELSE x END), '[]'::jsonb)
                  FROM jsonb_array_elements_text(k.quyen) AS t(x))
 WHERE k.quyen ?| array['khach:doc','khach:ghi','nhan_vien:doc','nhan_vien:ghi',
                        'tai_lieu:doc','tai_lieu:ghi','tai_lieu:xoa'];

-- ---------------------------------------------------------------------------
-- 04/11/2026: API v2 cho HDS Work — vụ việc, thành viên, chia sẻ, hỏi AI theo
-- nhân viên / khách, xoá vĩnh viễn, webhook. Chỉ THÊM; 31 đường v1 không đổi.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS tich_hop_vu_viec (
  nguon       TEXT NOT NULL,
  case_id     TEXT NOT NULL,
  case_code   TEXT,
  case_name   TEXT NOT NULL,
  client_id   INT NOT NULL REFERENCES clients(id),
  lead_lawyer TEXT,                       -- username chữ thường
  trang_thai  TEXT NOT NULL DEFAULT 'in_progress',
  khoa_id     INT REFERENCES khoa_tich_hop(id),
  created_at  TIMESTAMPTZ DEFAULT now(),
  updated_at  TIMESTAMPTZ DEFAULT now(),
  PRIMARY KEY (nguon, case_id)
);
CREATE INDEX IF NOT EXISTS idx_tich_hop_vu_khach ON tich_hop_vu_viec(nguon, client_id);
CREATE INDEX IF NOT EXISTS idx_tich_hop_vu_lead ON tich_hop_vu_viec(nguon, lead_lawyer);

CREATE TABLE IF NOT EXISTS tich_hop_thanh_vien_vu (
  nguon     TEXT NOT NULL,
  case_id   TEXT NOT NULL,
  username  TEXT NOT NULL,                -- chữ thường
  vai_tro   TEXT,
  PRIMARY KEY (nguon, case_id, username),
  FOREIGN KEY (nguon, case_id) REFERENCES tich_hop_vu_viec(nguon, case_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_tich_hop_tv_nguoi ON tich_hop_thanh_vien_vu(nguon, username);

-- Bản lưu nhớ tệp từng nằm ở khoá kho nào: đổi tên/chuyển thư mục để lại bản ghi
-- documents và bản trong thùng đã gỡ ở khoá CŨ, xoá vĩnh viễn phải tìm được chúng.
ALTER TABLE tich_hop_phien_ban ADD COLUMN IF NOT EXISTS khoa_kho TEXT;

ALTER TABLE tich_hop_tai_lieu ADD COLUMN IF NOT EXISTS case_id TEXT;
ALTER TABLE tich_hop_tai_lieu ADD COLUMN IF NOT EXISTS is_shared BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE tich_hop_tai_lieu ADD COLUMN IF NOT EXISTS shared_expire_at TIMESTAMPTZ;
ALTER TABLE tich_hop_tai_lieu ADD COLUMN IF NOT EXISTS sha256 TEXT;
-- Trạng thái đã báo qua webhook: lệch với trạng thái hiện tại là phải báo.
ALTER TABLE tich_hop_tai_lieu ADD COLUMN IF NOT EXISTS trang_thai_da_bao TEXT;
CREATE INDEX IF NOT EXISTS idx_tich_hop_tl_vu ON tich_hop_tai_lieu(nguon, case_id)
  WHERE case_id IS NOT NULL;

-- Nhân viên = Users của HDS Work. Cờ do HDS Work đặt: kho không cần biết tên
-- vai trò bên đó. Một người một Username, không phân biệt hoa thường.
ALTER TABLE employees ADD COLUMN IF NOT EXISTS username TEXT;
ALTER TABLE employees ADD COLUMN IF NOT EXISTS phong_ban TEXT;
ALTER TABLE employees ADD COLUMN IF NOT EXISTS vai_tro TEXT;
ALTER TABLE employees ADD COLUMN IF NOT EXISTS all_cases BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE employees ADD COLUMN IF NOT EXISTS hr_access BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE employees ADD COLUMN IF NOT EXISTS finance_access BOOLEAN NOT NULL DEFAULT false;
CREATE UNIQUE INDEX IF NOT EXISTS idx_employees_username ON employees(lower(username))
  WHERE username IS NOT NULL;

-- Hội thoại của người bên HDS Work: không có tài khoản trong bảng users, chủ
-- hội thoại là (nguồn, username hoặc tài khoản cổng).
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS nguon_ngoai TEXT;
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS nguoi_ngoai TEXT;
-- Chỉ đổi khi khác (hàm pg_temp.hds_dam_bao_check ở mục NÂNG CẤP phía trên).
SELECT pg_temp.hds_dam_bao_check('conversations', 'conversations_channel_check',
  $c$CHECK (channel IN ('public','internal','portal','work','work_khach'))$c$);
SELECT pg_temp.hds_xac_nhan_check('conversations', 'conversations_channel_check');
CREATE INDEX IF NOT EXISTS idx_conversations_nguoi_ngoai
  ON conversations(channel, nguon_ngoai, nguoi_ngoai) WHERE nguoi_ngoai IS NOT NULL;

-- Giới hạn IP theo khoá: rỗng = chưa giới hạn (chờ HDS gửi IP máy chủ).
ALTER TABLE khoa_tich_hop ADD COLUMN IF NOT EXISTS ip_cho_phep TEXT[] NOT NULL DEFAULT '{}';

-- Dòng còn lại sau khi xoá vĩnh viễn: không giữ nội dung, giữ để mã không bị
-- dùng lại và để có căn cứ khi kiểm toán.
CREATE TABLE IF NOT EXISTS tich_hop_da_xoa (
  nguon        TEXT NOT NULL,
  ma_ngoai     TEXT NOT NULL,
  requested_by TEXT NOT NULL,
  reason       TEXT NOT NULL,
  removed      JSONB,
  khoa_id      INT REFERENCES khoa_tich_hop(id),
  purged_at    TIMESTAMPTZ DEFAULT now(),
  PRIMARY KEY (nguon, ma_ngoai)
);

CREATE TABLE IF NOT EXISTS tich_hop_webhook (
  nguon      TEXT PRIMARY KEY,
  url        TEXT NOT NULL,
  secret     TEXT NOT NULL,
  active     BOOLEAN NOT NULL DEFAULT true,
  updated_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS tich_hop_su_kien (
  id         BIGSERIAL PRIMARY KEY,
  event_id   TEXT NOT NULL UNIQUE,
  nguon      TEXT NOT NULL,
  su_kien    TEXT NOT NULL,
  du_lieu    JSONB NOT NULL,
  xay_ra_luc TIMESTAMPTZ DEFAULT now(),
  so_lan     INT NOT NULL DEFAULT 0,
  lan_sau    TIMESTAMPTZ DEFAULT now(),
  gui_xong   TIMESTAMPTZ,
  bo_cuoc    BOOLEAN NOT NULL DEFAULT false,
  loi        TEXT
);
CREATE INDEX IF NOT EXISTS idx_tich_hop_su_kien_cho ON tich_hop_su_kien(lan_sau)
  WHERE gui_xong IS NULL AND NOT bo_cuoc;

-- 11/11/2026 (rà soát): chỉ mục cho hai truy vấn hay chạy mà chưa có chỗ dựa.
--   · danh sách hội thoại theo người dùng — mỗi lần mở tab Hội thoại;
--   · lọc kho theo tiền tố drive_file_id ('local:<ngăn>/%') ở tab Kho và bộ
--     quét. Chỉ mục UNIQUE sẵn có không dùng được cho LIKE vì CSDL dựng với
--     locale C.UTF-8 (không phải "C"), nên cần text_pattern_ops.
-- Không dùng CONCURRENTLY: lỗi giữa chừng để lại chỉ mục INVALID mà IF NOT
-- EXISTS sẽ bỏ qua mãi. Lần đầu tạo khoá ghi vào bảng vài giây (đọc vẫn chạy);
-- các lần deploy sau IF NOT EXISTS không làm gì.
CREATE INDEX IF NOT EXISTS idx_conversations_user ON conversations(user_id);
CREATE INDEX IF NOT EXISTS idx_doc_drive_file_id_tien_to
  ON documents(drive_file_id text_pattern_ops);

-- ============================================================
-- PHIÊN BẢN KHI TẢI TRÙNG TÊN + QUYỀN XOÁ TỪNG NGƯỜI (15/11/2026)
-- ------------------------------------------------------------
-- Yêu cầu chủ dự án 15/11: tài liệu / hồ sơ khách tải lên trùng tên thì thành
-- phiên bản mới (bot chỉ dùng bản mới nhất); admin hoặc nhân viên được admin
-- cấp quyền thì được xoá (gỡ), và khi gỡ bot xoá luôn phần đã học.
--
-- can_delete_docs: cờ cấp từng người như can_review. Mặc định KHÔNG ai có —
-- admin luôn có (api.get_user), vai khách không bao giờ có.
ALTER TABLE users ADD COLUMN IF NOT EXISTS can_delete_docs BOOLEAN DEFAULT false;
-- Nhân viên HDS Work được gỡ tài liệu qua API (DELETE /documents/{id}?username=).
ALTER TABLE employees ADD COLUMN IF NOT EXISTS delete_access BOOLEAN NOT NULL DEFAULT false;

-- kho_phien_ban: bản cũ của MỘT tệp trong kho bị thay khi tải trùng tên từ web
-- (app/phien_ban_kho.py). Tệp lưu ở data/_phien_ban_kho, ngoài kho để bộ quét
-- không học lại bản cũ. Khoá theo khoa_kho ('local:<đường dẫn>' lúc lưu) —
-- tệp do HDS Work quản lý không đi bảng này mà đi tich_hop_phien_ban theo mã ngoài.
CREATE TABLE IF NOT EXISTS kho_phien_ban (
  id            SERIAL PRIMARY KEY,
  khoa_kho      TEXT NOT NULL,
  so            INT NOT NULL,
  ten_file      TEXT,
  checksum      TEXT,
  kich_thuoc    BIGINT,
  duong_dan_luu TEXT NOT NULL,
  ly_do         TEXT,                       -- thay_ban | khoi_phuc
  user_id       INT REFERENCES users(id),
  created_at    TIMESTAMPTZ DEFAULT now(),
  UNIQUE (khoa_kho, so)
);
GRANT SELECT, INSERT, DELETE ON kho_phien_ban TO hds_app;
GRANT USAGE, SELECT ON SEQUENCE kho_phien_ban_id_seq TO hds_app;

-- ============================================================
-- MASTER DATA KHÁCH HÀNG (04/12/2026) — app/master_khach.py
-- ------------------------------------------------------------
-- Bản ĐỌC VÀO từ tệp Excel "Master Data" trong thư mục khách (nguồn gốc vẫn là
-- tệp đó). Mỗi lần nhập ghi một dòng mdk_nhap và THAY toàn bộ mdk_dong của
-- khách. Cột "Mật" (CCCD, lương…) nằm riêng ở du_lieu_mat, không vào prompt.
-- Không RLS (như clients): mã gọi tự lọc khách theo phòng người hỏi.
CREATE TABLE IF NOT EXISTS mdk_nhap (
  id          SERIAL PRIMARY KEY,
  client_id   INT NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
  ten_tep     TEXT,
  khoa_kho    TEXT,
  checksum    TEXT,
  kich_thuoc  BIGINT,
  mtime       DOUBLE PRECISION,
  so_dong     INT,
  canh_bao    JSONB,
  cot         JSONB,
  tom_tat     JSONB,
  user_id     INT REFERENCES users(id),
  created_at  TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_mdk_nhap_client ON mdk_nhap(client_id, id DESC);
CREATE TABLE IF NOT EXISTS mdk_dong (
  id           BIGSERIAL PRIMARY KEY,
  client_id    INT NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
  tab          TEXT NOT NULL,
  ma_dong      TEXT NOT NULL,
  du_lieu      JSONB NOT NULL,
  du_lieu_mat  JSONB,
  nhap_id      INT REFERENCES mdk_nhap(id) ON DELETE SET NULL,
  UNIQUE (client_id, tab, ma_dong)
);
GRANT SELECT, INSERT, UPDATE ON mdk_nhap TO hds_app;
GRANT USAGE, SELECT ON SEQUENCE mdk_nhap_id_seq TO hds_app;
GRANT SELECT, INSERT, DELETE ON mdk_dong TO hds_app;
GRANT USAGE, SELECT ON SEQUENCE mdk_dong_id_seq TO hds_app;
