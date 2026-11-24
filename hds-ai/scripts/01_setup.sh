#!/usr/bin/env bash
# 01_setup.sh — Cài môi trường & khởi động dịch vụ
set -e
cd "$(dirname "$0")/.."

echo "=== CÀI ĐẶT MÔI TRƯỜNG HDS AI ==="

echo ">> 1/5 Gói hệ thống (cần sudo)"
sudo apt-get update -qq
sudo apt-get install -y -qq python3-venv python3-pip tesseract-ocr tesseract-ocr-vie \
  poppler-utils libreoffice-writer postgresql-client curl jq

echo ">> 2/5 File cấu hình .env"
[ -f .env ] || { cp .env.example .env; echo "   Đã tạo .env — SỬA MẬT KHẨU trước khi chạy thật."; }
mkdir -p data/raw data/work logs backups credentials

echo ">> 3/5 Môi trường Python"
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
pip install -q --upgrade pip
# requirements.txt đi kèm repo là nguồn DUY NHẤT. Trước 11/11/2026 ở đây có danh
# sách dự phòng chép tay — thiếu anthropic, openpyxl, psycopg_pool, httpx và còn
# gói Google Drive đã bỏ; thiếu tệp thì dừng hẳn còn hơn cài một bộ lệch.
[ -f requirements.txt ] || { echo "   LỖI: thiếu requirements.txt — lấy lại mã nguồn đầy đủ (git)."; exit 1; }
echo "   Cài thư viện Python (1-2 phút)..."
pip install -q -r requirements.txt

echo ">> 4/5 PostgreSQL + pgvector"
docker compose up -d
for i in $(seq 1 30); do
  docker exec hds-postgres pg_isready -U hds -d hdsai >/dev/null 2>&1 && { echo "   CSDL sẵn sàng."; break; }
  sleep 2; [ "$i" = 30 ] && { echo "   LỖI: CSDL không lên"; exit 1; }
done

echo ">> 5/5 Kiểm tra Ollama"
if curl -s --max-time 3 http://localhost:11434/api/tags >/dev/null 2>&1; then
  # Tên model theo .env (vừa tạo từ .env.example nếu chưa có) — không viết cứng.
  for K in LLM_MODEL EMBED_MODEL; do
    M="$(grep -E "^$K=" .env 2>/dev/null | head -1 | cut -d= -f2- | tr -d "\"'")"
    [ -n "$M" ] || { echo "   CẢNH BÁO: .env chưa có $K"; continue; }
    ollama list 2>/dev/null | awk '{print $1}' | grep -qE "^${M}(:latest)?$" && echo "   Model $M OK" || echo "   THIẾU $M — ollama pull $M"
  done
else
  echo "   CẢNH BÁO: Ollama chưa chạy"
fi

echo ""
echo "=== XONG. Bước tiếp: ==="
echo "  1. nano .env                       # sửa mật khẩu"
echo "  2. bash scripts/10_init_db.sh      # nạp schema"
echo "  3. bash scripts/99_healthcheck.sh  # kiểm tra"
echo "  (Máy chủ thật: dùng deploy/setup.sh — xem deploy/README.md)"
