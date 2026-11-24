#!/usr/bin/env bash
# =====================================================================
# hoc-lai-tu-dau.sh — XOÁ mọi tài liệu đã học TỪ KHO rồi học lại từ kho
#
# Dùng khi nào: sau khi đổi cách tách đoạn (chia nhỏ hơn, tách theo Điều
# luật), hoặc khi nghi kho vector bị lỗi. Tệp GỐC trong kho trên máy chủ
# (DATA_LIB) KHÔNG bị đụng tới — script chỉ xoá bản đã học trong CSDL của
# những tài liệu có tệp trong kho (khoá local:…) rồi chạy bộ quét kho
# (app.local_learn) đọc lại. Từ 27/08/2026 kho không còn trên Google Drive.
#
# Tài liệu KHÔNG có tệp trong kho (tải qua chat/web, drive_file_id rỗng) được
# GIỮ NGUYÊN: không có gì để học lại chúng, xoá là mất hẳn.
#
# Chạy:  sudo bash deploy/hoc-lai-tu-dau.sh --toi-hieu-se-xoa-het
#        sudo bash deploy/hoc-lai-tu-dau.sh --chi-tra-dau   # chỉ trả con dấu duyệt
#
# THỜI GIAN: kho hơn 100 nghìn tài liệu — học lại mất NHIỀU NGÀY (mỗi đoạn
# phải tạo lại vector, bản scan phải OCR lại). id tài liệu đổi hết sau khi
# học lại. Chỉ chạy khi thật cần và đã báo trước cho người dùng.
# =====================================================================
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Theo vị trí script như các script khác. Mặc định cũ /opt/hds-ai là cây cũ:
# còn tồn tại trên máy là script thao tác nhầm cây (rà soát 11/11/2026).
BACKEND_DIR="${BACKEND_DIR:-$(cd "$SCRIPT_DIR/../hds-ai" && pwd)}"
ENV_FILE="$BACKEND_DIR/.env"

c_ok()   { printf '\033[32m  ✔ %s\033[0m\n' "$1"; }
c_bad()  { printf '\033[31m  ✘ %s\033[0m\n' "$1"; }
c_warn() { printf '\033[33m  ! %s\033[0m\n' "$1"; }
c_head() { printf '\n\033[1m%s\033[0m\n' "$1"; }

DONG_Y=0; CHI_TRA_DAU=0
for tham_so in "$@"; do
  case "$tham_so" in
    --toi-hieu-se-xoa-het) DONG_Y=1 ;;
    --chi-tra-dau) CHI_TRA_DAU=1 ;;
    *) c_bad "Tham số lạ: $tham_so"; sed -n '14,15p' "$0"; exit 1 ;;
  esac
done

[ -f "$ENV_FILE" ] || { c_bad "Không thấy $ENV_FILE — chạy trên máy chủ đã cài backend."; exit 1; }

# setup.sh dựng PostgreSQL trong container `hds-postgres`; psql trên host luôn
# lỗi socket. Ba hàm dưới là toàn bộ chỗ script này chạm vào CSDL.
PG_CONTAINER="${PG_CONTAINER:-hds-postgres}"
if command -v docker >/dev/null 2>&1 && docker ps --format '{{.Names}}' 2>/dev/null | grep -qx "$PG_CONTAINER"; then
  q()       { docker exec -i "$PG_CONTAINER" psql -U hds -d hdsai -tAX -c "$1" 2>/dev/null; }
  psql_in() { docker exec -i "$PG_CONTAINER" psql -U hds -d hdsai -v ON_ERROR_STOP=1; }
  dump_docs() { docker exec -i "$PG_CONTAINER" pg_dump -U hds -d hdsai -t documents -t chunks 2>/dev/null; }
else
  c_bad "Container '$PG_CONTAINER' không chạy — kiểm tra: docker ps"
  exit 1
fi

if [ "$(q 'SELECT 1')" != "1" ]; then
  c_bad "Không kết nối được PostgreSQL. Kiểm tra: docker ps | grep $PG_CONTAINER"
  exit 1
fi

# --- Trả con dấu duyệt -----------------------------------------------
# Chỉ trả cho tài liệu đọc SẠCH lần này. File nào lần này bị cảnh báo trích xuất
# (OCR mờ, bảng bị cắt) thì phải để người xem lại, dù trước đây đã duyệt — nội
# dung đã khác đi thì con dấu cũ không còn nói lên điều gì.
#
# Chỉ xoá khỏi relearn_approvals những dòng ĐÃ ghép được với một tài liệu (kể
# cả tài liệu đọc lỗi: quyết định "để người xem lại" đã có). Dòng còn lại là
# tài liệu chưa được học lại — bộ quét nhường khoá cho lượt cron, ổ chưa gắn…
# — giữ để lần --chi-tra-dau sau trả nốt. Bảng chỉ DROP khi đã trống.
tra_dau() {
  psql_in <<'SQL' || return 1
BEGIN;
-- Ghép theo danh tính nguồn, hoặc theo đường dẫn tệp nếu danh tính đã đổi
-- (đổi bộ học Drive ↔ local). Thiếu vế source_path là mất sạch con dấu duyệt
-- khi khoá hai bên khác không gian tên.
UPDATE documents d
   SET approved       = d.approved OR r.approved,
       label_verified = d.label_verified OR r.label_verified,
       updated_at     = now()
  FROM relearn_approvals r
 WHERE (d.drive_file_id = r.drive_file_id
        OR (r.source_path IS NOT NULL AND d.source_path = r.source_path))
   AND coalesce(d.extraction_status,'ready') = 'ready';
DELETE FROM relearn_approvals r
 USING documents d
 WHERE d.drive_file_id = r.drive_file_id
    OR (r.source_path IS NOT NULL AND d.source_path = r.source_path);
COMMIT;
SQL
  CON_LAI="$(q 'SELECT count(*) FROM relearn_approvals')"
  if [ "${CON_LAI:-x}" = "0" ]; then
    q 'DROP TABLE IF EXISTS relearn_approvals' >/dev/null
    c_ok "Đã trả hết con dấu duyệt."
  else
    c_warn "${CON_LAI:-?} con dấu duyệt CHƯA trả được: tài liệu tương ứng chưa được học lại."
    echo "     Bảng relearn_approvals vẫn giữ chúng. Khi bộ quét kho học xong, chạy:"
    echo "       sudo bash deploy/hoc-lai-tu-dau.sh --chi-tra-dau"
  fi
}

bang_dau_ton_tai() { [ "$(q "SELECT to_regclass('public.relearn_approvals') IS NOT NULL")" = "t" ]; }

if [ "$CHI_TRA_DAU" -eq 1 ]; then
  bang_dau_ton_tai || { c_bad "Không có bảng relearn_approvals — không có con dấu nào chờ trả."; exit 1; }
  c_head "Trả con dấu duyệt ($(q 'SELECT count(*) FROM relearn_approvals') dòng đang chờ)..."
  tra_dau || { c_bad "Trả dấu thất bại — bảng relearn_approvals giữ nguyên."; exit 1; }
  exit 0
fi

# Lần chạy trước chết giữa chừng thì bảng con dấu còn đó và CÓ DÒNG. Trước
# 11/11/2026 script DROP nó ngay đầu lượt — đúng thứ thông báo lỗi của chính nó
# bảo người vận hành "chạy lại script này để trả con dấu" — mất trắng.
if bang_dau_ton_tai; then
  CON_DAU="$(q 'SELECT count(*) FROM relearn_approvals')"
  if [ "${CON_DAU:-x}" != "0" ]; then
    c_bad "Bảng relearn_approvals còn ${CON_DAU:-?} con dấu duyệt của lần học lại trước (chưa trả)."
    echo "     Học lại tiếp từ đầu sẽ xoá chúng. Trả dấu trước:"
    echo "       sudo bash deploy/hoc-lai-tu-dau.sh --chi-tra-dau"
    exit 1
  fi
fi

# --- Cho xem sẽ mất gì TRƯỚC khi hỏi ---------------------------------
# Con dấu duyệt được nhớ theo drive_file_id. Tài liệu còn mang danh tính Drive
# cũ thì khoá không khớp với bộ quét thư mục và TOÀN BỘ con dấu mất — cả kho
# rơi về hàng chờ duyệt (rà soát 27/08/2026).
DRIVE_KEYS="$(q "SELECT count(*) FROM documents WHERE drive_file_id IS NOT NULL AND drive_file_id NOT LIKE 'local:%'")"
if [ "${DRIVE_KEYS:-0}" != "0" ]; then
  c_bad "$DRIVE_KEYS tài liệu vẫn mang danh tính Drive — con dấu duyệt sẽ KHÔNG trả lại được."
  echo "     Chạy trước:  cd $BACKEND_DIR && .venv/bin/python -m app.local_learn --chuyen-doi"
  exit 1
fi

N_KHO="$(q "SELECT count(*) FROM documents WHERE drive_file_id LIKE 'local:%'")"
N_DOAN="$(q "SELECT count(*) FROM chunks c JOIN documents d ON d.id=c.document_id WHERE d.drive_file_id LIKE 'local:%'")"
N_KHONG_NGUON="$(q "SELECT count(*) FROM documents WHERE drive_file_id IS NULL")"
N_BAN_NHAP="$(q "SELECT count(DISTINCT s.draft_id) FROM document_draft_sources s JOIN documents d ON d.id=s.document_id WHERE d.drive_file_id LIKE 'local:%'" || true)"
N_THAM_CHIEU="$(q "SELECT (SELECT count(*) FROM employees e JOIN documents d ON d.id=e.source_document_id WHERE d.drive_file_id LIKE 'local:%') + (SELECT count(*) FROM employment_contracts e JOIN documents d ON d.id=e.source_document_id WHERE d.drive_file_id LIKE 'local:%')" || true)"
# Ước tính thô theo số đoạn phải tạo lại vector. Đổi bằng biến môi trường
# HOC_LAI_DOAN_MOI_GIAY khi đã đo được tốc độ thật trên máy (kiem-tra-toc-do.sh).
TOC_DO="${HOC_LAI_DOAN_MOI_GIAY:-20}"
case "$TOC_DO" in ''|*[!0-9]*|0) TOC_DO=20 ;; esac
GIO=$(( ${N_DOAN:-0} / TOC_DO / 3600 ))

c_head "Sắp xoá khỏi CSDL (tệp gốc trong kho KHÔNG bị đụng tới):"
echo "  Tài liệu có tệp trong kho : ${N_KHO:-?}"
echo "  Đoạn đã vector của chúng  : ${N_DOAN:-?}"
echo "  Ước tính học lại          : ~${GIO} giờ (giả định ${TOC_DO} đoạn/giây, chưa tính OCR bản scan)"
echo "  id tài liệu sẽ ĐỔI HẾT. Đang trỏ theo id và sẽ đứt:"
echo "    · ${N_BAN_NHAP:-?} bản nháp mất nguồn đã chọn (document_draft_sources xoá theo)"
echo "    · ${N_THAM_CHIEU:-?} hồ sơ nhân sự/HĐLĐ mất liên kết tài liệu gốc"
echo "    · liên kết hội thoại → tài liệu đã đưa vào kho (messages.promoted_doc_id)"
echo "    · phiên bản cũ ghi trong document_versions của các tài liệu này"

c_head "KHÔNG bị xoá:"
echo "  · ${N_KHONG_NGUON:-?} tài liệu KHÔNG có tệp trong kho (tải qua chat/web) — giữ nguyên, kể cả id"
echo "  · Toàn bộ tệp gốc trong kho trên máy chủ"
echo "  · Ánh xạ tài liệu HDS Work/CRM (tich_hop_tai_lieu khoá theo đường dẫn kho, không theo id)"
echo "  · Lịch sử hội thoại, ghi chú, khách hàng, vụ việc, nhân sự, tài khoản người dùng"
echo "  · Trạng thái đã duyệt: script ghi nhớ rồi trả lại sau khi học xong."

c_head "Trong lúc chạy:"
echo "  Bot TẠM THỜI không tra cứu được các tài liệu này cho tới khi học xong."

if [ "$DONG_Y" -ne 1 ]; then
  echo
  c_bad "Chưa có cờ xác nhận. Đọc kỹ phần trên rồi chạy lại với:"
  echo "       sudo bash deploy/hoc-lai-tu-dau.sh --toi-hieu-se-xoa-het"
  exit 1
fi

printf '\n\033[1;33mGõ đúng số tài liệu sẽ xoá (%s) rồi Enter để tiếp tục (Enter suông = huỷ): \033[0m' "${N_KHO:-?}"
read -r CONFIRM </dev/tty
if [ -z "${N_KHO:-}" ] || [ "$CONFIRM" != "$N_KHO" ]; then
  echo "Đã huỷ, không thay đổi gì."
  exit 0
fi

# --- Sao lưu trước khi xoá -------------------------------------------
# Xoá xong mới phát hiện sai thì không còn đường lùi. Bản sao này chỉ chứa hai
# bảng, đủ để khôi phục nếu lần học lại gặp sự cố.
# /var/backups là thư mục hệ thống: user thường TẠO được (nó có sẵn) nhưng GHI
# thì không. Kiểm tra quyền ghi thật, đừng tin mỗi mkdir — nếu không, script đi
# tới bước ghi rồi mới chết vì Permission denied (gặp thật 21/08/2026).
BACKUP_DIR="/var/backups"
mkdir -p "$BACKUP_DIR" 2>/dev/null
[ -w "$BACKUP_DIR" ] || BACKUP_DIR="$HOME"
BACKUP="$BACKUP_DIR/hds-ai-tailieu-$(date +%Y%m%d-%H%M%S).sql.gz"
c_head "Sao lưu trước khi xoá → $BACKUP"
if dump_docs | gzip > "$BACKUP" && [ -s "$BACKUP" ]; then
  c_ok "Đã sao lưu ($(du -h "$BACKUP" | cut -f1))."
else
  c_bad "Sao lưu THẤT BẠI. Dừng lại để bạn không mất dữ liệu không phục hồi được."
  rm -f "$BACKUP"
  exit 1
fi

# --- Giữ lại quyết định duyệt của con người ---------------------------
# Học lại đưa MỌI tài liệu vào hàng chờ duyệt (AUTO_LEARN_AUTO_APPROVE mặc định
# tắt). Không giữ gì thì sau khi chạy xong bot mất sạch tài liệu dùng được, và
# người ta phải ngồi duyệt tay lại từng file — trong khi chính họ đã duyệt
# những file đó rồi, từ cùng thư mục, cùng nhãn.
#
# Nhãn bám theo cấu trúc thư mục nên học lại cho ra nhãn y hệt; thứ duy nhất
# đáng giữ là con dấu "đã có người xem và đồng ý". Ghi ra bảng thật (không phải
# temp) vì nó phải sống qua nhiều phiên psql và cả lượt chạy python ở giữa.
# Ghi nhớ + xoá trong MỘT giao dịch: hỏng giữa chừng thì quay về nguyên trạng.
# Không còn DROP relearn_approvals ở đây: đã kiểm ở trên là bảng không có hoặc
# trống (bảng trống còn sót thì xoá cho CREATE chạy được).
c_head "Ghi nhớ trạng thái duyệt rồi xoá bản đã học..."
psql_in <<'SQL'
BEGIN;
DO $$
BEGIN
  IF to_regclass('public.relearn_approvals') IS NOT NULL THEN
    IF EXISTS (SELECT 1 FROM relearn_approvals) THEN
      RAISE EXCEPTION 'relearn_approvals con dong — chay --chi-tra-dau truoc';
    END IF;
    DROP TABLE relearn_approvals;
  END IF;
END $$;
CREATE TABLE relearn_approvals AS
  SELECT drive_file_id, source_path, approved, label_verified
    FROM documents
   WHERE drive_file_id LIKE 'local:%' AND (approved OR label_verified);
-- messages.promoted_doc_id không có ON DELETE nên phải gỡ tham chiếu trước,
-- nếu không lệnh DELETE sẽ bị khoá ngoại chặn lại.
UPDATE messages SET promoted_doc_id = NULL
 WHERE promoted_doc_id IN (SELECT id FROM documents WHERE drive_file_id LIKE 'local:%');
-- chunks/document_versions/document_draft_sources đi theo ON DELETE CASCADE.
DELETE FROM documents WHERE drive_file_id LIKE 'local:%';
-- Lịch sử lỗi học cũng phải dọn: file hỏng sẽ được ghi lại ở lần quét tới,
-- giữ bản cũ chỉ làm dashboard hiện lỗi của lần học trước.
DO $$
BEGIN
  IF to_regclass('public.ingest_failures') IS NOT NULL THEN
    DELETE FROM ingest_failures;
  END IF;
END $$;
COMMIT;
SQL
if [ $? -ne 0 ]; then
  c_bad "Xoá thất bại — CSDL giữ nguyên như cũ. Xem lỗi ở trên."
  echo "Bản sao lưu vẫn còn tại: $BACKUP"
  exit 1
fi
KEPT="$(q 'SELECT count(*) FROM relearn_approvals')"
c_ok "Đã xoá ${N_KHO} tài liệu đã học (ghi nhớ ${KEPT:-0} con dấu duyệt)."

# --- Học lại ------------------------------------------------------------
LEARNER="app.local_learn"
c_head "Bắt đầu học lại từ kho trên máy chủ (có thể mất nhiều ngày)..."
echo "Theo dõi tiến độ ở cửa sổ này, hoặc mở Quản trị → Kho tài liệu đã học."
echo

# Bộ học chết giữa chừng thì KHÔNG trả dấu: bảng relearn_approvals giữ nguyên
# để chạy --chi-tra-dau sau.
cd "$BACKEND_DIR" || { c_bad "Không vào được $BACKEND_DIR."; exit 1; }
if ! "$BACKEND_DIR/.venv/bin/python" -m "$LEARNER"; then
  c_bad "Bộ học $LEARNER DỪNG GIỮA CHỪNG — kho vừa bị xoá và CHƯA học lại hết."
  echo "  Con dấu duyệt (${KEPT:-0}) VẪN GIỮ trong bảng relearn_approvals."
  echo "  Sửa nguyên nhân (thường là thư mục kho chưa mount / sai DATA_LIB), rồi chạy:"
  echo "    cd $BACKEND_DIR && .venv/bin/python -m $LEARNER"
  echo "  sau đó trả con dấu duyệt:  sudo bash deploy/hoc-lai-tu-dau.sh --chi-tra-dau"
  echo "  hoặc phục hồi: $BACKUP"
  exit 1
fi

# Học xong mà kho vẫn trống = bộ học chạy nhưng không thấy tệp nào (ổ chưa
# mount) hoặc nhường khoá cho lượt quét khác.
LEARNED="$(q "SELECT count(*) FROM documents WHERE drive_file_id LIKE 'local:%'")"
if [ "${LEARNED:-0}" = "0" ] && [ "${KEPT:-0}" != "0" ]; then
  c_bad "Học xong nhưng kho TRỐNG (0 tài liệu) trong khi trước đó có ${KEPT} tài liệu đã duyệt."
  echo "  Thư mục kho chưa mount, hoặc bộ quét khác đang giữ khoá. Con dấu duyệt vẫn giữ."
  echo "  Kiểm tra rồi chạy lại bộ học, sau đó:  sudo bash deploy/hoc-lai-tu-dau.sh --chi-tra-dau"
  echo "  hoặc phục hồi: $BACKUP"
  exit 1
fi

c_head "Trả lại trạng thái duyệt cho tài liệu đã được duyệt trước đây..."
tra_dau || c_bad "Trả dấu thất bại — bảng relearn_approvals giữ nguyên; chạy lại --chi-tra-dau."

USABLE="$(q "SELECT count(*) FROM documents WHERE approved AND label_verified AND coalesce(active,true) AND coalesce(extraction_status,'ready')='ready'")"
PENDING="$(q "SELECT count(*) FROM documents WHERE NOT (approved AND label_verified)")"
c_ok "Bot dùng được ${USABLE:-0} tài liệu."
[ "${PENDING:-0}" != "0" ] && c_warn "${PENDING} tài liệu đang chờ duyệt — mở Quản trị → Duyệt nhãn tài liệu."

c_head "Xong. Kiểm tra lại kho:"
echo "  bash deploy/kiem-tra-vector.sh"
echo
echo "Bản sao lưu kho cũ vẫn giữ tại: $BACKUP"
echo "Chạy tốt vài ngày rồi hãy xoá bản sao đó."
