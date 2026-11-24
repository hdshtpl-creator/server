#!/usr/bin/env bash
# sao-luu.sh — Sao lưu CSDL + kho tài liệu, có xoay vòng và thử phục hồi.
#
# Từ khi bỏ Google Drive (27/08/2026) kho trên máy chủ là BẢN GỐC DUY NHẤT;
# CSDL giữ vector, nhãn duyệt, hội thoại, nhật ký. Mất một trong hai là làm
# lại từ đầu. Script này KHÔNG cần root: chạy bằng user chạy backend (user
# đó trong nhóm docker nên pg_dump qua `docker exec` được).
#
#   bash deploy/sao-luu.sh --run            # sao lưu ngay (CSDL + kho)
#   bash deploy/sao-luu.sh --run --chi-db   # chỉ CSDL (nhanh, vài phút)
#   bash deploy/sao-luu.sh --restore-test   # phục hồi bản mới nhất vào CSDL TẠM rồi đếm, không đụng CSDL thật
#   bash deploy/sao-luu.sh --status         # bản gần nhất, dung lượng, lịch
#   bash deploy/sao-luu.sh --install-cron   # 02:30 hằng đêm (crontab của user, không cần root)
#   bash deploy/sao-luu.sh --remove-cron
#
# Nơi lưu: $HDS_BACKUP_DIR (đặt trong hds-ai/.env hoặc môi trường), mặc định
# $HOME/hds-backup. Đặt biến này trỏ sang ổ ngoài / ổ mạng khi có — bản sao
# nằm cùng ổ với bản gốc chỉ chống được xoá nhầm, không chống được hỏng ổ.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$(cd "$SCRIPT_DIR/../hds-ai" && pwd)"
ENV_FILE="$BACKEND_DIR/.env"
if [ -f "$ENV_FILE" ]; then
  # Chỉ lấy mấy khoá cần: không `source` cả file để một dòng lạ trong .env
  # không thành lệnh chạy.
  _env() { grep -E "^$1=" "$ENV_FILE" | tail -n1 | cut -d= -f2- | tr -d '"' || true; }
  DB_NAME="${DB_NAME:-$(_env DB_NAME)}"
  DB_USER="${DB_USER:-$(_env DB_USER)}"
  HDS_BACKUP_DIR="${HDS_BACKUP_DIR:-$(_env HDS_BACKUP_DIR)}"
  DATA_LIB="${DATA_LIB:-$(_env DATA_LIB)}"
  HDS_BACKUP_KEEP="${HDS_BACKUP_KEEP:-$(_env HDS_BACKUP_KEEP)}"
  DATA_DA_GO="${DATA_DA_GO:-$(_env DATA_DA_GO)}"
  DATA_PHIEN_BAN="${DATA_PHIEN_BAN:-$(_env DATA_PHIEN_BAN)}"
  DATA_PHIEN_BAN_KHO="${DATA_PHIEN_BAN_KHO:-$(_env DATA_PHIEN_BAN_KHO)}"
fi
# Đường dẫn tương đối trong .env (DATA_LIB=./data/raw) là tương đối với thư
# mục backend — cron chạy ở $HOME, không đổi thì "./data/raw" trỏ nhầm chỗ.
_tuyet_doi() { case "$1" in ""|/*) echo "$1" ;; *) echo "$BACKEND_DIR/${1#./}" ;; esac; }
DATA_LIB="$(_tuyet_doi "${DATA_LIB:-}")"
DATA_DA_GO="$(_tuyet_doi "${DATA_DA_GO:-}")"
DATA_PHIEN_BAN="$(_tuyet_doi "${DATA_PHIEN_BAN:-}")"
DATA_PHIEN_BAN_KHO="$(_tuyet_doi "${DATA_PHIEN_BAN_KHO:-}")"
DB_NAME="${DB_NAME:-hdsai}"
DB_USER="${DB_USER:-hds}"
CONTAINER="${PG_CONTAINER:-hds-postgres}"
BACKUP_DIR="${HDS_BACKUP_DIR:-$HOME/hds-backup}"
KHO_DIR="${DATA_LIB:-$BACKEND_DIR/data/raw}"
# Từ 29/09/2026 máy chủ là nơi giữ bản gốc DUY NHẤT (CRM chỉ là đầu cầu):
# bản đã gỡ và các phiên bản cũ cũng là dữ liệu gốc, phải sao lưu cùng.
DA_GO_DIR="${DATA_DA_GO:-$(dirname "$KHO_DIR")/_da_go}"
PHIEN_BAN_DIR="${DATA_PHIEN_BAN:-$(dirname "$KHO_DIR")/_phien_ban}"
# Bản cũ khi tải trùng tên từ web (app/phien_ban_kho.py, 15/11/2026).
PHIEN_BAN_KHO_DIR="${DATA_PHIEN_BAN_KHO:-$(dirname "$KHO_DIR")/_phien_ban_kho}"
# Số bản dump CSDL giữ lại. 01/10/2026 chủ dự án chốt 3 (mỗi bản ~11 GB, giữ 14
# là ~154 GB — ổ còn 162 GB thì giữa tháng đầy). Đổi bằng HDS_BACKUP_KEEP trong
# hds-ai/.env; lịch cron không nạp biến môi trường nên phải đọc từ .env.
GIU_BAN="${HDS_BACKUP_KEEP:-3}"
case "$GIU_BAN" in ""|*[!0-9]*|0) GIU_BAN=3 ;; esac
LOG="$BACKEND_DIR/data/sao_luu.log"      # lượt gần nhất (ghi đè)
HIST="$BACKEND_DIR/data/sao_luu_lich_su.log"  # một dòng mỗi lượt
# Trạng thái lượt gần nhất cho backend đọc (thẻ cảnh báo trên Tổng quan).
# Cron sao lưu từng chết từ 16/09 tới 29/09/2026 mà không ai biết vì --cron nuốt
# mọi lỗi; nay mỗi lượt --run/--cron ghi đè tệp này, kể cả khi thành công, để
# bên đọc phân biệt được "lỗi" với "lâu rồi không chạy" (so trường "luc").
TRANG_THAI="$BACKEND_DIR/data/sao_luu_trang_thai.json"
# Kho bản sao vơi quá ngưỡng này so với bản sao hiện có thì không rsync --delete.
NGUONG_VOI_PHAN_TRAM=50
CRON_MARK="sao-luu.sh' --cron"
CRON_LINE="30 2 * * * /usr/bin/env bash '$SCRIPT_DIR/sao-luu.sh' --cron  # hds-ai: sao luu CSDL + kho"

cron_cmd() { if [ "$(id -u)" = 0 ] && [ "$1" != root ]; then crontab -u "$1" "${@:2}"; else crontab "${@:2}"; fi; }
go_cron_line() { cron_cmd "$1" -l 2>/dev/null | grep -vF "$CRON_MARK" || true; }
ts() { date '+%Y-%m-%d %H:%M:%S'; }

ghi_trang_thai() {  # $1 = mã thoát, $2 = chế độ (run|cron)
  local tom_tat
  # Dòng lịch sử cuối, bỏ ký tự phá JSON (", \, ký tự điều khiển).
  tom_tat="$(tail -n1 "$HIST" 2>/dev/null | tr -d '"\\' | tr -d '\000-\037' || true)"
  mkdir -p "$(dirname "$TRANG_THAI")"
  printf '{"trang_thai": "%s", "rc": %d, "luc": "%s", "che_do": "%s", "nhat_ky": "%s", "tom_tat": "%s"}\n' \
    "$([ "$1" -eq 0 ] && echo ok || echo loi)" "$1" "$(date -Iseconds)" "$2" "$LOG" "$tom_tat" \
    > "$TRANG_THAI.tmp" && mv -f "$TRANG_THAI.tmp" "$TRANG_THAI"
}

# Đếm tệp thường dưới một thư mục (thư mục không có → 0).
dem_tep() { [ -d "$1" ] || { echo 0; return 0; }; find "$1" -type f 2>/dev/null | wc -l | tr -d ' '; }

# Bản sao nằm CÙNG Ổ với dữ liệu gốc thì hỏng ổ là mất cả hai (kiểm thử
# 02/10/2026, F-01: mặc định $HOME/hds-backup nằm ngay trên ổ chứa kho). So mã
# thiết bị (stat -c %d) của thư mục sao lưu với thư mục kho; thư mục chưa tạo
# thì lấy thư mục cha gần nhất đang có. Không xác định được thì im lặng —
# hàm chỉ để CẢNH BÁO, không bao giờ làm hỏng lượt sao lưu.
_thiet_bi() {  # in "<mã thiết bị> <tên thiết bị theo df>"
  local d="$1"
  while [ -n "$d" ] && [ ! -e "$d" ]; do d="$(dirname "$d")"; done
  [ -n "$d" ] || return 0
  printf '%s %s\n' "$(stat -c %d "$d" 2>/dev/null || echo '?')" \
    "$(df -P "$d" 2>/dev/null | awk 'NR==2{print $1}' || true)"
}
canh_bao_cung_o() {
  local a b
  a="$(_thiet_bi "$BACKUP_DIR")"
  b="$(_thiet_bi "$KHO_DIR")"
  [ -n "$a" ] && [ -n "$b" ] || return 0
  if [ "${a%% *}" != "?" ] && [ "${a%% *}" = "${b%% *}" ]; then
    echo "⚠ CẢNH BÁO: bản sao lưu đang nằm CÙNG Ổ với dữ liệu gốc (${b#* }) — hỏng ổ là mất cả hai. Gắn ổ ngoài rồi đặt HDS_BACKUP_DIR trong hds-ai/.env."
  fi
  return 0
}

sao_luu() {  # $1 = "db" | "all"
  mkdir -p "$BACKUP_DIR/db" "$BACKUP_DIR/kho" "$BACKEND_DIR/data"
  chmod 700 "$BACKUP_DIR" 2>/dev/null || true
  local start rc=0 dump size kho_msg=""
  start="$(date +%s)"
  dump="$BACKUP_DIR/db/${DB_NAME}-$(date +%Y%m%d-%H%M).dump"
  echo "[$(ts)] pg_dump $DB_NAME → $dump"
  # -Fc: định dạng nén của pg_restore (khôi phục từng bảng được, không phải
  # SQL thuần như bản hoc-lai-*.sh tạo ra).
  if docker exec "$CONTAINER" pg_dump -U "$DB_USER" -Fc "$DB_NAME" > "$dump.part"; then
    mv "$dump.part" "$dump"
    size="$(du -h "$dump" | cut -f1)"
    echo "[$(ts)] CSDL xong: $size"
  else
    rc=1; rm -f "$dump.part"
    echo "[$(ts)] LỖI pg_dump" >&2
  fi
  # Xoay vòng: giữ $GIU_BAN bản mới nhất. -d '\n': HDS_BACKUP_DIR trỏ ổ ngoài
  # có dấu cách trong tên ("/media/pc/My Passport") thì xargs mặc định cắt sai.
  ls -1t "$BACKUP_DIR"/db/*.dump 2>/dev/null | tail -n +$((GIU_BAN + 1)) | xargs -r -d '\n' rm -f
  # .env không nằm trong dump nhưng thiếu nó là không dựng lại được máy.
  [ -f "$ENV_FILE" ] && cp -p "$ENV_FILE" "$BACKUP_DIR/env.backup" && chmod 600 "$BACKUP_DIR/env.backup"
  if [ "$1" = "all" ]; then
    local n_nguon n_sao
    n_nguon="$(dem_tep "$KHO_DIR")"
    n_sao="$(dem_tep "$BACKUP_DIR/kho")"
    if [ -d "$KHO_DIR" ] && [ "$n_nguon" -eq 0 ]; then
      # Thư mục có mà rỗng = thường là ổ chưa gắn (điểm gắn trống). rsync
      # --delete lúc này xoá sạch bản sao kho — đúng lúc cần nó nhất.
      rc=1; kho_msg="kho NGUỒN RỖNG — không rsync"
      echo "[$(ts)] LỖI: $KHO_DIR không có tệp nào (ổ chưa gắn?). Không rsync để giữ bản sao ($n_sao tệp)." >&2
    elif [ -d "$KHO_DIR" ] && [ "$n_sao" -gt 0 ] \
         && [ $(( n_nguon * 100 )) -lt $(( n_sao * NGUONG_VOI_PHAN_TRAM )) ] \
         && [ "${HDS_BACKUP_CHO_PHEP_VOI:-}" != "1" ]; then
      # Kho vơi quá nửa so với bản sao: ổ gắn nhầm, thư mục bị đổi tên, hay xoá
      # nhầm hàng loạt — cả ba trường hợp bản sao là thứ duy nhất còn lại.
      rc=1; kho_msg="kho VƠI $n_nguon/$n_sao tệp — không rsync"
      echo "[$(ts)] LỖI: kho chỉ còn $n_nguon tệp, bản sao có $n_sao (< ${NGUONG_VOI_PHAN_TRAM}%). Không rsync --delete." >&2
      echo "[$(ts)] Nếu kho vơi là CÓ CHỦ Ý: HDS_BACKUP_CHO_PHEP_VOI=1 bash deploy/sao-luu.sh --run" >&2
    elif [ -d "$KHO_DIR" ]; then
      echo "[$(ts)] rsync kho $KHO_DIR ($n_nguon tệp) → $BACKUP_DIR/kho/ ($n_sao tệp)"
      # --delete để bản sao phản ánh đúng kho (file đã gỡ không sống mãi
      # trong bản sao); lỗi từng file (đang ghi dở) không làm hỏng cả lượt.
      if rsync -a --delete --exclude 'uploads/.tmp*' "$KHO_DIR/" "$BACKUP_DIR/kho/"; then
        kho_msg="kho $(du -sh "$BACKUP_DIR/kho" 2>/dev/null | cut -f1)"
      else
        rc=1; kho_msg="kho LỖI rsync"
      fi
      echo "[$(ts)] $kho_msg"
    else
      echo "[$(ts)] Không thấy thư mục kho $KHO_DIR — bỏ qua phần kho" >&2
      rc=1; kho_msg="kho không thấy"
    fi
    # Bản đã gỡ + phiên bản cũ: KHÔNG --delete — chỉ cộng dồn, một bản đã
    # vào bản sao thì không mất vì bên gốc bị dọn.
    local ten thu_muc
    for ten in _da_go _phien_ban _phien_ban_kho; do
      case "$ten" in
        _da_go) thu_muc="$DA_GO_DIR" ;;
        _phien_ban) thu_muc="$PHIEN_BAN_DIR" ;;
        *) thu_muc="$PHIEN_BAN_KHO_DIR" ;;
      esac
      [ -d "$thu_muc" ] || continue
      mkdir -p "$BACKUP_DIR/$ten"
      if rsync -a "$thu_muc/" "$BACKUP_DIR/$ten/"; then
        kho_msg="$kho_msg $ten $(du -sh "$BACKUP_DIR/$ten" 2>/dev/null | cut -f1)"
      else
        rc=1; kho_msg="$kho_msg $ten LỖI rsync"
      fi
    done
    echo "[$(ts)] $kho_msg"
  fi
  local giay=$(( $(date +%s) - start ))
  echo "$(date -d @"$start" '+%Y-%m-%d %H:%M:%S') → $(date '+%H:%M:%S') rc=$rc db=${size:-LỖI} ${kho_msg} (${giay}s) đích=$BACKUP_DIR" >> "$HIST"
  canh_bao_cung_o
  return "$rc"
}

restore_test() {
  local dump tmpdb n_doc n_chunk n_bang
  dump="$(ls -1t "$BACKUP_DIR"/db/*.dump 2>/dev/null | head -n1 || true)"
  [ -n "$dump" ] || { echo "Chưa có bản dump nào trong $BACKUP_DIR/db — chạy --run trước."; exit 1; }
  tmpdb="${DB_NAME}_kiemtra_$(date +%H%M%S)"
  echo "Phục hồi $(basename "$dump") vào CSDL tạm $tmpdb (CSDL thật không bị đụng)…"
  # Chết giữa chừng (Ctrl+C, mất SSH, pg_restore lỗi) vẫn phải dọn CSDL tạm:
  # mỗi bản phục hồi ~11 GB, sót vài lần là đầy ổ của chính CSDL thật.
  # shellcheck disable=SC2064  # cố ý mở rộng $tmpdb ngay lúc đặt trap
  trap "docker exec '$CONTAINER' psql -U '$DB_USER' -d postgres -qc 'DROP DATABASE IF EXISTS \"$tmpdb\"' >/dev/null 2>&1 || true" EXIT
  trap 'exit 130' INT TERM HUP
  docker exec "$CONTAINER" psql -U "$DB_USER" -d postgres -qc "CREATE DATABASE \"$tmpdb\"" >/dev/null
  # pg_restore trả mã khác 0 khi có cảnh báo vặt (role không tồn tại…) —
  # không dừng ở đó, đếm bảng để kết luận.
  docker exec -i "$CONTAINER" pg_restore -U "$DB_USER" -d "$tmpdb" --no-owner --no-privileges < "$dump" 2> "$BACKEND_DIR/data/sao_luu_restore.err" || true
  n_bang="$(docker exec "$CONTAINER" psql -U "$DB_USER" -d "$tmpdb" -At -c "select count(*) from information_schema.tables where table_schema='public'")"
  n_doc="$(docker exec "$CONTAINER" psql -U "$DB_USER" -d "$tmpdb" -At -c "select count(*) from documents" 2>/dev/null || echo 0)"
  n_chunk="$(docker exec "$CONTAINER" psql -U "$DB_USER" -d "$tmpdb" -At -c "select count(*) from chunks" 2>/dev/null || echo 0)"
  docker exec "$CONTAINER" psql -U "$DB_USER" -d postgres -qc "DROP DATABASE \"$tmpdb\"" >/dev/null
  trap - EXIT INT TERM HUP
  echo "Bản sao phục hồi được: $n_bang bảng, $n_doc tài liệu, $n_chunk đoạn."
  echo "$(ts) RESTORE-TEST $(basename "$dump"): $n_bang bảng, $n_doc tài liệu, $n_chunk đoạn" >> "$HIST"
  [ "${n_doc:-0}" -gt 0 ] && [ "${n_chunk:-0}" -gt 0 ] || { echo "✘ Bản sao KHÔNG dùng được (0 tài liệu/đoạn) — xem $BACKEND_DIR/data/sao_luu_restore.err"; exit 1; }
  echo "✓ Thử phục hồi ĐẠT."
}

case "${1:-}" in
  --run)
    kieu="all"; [ "${2:-}" = "--chi-db" ] && kieu="db"
    mkdir -p "$BACKEND_DIR/data"
    rc=0
    sao_luu "$kieu" 2>&1 | tee "$LOG" || rc=$?
    ghi_trang_thai "$rc" run
    exit "$rc"
    ;;
  --cron)
    export PATH="/usr/local/bin:/usr/bin:/bin:$PATH"
    exec 9>"/tmp/hds-ai-sao-luu.lock"
    flock -n 9 || exit 0
    mkdir -p "$BACKEND_DIR/data"
    # Không nuốt lỗi nữa (11/11/2026): mã thoát khác 0 để cron gửi thư / người
    # xem `journalctl` thấy, và tệp trạng thái để giao diện cảnh báo.
    rc=0
    sao_luu all > "$LOG" 2>&1 || rc=$?
    ghi_trang_thai "$rc" cron
    exit "$rc"
    ;;
  --restore-test)
    restore_test
    ;;
  --status)
    echo "Nơi lưu      : $BACKUP_DIR"
    echo "Bản CSDL     : $(ls -1t "$BACKUP_DIR"/db/*.dump 2>/dev/null | head -n1 || echo '(chưa có)')"
    echo "Dung lượng   : $(du -sh "$BACKUP_DIR" 2>/dev/null | cut -f1 || echo '?')"
    echo "Lịch cron    : $(crontab -l 2>/dev/null | grep -F "$CRON_MARK" || echo '(chưa đặt — chạy --install-cron)')"
    echo "Lượt gần nhất: $(tail -n1 "$HIST" 2>/dev/null || echo '(chưa chạy lượt nào)')"
    echo "Trạng thái   : $(cat "$TRANG_THAI" 2>/dev/null || echo '(chưa có — lượt --run/--cron đầu tiên sẽ ghi)')"
    canh_bao_cung_o
    ;;
  --install-cron)
    command -v crontab >/dev/null || { echo "Máy không có crontab."; exit 1; }
    command -v flock   >/dev/null || { echo "Thiếu flock (util-linux)."; exit 1; }
    me="$(id -un)"
    { go_cron_line "$me"; echo "$CRON_LINE"; } | cron_cmd "$me" -
    echo "✓ Đã đặt lịch sao lưu 02:30 hằng đêm (crontab của $me). Đích: $BACKUP_DIR"
    echo "  Kiểm tra : bash deploy/sao-luu.sh --status"
    echo "  Thử phục hồi : bash deploy/sao-luu.sh --restore-test"
    ;;
  --remove-cron)
    me="$(id -un)"; go_cron_line "$me" | cron_cmd "$me" -
    echo "✓ Đã gỡ lịch sao lưu."
    ;;
  *)
    sed -n '2,20p' "$0"; exit 1
    ;;
esac
