# HDS AI — Bộ mã đầy đủ (Lớp 1 + Lớp 2)

Trợ lý AI local cho công ty luật: phân quyền theo BỘ PHẬN, hồ sơ khách 360°,
vụ việc (matter), tự học, 2 chế độ file, hạn mức khách, sẵn nền mở API.

---

## Chạy nhanh — theo thứ tự

> **Cài đặt / vận hành máy chủ: xem [`../deploy/README.md`](../deploy/README.md) và sổ tay IT
> [`../deploy/HUONG_DAN_IT.md`](../deploy/HUONG_DAN_IT.md)** — một lệnh `sudo bash deploy/setup.sh`
> dựng trọn gói, cập nhật bằng `sudo bash deploy/update.sh`. Phần dưới đây chỉ là cách chạy backend
> thủ công trên máy phát triển.

```bash
cd hds-ai
bash scripts/00_preflight.sh      # kiểm tra máy (chỉ đọc)
bash scripts/01_setup.sh          # cài môi trường + PostgreSQL
nano .env                         # BẮT BUỘC đổi JWT_SECRET + mật khẩu CSDL (xem lưu ý dưới)
bash scripts/10_init_db.sh        # nạp schema + RLS + bộ phận + ma trận quyền + một tài khoản admin
bash scripts/99_healthcheck.sh    # kiểm tra

python -m tests.test_security     # ⚠️ BẮT BUỘC — test cô lập khách + phòng
```

> **⚠️ Không còn "để mặc định lần đầu".** Mã đã siết bảo mật: `app/auth.py` từ chối
> khởi động nếu `JWT_SECRET` trống, dưới 32 ký tự, hoặc còn là chuỗi mẫu; `app/db.py`
> và `docker-compose.yml` từ chối nếu thiếu mật khẩu CSDL. Sinh khoá mạnh:
> ```bash
> sed -i "s/^JWT_SECRET=.*/JWT_SECRET=$(openssl rand -hex 32)/" .env
> sed -i "s/^DB_PASSWORD=.*/DB_PASSWORD=$(openssl rand -hex 24)/" .env
> sed -i "s/^APP_DB_PASSWORD=.*/APP_DB_PASSWORD=$(openssl rand -hex 24)/" .env
> ```
> Làm việc này **trước** `01_setup.sh` (lần đầu). Nếu CSDL đã tạo bằng mật khẩu cũ,
> đừng đổi `DB_PASSWORD`/`APP_DB_PASSWORD` thủ công — hãy để `deploy/setup.sh` lo,
> nó tự đồng bộ vai `hds_app` cho khớp.

Chạy máy chủ:

```bash
source .venv/bin/activate
uvicorn app.api:app --host 0.0.0.0 --port 8000
# Giao diện quản trị là frontend React (../hds-ai-assistant), không còn trang HTML /admin.
# http://localhost:8000/docs    (thử API — chỉ khi đặt API_DOCS=1)
```

---

## Phân quyền — 6 vai nội bộ + 3 gói khách

| Vai | Mức RLS | Thấy gì |
|---|---|---|
| admin | internal + banqt | Quản trị kỹ thuật, thấy tất cả |
| ban_qt | internal + banqt | Thấy TẤT CẢ (Ban Quản trị: GĐ, Phó GĐ) |
| truong_bph | internal + phòng | Nội bộ + hồ sơ khách phòng mình |
| chuyen_vien | internal + phòng | Khách phòng mình, lọc theo loại tài liệu |
| tro_ly | internal + phòng | Nội bộ chung, KHÔNG hồ sơ khách |
| client_free/plus/pro | client | Chỉ hồ sơ của mình + hạn mức câu hỏi/tháng |

**Một người nhiều phòng:** gán qua bảng `user_departments` (Ngân, Nhi thuộc nhiều phòng).

**Quyền duyệt** là quyền riêng (`can_review`), admin cấp từng người — không phải cứ trưởng phòng là có.

**Cô lập dữ liệu** khóa ở tầng CSDL bằng RLS (`app.role`, `app.dept_ids`, `app.is_banqt`).
Khách A không thấy khách B; phòng 1 không thấy hồ sơ khách phòng 2. Dù code lỗi, CSDL vẫn chặn.

---

## Cách B — hiện tên che / khóa mở

Endpoint `/documents/browse` cho mọi nhân viên: thấy được có tài liệu tồn tại, nhưng
hồ sơ khách ngoài phòng bị CHE TÊN thành `[Hồ sơ KH - Phòng X] 🔒 chưa có quyền xem`
và không mở/tải được. Tài liệu nội bộ chung (luật, mẫu) hiện tên đầy đủ.

Ma trận quyền chi tiết (ai mở được loại nào) nằm ở bảng `access_rules` — đổi quyền chỉ
sửa dữ liệu, không sửa code. Nạp sẵn theo bảng nhân sự HDS trong `app/seed_departments.py`.

---

## Hồ sơ khách 360° (như thư ký vụ việc)

`GET /clients/{id}/360` trả về, gom theo khách:
- Tóm tắt lịch sử dịch vụ, vấn đề nổi bật, cảnh báo, gợi ý (admin train qua `/clients/{id}/profile`)
- Danh sách vụ việc (matters) và trạng thái
- Toàn bộ giấy tờ đã có — tải về được

Chỉ Ban QT hoặc người cùng phòng khách mới xem được. Xem ở tab "Hồ sơ khách 360°" trong dashboard.

---

## Vụ việc (matter)

Mỗi tài liệu/hồ sơ gắn vào một vụ việc của khách (bảng `matters`). Đây là nền cho
hồ sơ 360° và cho Lớp 3 sau này (thời hiệu, timeline, án lệ).

---

## Hai chế độ file & tự học

- **Đính kèm trong chat (dùng xong bỏ):** kẹp giấy ở khung chat → bảng `temp_files`, tự xoá sau 6 giờ, không vào kho.
- **Vào kho:** Quản trị → Tổng quan → Kho tài liệu → *Tải lên vào đây* (`POST /kho/tai-len`, học ngay theo nhãn
  thư mục), hoặc thả tệp vào thư mục kho trên máy chủ — bộ quét `app.local_learn` học mỗi 3 phút.
- **Học câu trả lời hay:** dashboard → Duyệt hội thoại → "Đạt".
- **Học cách phân tích:** dashboard → Skill (mẫu phương pháp). Hỏi kèm `skill_id` để áp
  đúng một skill (nút "Chọn skill" ở Kiểm tra pháp lý), hoặc `use_method:true` để hệ thống
  tự tìm skill gần câu hỏi. Xem `app/ky_nang.py`.

Kho tài liệu nằm trên đĩa máy chủ (`data/raw/` hoặc `DATA_LIB`; Google Drive bỏ từ 27/08/2026 — cây
thư mục ở [`../deploy/CAU_TRUC_KHO.md`](../deploy/CAU_TRUC_KHO.md)). Bộ quét nhận PDF, DOCX, DOC, TXT, MD,
XLSX, CSV và ảnh (OCR). File mới **tự duyệt khi máy đọc sạch** (tỉ lệ chữ rác ≤ 20% — chính sách 28/09/2026, chỉnh ở
Cài đặt AI); đọc lỗi quá ngưỡng thì chờ duyệt để không đưa dữ liệu thiếu/sai vào câu trả
lời. `AUTO_LEARN_AUTO_APPROVE` chỉ còn tác dụng khi ngưỡng đặt *Tắt*.

---

## Hạn mức khách

Gói khách có `monthly_quota`. Hỏi quá → API trả 429 "hết lượt". Đặt khi tạo user
(trường `monthly_quota`).

---

## Cấu trúc

```
hds-ai/
├── sql/schema.sql            Toàn bộ bảng + RLS theo phòng  ← đọc kỹ
├── app/
│   ├── db.py                 Kết nối + set app.role/dept_ids/is_banqt
│   ├── models.py             Qwen + bge-m3 + tóm tắt
│   ├── rag.py                RAG chung 3 kênh + mask + client_360
│   ├── ingest.py             Đọc → OCR → đoạn → vector (có department)
│   ├── local_learn.py        Bộ quét kho trên máy chủ (cron 3 phút qua deploy/hoc-tu-thu-muc.sh)
│   ├── kho.py                Thẻ Kho tài liệu trên web: cây, tìm, tải lên, gỡ
│   ├── seed_departments.py   Phòng ban + ma trận quyền (bảng khách)
│   ├── seed_accounts.py      Chỉ tạo một tài khoản admin (mật khẩu tạm ngẫu nhiên)
│   ├── tich_hop*.py          API tích hợp v1 (CRM, khoá hdsi_) + v2 HDS Work theo vụ việc
│   └── api.py                FastAPI: chat, kho, duyệt, học, 360°, phòng, người dùng
├── scripts/                  00 → 99
└── tests/                    unittest — update.sh chạy trên máy chủ trước khi khởi động bản mới
```

---

## Model AI

Mặc định `hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q3_K_XL` (Qwen3.8-27B, bản lượng tử Q3_K_XL vừa GPU 16 GB
của máy chủ) + `bge-m3` tạo vector 1024 chiều. Model 14b/8b đời trước đã xoá khỏi máy chủ (02/11/2026).

```bash
ollama pull hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q3_K_XL
ollama pull bge-m3
# đổi model ở Quản trị → Cài đặt AI → Model sinh câu trả lời
# (biến LLM_MODEL trong .env chỉ là giá trị khởi đầu — cài đặt trên web thắng)
```

Không đổi code. **Không đổi `bge-m3`** trên kho đã có dữ liệu — mọi vector cũ thành vô nghĩa.

---

## Đăng nhập (JWT)

Đã có đăng nhập thật: mật khẩu mã hóa bcrypt + token JWT.

```
POST /auth/login {email,password} → {access_token,user}
Mọi request sau đó: header  Authorization: Bearer <token>
POST /auth/change-password {old_password,new_password}
GET  /auth/me
```

Cài đặt chỉ tạo **một tài khoản admin** (mật khẩu ngẫu nhiên, in ra một lần, bắt đổi ở lần
đăng nhập đầu) — không còn tài khoản demo. Nhân viên do admin tạo ở Quản trị → Người dùng.
`JWT_SECRET` phải là chuỗi ngẫu nhiên dài — mã đã **bắt buộc** (xem lưu ý ở phần đầu).

## ⚠️ Trước khi công khai ra internet

- **HTTPS + Nginx + giao diện React**: đã có sẵn bộ triển khai một lệnh ở
  [`../deploy/`](../deploy/README.md) (nginx phục vụ frontend + proxy `/api`). Máy chủ HDS ra
  Internet qua Cloudflare Tunnel (HTTPS do Cloudflare cấp); certbot chỉ cho máy không dùng Tunnel.
- **Rate limit theo gói**: khách đã có `monthly_quota` (429 khi hết lượt).
- Tài khoản: `seed_accounts` chỉ tạo admin với mật khẩu tạm ngẫu nhiên; tài khoản
  mẫu không còn trong seed mặc định (chỉ tạo khi gọi rõ `--demo` — không dùng trên máy thật). Chạy
  `python -m app.ra_soat_tai_khoan --thuc-hien` để khoá tài khoản mẫu còn sót và
  bắt đổi mật khẩu mặc định trước khi mở ra ngoài.

---

## Lớp 3 (giai đoạn kế tiếp — theo app.jpg)

Chưa làm ở bản này, thêm sau khi lõi chạy ổn (không đụng phân quyền nhạy cảm):
quản lý thời hiệu & deadline + cảnh báo, kho án lệ/bản án, timeline vụ việc,
soạn thảo theo 8 chặng tố tụng.

---

## Nguyên tắc không được vi phạm

1. Phân quyền bằng RLS ở CSDL, không filter quyền trong Python.
2. RAG viết chung 1 lần cho 3 kênh.
3. Hồ sơ khách thiếu client_id → CSDL chặn.
4. App kết nối bằng `hds_app` (bị RLS ràng buộc), không dùng `hds`.
5. `python -m tests.test_security` phải đạt 100% (gồm cô lập theo phòng) trước khi bàn giao.
