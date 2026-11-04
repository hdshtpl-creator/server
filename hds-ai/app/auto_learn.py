"""
auto_learn.py — Bot TỰ HỌC tài liệu từ Google Drive theo CẤU TRÚC THƯ MỤC.

Khác với drive_sync + classify (gộp phẳng rồi nhờ AI đoán nhãn + người duyệt tay),
module này lấy chính THƯ MỤC trên Drive làm nhãn — không cần AI đoán. File mới mặc
định vẫn chờ người duyệt chất lượng trích xuất trước khi được dùng để trả lời.
Mỗi lần chạy chỉ xử lý file MỚI hoặc file ĐÃ SỬA (checksum; Google-native dùng modifiedTime).

────────────────────────────────────────────────────────────────────────
CÂY THƯ MỤC (xem đầy đủ ở deploy/CAU_TRUC_DRIVE.md):

  HDS. CƠ SỞ DỮ LIỆU/            ← DRIVE_FOLDER_ID trỏ vào đây
  ├── 1. VĂN BẢN PHÁP LUẬT/      → law      (công khai)
  ├── 2. BẢN ÁN - ÁN LỆ/         → ban_an / an_le
  ├── 3. HỢP ĐỒNG MẪU/           → mau_hd
  ├── 4. QUAN ĐIỂM PHÁP LÝ/      → advisory
  ├── ...
  └── 9. HỒ SƠ KHÁCH HÀNG/
      └── [SUNGROUP] Tập đoàn SunGroup/     → access_level=client
          ├── 1. Thông tin khách hàng/
          └── 2. Dự án - Vụ việc/
              └── [M-2026-001] Tái cấu trúc vốn/   → tự gắn matter_id

Tên thư mục được CHUẨN HOÁ trước khi so khớp (bỏ số thứ tự đầu, bỏ dấu, hạ chữ
thường) nên "1. VĂN BẢN PHÁP LUẬT" = "Văn bản pháp luật" = "van ban phap luat".
Đánh số lại thư mục không làm hỏng gì.

Bản đồ thư mục → nhãn nằm trong CÀI ĐẶT (bảng app_settings, khoá `drive_map`),
admin sửa trực tiếp trên web mà không cần sửa code.

Hồ sơ khách: tên thư mục nên có mã trong ngoặc vuông — `[MÃ_KHÁCH] Tên khách` —
và mã phải khớp cột `code` bảng clients. Không xác định được khách thì file bị
BỎ QUA (thà thiếu còn hơn lộ dữ liệu chéo giữa các khách).
────────────────────────────────────────────────────────────────────────

Chạy tay:      python -m app.auto_learn            # học file mới/sửa
               python -m app.auto_learn --dry-run  # chỉ liệt kê, không ghi
Chạy định kỳ:  xem deploy/auto-learn.sh + hướng dẫn cron trong deploy/README.md
"""
import hashlib
import io
import json
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from app import db, settings, van_ban
from app.chat_luong import ty_le_rac
from app.ingest import (ExtractionError, MAX_SOURCE_BYTES, SUPPORTED_EXTENSIONS,
                        apply_context_headers, client_display_name,
                        extract_text_with_metadata, safe_path_component,
                        split_document_with_metadata)
from app.models import embed, summarize

load_dotenv()

MAX_STATUS_ITEMS = 30  # giới hạn số dòng chi tiết lưu vào trạng thái để không phình CSDL

FOLDER_ID = os.getenv("DRIVE_FOLDER_ID", "")
SA_FILE = os.getenv("DRIVE_SA_FILE", "credentials/service-account.json")
DEST = Path(os.getenv("DATA_RAW", "./data/raw"))


def _env_bool(value, default=False):
    if value is None:
        return default
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return default


def auto_approve_from_env(env=None):
    """Mặc định an toàn là chờ duyệt; vẫn hiểu biến AUTO_LEARN_REVIEW cũ."""
    env = os.environ if env is None else env
    explicit = env.get("AUTO_LEARN_AUTO_APPROVE")
    if explicit is not None:
        return _env_bool(explicit, default=False)
    legacy_review = env.get("AUTO_LEARN_REVIEW")
    if legacy_review is not None:
        return not _env_bool(legacy_review, default=True)
    return False


# Biến mới diễn đạt trực tiếp. Tương thích cũ: AUTO_LEARN_REVIEW=0 vẫn tự duyệt,
# AUTO_LEARN_REVIEW=1 vẫn đưa vào hàng chờ. Khi không đặt biến nào, luôn chờ duyệt.
AUTO_APPROVE = auto_approve_from_env()
# Lối mở cho lô văn bản công khai lớn: tự duyệt CẢ PDF. Chỉ đặt trước lệnh
# chạy (AUTO_LEARN_APPROVE_PDF=1 bash deploy/hoc-tu-thu-muc.sh), đừng ghi vào
# .env — xem decide_approval.
APPROVE_PDF = _env_bool(os.getenv("AUTO_LEARN_APPROVE_PDF"), default=False)
# Lô rất lớn (26 nghìn bản án 07/09/2026): bản tóm tắt mỗi tài liệu là một lượt
# LLM ~8 giây — riêng bước này đã 2-3 ngày, trong khi tóm tắt chỉ hiện ở danh
# sách Kho tài liệu (không dùng để tra cứu). Đặt trước lệnh chạy:
#   AUTO_LEARN_BO_TOM_TAT=1 bash deploy/hoc-tu-thu-muc.sh
# Đừng ghi vào .env — tài liệu lẻ nhân viên thả vào vẫn nên có tóm tắt.
BO_TOM_TAT = _env_bool(os.getenv("AUTO_LEARN_BO_TOM_TAT"), default=False)
try:
    MAX_DOWNLOAD_BYTES = int(os.getenv("DRIVE_MAX_DOWNLOAD_BYTES", str(MAX_SOURCE_BYTES)))
    if MAX_DOWNLOAD_BYTES <= 0:
        raise ValueError
except (TypeError, ValueError):
    MAX_DOWNLOAD_BYTES = MAX_SOURCE_BYTES

EXPORT_MAP = {
    "application/vnd.google-apps.document":
        ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx"),
    "application/vnd.google-apps.spreadsheet":
        ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"),
}
ALLOWED = set(SUPPORTED_EXTENSIONS)


# Bắt mã trong ngoặc vuông ở đầu tên thư mục: "[SUNGROUP] Tập đoàn SunGroup"
RE_CODE = re.compile(r"^\s*\[([A-Za-z0-9._\-]+)\]")
# Bỏ số thứ tự đầu tên: "1. ", "2.3 ", "09) ", "1 - "
RE_ORDINAL = re.compile(r"^\s*\d+(\.\d+)*\s*[.)\-–]?\s*")
# Mã khách theo kiểu số đầu tên: "1729. Công ty..." → 1729. Nhận cả khi nhân
# viên quên dấu cách sau dấu chấm ("1043.Chị Trang Gola") — kho thật 12/09/2026
# có tám thư mục như vậy, trước đây bị bỏ qua lặng lẽ "chưa tách được mã khách".
# Mã 1–2 chữ số CŨNG là mã khách thật ("9. CHI NHÁNH CÔNG TY TNHH KIỂM TOÁN DFK"
# — bảy khách đời đầu, 712 file, từng bị luật "≥3 chữ số" bỏ qua); chỉ chặn khi
# phần tên trùng tên một ngăn con — xem _ma_ngan_dat_nham.
RE_CLIENT_NUM = re.compile(r"^\s*(\d+)\s*(?:[.)\-–]\s*|\s+)(.*\S)")


def _norm(name: str) -> str:
    """Chuẩn hoá tên thư mục để so khớp bản đồ nhãn.

    Bỏ số thứ tự đầu, bỏ dấu tiếng Việt, hạ chữ thường, gộp khoảng trắng.
    Nhờ vậy "1. VĂN BẢN PHÁP LUẬT", "Văn bản pháp luật", "van ban phap luat"
    đều khớp cùng một khoá — bạn đánh số lại thư mục cũng không hỏng.
    """
    s = (name or "").strip()
    s = RE_ORDINAL.sub("", s)
    s = RE_CODE.sub("", s).strip()          # bỏ phần [MÃ] nếu có
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")   # bỏ dấu
    s = s.replace("đ", "d").replace("Đ", "d")
    s = re.sub(r"[\s_]+", " ", s).strip().lower()
    return s


def _client_code_and_name(folder: str):
    """Tách (mã khách, tên khách) từ tên thư mục khách. Hỗ trợ hai kiểu:

        '[SUNGROUP] Tập đoàn SunGroup'   → ('SUNGROUP', 'Tập đoàn SunGroup')
        '1729. Công ty Cổ phần Đại Hữu'  → ('1729', 'Công ty Cổ phần Đại Hữu')

    Trả (None, None) nếu không tách được mã — khi đó bỏ qua để tránh gắn nhầm
    hồ sơ sang khách khác."""
    folder = (folder or "").strip()
    m = RE_CODE.match(folder)
    if m:
        name = RE_CODE.sub("", folder).strip()
        return m.group(1).strip(), (name or folder)
    m = RE_CLIENT_NUM.match(folder)
    if m:
        return m.group(1), m.group(2).strip()
    return None, None


def _ma_ngan_dat_nham(code: str, cname: str, cats: dict, subs: dict, roots=()) -> bool:
    """Thư mục "N. Tên" ở TẦNG KHÁCH mà N chỉ 1–2 chữ số: là khách đời đầu hay
    là ngăn thả nhầm tầng? Hai kiểu nhầm có thật:
      · "1. Tổng hợp thông tin khách hàng" đặt thẳng trong Hồ sơ khách hàng
        (tên trùng một ngăn con / loại giấy tờ trong bản đồ);
      · "1. HỒ SƠ KHÁCH HÀNG-20260912T071314Z-1-004" — gói export Drive giải
        nén nguyên vỏ vào tầng khách (kho thật 12/09/2026, 1.234 file); tên bắt
        đầu bằng tên một thư mục gốc khách hàng.
    Gắn chúng thành khách số 1 là vừa tạo khách rác vừa gom hồ sơ nhiều khách
    vào một chỗ. Mã ≥3 chữ số không bao giờ bị chặn: khách 1729 đặt tên thư
    mục là gì cũng là khách 1729."""
    if not code or not code.isdigit() or len(code) >= 3:
        return False
    key = _norm(cname)
    if not key:
        return False
    if key in cats or key in subs:
        return True
    return any(key == r or key.startswith(r) for r in roots if r)


def _matter_code_candidates(segment: str) -> list[str]:
    """Các mã vụ việc KHẢ DĨ trong tên một thư mục dự án, xếp theo độ ưu tiên.

    HDS đặt tên dự án theo quy ước số giống mã khách — '1572. Thành lập mới…',
    thậm chí kèm ngày phía trước: '160426. 1593. Thành lập mới…'. Kiểu ngoặc
    vuông '[M-2026-001] Tên' vẫn được nhận như cũ.

    Chỉ lấy các CỤM SỐ NỐI TIẾP NHAU Ở ĐẦU TÊN (không quét số trong thân tên,
    tránh vớ nhầm năm/tỷ lệ), và cụm đứng SÁT TÊN xếp trước — trong
    '160426. 1593. Thành lập' thì 1593 là mã, 160426 là ngày. An toàn vì nơi
    gọi chỉ gắn khi hệ thống THẬT SỰ có vụ việc mang mã đó của đúng khách này.
    """
    out: list[str] = []
    m = RE_CODE.match(segment or "")
    if m:
        out.append(m.group(1).strip().upper())
    numbers: list[str] = []
    rest = (segment or "").strip()
    while True:
        m = re.match(r"^(\d{3,})\s*[.)\-–]\s*", rest)
        if not m:
            break
        numbers.append(m.group(1))
        rest = rest[m.end():]
    out.extend(reversed(numbers))
    return out


def _load_map():
    """Bản đồ thư mục → nhãn, lấy từ cài đặt (admin sửa trên web)."""
    raw = settings.get_json("drive_map") or {}
    cats = {_norm(k): v for k, v in (raw.get("categories") or {}).items()}
    subs = {_norm(k): v for k, v in (raw.get("client_subcategories") or {}).items()}
    roots = {_norm(r) for r in (raw.get("client_roots") or ["ho so khach hang"])}
    return cats, subs, roots


def get_service():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    if not Path(SA_FILE).exists():
        print(f"[LỖI] Không thấy khoá service account: {SA_FILE}")
        print("      Tạo theo hướng dẫn ở deploy/README.md rồi chia sẻ thư mục Drive cho email của nó.")
        sys.exit(1)
    creds = service_account.Credentials.from_service_account_file(
        SA_FILE, scopes=["https://www.googleapis.com/auth/drive.readonly"])
    return build("drive", "v3", credentials=creds)


def walk(service, root_id):
    """Duyệt cây Drive, trả về (file_dict, [tên các thư mục cha từ gốc])."""
    out, stack = [], [(root_id, [])]
    while stack:
        fid, parts = stack.pop()
        page = None
        while True:
            resp = service.files().list(
                q=f"'{fid}' in parents and trashed=false",
                fields="nextPageToken, files(id,name,mimeType,md5Checksum,modifiedTime,size)",
                pageSize=200, pageToken=page).execute()
            for f in resp.get("files", []):
                if f["mimeType"] == "application/vnd.google-apps.folder":
                    stack.append((f["id"], parts + [f["name"]]))
                else:
                    out.append((f, parts))
            page = resp.get("nextPageToken")
            if not page:
                break
    return out


def drive_fingerprint(file_info):
    """Dấu vết ổn định cả cho file Google-native (vốn không có md5Checksum)."""
    if file_info.get("md5Checksum"):
        # Giữ đúng định dạng md5 cũ để file nhị phân đã học không bị nạp lại hàng loạt.
        return file_info["md5Checksum"]
    if file_info.get("modifiedTime"):
        return f"gdrive-modified:{file_info['modifiedTime']}"
    return None


def resolve_labels(parts, create_missing_client=True):
    """Từ đường dẫn thư mục → nhãn. Trả về dict nhãn, hoặc (None, lý do bỏ qua)."""
    if not parts:
        return None, "nằm ở thư mục gốc (không rõ loại)"

    cats, subs, roots = _load_map()
    top = _norm(parts[0])

    # ---- Nhánh hồ sơ khách hàng ----
    if top in roots:
        if len(parts) < 2:
            return None, "nằm ngay trong 'Hồ sơ khách hàng' — cần thêm thư mục của từng khách"

        # Mã + tên khách từ tên thư mục: '[MÃ] Tên' hoặc 'số. Tên' (số đầu = mã).
        folder = parts[1].strip()
        code, cname = _client_code_and_name(folder)
        if not code:
            return None, (f"chưa tách được mã khách từ thư mục '{folder}'. "
                          f"Đặt tên dạng '1729. Tên công ty' hoặc '[MÃ] Tên khách'")
        if _ma_ngan_dat_nham(code, cname, cats, subs, roots):
            return None, (f"'{folder}' trông như ngăn con đặt nhầm ở tầng khách "
                          f"(mã '{code}' + tên trùng một loại giấy tờ). Chuyển nó "
                          f"vào đúng thư mục khách rồi bộ quét sẽ học")
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id, department_id FROM clients WHERE upper(code)=upper(%s)", (code,))
                row = cur.fetchone()
                if not row and create_missing_client:
                    # Chưa có trong hệ thống → tự tạo bản ghi khách từ thư mục.
                    # DO NOTHING để không ghi đè tên/phòng admin đã sửa tay.
                    cur.execute(
                        """INSERT INTO clients (name, code, note)
                           VALUES (%s, %s, 'Tự tạo từ thư mục Drive — gán phòng phụ trách nếu cần')
                           ON CONFLICT (code) DO NOTHING""",
                        (cname or code, code))
                    cur.execute("SELECT id, department_id FROM clients WHERE upper(code)=upper(%s)",
                                (code,))
                    row = cur.fetchone()
        if not row:
            action = ("chưa có trong hệ thống (dry-run không tạo dữ liệu)"
                      if not create_missing_client else "không tạo được bản ghi khách")
            return None, f"{action} cho '{folder}'"
        client_id, dept_id = row

        # Loại giấy tờ: quét các thư mục con, lấy khớp SÂU NHẤT (cụ thể nhất)
        doc_type = "ho_so_kh"
        for seg in parts[2:]:
            key = _norm(seg)
            if key in subs:
                doc_type = subs[key]
            elif key in cats:
                doc_type = cats[key]["doc_type"]

        # Vụ việc: '[MÃ] Tên' hoặc quy ước số '1572. Tên' / '160426. 1593. Tên'
        # → tự gắn matter_id. Chỉ gắn khi mã khớp vụ việc CÓ THẬT của đúng
        # khách này, nên tên thư mục không theo quy ước cũng không gắn nhầm.
        matter_id = None
        for seg in parts[2:]:
            candidates = _matter_code_candidates(seg)
            if not candidates:
                continue
            with db.session(role="internal", admin=True) as conn:
                with conn.cursor() as cur:
                    cur.execute("""SELECT id FROM matters
                                    WHERE upper(code)=ANY(%s) AND client_id=%s
                                    ORDER BY array_position(%s::text[], upper(code))
                                    LIMIT 1""",
                                (candidates, client_id, candidates))
                    mrow = cur.fetchone()
            if mrow:
                matter_id = mrow[0]
                break

        return {"doc_type": doc_type, "access_level": "client",
                "client_id": client_id, "department_id": dept_id,
                "matter_id": matter_id}, None

    # ---- Nhánh tài liệu chung: lấy khớp SÂU NHẤT trên đường dẫn ----
    hit = None
    for seg in parts:
        key = _norm(seg)
        if key in cats:
            hit = cats[key]
    if hit:
        labels = {"doc_type": hit.get("doc_type", "other"),
                  "access_level": hit.get("access_level", "internal"),
                  "client_id": None, "department_id": None, "matter_id": None}
        if labels["doc_type"] == "ho_so_ns":
            # Thư mục con dưới "8. HỒ SƠ NHÂN SỰ" là TÊN NGƯỜI ("Ngân", "Mai").
            # Tên file lại chung chung ("Sơ yếu lý lịch.pdf") nên ba nhân sự là
            # ba tài liệu trùng tên — nguồn trích dẫn không biết của ai, và
            # dòng danh tính nhúng vào embedding cũng không mang tên người.
            # Giữ lại thư mục con (đoạn sâu nhất KHÔNG phải nhãn) để learn_one
            # ghép vào tiêu đề: "Ngân — Sơ yếu lý lịch".
            for seg in parts[1:]:
                key = _norm(seg)
                if key not in cats and key not in subs:
                    labels["title_context"] = seg.strip()
        return labels, None

    return None, (f"thư mục '{parts[0]}' chưa có trong bản đồ nhãn "
                  f"(thêm ở web: Cài đặt AI → Bản đồ thư mục Drive)")


def existing(drive_id):
    """(doc_id, checksum, doc_type, access_level, client_id, department_id,
    matter_id, approved, label_verified, title, person_folder) của tài liệu đã
    học từ file Drive này, hoặc None. Cột mới nằm CUỐI để chỗ khác dùng
    row[0..6] không xê dịch."""
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT id, checksum, doc_type, access_level,
                                  client_id, department_id, matter_id,
                                  approved, label_verified, title, person_folder
                             FROM documents WHERE drive_file_id=%s""", (drive_id,))
            return cur.fetchone()


def existing_map(prefix: str) -> dict:
    """{danh tính: hàng như existing() trả về} cho MỌI tài liệu có danh tính bắt
    đầu bằng `prefix`, lấy trong MỘT truy vấn.

    Vì sao: bộ quét kho gọi existing() cho từng tệp. Đo trên máy chủ 16/09/2026
    là 6,9 ms mỗi lời gọi (một vòng đi-về tới PostgreSQL), nhân 42 nghìn tệp
    thành 288 giây — chiếm gần trọn một lượt quét, kể cả lượt không có gì để
    học. Nạp trước một lần tốn chưa tới một giây.

    Cột và thứ tự cột GIỮ ĐÚNG như existing(); không lọc `active` cũng giống
    existing(), để hai đường cho ra cùng một kết quả.
    """
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT drive_file_id, id, checksum, doc_type, access_level,
                                  client_id, department_id, matter_id,
                                  approved, label_verified, title, person_folder
                             FROM documents WHERE drive_file_id LIKE %s""",
                        (prefix + "%",))
            return {r[0]: r[1:] for r in cur.fetchall()}


def relabel(doc_id, labels, title=None):
    """Cập nhật NHÃN cho tài liệu mà không nạp lại nội dung (file không đổi, chỉ
    đổi khách/loại). Trigger sync_chunk_labels tự lan nhãn xuống các chunk.

    ``title``: tiêu đề hiển thị mới (vd hồ sơ nhân sự học trước khi tiêu đề
    mang tên người). Chỉ đổi phần hiển thị/nguồn trích dẫn — vector đã lưu giữ
    nguyên, muốn danh tính vào cả embedding thì học lại file."""
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""UPDATE documents SET doc_type=%s, access_level=%s, client_id=%s,
                           department_id=%s, matter_id=%s,
                           person_folder=%s,
                           title=coalesce(%s, title), updated_at=now() WHERE id=%s""",
                        (labels["doc_type"], labels["access_level"], labels["client_id"],
                         labels["department_id"], labels.get("matter_id"),
                         labels.get("title_context"), title, doc_id))
        db.audit(conn, None, "auto_relabel", "documents", doc_id,
                 {"labels": labels, **({"title": title} if title else {})})


def download(service, f, parts):
    from googleapiclient.http import MediaIoBaseDownload
    name, mime = f["name"], f["mimeType"]
    try:
        remote_size = int(f.get("size") or 0)
    except (TypeError, ValueError):
        remote_size = 0
    if remote_size > MAX_DOWNLOAD_BYTES:
        raise ExtractionError(
            "drive_file_too_large", f"File Drive lớn hơn giới hạn {MAX_DOWNLOAD_BYTES:,} byte.",
            "Tách file hoặc tăng DRIVE_MAX_DOWNLOAD_BYTES có kiểm soát.")
    if mime in EXPORT_MAP:
        emime, ext = EXPORT_MAP[mime]
        if not name.lower().endswith(ext):
            name += ext
        req = service.files().export_media(fileId=f["id"], mimeType=emime)
    else:
        if Path(name).suffix.lower() not in ALLOWED:
            return None
        req = service.files().get_media(fileId=f["id"])
    safe_parts = [safe_path_component(part) for part in parts]
    out_dir = DEST.joinpath(*safe_parts) if safe_parts else DEST
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / safe_path_component(name)
    buf = io.BytesIO()
    dl = MediaIoBaseDownload(buf, req)
    done = False
    while not done:
        _, done = dl.next_chunk()
        if buf.tell() > MAX_DOWNLOAD_BYTES:
            raise ExtractionError(
                "drive_file_too_large", f"File tải về vượt giới hạn {MAX_DOWNLOAD_BYTES:,} byte.",
                "Tách file hoặc tăng DRIVE_MAX_DOWNLOAD_BYTES có kiểm soát.")
    out.write_bytes(buf.getvalue())
    return out


def decide_approval(suffix: str, extraction_ok: bool, prev_approved: bool,
                    auto_approve: bool, approve_pdf: bool = False) -> bool:
    """Bản mới có được TỰ duyệt không.

    Chính sách 20/08/2026: **PDF luôn chờ người duyệt** — kể cả bật tự duyệt,
    kể cả bản cũ từng được duyệt. PDF của hãng toàn giấy scan (HĐLĐ, CCCD,
    bản án); OCR đọc sai một con số là sai cả căn cứ pháp lý, nên bắt buộc
    mắt người soát (và sửa nội dung nếu cần) trước khi bot được dùng. Các định
    dạng khác giữ nguyên nếp cũ: sạch + (tự duyệt bật hoặc kế thừa duyệt).

    approve_pdf: LỐI MỞ CÓ CHỦ Ý cho từng lượt chạy (AUTO_LEARN_APPROVE_PDF=1),
    dùng khi nạp một lô văn bản CÔNG KHAI lớn mà chủ dự án chấp nhận rủi ro OCR
    để khỏi phải bấm duyệt hàng trăm lần. Cố tình KHÔNG đặt được trong .env
    thường trực: nó phải là quyết định của một lượt chạy cụ thể, không được
    lặng lẽ thành mặc định của hệ thống. Vẫn đòi auto_approve bật cùng, để
    không ai bật nhầm một biến mà mở toang cả hai lớp.
    """
    if (suffix or "").lower() == ".pdf":
        return bool(approve_pdf and auto_approve)
    return (auto_approve or prev_approved) and extraction_ok


_TU_CAI_DAT = object()


def nguong_tu_duyet():
    """Ngưỡng tỉ lệ rác để TỰ DUYỆT (cài đặt `tu_duyet_nguong_rac`, admin đổi
    trên web). None = tắt chính sách mới, dùng decide_approval (chính sách cũ)."""
    raw = str(settings.get("tu_duyet_nguong_rac", "0.2") or "").strip().lower()
    if raw in ("", "off", "tat", "tắt", "cu", "cũ", "none"):
        return None
    try:
        v = float(raw)
    except ValueError:
        return 0.2
    return None if v < 0 else min(v, 1.0)


def quyet_dinh_duyet(text, suffix, extraction_ok, prev_approved, force_pending=False,
                     nguong=_TU_CAI_DAT):
    """→ (tự duyệt?, tỉ lệ rác, lý do).

    CHÍNH SÁCH 28/09/2026 (chủ dự án): tài liệu mới — nhân viên tải lên, thả
    vào kho hay CRM gửi sang — MẶC ĐỊNH TỰ DUYỆT; chỉ tài liệu đọc lỗi quá
    ngưỡng (tỉ lệ token rác > 20%, đo bằng app/chat_luong.ty_le_rac trên chính
    văn bản đã trích xuất) mới vào hàng chờ người duyệt. Thay cho chính sách
    20/08 "PDF luôn chờ duyệt": hàng chờ đã lên hàng nghìn tài liệu scan mà
    không ai duyệt nổi, trong khi số thật sự đọc hỏng chỉ vài phần trăm.

    Ngưỡng đổi được trên web; đặt 'off' là quay về chính sách cũ nguyên vẹn
    (AUTO_LEARN_AUTO_APPROVE + PDF chờ duyệt) — đường lùi không cần sửa mã.
    `force_pending` (tài liệu bộ quét web tải về) vẫn thắng mọi cấu hình.
    Văn bản rỗng không bao giờ tự duyệt (ty_le_rac('') = 1.0).
    """
    ty_le = ty_le_rac(text)
    if force_pending:
        return False, ty_le, "bat_buoc_duyet"
    if nguong is _TU_CAI_DAT:
        nguong = nguong_tu_duyet()
    if nguong is None:
        ok = decide_approval(suffix, extraction_ok, prev_approved, AUTO_APPROVE, APPROVE_PDF)
        if not ok and (suffix or "").lower() == ".pdf":
            return False, ty_le, "pdf_cho_duyet"
        return bool(ok), ty_le, "chinh_sach_cu"
    if ty_le <= nguong:
        return True, ty_le, f"rac_{ty_le:.0%}_duoi_nguong"
    return False, ty_le, f"rac_{ty_le:.0%}_qua_nguong"


def compose_title(stem: str, title_context=None) -> str:
    """Tiêu đề hiển thị: 'Ngân — Sơ yếu lý lịch' khi biết thư mục con tên người.

    Không ghép trùng: file người dùng đã tự đặt 'Ngân. KPI quý.xlsx' thì thôi.
    """
    ctx = (title_context or "").strip()
    if not ctx or _norm(ctx) in _norm(stem):
        return stem
    return f"{ctx} — {stem}"


def learn_one(path, labels, drive_id, drive_md5, replace_id=None, diagnostics=None,
              prev_approved=False, source_kind="drive", force_pending=False):
    """Học một file; ``diagnostics`` nhận method/warnings/lỗi mà không phá API bool cũ.

    ``prev_approved``: bản cũ của CHÍNH file này đã được duyệt và đang phục vụ
    trả lời. Truyền vào để bản thay thế kế thừa trạng thái duyệt (xem chú thích
    tại chỗ tính ``should_approve``).

    ``force_pending``: file này BẮT BUỘC chờ người duyệt, không cãi được bằng
    cấu hình nào. Dành cho tài liệu bộ quét web tải về (app/web_watch.py) —
    mọi thứ khác trong kho đều do nhân viên tự tay đặt vào, đây là loại đầu
    tiên không ai nhìn qua trước khi bot dùng để trả lời."""
    diagnostics = diagnostics if diagnostics is not None else {}
    try:
        extraction = extract_text_with_metadata(path)
    except ExtractionError as exc:
        diagnostics["error"] = exc.as_dict()
        print(f"     [BỎ QUA] [{exc.code}] {exc}")
        return False
    text = extraction.text
    diagnostics.update({
        "method": extraction.method,
        "status": extraction.status,
        "warnings": extraction.warnings,
        "metadata": extraction.metadata,
    })
    print(f"     Trích xuất bằng {extraction.method}; {len(text):,} ký tự.")
    for warning in extraction.warnings:
        print(f"     [CẢNH BÁO] {warning}")
    pieces = split_document_with_metadata(extraction, labels["doc_type"],
                                          ten_file=path.name)
    if not pieces:
        error = ExtractionError("no_chunks", "Không chia được nội dung thành đoạn.",
                                "Kiểm tra nội dung trích xuất trước khi học lại.")
        diagnostics["error"] = error.as_dict()
        print(f"     [BỎ QUA] [{error.code}] {error}")
        return False
    # Danh tính (tên tài liệu + loại + khách sở hữu) nhúng thẳng vào nội dung
    # được embedding — xem chú thích ở ingest.context_header. Tiêu đề mang cả
    # thư mục con tên người ("Ngân — Sơ yếu lý lịch") để ba hồ sơ trùng tên
    # file phân biệt được ở nguồn trích dẫn LẪN trong vector.
    title = compose_title(path.stem, labels.get("title_context"))
    pieces = apply_context_headers(pieces, title, labels["doc_type"],
                                   client_display_name(labels.get("client_id")))
    checksum = drive_md5 or hashlib.md5(text.encode()).hexdigest()
    # Tự duyệt hay chờ người duyệt — xem quyet_dinh_duyet (chính sách 28/09:
    # theo tỉ lệ rác của chính văn bản này; 'off' = chính sách cũ 20/08).
    # Bản cũ ĐÃ DUYỆT mà bản mới rơi lại hàng chờ thì caller báo to "tài liệu
    # đang dùng bị gỡ" (was_live) thay vì im lặng — bài học 19/08.
    should_approve, ty_le, ly_do_duyet = quyet_dinh_duyet(
        text, path.suffix, extraction.status == "ok", prev_approved, force_pending)
    diagnostics["approved"] = should_approve
    diagnostics["was_live"] = bool(prev_approved)
    diagnostics["ty_le_rac"] = round(ty_le, 4)
    diagnostics["ly_do_duyet"] = ly_do_duyet
    diagnostics["forced_review"] = ly_do_duyet in ("bat_buoc_duyet", "pdf_cho_duyet")
    vecs = embed([piece.content for piece in pieces])
    summary = "" if BO_TOM_TAT else summarize(text, title)
    # Danh tính văn bản pháp lý (số hiệu/loại/trích yếu/ngày) — bóc trượt trả
    # None, không warning, không chặn học. Quan hệ thay_thế/sửa_đổi ghi ở
    # van_ban.xu_ly_sau_hoc, khoá theo SỐ HIỆU nên sống qua vòng DELETE+INSERT
    # ngay bên dưới (documents.id đổi mỗi lần học lại là hành vi có sẵn).
    vb_meta = (van_ban.boc_metadata(text, ten_file=path.name)
               if labels["doc_type"] in ("law", "an_le", "ban_an") else {})
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            source_version = 1
            trang_thai_cu = None
            if replace_id:                       # file đã đổi → xoá bản cũ (chunks tự xoá theo)
                cur.execute("""SELECT coalesce(source_version,1)+1, trang_thai_hieu_luc
                                 FROM documents WHERE id=%s""", (replace_id,))
                version_row = cur.fetchone()
                source_version = version_row[0] if version_row else 1
                # Trạng thái hiệu lực do NGƯỜI DUYỆT đặt tay phải sống qua lượt
                # học lại: bản ghi cũ bị DELETE, bản mới mặc định 'chua_ro' —
                # không kế thừa thì mỗi lần ai đó sửa file là công xác minh
                # hiệu lực của luật sư bị xoá lặng lẽ (cùng loại bài học với
                # kế thừa trạng thái duyệt 19/08).
                if version_row and version_row[1] == "con_hieu_luc":
                    trang_thai_cu = version_row[1]
                cur.execute("DELETE FROM documents WHERE id=%s", (replace_id,))
            # Đường dẫn này đang bị một bản ghi ĐÃ GỠ (active=false) giữ: gỡ chỉ
            # tắt bản ghi chứ không nhả khoá duy nhất drive_file_id, nên thả /
            # tải lại đúng tệp vào đúng chỗ thì INSERT dưới đây hỏng
            # UniqueViolation — và bộ quét thử lại mãi vẫn hỏng (kiểm thử
            # 03/10/2026). Nhả khoá cho bản mới; bản cũ giữ dấu vết
            # "da_go:<id>:<khoá cũ>" để còn tra lịch sử.
            if drive_id:
                cur.execute("""UPDATE documents
                                  SET drive_file_id = 'da_go:' || id || ':' || drive_file_id
                                WHERE drive_file_id = %s AND NOT coalesce(active, true)""",
                            (drive_id,))
            cur.execute("""INSERT INTO documents
                (title, source_path, drive_file_id, checksum, doc_type, access_level,
                 client_id, department_id, matter_id, approved, label_verified, source_kind, summary,
                 extraction_status,extraction_error,source_version,person_folder,
                 so_hieu,loai_van_ban,trich_yeu,ngay_ban_hanh,ngay_hieu_luc,
                 trang_thai_hieu_luc, ty_le_rac)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                        coalesce(%s,'chua_ro'), %s) RETURNING id""",
                (title, str(path), drive_id, checksum,
                 labels["doc_type"], labels["access_level"],
                 labels["client_id"], labels["department_id"], labels.get("matter_id"),
                 should_approve, should_approve, source_kind, summary,
                 "warning" if extraction.warnings else "ready",
                 json.dumps(extraction.warnings, ensure_ascii=False) if extraction.warnings else None,
                 source_version, labels.get("title_context"),
                 vb_meta.get("so_hieu"), vb_meta.get("loai_van_ban"),
                 vb_meta.get("trich_yeu"), vb_meta.get("ngay_ban_hanh"),
                 vb_meta.get("ngay_hieu_luc"), trang_thai_cu, round(ty_le, 4)))
            doc_id = cur.fetchone()[0]
            n_qh, n_ha = van_ban.xu_ly_sau_hoc(cur, labels["doc_type"], text, vb_meta)
            if n_qh or n_ha:
                diagnostics["van_ban"] = {"quan_he": n_qh, "ha_hieu_luc": n_ha}
                print(f"     Văn bản: {n_qh} quan hệ, {n_ha} văn bản đổi trạng thái hiệu lực.")
            for idx, (piece, vec) in enumerate(zip(pieces, vecs)):
                cur.execute("""INSERT INTO chunks
                    (document_id, chunk_index, content, page_number, section_title, source_locator,
                     access_level, client_id, department_id, doc_type, embedding)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (doc_id, idx, piece.content, piece.page_number, piece.section_title,
                     piece.source_locator, labels["access_level"], labels["client_id"],
                     labels["department_id"], labels["doc_type"], json.dumps(vec)))
        db.audit(conn, None, "auto_learn", "documents", doc_id,
                 {"file": path.name, "chunks": len(pieces), "labels": labels,
                  "extraction": {"method": extraction.method,
                                 "status": extraction.status,
                                 "warnings": extraction.warnings,
                                 "metadata": extraction.metadata}})
    # CHỐT TỆP BIẾN MẤT (05/11/2026). Từ lúc đọc tệp tới lúc ghi mất vài giây tới vài
    # phút (embedding, OCR). Tệp bị đổi tên, gỡ hoặc XOÁ VĨNH VIỄN trong khoảng đó thì
    # lệnh INSERT trên đã hồi sinh tài liệu ở đường dẫn không còn tồn tại, mà bộ quét
    # không dọn bản ghi mất tệp nên bot trả lời bằng nó mãi. Phải kiểm SAU commit: tệp
    # còn lúc này thì lệnh xoá (xoá tệp trước, CSDL sau) sẽ thấy dòng vừa ghi; kiểm
    # trước commit là hở, dòng chưa commit thì lệnh xoá không thấy để xoá.
    if source_kind == "local" and not path.exists():
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM documents WHERE id=%s", (doc_id,))   # chunks tự xoá theo
            db.audit(conn, None, "auto_learn_bo_tep_bien_mat", "documents", doc_id,
                     {"file": path.name})
        diagnostics["tep_bien_mat"] = True
        print(f"     [BỎ] {path.name}: tệp không còn trong kho sau khi đọc — không giữ bản ghi.")
        return False
    state = "đã học" if should_approve else "vào hàng chờ duyệt"
    print(f"     [OK] document_id={doc_id}, {len(pieces)} đoạn — {state}.")
    return True


def _record_failure(drive_file_id, name, location, error, checksum=None):
    """Ghi/cập nhật một file KHÔNG HỌC ĐƯỢC để dashboard thấy được lâu dài.

    Lần quét sau, nếu file vẫn hỏng thì chỉ tăng `attempts` chứ không tạo dòng
    mới — admin cần biết "hỏng từ bao giờ, đã thử mấy lần", không cần một trang
    dài toàn dòng trùng nhau.

    `checksum` là md5 của tệp lúc hỏng. Bộ quét dùng nó để KHÔNG thử lại tệp y
    nguyên ở mọi lượt sau (16/09/2026): 65 tệp hỏng, phần lớn là PDF không có
    lớp chữ, chiếm hơn 5 phút mỗi lượt quét vì lần nào cũng chạy OCR rồi lại
    hỏng. Tệp được sửa (md5 đổi) vẫn được thử lại bình thường.
    """
    try:
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO ingest_failures
                         (drive_file_id,file_name,location,error_code,error_message,
                          hint,checksum)
                       VALUES (%s,%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (drive_file_id) DO UPDATE SET
                         file_name=EXCLUDED.file_name,
                         location=EXCLUDED.location,
                         error_code=EXCLUDED.error_code,
                         error_message=EXCLUDED.error_message,
                         hint=EXCLUDED.hint,
                         checksum=EXCLUDED.checksum,
                         attempts=ingest_failures.attempts+1,
                         last_seen_at=now(),
                         resolved_at=NULL""",
                    (drive_file_id, name, location, error.get("code") or "unknown",
                     error.get("message"), error.get("hint"), checksum))
    except Exception as exc:
        # Không để việc ghi báo cáo làm hỏng cả lần quét.
        print(f"     [CẢNH BÁO] không ghi được nhật ký lỗi học: {exc}")


def failed_fingerprints() -> dict:
    """{danh tính tệp: md5 lúc hỏng} của các tệp đang nằm trong danh sách
    không học được. Chỉ lấy dòng CÓ md5 — dòng cũ (trước 16/09/2026) chưa có
    md5 nên vẫn được thử lại một lần để ghi md5 vào, sau đó mới yên."""
    try:
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT drive_file_id, checksum FROM ingest_failures
                                WHERE resolved_at IS NULL AND checksum IS NOT NULL
                                  AND drive_file_id IS NOT NULL""")
                return {row[0]: row[1] for row in cur.fetchall()}
    except Exception as exc:
        # Thiếu cột (chưa migrate) hoặc CSDL trục trặc: coi như không nhớ gì,
        # bộ quét chạy y như trước — chậm nhưng đúng.
        print(f"     [CẢNH BÁO] không đọc được nhật ký lỗi học: {exc}")
        return {}


def _clear_failure(drive_file_id):
    """Đánh dấu đã xử lý khi file học được — thẻ trên dashboard tự biến mất."""
    if not drive_file_id:
        return
    try:
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                cur.execute("""UPDATE ingest_failures SET resolved_at=now()
                                WHERE drive_file_id=%s AND resolved_at IS NULL""",
                            (drive_file_id,))
    except Exception:
        pass


def _write_status(started_at, folder_id, counts, new_items, updated_items,
                  skipped_items, error_items, warning_items=None, finished=True):
    """Ghi tóm tắt lần quét gần nhất vào app_settings để dashboard đọc được.

    Đây chính là 'cơ chế nhận biết file đã học và file mới chưa học': admin
    không cần SSH vào máy chủ hay xem log, chỉ cần mở web là thấy lần quét gần
    nhất chạy khi nào, học được bao nhiêu, và — quan trọng nhất — file nào bị
    BỎ QUA kèm lý do cụ thể để sửa (đổi tên thư mục, tạo khách hàng, v.v.).
    """
    summary = {
        "folder_id": folder_id,
        "started_at": started_at.isoformat(),
        "finished_at": datetime.now(timezone.utc).isoformat() if finished else None,
        "finished": finished,
        "counts": counts,
        "new_items": new_items[-MAX_STATUS_ITEMS:],
        "updated_items": updated_items[-MAX_STATUS_ITEMS:],
        "skipped_items": skipped_items[-MAX_STATUS_ITEMS:],
        "error_items": error_items[-MAX_STATUS_ITEMS:],
        "warning_items": (warning_items or [])[-MAX_STATUS_ITEMS:],
    }
    try:
        settings.set_system("drive_sync_status", json.dumps(summary, ensure_ascii=False))
    except Exception as e:
        print(f"[CẢNH BÁO] Không ghi được trạng thái đồng bộ vào CSDL: {e}")


def run(dry_run=False):
    if not FOLDER_ID:
        print("[LỖI] Chưa đặt DRIVE_FOLDER_ID trong .env")
        sys.exit(1)
    # Kho đã chuyển về máy chủ (27/08/2026) thì tài liệu mang danh tính
    # 'local:…'. Chạy bộ quét Drive lúc này sẽ KHÔNG nhận ra chúng và học lại
    # toàn bộ thành bản ghi trùng. Muốn quay lại Drive thật thì đảo danh tính
    # trước: python -m app.local_learn --chuyen-doi --nguoc
    try:
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT count(*) FROM documents "
                            "WHERE drive_file_id LIKE 'local:%'")
                n_local = cur.fetchone()[0]
    except Exception:  # noqa: BLE001 — không chặn được thì thôi, đừng chết ở đây
        n_local = 0
    if n_local and not dry_run:
        print(f"[DỪNG] {n_local} tài liệu đang mang danh tính KHO TRÊN MÁY CHỦ.")
        print("       Quét Drive bây giờ sẽ học lại toàn bộ thành bản ghi TRÙNG.")
        print("       Muốn quay lại Drive:  python -m app.local_learn --chuyen-doi --nguoc")
        print("       Muốn dùng kho local:  python -m app.local_learn")
        sys.exit(1)
    started_at = datetime.now(timezone.utc)
    service = get_service()
    review_mode = "TỰ DUYỆT" if AUTO_APPROVE else "CHỜ NGƯỜI DUYỆT (mặc định an toàn)"
    if AUTO_APPROVE and APPROVE_PDF:
        review_mode = "TỰ DUYỆT — KỂ CẢ PDF (lối mở một lượt, OCR không qua mắt người)"
    print(f">> Chế độ nhập: {review_mode}")
    print(f">> Duyệt cây thư mục Drive {FOLDER_ID}...")
    items = walk(service, FOLDER_ID)
    print(f"   {len(items)} file.\n")

    n_new = n_upd = n_skip = n_unmapped = n_badext = 0
    new_items, updated_items, skipped_items, error_items, warning_items = [], [], [], [], []

    for f, parts in items:
        ext = Path(f["name"]).suffix.lower()
        loc = "/".join(parts) or "(gốc)"

        if f["mimeType"] not in EXPORT_MAP and ext not in ALLOWED:
            n_badext += 1
            reason = (f"định dạng '{ext or '(không có đuôi)'}' chưa hỗ trợ; "
                      "dùng PDF, DOCX, DOC, TXT, MD, XLSX hoặc CSV")
            print(f"   [BỎ QUA] {f['name']}  ← {loc}: {reason}")
            skipped_items.append({"name": f["name"], "location": loc,
                                  "reason": reason, "code": "unsupported_format"})
            continue

        labels, reason = resolve_labels(parts, create_missing_client=not dry_run)
        if labels is None:
            print(f"   [BỎ QUA] {f['name']}  ← {loc}: {reason}")
            n_unmapped += 1
            # Chỉ dòng "không xác định được nhãn" mới đáng để admin xem trên
            # dashboard — sai định dạng tệp thì không cần hành động gì.
            skipped_items.append({"name": f["name"], "location": loc, "reason": reason})
            continue

        row = existing(f["id"])
        remote_fingerprint = drive_fingerprint(f)
        if row and remote_fingerprint and row[1] == remote_fingerprint:
            # Nội dung không đổi. Nhưng nếu NHÃN đã khác (vd trước đây chưa gắn
            # được khách, giờ gắn được), thì cập nhật nhãn — không nạp lại nội dung.
            cur_labels = (row[2], row[3], row[4], row[5], row[6], row[10])
            new_labels = (labels["doc_type"], labels["access_level"], labels["client_id"],
                          labels["department_id"], labels.get("matter_id"),
                          labels.get("title_context"))
            # Tiêu đề kỳ vọng có thể đã đổi dù nội dung y nguyên — hồ sơ nhân
            # sự học từ trước khi tiêu đề mang tên người ("Sơ yếu lý lịch" →
            # "Ngân — Sơ yếu lý lịch"). Cập nhật để nguồn trích dẫn phân biệt
            # được ba hồ sơ trùng tên file của ba người.
            wanted_title = compose_title(Path(f["name"]).stem,
                                         labels.get("title_context"))
            new_title = wanted_title if row[9] != wanted_title else None
            if cur_labels != new_labels or new_title:
                if not dry_run:
                    relabel(row[0], labels, title=new_title)
                why = ("cập nhật nhãn (khách/loại)" if cur_labels != new_labels
                       else f"đổi tiêu đề → '{new_title}'")
                print(f"   [GẮN LẠI] {f['name']}  ← {loc}: {why}")
                updated_items.append({"name": f["name"], "location": loc,
                                      "doc_type": labels["doc_type"],
                                      "access_level": labels["access_level"]})
                n_upd += 1
            else:
                n_skip += 1
            continue

        tag = f"{labels['access_level']}/{labels['doc_type']}"
        if labels["client_id"]:
            tag += f"/client={labels['client_id']}"
        action = "CẬP NHẬT" if row else "MỚI"
        print(f"   [{action}] {f['name']}  ← {loc}  → {tag}")
        item_info = {"name": f["name"], "location": loc, "doc_type": labels["doc_type"],
                     "access_level": labels["access_level"]}
        if dry_run:
            (updated_items if row else new_items).append(item_info)
            if row:
                n_upd += 1
            else:
                n_new += 1
            continue

        try:
            p = download(service, f, parts)
            if not p:
                n_badext += 1
                skipped_items.append({"name": f["name"], "location": loc,
                                      "reason": "định dạng chưa hỗ trợ",
                                      "code": "unsupported_format"})
                continue
            extraction_info = {}
            was_live = bool(row and row[7] and row[8])
            if learn_one(p, labels, f["id"], remote_fingerprint,
                         replace_id=row[0] if row else None, diagnostics=extraction_info,
                         prev_approved=was_live):
                (updated_items if row else new_items).append(item_info)
                if extraction_info.get("warnings"):
                    requires_review = not extraction_info.get("approved", False)
                    if was_live and requires_review:
                        # Bản đã duyệt vừa bị thay bằng bản chờ duyệt — bot MẤT
                        # tài liệu này cho tới khi admin duyệt lại. Phải nói to,
                        # đừng để "tự nhiên mất" thêm lần nào nữa.
                        print(f"     [GỠ KHỎI KHO] {f['name']}: bản đã duyệt bị thay "
                              "bằng bản chờ duyệt (trích xuất có cảnh báo). Bot sẽ "
                              "không dùng tài liệu này cho tới khi duyệt lại — "
                              "vào Quản trị → Duyệt nhãn tài liệu.")
                    warning_items.append({
                        "name": f["name"], "location": loc,
                        "method": extraction_info.get("method"),
                        "warnings": extraction_info["warnings"],
                        "requires_review": requires_review,
                        "was_live": was_live,
                    })
                # Học được rồi thì gỡ khỏi danh sách lỗi cũ (nếu có).
                _clear_failure(f.get("id"))
                if row:
                    n_upd += 1
                else:
                    n_new += 1
            else:
                # learn_one bỏ qua vì không đọc được nội dung. Trước đây file này
                # biến mất không dấu vết — admin tưởng đã học. Giờ đưa vào danh
                # sách lỗi để thấy trên dashboard và biết đường xử lý.
                error = extraction_info.get("error") or {
                    "code": "extraction_failed", "message": "Không đọc được nội dung.",
                    "hint": "Kiểm tra định dạng file rồi học lại.",
                }
                error_items.append({
                    "name": f["name"], "location": loc,
                    "code": error.get("code"), "error": error.get("message"),
                    "hint": error.get("hint"), "preserved_existing": bool(row),
                })
                _record_failure(f.get("id"), f["name"], loc, error)
        except Exception as e:
            print(f"     [LỖI] {f['name']}: {e}")
            if isinstance(e, ExtractionError):
                detail = e.as_dict()
                error_items.append({"name": f["name"], "location": loc,
                                    "code": detail["code"], "error": detail["message"],
                                    "hint": detail["hint"], "preserved_existing": bool(row)})
            else:
                error_items.append({"name": f["name"], "location": loc,
                                    "code": "unexpected_error", "error": str(e)[:500],
                                    "hint": "Xem journal của hds-ai-learn để biết chi tiết.",
                                    "preserved_existing": bool(row)})

    n_ig = n_unmapped + n_badext
    print(f"\n{n_new} mới | {n_upd} cập nhật | {n_skip} không đổi | "
          f"{n_ig} bỏ qua | {len(error_items)} lỗi | {len(warning_items)} cảnh báo")
    if not dry_run and (n_new or n_upd):
        if AUTO_APPROVE:
            print("Đã học xong — file sạch dùng ngay; file có cảnh báo vẫn chờ duyệt. "
                  "Kiểm tra: /admin → Kho tài liệu đã học.")
        else:
            print("Đang chờ duyệt — mở /admin → Duyệt nhãn tài liệu.")

    if not dry_run:
        counts = {"scanned": len(items), "new": n_new, "updated": n_upd,
                  "unchanged": n_skip, "unmapped": n_unmapped, "bad_format": n_badext,
                  "errors": len(error_items), "warnings": len(warning_items),
                  "auto_approved": AUTO_APPROVE}
        _write_status(started_at, FOLDER_ID, counts, new_items, updated_items,
                     skipped_items, error_items, warning_items)


if __name__ == "__main__":
    run(dry_run="--dry-run" in sys.argv)
