# HDS AI — hướng dẫn cho trợ lý lập trình

Trợ lý RAG pháp lý tiếng Việt nội bộ cho một công ty luật.
Kho GitHub có thể đang công khai: không ghi IP, đường dẫn khoá SSH, tên khách hay dữ liệu nhân sự vào tệp này hay bất kỳ tệp nào được commit.

## Bố cục
- `hds-ai/` backend FastAPI + Postgres/pgvector (RLS) + Ollama (Qwen 27B, embedding bge-m3). Nhánh gọi Claude/ChatGPT/Gemini qua API mặc định TẮT.
- `hds-ai-assistant/` frontend React + TS + Vite + Tailwind. `src/api.ts` chỉ khai kiểu; lời gọi HTTP nằm trong `src/api.js`.
- `deploy/` script vận hành máy chủ Ubuntu; `deploy/kiem-thu/` bộ kiểm thử nghiệm thu (nguồn ở `nguon/`, md/xlsx sinh ra từ đó).
- `data/` bị gitignore: tài liệu gửi đối tác, kết quả kiểm thử chạy thật, trang rà soát.

## Chạy và kiểm tra trên máy phát triển (Windows)
- Python: `D:\hds-venv\Scripts\python.exe` — lệnh `python` trơn là bản Store rỗng.
- Test backend: `cd hds-ai && D:\hds-venv\Scripts\python.exe -m unittest discover -s tests`. 12 lỗi ở `test_dkkd_extract` là do máy này thiếu Pillow; 3 skip do không có fcntl.
- Frontend: `npx tsc --noEmit`, `npm run build` trong `hds-ai-assistant/`. Xem giao diện không cần backend: chạy vite dev rồi `localStorage.hds_mock_mode=1` (chế độ giả lập chỉ có ở bản dev).
- Máy này không có Docker/Postgres.

## Đường mã lên máy chủ
- Máy phát triển → GitHub → máy chủ `git pull` → `sudo bash deploy/update.sh`. Trợ lý KHÔNG đẩy tệp, không scp, không `git apply` trên máy chủ; SSH chỉ để đọc.
- `update.sh` chạy unittest NGAY TRÊN PRODUCTION (với `HDS_TEST_KHONG_CSDL=1`, mọi kết nối CSDL hỏng ngay): test không được cần CSDL thật (mock `db.session`/`settings`) hay gọi mạng. Thử ở máy dev cùng điều kiện: đặt biến đó khi chạy test.
- Postgres chạy trong container `hds-postgres`; `psql` trên host luôn lỗi socket — đi qua `docker exec hds-postgres psql -U hds -d hdsai`.
- Thay đổi `hds-ai/sql/schema.sql` phải diễn tập trên một Postgres tạm trước khi deploy; DROP/CREATE POLICY phải nằm trong BEGIN…COMMIT.
- Không restart backend khi bộ kiểm thử đang chạy trên máy chủ.

## Quy ước mã
- Chú thích tiếng Việt, nói VÌ SAO, kèm ngày khi dẫn sự cố.
- Chốt quyền hỏng theo hướng ĐÓNG: lỗi đọc ma trận quyền, lỗi che tên khách, lỗi đếm hạn mức → chặn, không cho qua.
- Mọi đường mở/đọc tài liệu đi qua `rag.can_open_doc` / `rag.loc_theo_quyen_mo`; đường mở phiên `admin=True` bỏ qua RLS nên càng phải gọi.
- SQL psycopg: không viết dấu `%` trần trong câu có tham số; `%s IS NULL` cần ép kiểu.
- Kho tài liệu nằm trên đĩa máy chủ (Google Drive đã bỏ từ 27/08/2026); cột `drive_file_id` được tái dụng làm khoá vị trí (`local:<đường dẫn>`).
- Chỉ một bộ học kho chạy tại một thời điểm (khoá `/tmp/hds-ai-quet-kho.lock`).
- Prompt: đừng viết sẵn câu từ chối trong dấu nháy (model nhỏ chép nguyên văn); thêm cụm từ nhận diện ý định thì thử cả cách nói tự nhiên.
- Frontend: hộp xác nhận dùng `xacNhan()` thay `window.confirm`; chữ tối thiểu `text-xs`; nút hành động hiện thường trực, không ẩn chờ rê chuột.
- Văn bản pháp lý, số hiệu, điều khoản: đối chiếu với văn bản trong kho, không dựa trí nhớ; tiêu chí đổi theo luật mới ghi "chờ luật sư HDS xác nhận".
