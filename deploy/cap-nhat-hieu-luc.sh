#!/usr/bin/env bash
# Do trang thai hieu luc tu vbpl.vn (tep TSV, mac dinh /home/pc/vbpl_hieu_luc.tsv,
# doi bang bien HDS_TSV_HIEU_LUC) vao cot trang_thai_hieu_luc — cron moi gio.
#
# Chu du an chot 17/09/2026: lay vbpl.vn lam chuan. NHUNG (05/10/2026): tep tsv
# cua dot tai ve KHONG CO gia tri "het_hieu_luc" nao (55.485 con_hieu_luc, 4.985
# het_hieu_luc_mot_phan, 2.088 chua_ro) — luc tai da doc sai cot trang thai, nen
# van ban da chet (Luat Dat dai 2013…) bi ghi "con hieu luc" lai moi gio.
# Tu 05/10/2026: tep tsv KHONG duoc de len 'het_hieu_luc' — nhan nay chi do bo
# boc quan he dat (cau "… het hieu luc ke tu …" / "thay the" trong chinh van ban
# thay the dang nam trong kho, xem app/backfill_hieu_luc.py).
#
# Cron PHAI tro thang ban trong repo (git pull la cap nhat theo). Truoc
# 11/11/2026 cron chay ban chep tay ~/cap-nhat-hieu-luc.sh nam ngoai repo — sua
# trong repo khong bao gio toi may chu. Dong crontab cua user pc:
#   7 * * * * /usr/bin/env bash /home/pc/hds-ai-full/deploy/cap-nhat-hieu-luc.sh >> /home/pc/cap-nhat-hieu-luc.log 2>&1
# Chay lai duoc nhieu lan: chi dong vao dong nao dang khac gia tri chuan.
# -e/pipefail: psql loi (container tat, COPY hong) phai thoat ma khac 0 de cron
# ghi lai, khong lang le nhu truoc.
set -euo pipefail
# Tu 09/12/2026 trang thai hieu luc nhap tu tep "Xuat Excel" cua vbpl.vn tai len
# tren web (app/ban_tin_van_ban.py). Da nhap Excel it nhat mot lan thi tep TSV
# cu (tai thang 9) KHONG duoc de len du lieu moi hon moi gio nua — dung tai day.
if docker exec hds-postgres psql -U hds -d hdsai -tAc      "SELECT 1 FROM app_settings WHERE key='vbpl_excel_lan_cuoi'" 2>/dev/null | grep -q 1; then
  echo "$(date '+%F %T') da chuyen sang nhap Excel vbpl tren web - bo qua tep TSV cu"
  exit 0
fi
TSV="${HDS_TSV_HIEU_LUC:-/home/pc/vbpl_hieu_luc.tsv}"
[ -s "$TSV" ] || { echo "thieu $TSV"; exit 1; }
{
  echo "CREATE TEMP TABLE t(khoa text, tt text);"
  echo "COPY t FROM STDIN;"
  cat "$TSV"
  echo "\."
  cat <<"S'L"
CREATE INDEX ON t(khoa);
UPDATE documents d
   SET trang_thai_hieu_luc = t.tt, updated_at = now()
  FROM t
 WHERE regexp_replace(regexp_replace(d.source_path, '^.*/', ''), '\.[^.]*$', '') = t.khoa
   AND d.source_path LIKE '%/1. VĂN BẢN PHÁP LUẬT/%'
   AND coalesce(d.active, true)
   AND coalesce(d.trang_thai_hieu_luc, 'chua_ro') <> 'het_hieu_luc'
   AND coalesce(d.trang_thai_hieu_luc, 'chua_ro') IS DISTINCT FROM t.tt;
S'L
echo "\echo $(date '+%F %T')"
} | docker exec -i hds-postgres psql -U hds -d hdsai -v ON_ERROR_STOP=1
