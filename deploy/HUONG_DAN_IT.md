# SỔ TAY IT — VẬN HÀNH HỆ THỐNG AI HDS

Dành cho người cài đặt, vận hành và bảo trì máy chủ. Sổ tay người dùng cuối:
[HUONG_DAN_NHAN_VIEN.md](HUONG_DAN_NHAN_VIEN.md).

Mọi lệnh trong tài liệu này chạy trên **máy chủ Ubuntu**, từ **thư mục gốc của repo**
(nơi chứa `deploy/`, `hds-ai/`, `hds-ai-assistant/`), trừ khi ghi khác.

---

## MỤC LỤC

1. [Kiến trúc — cái gì chạy ở đâu](#1-kiến-trúc--cái-gì-chạy-ở-đâu)
2. [Cấu trúc thư mục và dữ liệu nằm đâu](#2-cấu-trúc-thư-mục-và-dữ-liệu-nằm-đâu)
3. [Cài đặt lần đầu](#3-cài-đặt-lần-đầu)
4. [Kho tài liệu trên máy chủ](#4-kho-tài-liệu-trên-máy-chủ)
5. [Tên miền và HTTPS](#5-tên-miền-và-https)
6. [Cập nhật phiên bản mới](#6-cập-nhật-phiên-bản-mới)
7. [Sao lưu và phục hồi](#7-sao-lưu-và-phục-hồi)
8. [Quản lý người dùng và phân quyền](#8-quản-lý-người-dùng-và-phân-quyền)
9. [Cài đặt AI — bảng tham số](#9-cài-đặt-ai--bảng-tham-số)
10. [Bộ công cụ chẩn đoán](#10-bộ-công-cụ-chẩn-đoán)
11. [Triệu chứng → lệnh xử lý](#11-triệu-chứng--lệnh-xử-lý)
12. [Việc định kỳ](#12-việc-định-kỳ)
13. [Cấm kỵ — làm là mất dữ liệu](#13-cấm-kỵ--làm-là-mất-dữ-liệu)
14. [Phụ lục](#14-phụ-lục)

---

## 1. KIẾN TRÚC — CÁI GÌ CHẠY Ở ĐÂU

```
Trình duyệt ──HTTPS──▶ Cloudflare Tunnel ──▶ nginx :80 ──▶ /        → giao diện React tĩnh (hds-ai-assistant/dist)
                       (cloudflared)                    └▶ /api/*  → FastAPI  127.0.0.1:8000  (systemd: hds-ai-backend)
                                                   ├─▶ PostgreSQL 16 + pgvector  (Docker: hds-postgres, cổng 5432)
                                                   └─▶ Ollama                    (127.0.0.1:11434, GPU 16 GB)
                                                          ├─ Qwen3.8-27B (hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q3_K_XL) — sinh câu trả lời
                                                          └─ bge-m3     — tạo vector 1024 chiều

Kho tài liệu ──3 phút/lần───▶ app.local_learn (cron / systemd timer) ──▶ PostgreSQL
(thư mục trên máy chủ, chia sẻ cho nhân viên qua ổ mạng Samba)
```

Bốn tiến trình cần nhớ:

| Thành phần | Tên | Kiểm tra |
|---|---|---|
| Backend | `hds-ai-backend.service` | `systemctl status hds-ai-backend` |
| CSDL | container `hds-postgres` | `docker ps \| grep hds-postgres` |
| Model AI | `ollama` | `curl -s http://localhost:11434/api/tags` |
| Web server | `nginx` | `nginx -t && systemctl status nginx` |
| Đường ra Internet | `cloudflared` (Cloudflare Tunnel) | `systemctl status cloudflared` |

Timer **tuỳ chọn**, không tự cài: `hds-ai-quet-kho.timer` — quét kho tài liệu mỗi 3 phút (`sudo bash deploy/hoc-tu-thu-muc.sh --install-timer`). Không có root thì `bash deploy/hoc-tu-thu-muc.sh --install-cron` (crontab của user, cùng chu kỳ). Xem mục 4 và 12.

**Backend chỉ lắng nghe 127.0.0.1:8000** — mọi thứ đi vào phải qua nginx `/api/`.

### Luồng trả lời một câu hỏi

1. Nhận câu hỏi → đọc lịch sử hội thoại: 10 lượt gần nhất **nguyên văn** + bản **tóm tắt phần cũ hơn** (cột `summary` trên `conversations`, LLM tự cập nhật ở luồng nền sau mỗi câu trả lời khi hội thoại đủ dài).
2. Câu đếm/danh sách xác định (bao nhiêu nhân sự, khách nào có mấy vụ) → **trả lời thẳng bằng SQL**, không gọi model.
3. Còn lại: tạo vector câu hỏi bằng `bge-m3` → **tìm lai ghép** (vector + từ khoá) trong bảng `chunks`.
4. **Row-Level Security của PostgreSQL lọc quyền** — câu SQL không hề có điều kiện phân quyền, chính CSDL từ chối trả về dòng người hỏi không được xem.
5. Dựng prompt (tài liệu + dữ liệu công ty + lịch sử) → gọi Ollama.
6. **Bot đọc lại** câu trả lời của chính nó (khi quá dài / bỏ lửng / lặp).
7. **Kiểm chứng nguồn**: câu nào không đối chiếu được với tài liệu thì bị cắt; không câu nào có căn cứ thì từ chối trả lời.
8. Lưu hội thoại + nguồn + nhật ký.

---

## 2. CẤU TRÚC THƯ MỤC VÀ DỮ LIỆU NẰM ĐÂU

> **Máy chủ HDS đặt repo ở `/home/pc/hds-ai-full`** (user `pc`) — các ví dụ trong sổ tay
> viết `~/hds-ai-full` hoặc đường đầy đủ này. Cài máy khác thì thay `/home/pc` bằng thư mục
> nhà của user chạy dịch vụ.

```
hds-ai-full/                          ← repo, máy chủ HDS: /home/pc/hds-ai-full  (KHÔNG đặt trong /root/)
├── deploy/                           ← toàn bộ script vận hành + tài liệu này
│   ├── setup.sh          cài lần đầu
│   ├── update.sh         cập nhật: tự kéo mã từ GitHub rồi build/test/khởi động lại
│   ├── go-public.sh      mở ra Internet + HTTPS — CHỈ cho máy KHÔNG dùng Cloudflare Tunnel
│   ├── sao-luu.sh        sao lưu CSDL + kho hằng đêm, thử phục hồi
│   ├── hoc-tu-thu-muc.sh    quét kho trên máy chủ / cài lịch 3 phút
│   ├── theo-doi-nguon-web.sh theo dõi nguồn văn bản trên mạng / timer 6 giờ
│   ├── kiem-tra-toc-do.sh   chẩn đoán tốc độ
│   ├── kiem-tra-vector.sh   chẩn đoán kho vector
│   ├── soi-ho-so.sh         soi một bộ hồ sơ nhân sự
│   ├── hoc-lai-file.sh      đọc lại vài tài liệu   (XOÁ rồi học lại)
│   ├── hoc-lai-tu-dau.sh    đọc lại toàn kho       (XOÁ SẠCH rồi học lại)
│   ├── deploy.env        DOMAIN + LETSENCRYPT_EMAIL   (gitignore, tự tạo)
│   └── *.md              CAU_TRUC_KHO, LUU_TRU_DU_LIEU, API_KHACH_HANG, API_TICH_HOP, NHAP_NHAN_SU
├── hds-ai/                           ← backend Python
│   ├── .env              ★ TOÀN BỘ BÍ MẬT: mật khẩu CSDL, JWT, đường dẫn kho, model  (gitignore)
│   ├── .venv/            môi trường Python
│   ├── app/              mã nguồn (api.py, rag.py, local_learn.py, ingest.py…)
│   ├── sql/schema.sql    lược đồ CSDL — chạy lại được nhiều lần
│   ├── tests/            bộ kiểm thử — cổng chặn của update.sh
│   └── data/
│       ├── raw/          ★ KHO TÀI LIỆU (DATA_LIB) — bản gốc DUY NHẤT
│       │   ├── 1. VĂN BẢN PHÁP LUẬT/ …    ← cây thư mục nhân viên thả file
│       │   └── uploads/<loại>/<YYYY-MM>/  ← file tải lên qua web (bộ quét bỏ qua)
│       └── work/         hàng tạm, xoá cả thư mục cũng không sao
│           ├── preview/        PDF xem trước của file Office
│           ├── template_fills/ file AI tạo (điền bộ, tạo từ chat) — dọn sau 7 ngày
│           ├── ho_so_da_luu/   bản ghi JSON "bộ hồ sơ đã lưu" của từng người,
│           │                   chỉ trỏ tới token trong template_fills — dọn sau 7 ngày
│           └── chat_uploads/   bản .docx gốc của file đính kèm chat
├── hds-ai-assistant/                 ← giao diện React
│   ├── dist/             ★ nginx phục vụ thư mục này
│   └── .env.production   VITE_API_BASE_URL=/api  (đường dẫn tương đối — đừng sửa)
└── (tuỳ chọn) kho đặt ở ổ khác — khai DATA_LIB, xem CAU_TRUC_KHO.md mục "Đặt kho ở ổ khác"
```

**Dữ liệu quan trọng nằm ngoài repo:** Docker volume `hds-ai_pgdata` (gắn vào `/var/lib/postgresql/data` trong container). **Đây là thứ duy nhất không tạo lại được.**

| Nơi lưu | Chứa gì | Mất thì sao | Sao lưu |
|---|---|---|---|
| Volume `pgdata` | Vector, nhãn, hội thoại, người dùng, phân quyền, cài đặt | **Mất toàn bộ tri thức** | **BẮT BUỘC** |
| `hds-ai/data/raw/` (kho) | **Bản gốc DUY NHẤT** của tài liệu công ty | Mất bản gốc; bot vẫn trả lời bằng nội dung đã học | **BẮT BUỘC** — rsync hằng đêm ra ổ ngoài |
| `hds-ai/.env` | Bí mật kết nối (mật khẩu CSDL, JWT_SECRET) | Phải cài lại từ đầu | **BẮT BUỘC** (chép tay, để nơi an toàn) |
| `hds-ai/data/work/` | Hàng tạm | Không mất gì | Không |
| Model Ollama | Qwen3.8-27B (`hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q3_K_XL`), bge-m3 | Tải lại được | Không |

> ⚠ Từ khi bỏ Drive, **thư mục kho là bản gốc duy nhất** — không còn Google giữ hộ. Sao lưu nó là bắt buộc (mục 7).

---

## 3. CÀI ĐẶT LẦN ĐẦU

### 3.1 Yêu cầu

- **Ubuntu 22.04 hoặc 24.04**, có `sudo`. (Script dùng `apt-get`, `systemd`, layout nginx kiểu Debian — không chạy trên RHEL/Alpine.)
- **GPU NVIDIA 16 GB VRAM** (máy chủ HDS: RTX 5060 Ti 16 GB, giới hạn 150 W) cho Qwen3.8-27B bản Q3_K_XL + `bge-m3`. Model 14b/8b đời trước đã xoá (02/11/2026). Không có GPU thì mỗi câu trả lời chậm hàng phút.
- Ổ cứng: tính OS ~30 GB + model ~20 GB + tài liệu + chỉ mục. Ổ 512 GB sẽ chật khi thêm kho lưu trữ — chuẩn bị ổ thứ hai.
- Repo đặt trong thư mục nhà của user chạy dịch vụ (máy chủ HDS: `/home/pc/hds-ai-full`). **Đặt trong `/root/` là nginx đọc không được → trang trắng / lỗi 403.**
- Dùng Cloudflare Tunnel (như máy chủ HDS) thì không cần mở cổng; chỉ máy dùng IP công khai mới mở 80/443.

Script tự cài giúp: Docker, Node.js 20, nginx, certbot, thư viện Python, **tesseract-ocr + gói tiếng Việt, poppler-utils, libreoffice-writer** (thiếu ba cái cuối thì bản scan và file `.doc` bị bỏ qua âm thầm).

Script **không** cài: Ollama và model, tường lửa, lịch sao lưu, chia sẻ ổ mạng Samba.

### 3.2 Chạy cài đặt

```bash
# 1. Lấy mã nguồn về thư mục nhà (KHÔNG sudo — repo phải thuộc user chạy dịch vụ)
cd ~ && git clone <URL repo GitHub> hds-ai-full && cd hds-ai-full

# 2. Khai báo tên miền trước — BỎ QUA nếu dùng Cloudflare Tunnel hoặc chỉ dùng LAN
cp deploy/deploy.env.example deploy/deploy.env
nano deploy/deploy.env      # DOMAIN=<tên-miền>   LETSENCRYPT_EMAIL=<email>

# 3. Cài
sudo bash deploy/setup.sh
```

Không tạo `deploy.env` thì script hỏi trực tiếp hai câu: *"Tên miền đã trỏ về máy chủ này"* và *"Email cho chứng chỉ HTTPS"*. **Để trống tên miền = nginx nghe HTTP cổng 80** — đúng cho Cloudflare Tunnel (tunnel trỏ vào `localhost:80`) và cho dùng LAN.

Script làm tuần tự: cài gói hệ thống → sinh `hds-ai/.env` với mật khẩu ngẫu nhiên → dựng container Postgres → nạp `schema.sql` → tạo phòng ban + ma trận quyền (chỉ khi bảng `access_rules` còn rỗng) + **một tài khoản admin** (mật khẩu tạm ngẫu nhiên) → cài thư viện Python → tạo `hds-ai-backend.service` → build giao diện → viết cấu hình nginx (đã có thì giữ nguyên) → xin chứng chỉ HTTPS (chỉ khi có tên miền).

### 3.3 Cài Ollama và model (thủ công, bắt buộc)

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q3_K_XL   # model trả lời (Qwen3.8-27B)
ollama pull bge-m3        # model tạo vector — KHÔNG BAO GIỜ đổi model này
```

Đổi model trả lời sau này: **Quản trị → Cài đặt AI → Model sinh câu trả lời** (không cần sửa file).
**Đổi `bge-m3` là hỏng toàn bộ tra cứu** — mọi đoạn đã lưu đều tạo vector bằng model đó; muốn đổi phải học lại từ đầu.

### 3.4 Sau khi cài xong

```bash
systemctl status hds-ai-backend           # phải là active (running)
curl -s http://localhost:11434/api/tags   # phải liệt kê Qwen3.8-27B và bge-m3
```

Mở web bằng địa chỉ script in ra, đăng nhập `admin@hdslaw.vn` bằng **mật khẩu tạm script in ở cuối** (ngẫu nhiên, chỉ in một lần). Web bắt đổi mật khẩu ngay trước khi cho vào.

Từ 22/09/2026 `seed_accounts` **chỉ tạo một tài khoản admin** và **không đụng** tài khoản đã có — chạy lại bao nhiêu lần cũng vô hại. Nhân viên tạo trên web (mục 8). Quên mật khẩu admin duy nhất:

```bash
# chạy bằng user đang chạy backend (máy chủ HDS: pc), trong thư mục hds-ai của repo
cd ~/hds-ai-full/hds-ai && .venv/bin/python -m app.seed_accounts --reset-admin
```

Tài khoản mẫu không còn trong seed mặc định (chỉ tạo khi gọi rõ `--demo` — **không chạy trên máy vận hành thật**). Máy nào đã lỡ tạo tài khoản mẫu trước 22/09 thì rà và khoá:

```bash
cd ~/hds-ai-full/hds-ai && .venv/bin/python -m app.ra_soat_tai_khoan   # xem trước
.venv/bin/python -m app.ra_soat_tai_khoan --thuc-hien  # khoá tài khoản mẫu chưa ai dùng, bắt đổi mật khẩu mặc định
```

> Chạy lại `setup.sh` trên máy đang hoạt động: giữ mật khẩu CSDL, mật khẩu tài khoản web, ma trận `access_rules` (khi đã có dữ liệu) và **cấu hình nginx đang có** (Tunnel/certbot sửa tay). Chỉ `sudo bash deploy/setup.sh --ghi-de-nginx` mới viết lại nginx từ mẫu (sao lưu `.bak` trước). Cập nhật mã thường ngày dùng `update.sh` (mục 6), không dùng `setup.sh`.

---

## 4. KHO TÀI LIỆU TRÊN MÁY CHỦ

Từ 27/08/2026 hệ thống **không dùng Google Drive** (việc chuyển đổi một lần đã xong). Kho tài liệu là một
thư mục trên máy chủ — `hds-ai/data/raw/` hoặc `DATA_LIB` — học bằng `app.local_learn`, lịch quét 3 phút.

### 4.1 Thư mục kho

Khai trong `hds-ai/.env`:

```bash
DATA_LIB=./data/raw              # bỏ trống = dùng DATA_RAW (mặc định)
AUTO_LEARN_AUTO_APPROVE=0        # chỉ còn tác dụng khi ngưỡng tự duyệt đặt "Tắt" (xem 4.4) — từ 28/09 tự duyệt khi rác ≤ 20%
```

Cây thư mục bên trong kho: xem [CAU_TRUC_KHO.md](CAU_TRUC_KHO.md) (trước tên là
CAU_TRUC_DRIVE.md; cấu trúc không đổi khi bỏ Drive). Sửa bản đồ thư mục → nhãn ở
**Quản trị → Cài đặt AI → Bản đồ thư mục kho → nhãn tài liệu** (JSON, hiệu lực ngay).

Thư mục `uploads/` bên trong kho là nơi API cất file tải lên qua web — **bộ quét
bỏ qua nó**; đừng để nhân viên thả tài liệu vào đó.

### 4.2 Chia sẻ kho cho nhân viên (Samba)

Một trong các đường đưa tài liệu vào kho (bên cạnh nút tải lên trên web và API tích hợp). Cấu
hình đầy đủ ở [CAU_TRUC_KHO.md](CAU_TRUC_KHO.md) mục "Ổ mạng cho nhân viên thả file" — tóm tắt:

```bash
sudo apt-get install -y samba
# thêm khối [KhoTaiLieu] trỏ vào thư mục kho, bật vfs recycle (thùng rác)
sudo smbpasswd -a ten.nhanvien
sudo systemctl restart smbd
```

Nhân viên nối ổ trên Windows: `\\<IP máy chủ>\KhoTaiLieu`.

### 4.3 Chạy bộ quét và bật lịch

```bash
cd hds-ai && .venv/bin/python -m app.local_learn --dry-run   # chỉ liệt kê
cd .. && bash deploy/hoc-tu-thu-muc.sh                       # quét và học một lần
sudo bash deploy/hoc-tu-thu-muc.sh --install-timer           # lịch 3 phút/lần (systemd)
systemctl list-timers hds-ai-quet-kho.timer
journalctl -u hds-ai-quet-kho.service -n 40 --no-pager
# Không có root: crontab của user, cùng chu kỳ, tự khoá chống chạy chồng
bash deploy/hoc-tu-thu-muc.sh --install-cron
tail -n 40 hds-ai/data/quet_kho.log        # lượt gần nhất
tail hds-ai/data/quet_kho_lich_su.log      # một dòng mỗi lượt
```

Bộ quét **tự dừng** trong ba tình huống nguy hiểm, đọc kỹ thông báo (xử lý chi tiết: [CAU_TRUC_KHO.md](CAU_TRUC_KHO.md) mục "Xử lý sự cố bộ quét"):

| Thông báo | Nghĩa | Xử lý |
|---|---|---|
| `[DỪNG] N tài liệu vẫn mang danh tính Drive` | Còn bản ghi chưa gắn lại danh tính kho | `.venv/bin/python -m app.local_learn --chuyen-doi` |
| `[DỪNG] Kho chỉ thấy N tệp trong khi đã học M` | Ổ chưa mount / mất quyền đọc | `mount \| grep <đường dẫn>` |
| `[DỪNG] .env vẫn còn DRIVE_FOLDER_ID` | `.env` còn khai báo Drive cũ | Xoá dòng đó khỏi `hds-ai/.env` |

> Máy cài từ thời Drive có thể còn lịch học Drive cũ `hds-ai-learn.timer`. `deploy/auto-learn.sh` đã xoá
> (11/11/2026) nên timer đó nay chỉ báo lỗi mỗi lượt — tắt hẳn:
> `sudo systemctl disable --now hds-ai-learn.timer` (kiểm: `systemctl list-timers | grep hds-ai`).

### 4.4 Ba đường tài liệu vào hệ thống

| Đường | Thao tác | Duyệt |
|---|---|---|
| **Ổ mạng (kho)** | Thả file vào đúng thư mục, chờ ≤3 phút | Tự duyệt nếu đọc sạch (xem chính sách dưới) |
| **Trang Tổng quan → Kho tài liệu** | Chọn thư mục → *Tải lên vào đây* (học ngay, không đợi quét) | Tự duyệt nếu đọc sạch; tick "Duyệt luôn" chỉ còn cần cho file đọc lỗi |
| **Tải lên web** | Quản trị → Kho tài liệu → *Tải lên vào đây*, hoặc Kho tài liệu đã học → *Nạp tài liệu vào kho* (khung chat chỉ đính kèm tạm 6 giờ, không vào kho) | Tự duyệt khi tỉ lệ chữ rác ≤ ngưỡng; đọc lỗi hơn thì chờ duyệt (người có quyền tick "Duyệt luôn" vẫn được) |
| **API tích hợp (CRM)** | CRM gọi `POST /integration/v1/clients/{code}/documents` — xem 4.9 | Tự duyệt nếu đọc sạch |
| **Từ hội thoại** | Người dùng 👎 → admin sửa → *Đạt — nạp học* | Chính admin là bước duyệt |

**Chính sách duyệt từ 28/09/2026** (chủ dự án quyết; trước đó là "PDF luôn chờ
duyệt"): tài liệu mới vào kho **tự duyệt** — trợ lý dùng ngay — trừ khi máy đọc
lỗi quá ngưỡng: tỉ lệ chữ rác (`app/chat_luong.ty_le_rac`, đo trên chính văn
bản đã trích xuất) **lớn hơn 20%** thì vào hàng chờ duyệt như cũ. Ngưỡng đổi ở
**Cài đặt AI → "Tự duyệt tài liệu mới — ngưỡng tỉ lệ chữ rác"**; chọn *Tắt* là
quay về chính sách cũ nguyên vẹn (kể cả `AUTO_LEARN_AUTO_APPROVE`). Bản thay thế
của tài liệu đã duyệt mà đọc lỗi vẫn rơi lại hàng chờ và bộ quét in `[GỠ KHỎI
KHO]` như trước. Mọi tài liệu học từ nay có `documents.ty_le_rac` để tab Duyệt
nhãn xếp cái tệ lên trước.

> **KHÔNG chạy `python -m app.ingest data/raw …` (đã bỏ 02/10/2026).** Lệnh này nạp
> MỌI tệp trong thư mục chỉ định với mức **Nội bộ**, **đã duyệt**, không kiểm trùng
> (`ingest.py` `ingest_folder`): chạy trên `data/raw` là nhân đôi toàn bộ kho và gắn
> hồ sơ khách thành tài liệu nội bộ. Muốn học ngay một tệp / một thư mục: thả vào
> đúng ngăn rồi bấm **Quét ngay** (Quản trị → Tổng quan) hoặc **Học ngay** trên từng
> tệp ở thẻ Kho tài liệu; chạy tay thì `bash deploy/hoc-tu-thu-muc.sh`.

### 4.4b Tệp không đọc được — bộ quét KHÔNG thử lại mãi (16/09/2026)

Tệp học hỏng (PDF scan không có lớp chữ, tệp rỗng, tệp quá lớn…) được ghi vào
danh sách *tài liệu không học được* **kèm md5**. Lượt quét sau, nếu nội dung tệp
còn y nguyên thì bộ quét **bỏ qua**, không đọc lại.

Vì sao: trước đó 65 tệp loại này bị OCR lại ở mọi lượt và chiếm hơn 5 phút mỗi
lượt quét — một tệp đã thử 924 lần kể từ 19/08 mà vẫn hỏng y như vậy.

- Sửa tệp (quét lại cho rõ, lưu lại bằng Word…) → md5 đổi → **tự học lại**, không
  phải làm gì thêm.
- Ép thử lại toàn bộ: `cd ~/hds-ai-full/hds-ai && .venv/bin/python -m app.local_learn --thu-lai-loi`
- Dòng tổng kết mỗi lượt có thêm cột `N hỏng (bỏ qua)`.

Nếu một tệp lẽ ra đọc được mà cứ nằm trong danh sách: mở bản gốc xem có phải bản
scan mờ không, hoặc chạy lệnh `--thu-lai-loi` ở trên rồi xem log
`hds-ai/data/quet_kho.log`.

---

### 4.5 Điều bộ quét làm và KHÔNG làm

- **Đổi tên / chuyển thư mục** một file: nhận ra bằng md5 nội dung, gắn lại nhãn
  theo thư mục mới — **không** tạo bản ghi trùng.
- **Xoá file khỏi kho**: chỉ **báo**, không tự gỡ khỏi kho tri thức. Bot vẫn trả
  lời bằng nội dung đã học. Muốn gỡ hẳn: **Quản trị → Tổng quan → Kho tài liệu → nút Gỡ** (mục 4.8);
  không có web thì `UPDATE documents SET active=false WHERE id=…`.
- **Sửa nội dung file**: học lại. Nếu bản mới rơi lại hàng chờ duyệt (đọc lỗi quá
  ngưỡng tỉ lệ chữ rác, hoặc trích xuất có cảnh báo) thì in `[GỠ KHỎI KHO]` và hiện cảnh báo cam
  trên thẻ trạng thái — **đó là lúc bot mất một tài liệu đang phục vụ**.

### 4.5b Danh tính + quan hệ văn bản luật (31/08/2026)

Từ bản này, mỗi văn bản luật vào kho được bóc **số hiệu, loại, trích yếu, ngày
ban hành, ngày hiệu lực** và **quan hệ** với văn bản khác (thay thế / sửa đổi,
bổ sung / hướng dẫn / căn cứ) — tự động lúc học, người duyệt soát và sửa được
ngay trên form duyệt nhãn. Văn bản trong kho bị một văn bản khác (cũng trong
kho) thay thế thì tự mang trạng thái **hết hiệu lực**: bot phạt điểm khi tra
cứu, kéo bản thay thế vào nguồn và dán cảnh báo đỏ — **không** ẩn bản cũ.

**Sau lần deploy đầu tiên có tính năng này, chạy backfill MỘT LẦN** để kho cũ
(file không đổi nội dung nên bộ quét bỏ qua) cũng có metadata:

```bash
cd hds-ai
.venv/bin/python -m app.backfill_van_ban --dry-run   # xem trước, không ghi
.venv/bin/python -m app.backfill_van_ban             # điền metadata + quan hệ
# Tùy chọn, tốn thời gian embed (chạy đêm): cắt lại đoạn cho văn bản luật cũ
# để từng vector cũng mang trích dẫn đầy đủ + đoạn "Phần mở đầu":
.venv/bin/python -m app.backfill_van_ban --lam-lai-doan
```

### Sửa nhãn Chương/Mục của đoạn luật (18/09/2026) — KHÔNG học lại

Khi bộ cắt đổi cách tính nhãn (ví dụ bản 18/09/2026: Mục của Chương trước bị
dán sang Chương sau, Điều 111–113 Luật Doanh nghiệp mang nhãn *"Mục 2. Công ty
TNHH một thành viên"*), **đừng học lại cả ngăn**:

```bash
cd hds-ai
.venv/bin/python -m app.backfill_van_ban --sua-nhan --dry-run  # đếm đoạn sai nhãn
.venv/bin/python -m app.backfill_van_ban --sua-nhan            # sửa thật
```

Bước này cắt lại trong bộ nhớ, đối chiếu **từng đoạn**, chỉ ghi khi số đoạn và
thân đoạn khớp y nguyên — tức chắc chắn chỉ có nhãn đổi; vector **giữ nguyên**
nên chạy vài phút thay vì hàng chục giờ. Văn bản nào lệch cấu trúc thì nó bỏ
qua và nêu lý do: những cái đó mới cần `--lam-lai-doan`.

Nó **tự giữ khoá của bộ quét kho** (`/tmp/hds-ai-quet-kho.lock`) và từ chối
chạy khi bộ quét đang chạy — hai bộ cùng ghi bảng `chunks` là hỏng dữ liệu.
Chọn lúc kho đang rảnh: `tail -2 hds-ai/data/quet_kho_lich_su.log` thấy các
lượt chỉ vài chục giây ("0 mới … 27 giây") nghĩa là không còn tài liệu mới.

> **Đừng dùng `hoc-lai-file.sh` để sửa nhãn.** Script đó **xoá rồi học lại**,
> không có chế độ chọn theo ngăn (chỉ `--hong`, `--pdf`, `--bo <tên>`, hoặc mã
> tài liệu), và `--pdf` sẽ ôm luôn hơn 32.000 bản án. Riêng ngăn
> *1. VĂN BẢN PHÁP LUẬT* hiện có **10.221 văn bản / 390.210 đoạn** — đo trên
> kho thật 18/09/2026, tốc độ học ≈ 13.000 đoạn/giờ (đã gồm trích xuất + OCR +
> vector) nên học lại mất **khoảng 30 giờ**, và trong suốt thời gian đó số văn
> bản đã xoá không tra cứu được.

Backfill **không** đụng trạng thái duyệt (tuyệt đối không "học lại cả kho" để
điền metadata — PDF sẽ rơi hết về hàng chờ duyệt, bot mất cả kho luật đang
phục vụ). Máy chỉ tự đánh dấu chiều xấu đi (hết hiệu lực / đã sửa đổi);
"còn hiệu lực" là xác nhận tay của người duyệt trong nút **Chi tiết** ở
Kho tri thức, và giá trị người đặt tay không bị máy ghi đè.

**Bài học 06/09/2026 — backfill chưa từng được chạy.** Kiểm kho thấy 65/65 văn
bản luật `so_hieu = NULL`, bảng quan hệ trống, đoạn vẫn khuôn cũ: toàn bộ cơ chế
hiệu lực đứng im một tuần mà không ai biết. `update.sh` nay **đếm và nhắc** khi
còn văn bản luật thiếu danh tính. Lần này chạy **bắt buộc cả `--lam-lai-doan`**:
nhãn đoạn cũ mang số hiệu SAI (Nghị định 96/2026 bị gắn "Nghị Định số
63/2025/QH15", Luật 143/2025 bị gắn "203/2025/QH15") — bot "bịa số hiệu" thực
ra là chép đúng nhãn sai này. Chỉ cắt lại đoạn mới sửa được.

**Tên file là danh tính.** File .docx tải từ thuvienphapluat/chinhphu.vn không
có dòng "Số: …" ở đầu, nên số hiệu được lấy **ưu tiên từ tên file**. Đặt tên
theo một trong hai khuôn, hệ thống tự đọc số hiệu, loại, và ngày ban hành:

| Khuôn | Ví dụ | Hệ thống hiểu |
|---|---|---|
| `<Loại>-<số>-<năm>-<ký hiệu>` | `Nghị-định-96-2026-NĐ-CP.docx` | Nghị định số 96/2026/NĐ-CP |
| `<số>-<năm>-<ký hiệu>_ddmmyyyy` | `58-2026-ND-CP_13022026.pdf` | Nghị định số 58/2026/NĐ-CP, ban hành 13/02/2026 |
| Không có năm | `09-CD-TTg_03022025.pdf`, `Văn-bản-hợp-nhất-67-VBHN-VPQH.docx` | 09/CĐ-TTg; 67/VBHN-VPQH (giữ thêm số luật gốc đọc trong chữ) |

Tên kiểu "Luat DN moi.docx" thì hệ thống chỉ còn dựa vào chữ trong văn bản —
đúng khi file có dòng "Số:", còn không thì văn bản vô danh. Kho đang có hai bản
Bộ luật Dân sự (`.docx` và `.doc` cùng tên) và hai bản Luật Doanh nghiệp (bản
gốc + văn bản hợp nhất 67/VBHN-VPQH): chúng chiếm chỗ top-k của nhau — nên giữ
một bản cho mỗi văn bản (với luật đã sửa đổi, giữ bản hợp nhất).

### 4.6 Đẩy tài liệu từ máy cá nhân lên kho (qua SSH)

Ngoài ổ mạng Samba (4.2), có thể đẩy thẳng qua SSH — tiện khi IT nạp một lô lớn.

**Bỏ đúng chỗ mới học được.** Ba quy tắc, sai là file nằm im mà không ai báo:

- File để ở **gốc** `data/raw` bị bỏ qua với lý do *"nằm ở thư mục gốc (không rõ
  loại)"*. Phải nằm trong một thư mục cấp 1 — tên thư mục quyết định loại tài
  liệu **và ai được xem**.
- Trong `9. HỒ SƠ KHÁCH HÀNG` phải có thêm một cấp nữa: thư mục của từng khách,
  đặt tên `1729. Tên công ty` hoặc `[MÃ] Tên khách`. Không tách được mã là bỏ qua.
- `uploads/` là chỗ API cất file tải lên qua web — đừng thả tài liệu vào đó.

**Cách 1 — MobaXterm** (dễ nhất): panel SFTP bên trái, gõ đường dẫn kho rồi kéo thả.

**Cách 2 — `scp` từ Git Bash trên Windows:**

```bash
scp -i ~/.ssh/<khoá> -r "/c/Users/<bạn>/Desktop/tai-lieu-moi/." "pc@<IP máy chủ>:/home/pc/hds-ai-full/hds-ai/data/raw/1. VĂN BẢN PHÁP LUẬT/"
```

OpenSSH từ bản 9 trở đi chạy `scp` qua giao thức SFTP, **không** qua shell của
máy chủ. Vì vậy đường dẫn có dấu cách và tiếng Việt chỉ bọc **một lớp** nháy kép;
lồng thêm nháy đơn bên trong sẽ tạo ra thư mục mang cả dấu nháy trong tên.

Máy Windows thường không có `rsync`, máy chủ thì có. Lô lớn cần đồng bộ nhiều
lần thì chép sang máy chủ một lần rồi `rsync` tại chỗ.

**Kiểm sau khi chép** — số file phải tăng:

```bash
ssh pc@<IP máy chủ> "find ~/hds-ai-full/hds-ai/data/raw -type f | wc -l"
```

Chép xong vẫn phải chạy bộ quét (4.3) thì bot mới học; tài liệu vào hàng chờ duyệt.

**Cách 3 — thả cả lô vào một thư mục rồi để `nap-van-ban.sh` chia ngăn** (từ
06/09/2026). Đỡ phải nhớ văn bản nào thuộc ngăn nào, và chặn ngay tên file không
mang số hiệu — thứ sinh ra "văn bản vô danh" trong kho luật:

```bash
bash deploy/nap-van-ban.sh ~/van-ban-moi --dry-run   # xem sẽ vào ngăn nào
bash deploy/nap-van-ban.sh ~/van-ban-moi             # chép + gọi bộ quét học luôn
bash deploy/nap-van-ban.sh ~/van-ban-moi --khong-hoc # chép, để học sau
```

Nó đọc danh tính bằng chính hàm bộ học dùng (`van_ban.danh_tinh_tu_ten_file`),
nên đặt tên đúng khuôn ở 4.5b là đủ. Tệp báo `✗` **không** được chép — sửa tên
rồi chạy lại. Tệp trùng tên trong kho bị ghi đè và bot học lại bản mới, script
cảnh báo trước khi làm.

**Lô rất lớn (hàng nghìn file, ví dụ kho bản án 07/09/2026):** hai cờ đặt
*trước* lệnh chạy, đừng ghi vào `.env`:

```bash
AUTO_LEARN_AUTO_APPROVE=1 AUTO_LEARN_APPROVE_PDF=1 AUTO_LEARN_BO_TOM_TAT=1 bash deploy/hoc-tu-thu-muc.sh
```

- `AUTO_LEARN_BO_TOM_TAT=1` bỏ bước tóm tắt bằng LLM (~8 giây/tài liệu; 26
  nghìn bản án riêng bước này đã 2–3 ngày). Tóm tắt chỉ hiện ở danh sách Kho
  tài liệu, không dùng để trả lời.
- `AUTO_LEARN_APPROVE_PDF=1` (kèm `AUTO_LEARN_AUTO_APPROVE=1`) duyệt luôn cả
  PDF — chỉ cho lô văn bản **công khai** (bản án đã công bố, văn bản luật),
  tuyệt đối không cho hồ sơ khách. Không có cờ này thì 26 nghìn file rơi vào
  hàng chờ duyệt tay.

Tài liệu đã **gỡ** (`active=false`) nên chuyển file gốc ra ngoài kho
(`hds-ai/data/_da_go/`): bộ quét không báo "mất tệp" cho tài liệu đã gỡ, nhưng
file còn nằm trong kho thì lần quét sau nó học lại thành tài liệu mới.

### 4.7 Bộ quét nguồn văn bản trên mạng

Từ 30/08/2026. Theo dõi vài trang nguồn đã chọn, tải file mới về đúng thư mục
kho, rồi **để bộ quét kho (4.3) học như file nhân viên thả vào** — nghĩa là vẫn
qua cổng duyệt, vẫn phân quyền theo tên thư mục. Không có LLM nào quyết định gì
trong bộ quét này.

**Từ 09/12/2026 có nguồn dựng sẵn chinhphu.vn** (`app/nguon_chinhphu.py`, bật
mặc định): đọc trang chinhphu.vn/he-thong-van-ban + các trang theo nhóm loại, chỉ
lấy văn bản quy phạm (số hiệu có năm, hoặc VBHN; bỏ công điện, quyết định cá
biệt, công văn, văn bản UBND/HĐND), bỏ văn bản kho đã có theo SỐ HIỆU (kể cả bản
đã gỡ), đặt tên `<Loại>-<số>-<năm>-<ký hiệu>_ddmmyyyy.pdf` vào ngăn 1.1–1.5.
Không đối chiếu được với CSDL thì không tải gì. Kết quả + công tắc nằm ở
**Quản trị → Tổng quan → Văn bản pháp luật mới**:

- *Tự lấy văn bản từ chinhphu.vn* — khoá `nguon_chinhphu_bat`.
- *Duyệt trước khi vào kho* — khoá `web_watch_can_duyet` (mặc định bật). Tắt thì
  tệp từ mạng theo chính sách duyệt chung của kho (vẫn chờ duyệt nếu đọc lỗi quá
  ngưỡng `tu_duyet_nguong_rac`).
- *Đối chiếu hiệu lực với vbpl.vn* — vbpl.vn chặn máy tự truy cập (JavaScript +
  chống bot + reCAPTCHA), nên người dùng bấm "Xuất Excel" trên vbpl rồi tải tệp
  lên; xem trước rồi mới Áp dụng. Chỉ ghi theo chiều xấu đi, không đè nhãn người
  đặt tay. Nhập lần đầu xong thì `cap-nhat-hieu-luc.sh` (tệp TSV cũ) tự dừng.

Lịch: cron **"Lấy văn bản pháp luật mới"** mỗi ngày 06:30 (Cài đặt → Lịch chạy →
Cài lại; nhật ký `hds-ai/data/nguon_web.log`). Cùng lượt đó hạ nhãn hiệu lực cho
văn bản mà bản thay thế vừa tới ngày có hiệu lực (`van_ban.ap_hieu_luc_den_han`)
— từ 09/12/2026 bản thay thế CHƯA có hiệu lực không còn khai tử văn bản cũ ngay.
Đã cài timer systemd cũ (`hds-ai-nguon-web.timer`) thì gỡ đi
(`sudo bash deploy/theo-doi-nguon-web.sh --remove-timer`) để không chạy hai lần.

Nguồn THÊM khai ở **Quản trị → Cài đặt AI → Nguồn văn bản trên mạng** (khoá
`web_sources`). Mặc định không nguồn thêm nào bật.

```json
{"nguon": [{"ten": "Công báo — văn bản mới",
            "bat": true,
            "kieu": "rss",
            "url": "https://…/rss",
            "mien_cho_phep": ["ten-mien.gov.vn"],
            "thu_muc": "1. VĂN BẢN PHÁP LUẬT",
            "duoi_file": [".pdf", ".doc", ".docx"],
            "mau_lien_ket": "",
            "toi_da_moi_lan": 20}]}
```

`kieu` nhận `rss`, `sitemap` hoặc `html`. `mien_cho_phep` **bắt buộc** — không có
thì không tải gì, kể cả link nằm ngay trong trang đó. `mau_lien_ket` là regex lọc
thêm khi trang trộn văn bản với tin tức, ví dụ `/van-ban/`.

```bash
bash deploy/theo-doi-nguon-web.sh --dry-run            # xem nhặt ra link nào, chưa tải gì
bash deploy/theo-doi-nguon-web.sh                      # tải thật
bash deploy/theo-doi-nguon-web.sh --nguon "chinhphu"   # chỉ một nguồn
bash deploy/theo-doi-nguon-web.sh --cron               # một lượt như cron (ghi nhật ký)
tail -40 hds-ai/data/nguon_web.log
```

**Luôn chạy `--dry-run` trước khi bật một nguồn mới**: mỗi trang dựng link một
kiểu, phải nhìn nó nhặt ra gì đã.

Năm chốt an toàn — đây là cửa **duy nhất** trong hệ thống nhận dữ liệu từ
Internet, gỡ chốt nào là mở đúng cửa đó:

1. Chỉ tải từ miền trong `mien_cho_phep`, kiểm lại **cả sau khi** đi hết chuyển hướng.
2. Nội dung phải đúng định dạng mà tên file tự xưng. Link `.pdf` trả về trang lỗi
   HTML là ca hỏng thường gặp nhất — không chặn thì kho có "văn bản luật" mà toàn
   văn là `404 Not Found`.
3. Trần dung lượng kiểm cả lúc đang tải, không tin `Content-Length`.
4. **File tải từ mạng luôn chờ người duyệt**, bất kể `AUTO_LEARN_AUTO_APPROVE`.
   Mọi tài liệu khác trong kho đều do nhân viên tự tay đặt vào; đây là loại đầu
   tiên không ai nhìn qua trước.
5. Thư mục đích và tên file lấy từ URL đều bị ràng phải nằm trong kho.

Không làm được: trang dựng danh sách bằng JavaScript (dùng RSS/sitemap của chính
trang đó thay thế), và trang cần đăng nhập.

### 4.8 Quản lý kho từ trang Tổng quan (11/09/2026)

Thẻ **Kho tài liệu trên máy chủ** ở cuối trang Quản trị → Tổng quan là chính
cây thư mục `data/raw` trên máy chủ, đọc trực tiếp từ đĩa — admin không cần SSH.

- **Cây bên trái** tải từng tầng khi mở; mỗi ngăn hiện `đã học/tổng file` và
  số chờ duyệt. Chênh lệch hai số = file chưa học, lỗi, hoặc định dạng không
  hỗ trợ — bấm vào ngăn để thấy từng file với trạng thái: *Đã học*, *Đã học ·
  cảnh báo* (scan/OCR), *Chờ duyệt*, *Chưa học*, *Lỗi học* (kèm lý do), *Không
  hỗ trợ*.
- **Tìm trong cả kho** so từng từ với tên, số hiệu, loại + trích yếu và đường
  dẫn ("Bộ luật Dân sự", "168/2025", "Hop dong mau bao hiem" đều ra); văn bản
  luật xếp trước bản án. Chỉ tìm được tài liệu ĐÃ có bản ghi.
- **Tải lên vào đây** (người có quyền duyệt): file vào đúng thư mục đang xem và
  được học ngay, nhãn lấy theo thư mục y như bộ quét (`resolve_labels`), nên
  KHÔNG tải vào gốc kho — chọn một ngăn. Tối đa 20 file/lần, mỗi file mất
  khoảng 10–20 giây (embedding + tóm tắt). Trùng tên file trong thư mục thì bị
  từ chối: gỡ bản cũ trước nếu muốn thay.
- **Học ngay**: file đang *Chưa học* hoặc *Lỗi học* (ví dụ vừa được thả qua
  Samba) được học tức thì; nội dung không đổi thì không học lại.
- **Bỏ** (chỉ admin): `active=false` + chuyển file gốc sang `data/_da_go/<đường
  dẫn cũ>`. Bot ngừng dùng ngay, bộ quét không học lại. File không bị xoá hẳn —
  muốn khôi phục thì chuyển file về chỗ cũ rồi bấm *Học ngay* (bản ghi mới).
  Đặt `DATA_DA_GO` trong `.env` nếu muốn thùng đã gỡ nằm chỗ khác.
  Từ 03/10/2026, khi một tệp được thả / tải lại vào ĐÚNG chỗ của tài liệu đã gỡ,
  bản ghi cũ đổi khoá thành `da_go:<id>:<khoá cũ>` để nhường chỗ (trước đó báo
  `UniqueViolation`). Thấy khoá dạng này trong CSDL là bình thường — nó vẫn giữ
  lịch sử, bộ quét và chốt "kho chưa chuyển đổi Drive" đều bỏ qua nó.
- **Thư mục con**: tạo ngăn con trong thư mục đang xem (không đặt tên bắt đầu
  bằng `.` hoặc `~$`, không dùng `uploads`).
- **Quét lại** (nút trên thẻ *Quét kho tài liệu trên máy chủ*, tab Kho tài liệu
  đã học): khởi động `python -m app.local_learn` chạy nền ngay trên máy chủ —
  học file mới thả qua Samba, nhận file đổi/đổi tên, báo file mất — với chính
  sách duyệt thường (không cờ tự duyệt). Thẻ thăm dò mỗi 10 giây, hiện đuôi
  nhật ký (`data/quet_kho.log`) và báo khi xong; cả kho 35.000 file mất
  khoảng 10 phút. Không bao giờ chạy hai lượt song song: đang có lượt quét
  (kể cả do IT chạy từ SSH) thì nút bị khoá.

Mọi thao tác ghi vào `audit_log` (`kho_hoc`, `kho_go`, `kho_tao_thu_muc`).
API tương ứng: `GET /kho/cay`, `GET /kho/tim`, `POST /kho/tai-len`, `POST
/kho/hoc`, `POST /kho/go`, `POST /kho/thu-muc` (`hds-ai/app/kho.py`).

### 4.9 CRM và hệ thống ngoài đẩy hồ sơ vào kho — API tích hợp (28/09/2026)

Quyết định 28/09/2026: **CRM của công ty là nơi duy nhất thêm/sửa hồ sơ khách và
hợp đồng**; kho của trợ lý chỉ nhận bản sao qua API. Đặc tả đầy đủ cho đội CRM:
**`deploy/API_TICH_HOP.md`**. Phía IT cần biết:

- **Cấp khoá:** Quản trị → **Khoá API & tích hợp** → *Cấp khoá mới* → bộ quyền
  *CRM* → đặt tên nguồn `crm` → sao chép khoá `hdsi_…` gửi đội CRM (chỉ hiện
  một lần). Khoá này KHÁC khoá `hds_…` trên thẻ tài khoản khách: không gắn với
  người dùng, mang danh sách quyền tick được (`khach:*`, `tai_lieu:*`, `chat`).
  Mất khoá: *Thu hồi* rồi cấp khoá mới **cùng tên nguồn** — dữ liệu đã gửi vẫn
  nhận ra.
- **Tệp CRM gửi nằm ở đâu:** đúng thư mục khách trong kho (`9. HỒ SƠ KHÁCH
  HÀNG/<mã>. <tên>/<thư mục con>/`), danh tính `local:…` như tệp thả tay, nên bộ
  quét 3 phút thấy "không đổi" và không học lại; màn 360°, nút Tải về, phân
  quyền theo khách đều như cũ. Ánh xạ mã CRM ↔ tệp ở bảng `tich_hop_tai_lieu`.
- **Học nền một luồng**, giữ cùng khoá tệp `/tmp/hds-ai-quet-kho.lock` với cron
  quét kho nên hai bộ học không chạy chồng. Máy chủ khởi động lại thì tài liệu
  còn `da_nhan/dang_hoc` được xếp lại hàng ở lời gọi API đầu tiên.
- **Mã khách mới** do máy chủ cấp = mã số lớn nhất hiện có + 1, đếm cả CSDL lẫn
  tên thư mục trên đĩa (1.237 thư mục khách trống chưa có bản ghi `clients`).
- **Khi CRM vận hành thật:** bật **Cài đặt AI → Khoá ghi ngăn Hồ sơ khách hàng
  từ web** (`kho_khach_chi_doc=true`: web không tải lên / tạo thư mục trong ngăn
  khách nữa, API vẫn ghi) và đặt Samba **chỉ đọc** cho ngăn khách — thêm
  `read only = yes` cho khối chia sẻ ngăn khách hoặc `write list =` rỗng, rồi
  `sudo systemctl reload smbd`. Không làm bước này là vẫn hai nơi cùng ghi.
- **Chẩn đoán:** `SELECT trang_thai, count(*) FROM tich_hop_tai_lieu GROUP BY 1;`
  · dòng `loi` có cột `loi` ghi lý do · nhật ký hệ thống lọc `tich_hop_*` ·
  `GET /integration/v1/me` với khoá của CRM trả `queued` = số tệp đang xếp
  hàng.
- Sao lưu: hai bảng mới nằm trong CSDL nên `sao-luu.sh` đã bao gồm; **CSDL riêng
  của CRM không thuộc bản sao lưu này** — đội CRM tự lo.

**Cập nhật 29/09/2026 — máy chủ là nơi giữ bản gốc DUY NHẤT, CRM chỉ là đầu cầu:**
- CRM tải về được mọi tệp của hồ sơ khách và hồ sơ nhân viên (kể cả tệp cũ), gắn
  mã cho tệp cũ, có bộ API nhân viên (`/integration/v1/employees/*`, ngăn `8. HỒ SƠ
  NHÂN SỰ`). Bộ quyền *CRM* nay có 7 quyền; khoá đã cấp trước thì bấm **Sửa
  quyền** tick thêm `employees:read`, `employees:write` — chuỗi khoá không đổi.
- 29/09/2026 API công khai đổi sang tiếng Anh: `/integration/v1/*`, tên trường
  và mã quyền tiếng Anh (`clients:read`…); mã cũ vẫn được hiểu, `schema.sql` tự
  đổi khoá đã cấp. Đặc tả: `deploy/API_TICH_HOP.md`.
- Bản cũ không mất: trước khi ghi đè / đổi tên / gỡ, bản hiện tại được chép sang
  `data/_phien_ban/<nguồn>/<mã ngoài>/` (đổi chỗ bằng `DATA_PHIEN_BAN` trong
  `.env`), ghi ở bảng `tich_hop_phien_ban`.
- `sao-luu.sh` nay sao lưu thêm `data/_da_go` và `data/_phien_ban` (cộng dồn,
  không `--delete`), và hiểu `DATA_LIB=./data/raw` là tương đối với thư mục
  backend. **Kiểm tra lịch sao lưu có đang chạy:** `bash deploy/sao-luu.sh
  --status` — 29/09/2026 đo thấy crontab KHÔNG còn dòng sao lưu, lượt cuối là
  16/09; đặt lại bằng `bash deploy/sao-luu.sh --install-cron`.
- CRM được tải toàn bộ hồ sơ khách + nhân sự bằng khoá `hdsi_` → coi khoá như mật
  khẩu quản trị; nên giới hạn `/api/integration/` trong nginx chỉ nhận IP máy CRM.

## 5. TÊN MIỀN VÀ HTTPS

**Máy chủ HDS ra Internet qua Cloudflare Tunnel** (viết lại 11/11/2026 — bản cũ của mục này mô tả
bản ghi A + `go-public.sh` + certbot, không còn là đường đang chạy). Dịch vụ `cloudflared` trên máy chủ
mở kết nối RA Cloudflare; Cloudflare nhận HTTPS của người dùng rồi chuyển vào `http://localhost:80`
(nginx). Vì vậy:

- **Không** cần IP công khai, **không** mở cổng router, **không** certbot — chứng chỉ HTTPS do Cloudflare cấp và gia hạn.
- nginx chỉ cần nghe **cổng 80** nội bộ, `server_name` không quan trọng (`setup.sh` để trống tên miền).
- **Đừng chạy `go-public.sh` hay `certbot --nginx` trên máy này**: chúng thêm khối 443 + chuyển hướng
  HTTP→HTTPS vào nginx, tunnel đang trỏ vào cổng 80 sẽ bị đẩy vòng chuyển hướng / mất đường vào.
  `go-public.sh` nay tự dừng khi thấy `cloudflared`.

### 5.1 Kiểm tra tunnel

```bash
systemctl status cloudflared              # phải active (running)
journalctl -u cloudflared -n 40 --no-pager
curl -sI http://localhost | head -1       # nginx nội bộ phải trả 200/301 — tunnel trỏ vào đây
```

Web không vào được từ Internet mà `curl` nội bộ vẫn chạy → lỗi nằm ở tunnel (dịch vụ dừng, token bị thu
hồi, Public Hostname bị sửa trên Cloudflare). `sudo systemctl restart cloudflared` rồi xem log.

### 5.2 Dựng tunnel cho máy mới / gắn thêm tên miền

1. Tên miền phải nằm trong tài khoản **Cloudflare** (Add site → đổi nameserver ở nhà cung cấp tên miền
   sang cặp Cloudflare cho).
2. Cloudflare dashboard → **Zero Trust → Networks → Tunnels → Create a tunnel** → *Cloudflared* → đặt
   tên. Dashboard in lệnh cài kèm token — chạy trên máy chủ:
   ```bash
   # ví dụ — lệnh thật lấy từ dashboard, đã kèm token:
   curl -L https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb -o cloudflared.deb
   sudo dpkg -i cloudflared.deb
   sudo cloudflared service install <TOKEN-TỪ-DASHBOARD>
   ```
3. Trong tunnel → **Public Hostname → Add**: `<tên-miền>` → Service **HTTP** → `localhost:80`.
   Đổi / thêm tên miền sau này cũng làm ở đây — **không sửa gì trên máy chủ**.

**Không cần** làm gì thêm khi đổi tên miền: giao diện gọi API bằng đường dẫn tương đối `/api` nên **không
phải build lại**; `CORS_ORIGINS` phải **để trống**; không có cấu hình tên miền nào trong CSDL. Riêng tài
liệu gửi khách/CRM (`deploy/API_KHACH_HANG.md`, `deploy/API_TICH_HOP.md`) viết `<tên-miền>` — điền tên thật
khi gửi.

**Một người dùng lỗi mạng còn cả công ty bình thường?** Trình duyệt người đó có lưu địa chỉ backend cũ (ai
đó từng bấm "Cấu hình kết nối"). Sửa: F12 → Application → Local Storage → xoá khoá `hds_api_base_url`, tải lại trang.

### 5.3 Dùng trong mạng nội bộ / Tailscale

Không qua Internet vẫn vào được bằng `http://<IP LAN>` hoặc `http://<IP Tailscale>` (nginx cổng 80).

### 5.4 Máy KHÔNG dùng Tunnel — bản ghi A + `go-public.sh` + certbot

Chỉ cho máy có IP công khai (VPS) hoặc mở được cổng 80/443 trên router:

1. Tạo bản ghi **A** `<tên-miền>` → IP công khai (`curl -s https://ifconfig.me`); kiểm tra `getent hosts <tên-miền>`.
2. `sudo bash deploy/go-public.sh <tên-miền> <email>` — dò IP, thử mở cổng bằng UPnP, gắn thêm tên tạm
   `hds-ai.<IP>.sslip.io`, xin chứng chỉ Let's Encrypt cho từng tên đã trỏ đúng. DNS chưa trỏ thì chỉ in
   hướng dẫn; trỏ xong chạy lại, chạy nhiều lần không hỏng gì.
3. Đổi tên miền: `go-public.sh` chỉ **thêm** tên. Gỡ tên cũ bằng tay trong `/etc/nginx/sites-available/hds-ai`
   (sao lưu trước; xoá tên khỏi mọi `server_name` và khối `if ($host = …)` certbot sinh), `sudo nginx -t &&
   sudo systemctl reload nginx`, rồi `sudo certbot delete --cert-name <tên cũ>` và sửa `DOMAIN` trong `deploy/deploy.env`.
4. Cạm bẫy: sau khi có HTTPS, `http://<IP LAN>` có thể trả 404 (khối certbot chỉ phục vụ đúng tên miền);
   không script nào cấu hình tường lửa — `ufw` bật thì `sudo ufw allow 80,443/tcp`; gia hạn chứng chỉ nhờ
   `certbot.timer` của Ubuntu (`sudo certbot renew --dry-run` để thử).

`setup.sh` chạy lại **không ghi đè** nginx đang có (từ 11/11/2026); chỉ `--ghi-de-nginx` mới viết lại từ mẫu
(sao lưu `.bak` trước). `update.sh` không ghi đè tệp này, nhưng CÓ vá tại chỗ vài dòng (tắt đệm, no-cache cho
`index.html`) — xem khối nginx trong `update.sh` trước khi chỉnh tay.

---

## 6. CẬP NHẬT PHIÊN BẢN MỚI

**Đường đi của mã (chốt 16/09/2026): máy phát triển → GitHub → máy chủ.**
Không chép tệp thẳng vào máy chủ, kể cả khi chỉ sửa một dòng — làm vậy là máy
chủ và GitHub lệch nhau, lần cập nhật sau dừng giữa chừng.

```bash
cd ~/hds-ai-full
sudo bash deploy/update.sh
```

`update.sh` tự kéo mã từ GitHub ở bước 0 (không phải `git pull` tay nữa).
Deploy đúng thứ đang có trên đĩa, bỏ qua bước kéo: thêm `--khong-keo-ma`.

**Khi bước 0 báo "máy chủ đã lệch nhánh với GitHub":** ai đó đã sửa/commit
thẳng trên máy chủ, hoặc lịch sử trên GitHub vừa được viết lại. Kiểm phần lệch
THẬT rồi lấy đúng bản trên GitHub:

```bash
git diff --stat --ignore-cr-at-eol HEAD origin/main   # xem khác gì thật sự
git fetch origin && git reset --hard origin/main      # lấy đúng bản GitHub
```

`git reset --hard` **không** đụng `hds-ai/.env` và `deploy/deploy.env` vì hai
tệp này nằm ngoài git (`.gitignore`). Đừng chạy `git clean` — lệnh đó mới xoá
chúng.

**Sau đợt cập nhật 11/11/2026** (system prompt nội bộ viết gọn lại, mục làm rõ trong câu trả lời đổi tên thành
*"Cần làm rõ để tư vấn chắc chắn hơn"*): máy nào đã lưu `prompt_internal` riêng trong `app_settings` (từng sửa
phong cách tư vấn trên web) vẫn dùng bản cũ — vào **Quản trị → Cài đặt AI → bấm "Khôi phục mặc định"** ở ô
prompt nội bộ thì mới nhận bản mới.

`update.sh` chạy các bước theo đúng thứ tự: kéo mã (bước 0) → cài thư viện Python → bổ sung công cụ OCR/Office còn thiếu → **chạy toàn bộ test** → **nạp lược đồ CSDL** → build giao diện → khởi động lại backend + nginx.

**Test là cổng chặn**: test hỏng thì backend cũ vẫn chạy nguyên, code mới không được khởi động, và từ 11/11/2026 test chạy **trước** migration nên CSDL cũng chưa bị đụng. Test chạy ngay trên máy production — test nào chạm CSDL thật hay gọi mạng là test sai.

Gặp lỗi:

| Thông báo | Xử lý |
|---|---|
| `Hãy chạy bằng quyền root` | thêm `sudo` |
| `Không kéo được mã: máy chủ đã lệch nhánh` | xem hai lệnh ở đầu mục 6 |
| `Thiếu APP_DB_PASSWORD trong .env` | `hds-ai/.env` bị hỏng/thiếu — khôi phục từ bản chép tay |
| `Migration schema thất bại` | đọc lỗi psql phía trên; kiểm tra `docker ps \| grep hds-postgres` |
| `Backend test thất bại` | chạy tay `cd hds-ai && .venv/bin/python -m unittest discover -s tests -v`; cần thì `git checkout <commit cũ>` rồi update lại |
| `Build frontend thất bại` | giao diện cũ vẫn đang được phục vụ; xem log npm |
| `Backend lỗi` | `journalctl -u hds-ai-backend -n 40 --no-pager` |

### Update xong mà người dùng bảo "vẫn lỗi cũ"

Gần như luôn là **trình duyệt còn chạy bản cũ**, không phải mã chưa lên. Tab mở sẵn từ trước không tải gì cả; tab mở mới vẫn có thể lấy `index.html` trong cache (Cloudflare gắn `max-age` 4 giờ cho file JS). Từ 06/09/2026 có ba lớp chống:

1. **nginx** trả `Cache-Control: no-cache` cho `index.html` (update.sh tự chèn vào cấu hình cũ) — mở tab mới là thấy bản mới.
2. **Dải vàng "HDS AI vừa có bản cập nhật — Tải lại ngay"** tự hiện trên tab đang mở: giao diện cứ 5 phút và mỗi lần quay lại tab lại đối chiếu tên bundle với `index.html` trên máy chủ.
3. **Dấu bản build** in ở chân khung chat (`HDS Law Firm — … · a1b2c3d-0609.0227`), tooltip logo và hộp *Cấu hình kết nối*. `update.sh` in cùng dấu đó (`Đã build bản …`). Hai dấu khác nhau → bấm **Ctrl+Shift+R**.

Ảnh chụp lỗi mà cả thanh địa chỉ lẫn DevTools cũng mờ là mờ ở tầng máy/công cụ chụp — trang web không thể làm mờ khung trình duyệt.

---

## 7. SAO LƯU VÀ PHỤC HỒI

> **Từ 15/09/2026 có script sao lưu + lịch hằng đêm** (`deploy/sao-luu.sh`, không cần root).
> Bản sao mặc định nằm ở `~/hds-backup` **cùng ổ với bản gốc** — chống được xoá nhầm,
> KHÔNG chống được hỏng ổ. Gắn ổ ngoài/ổ mạng rồi đặt `HDS_BACKUP_DIR` trong `hds-ai/.env`.
> Từ 03/10/2026 `--status` và cuối mỗi lượt sao lưu in dòng **⚠ CẢNH BÁO … CÙNG Ổ** cho tới khi làm việc này.

### 7.0 Script sao-luu.sh (cách chính thức)

```bash
bash deploy/sao-luu.sh --run            # sao lưu ngay: pg_dump -Fc + rsync kho (lần đầu ~15 phút, sau đó nhanh)
bash deploy/sao-luu.sh --run --chi-db   # chỉ CSDL (vài phút)
bash deploy/sao-luu.sh --restore-test   # phục hồi bản mới nhất vào CSDL TẠM rồi đếm bảng/tài liệu/đoạn — CSDL thật không bị đụng
bash deploy/sao-luu.sh --status         # bản gần nhất, dung lượng, lịch
bash deploy/sao-luu.sh --install-cron   # 02:30 hằng đêm (crontab của user chạy backend)
```

- Đích: `$HDS_BACKUP_DIR/db/hdsai-YYYYmmdd-HHMM.dump` (định dạng `pg_restore`, giữ **3 bản** mới nhất từ 01/10/2026 — mỗi bản ~11 GB; đổi bằng `HDS_BACKUP_KEEP=N` trong `hds-ai/.env`),
  `$HDS_BACKUP_DIR/kho/` (rsync `--delete` của kho tài liệu), `$HDS_BACKUP_DIR/env.backup` (bản chép `.env`, quyền 600).
- Nhật ký: `hds-ai/data/sao_luu.log` (lượt gần nhất) và `hds-ai/data/sao_luu_lich_su.log` (một dòng mỗi lượt, có `rc=`).
- Lượt đầu tiên chạy 15/09/2026: CSDL 3,9 GB + kho 71 GB trong 14 phút, thử phục hồi đạt.
- **Mỗi tháng chạy `--restore-test` một lần** — bản sao chưa từng phục hồi được thì chưa phải bản sao.

### 7.1 Sao lưu bằng tay — CHỈ khi không dùng được sao-luu.sh

> Đừng đặt thêm cron dưới đây khi đã có lịch `sao-luu.sh --install-cron`: hai lịch cùng
> chạy 02:30 là hai lượt pg_dump ~11 GB chồng nhau, và bản tay KHÔNG tự xoay vòng — ổ
> 468 GB đầy sau vài tuần. Cách chính thức là mục 7.0 (giữ 3 bản, có `--restore-test`).

```bash
mkdir -p /root/backup && chmod 700 /root/backup
docker exec hds-postgres pg_dump -U hds -Fc hdsai > /root/backup/hdsai_$(date +%F).dump
```

**Và kho tài liệu** — từ khi bỏ Drive, đây là bản gốc duy nhất:

```bash
rsync -a --delete /home/pc/hds-ai-full/hds-ai/data/raw/ /mnt/backup/kho-tai-lieu/
```

Đặt lịch hằng đêm 02:30 (`sudo crontab -e`) — nhớ escape dấu `%`:

```cron
# 02:30 — cơ sở dữ liệu
30 2 * * * /usr/bin/docker exec hds-postgres pg_dump -U hds -Fc hdsai > /root/backup/hdsai_$(date +\%F).dump 2>>/root/backup/pg_dump.err
# 03:00 — kho tài liệu (BẢN GỐC DUY NHẤT) ra ổ ngoài
0 3 * * * /usr/bin/rsync -a --delete /home/pc/hds-ai-full/hds-ai/data/raw/ /mnt/backup/kho-tai-lieu/ 2>>/root/backup/rsync.err
```

Ngoài CSDL, chép tay và cất nơi an toàn (những thứ này không nằm trong dump):
`hds-ai/.env`.

Nếu buộc phải làm tay: tự xoá bản cũ (mỗi bản ~11 GB — giữ 3 bản như script), và **chép một bản ra máy khác** — dump nằm cùng ổ với CSDL thì ổ hỏng là mất cả hai. Phục hồi thử bằng `pg_restore` vào CSDL tạm (mục 7.2) — script có sẵn `--restore-test`.

> Bản dump chứa **toàn bộ hồ sơ khách hàng**. Thư mục quyền 700, không đưa lên GitHub hay dịch vụ lưu trữ công khai, chép ra ổ ngoài thì cân nhắc mã hoá.

### 7.2 Phục hồi

Bản do `sao-luu.sh` tạo (`~/hds-backup/db/*.dump`) cũng là định dạng `pg_restore`:

```bash
docker exec -i hds-postgres pg_restore -U hds -d hdsai --clean --if-exists < ~/hds-backup/db/hdsai-20260915-1353.dump
sudo systemctl restart hds-ai-backend
```

Kiểm tra phục hồi thành công (không có script tự động, làm 4 bước):

```bash
docker exec -i hds-postgres psql -U hds -d hdsai -tAX -c \
  "SELECT count(*) FROM documents; SELECT count(*) FROM chunks;"   # so với số trước khi restore
sudo bash deploy/kiem-tra-vector.sh                                # không được có dòng ✘
cd hds-ai && .venv/bin/python -m tests.test_security               # không được có dòng [HỎNG]
```
rồi vào web hỏi một câu thật, xem có trả về trích dẫn không.

### 7.3 Bản sao lưu do script học lại tạo ra

`hoc-lai-*.sh` tự dump 2 bảng trước khi xoá, ra `/var/backups/hds-ai-tailieu-*.sql.gz` (hoặc `$HOME` nếu không ghi được `/var/backups`). Đây là **SQL thuần nén gzip**, `pg_restore` không đọc được:

```bash
gunzip -c /var/backups/hds-ai-tailieu-20260826-101500.sql.gz | docker exec -i hds-postgres psql -U hds -d hdsai
```

---

## 8. QUẢN LÝ NGƯỜI DÙNG VÀ PHÂN QUYỀN

### 8.1 Làm được trên web (admin: **Quản trị → Người dùng & Phòng ban**)

| Việc | Cách |
|---|---|
| Tạo tài khoản | Form **Thêm người dùng**. Để trống ô mật khẩu → máy chủ sinh **mật khẩu tạm ngẫu nhiên**, hiện **đúng một lần** dưới thẻ tài khoản; chép và gửi riêng cho người đó. Lần đăng nhập đầu web bắt họ đổi (≥ 8 ký tự, có chữ và số) |
| Sửa họ tên / vai / phòng ban / hồ sơ khách | Nút **Sửa** trên thẻ tài khoản (22/09/2026 — trước đó phải SQL) |
| Đặt lại mật khẩu cho người quên | Nút **Đặt lại mật khẩu** → mật khẩu tạm mới hiện một lần, người dùng bị bắt đổi ở lần đăng nhập kế |
| Khoá / mở tài khoản (nghỉ việc, nghi lộ) | Nút **Khoá** / **Mở khoá**. Khoá = chặn đăng nhập + thu khoá API, giữ nguyên dữ liệu và nhật ký. Không tự khoá mình, không khoá admin cuối cùng |
| Cấp/thu quyền duyệt | Bấm nút **Có quyền duyệt / Không có quyền duyệt** trên thẻ tài khoản |
| Cấp/thu quyền xem công nợ | Nút **Xem được công nợ / Không xem công nợ** |
| Cấp/thu khoá API cho khách | Nút **Cấp khoá API / Thu hồi khoá API** (chỉ tài khoản khách) |
| Đặt hạn mức câu hỏi/tháng | Ô **Hạn mức** lúc tạo tài khoản khách (0 = không giới hạn) |

Tài khoản khách (`client_*`) **bắt buộc** gắn với một khách hàng. Bản ghi khách được tạo tự động từ tên thư mục khách trong kho, hoặc bằng SQL.

### 8.1b Tài khoản khách: gắn hồ sơ khách và mở từng chức năng (20/09/2026)

**Quản trị → Người dùng & Phòng ban → Thêm người dùng.** Chọn vai `client_*`
thì ô **Khách hàng liên kết** trở thành bắt buộc — đó là thứ quyết định tài
khoản nhìn thấy hồ sơ của ai. Máy chủ từ chối tạo tài khoản khách không gắn
hồ sơ, và cũng từ chối gắn hồ sơ khách cho tài khoản nội bộ.

**Nhìn tài khoản nào của khách nào ở đâu:**

| Chỗ | Hiện gì |
|---|---|
| Danh sách người dùng | Dòng tên khách + mã khách ngay dưới email |
| Chính người khách khi đăng nhập | Tên hồ sơ khách in ở chân menu trái, thay cho tên vai |
| Nhật ký hệ thống | Dòng *Khách: …* dưới email người thao tác |

**Ô tick "Chức năng được dùng"** có 5 mục: hỏi đáp, đính kèm tệp, xem và tải
tài liệu của mình, kiểm tra pháp lý & rà soát rủi ro, soạn tài liệu. Không tick
gì thì theo mặc định của vai: **khách chỉ hỏi đáp**, nhân viên nội bộ mở hết.
Tài khoản đã tạo thì bấm thẳng vào các nhãn chức năng trong danh sách để bật
tắt, không phải tạo lại.

**Hạn mức câu hỏi mỗi tháng** đặt ở cùng biểu mẫu (0 = không giới hạn); danh
sách hiện *N câu hỏi/tháng · đã dùng M*.

> **Mở chức năng KHÔNG nới quyền dữ liệu.** Bật hết cho một tài khoản khách thì
> họ vẫn chỉ thấy hồ sơ của chính mình: `rag.can_open_doc` chặn theo mã khách,
> và khoá dòng RLS chặn ở tầng CSDL. Hai lớp đó độc lập với ô tick.

---

### 8.2 Chỉ làm được bằng SQL

Mở psql: `docker exec -it hds-postgres psql -U hds -d hdsai`

Khoá/mở tài khoản, đổi phòng ban, đặt lại mật khẩu **đã lên web** (mục 8.1) —
SQL bên dưới chỉ là đường lui khi không vào được web (ví dụ admin duy nhất bị
khoá nhầm):

```sql
-- Mở lại tài khoản admin khi không còn admin nào vào được web
UPDATE users SET active=true WHERE email='admin@hdslaw.vn';

-- Thêm phòng ban mới
INSERT INTO departments (code, name) VALUES ('m-a', 'Mua bán - Sáp nhập');

-- Tạo khách hàng mới (không có endpoint tạo khách)
INSERT INTO clients (name, code, department_id) VALUES ('Công ty ABC', 'ABC', 1);

-- Sửa ma trận quyền: cho trợ lý mở được mẫu hợp đồng
UPDATE access_rules SET can_open=true
 WHERE role_level='tro_ly' AND doc_type='mau_hd';    -- hiệu lực NGAY, không cần restart
```

**Đặt lại mật khẩu quên**: nút **Đặt lại mật khẩu** trên web. Chỉ khi quên
mật khẩu của **admin duy nhất** mới cần dòng lệnh:

```bash
# chạy bằng user đang chạy backend (máy chủ HDS: pc), trong thư mục hds-ai của repo
cd ~/hds-ai-full/hds-ai && .venv/bin/python -m app.seed_accounts --reset-admin
```

### 8.3 Ma trận quyền mặc định

`access_rules` quyết định **vai nào ở phòng nào mở được loại tài liệu nào**. Mặc định sau khi seed:

- **admin / ban_qt**: không có dòng nào — mặc định thấy hết (công nợ vẫn phải cấp riêng cho ban_qt).
- **truong_bph**: mở được cả 13 loại (hồ sơ khách vẫn giới hạn trong phòng mình).
- **chuyen_vien**: mở hầu hết, **trừ** bản án, hồ sơ nhân sự; mẫu hợp đồng và nhãn hiệu tuỳ phòng.
- **tro_ly**: chỉ mở luật, án lệ, thư mẫu, quy trình, khác.
- **Khách**: Free = chỉ luật · Plus = thêm quy trình, thư mẫu, hồ sơ/hợp đồng/tư vấn của chính họ · Pro = thêm án lệ, mẫu hợp đồng. **Công nợ chặn với cả ba gói.**

Không có dòng khớp = **từ chối**. Thêm `doc_type` mới mà quên thêm dòng thì không ai mở được (trừ admin/ban_qt).

### 8.4 Ba lớp bảo vệ dữ liệu khách

1. **RLS trong PostgreSQL** — câu truy vấn tìm kiếm không có điều kiện phân quyền; chính CSDL từ chối trả dòng. Prompt injection không vượt được vì nó chỉ tác động tới model, không tác động tới CSDL.
2. **`can_open_doc` trong ứng dụng** — chốt thứ hai cho các đường mở/tải file (những đường này mở phiên admin nên RLS không áp).
3. **Công nợ chặn trước tiên** — kiểm tra trước cả quyền Ban QT.

Kiểm tra ba lớp còn nguyên:
```bash
cd hds-ai && .venv/bin/python -m tests.test_security
```

---

## 9. CÀI ĐẶT AI — BẢNG THAM SỐ

**Quản trị → Cài đặt AI** (chỉ admin). Mọi thay đổi có hiệu lực **ngay ở câu hỏi tiếp theo**, không cần khởi động lại.

| Tham số | Mặc định | Ý nghĩa | Khi nào chỉnh |
|---|---|---|---|
| **Model sinh câu trả lời** | `hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q3_K_XL` (Qwen3.8-27B) | Model trả lời | Chỉ đổi sang model đã `ollama pull`; 14b/8b cũ đã xoá khỏi máy chủ (02/11/2026) |
| Model tạo vector | `bge-m3` | **Cố định, không có nút đổi** | Không bao giờ |
| Độ sáng tạo (`llm_temperature`) | 0.2 | 0 = bám tài liệu, 1 = phóng khoáng | Pháp lý nên để thấp |
| Số đoạn tham chiếu (`retrieval_top_k`) | 24 | Số đoạn tài liệu đưa vào mỗi câu | Chậm → giảm còn 4–6 |
| Trần ký tự tài liệu (`context_char_budget`) | 0 = không giới hạn | **Ảnh hưởng tốc độ mạnh nhất** | Chậm → đặt 6000 |
| Cắt mỗi đoạn (`chunk_char_limit`) | 0 = giữ trọn | Chặn một đoạn dài chiếm hết chỗ | Chậm → đặt 1500 |
| Ngưỡng liên quan (`min_relevance`) | 0.25 | Dưới ngưỡng bị loại | Bot trả lời lan man → tăng |
| Số lượt hỏi-đáp nhớ lại | 10 | Số lượt giữ NGUYÊN VĂN; phần cũ hơn dồn vào bản tóm tắt | Chậm → giảm còn 3 |
| **Bộ nhớ dài** (`history_summary_enabled`) | `true` | Hội thoại dài thì phần cũ được LLM cô đọng ở LUỒNG NỀN (không cộng thời gian chờ); prompt = tóm tắt + N lượt gần nhất | Máy CPU quá tải vì lượt tóm tắt nền → `false` |
| Trần tóm tắt (`history_summary_max_chars`) | 2500 | Độ dài tối đa bản tóm tắt (ký tự) — to hơn nhớ kỹ hơn, tốn ngữ cảnh hơn | Hiếm khi cần đổi |
| Trần độ dài trả lời (`llm_num_predict`) | -1 = không chặn | | Máy quá yếu → 700 |
| Cửa sổ ngữ cảnh (`llm_num_ctx`) | 32768 | **Trần vật lý duy nhất** | Thiếu RAM → 16384 |
| Số luồng CPU | 0 = tự quyết | Chỉ có tác dụng khi chạy CPU | Máy không GPU → bằng số nhân |
| **Bot đọc lại câu trả lời** (`answer_review`) | `auto` | `auto` = chỉ đọc lại khi có dấu hiệu chưa ổn (quá dài, bỏ lửng, lặp); `always` = mọi câu, **chậm gấp đôi**; `off` = tắt | Máy yếu và cần nhanh → `off` |
| **Chặn câu thiếu trích dẫn** (`strict_grounding`) | `true` | Câu trả lời dựa trên tài liệu mà không có `[Nguồn n]` hợp lệ thì bị chặn, không cho hiện | Chỉ tắt khi đang gỡ lỗi — tắt là mở cửa cho bot bịa |
| Số đoạn ứng viên (`retrieval_candidate_k`) | 300 | Hybrid search lấy rất rộng rồi mới xếp hạng lại. Ảnh hưởng thời gian *tìm*, không ảnh hưởng thời gian *viết* | Tìm chậm → giảm còn 150 |
| Trần đoạn mỗi tài liệu (`retrieval_max_chunks_per_doc`) | 8 | Chặn một file dài chiếm hết chỗ, ép nguồn đa dạng | Câu trả lời chỉ dựa vào một file → giảm còn 4 |
| **Phong cách tư vấn** ×4 | | Prompt hệ thống cho 4 kênh: nội bộ / cổng khách / website / **tab Kiểm tra pháp lý** (`prompt_legal_review` — giọng rà soát hồ sơ, khác hẳn giọng tư vấn) | Đổi giọng văn, quy tắc trích dẫn |
| **Bản đồ thư mục kho** | JSON | Tên thư mục trong kho → nhãn tài liệu | Thêm ngăn mới vào kho |
| **Gọi model qua API** (`cloud_enabled`) | `false` | Bật là dữ liệu câu hỏi **rời khỏi máy chủ** và mỗi lượt hỏi tốn tiền. Cần `ANTHROPIC_API_KEY` (hoặc `COMPAT_*`) trong `.env` | Cần lập luận pháp lý sâu hơn qwen3:14b |
| Phạm vi dữ liệu ra ngoài (`cloud_scope`) | `law_only` | `law_only` (chỉ văn bản pháp luật / án lệ / bản án) / `plus_attachments` / `all_but_finance`. Câu hỏi chạm dữ liệu ngoài phạm vi **không bị cắt xén** — nó tự chạy bằng model trên máy chủ. Công nợ chặn cứng ở mọi mức. **Từ 04/10/2026** tài liệu nội bộ không gắn khách (hồ sơ nhân sự, hợp đồng, mẫu, quy trình…) cũng bị giữ lại ở `law_only`/`plus_attachments` — trước đó chúng lọt qua. Dùng chung cho tính năng ChatGPT song song (mục dưới) | Muốn tab Kiểm tra pháp lý dùng cloud → `plus_attachments` |
| Model cloud (`cloud_model`) | `claude:claude-sonnet-5` | Tiền tố `claude:` (API Anthropic) hoặc `api:` (endpoint tương thích OpenAI — Qwen/DashScope, DeepSeek, OpenRouter) | Rẻ hơn → `claude:claude-haiku-4-5` |
| Kênh được gọi API (`cloud_channels`) | `internal` | **Không mở cho `public`** — đó là cửa cho người lạ gõ câu hỏi không giới hạn, mở cloud ở đó là mở hoá đơn cho người lạ bơm | Hiếm khi đổi |
| Độ sâu suy nghĩ (`cloud_effort`) | `medium` | Nút chỉnh chi phí chính sau khi đã chốt model | Rà soát hồ sơ → `high`; tra cứu thường → `low` |
| Trần ký tự cloud (`cloud_context_char_budget`) | 60000 | **Bắt buộc phải có**: qua API không còn `num_ctx` làm trần vật lý, prompt phình bao nhiêu hoá đơn theo bấy nhiêu | 0 = theo cửa sổ thật của model (rất đắt) |
| Trần token trả lời cloud (`cloud_max_tokens`) | 8000 | Khác `llm_num_predict` vì API tính tiền theo token sinh ra | Câu trả lời bị cụt → tăng |
| Lui về local khi API hỏng (`cloud_fallback_local`) | `true` | Mất mạng hoặc hết quota mà không có đường lui là mất luôn trợ lý | Chỉ tắt khi đang tìm nguyên nhân lỗi |
| **Nguồn văn bản trên mạng** (`web_sources`) | không nguồn nào bật | Bộ quét định kỳ tải văn bản mới về kho — xem mục 4.7 | Thêm nguồn theo dõi |

> **Cảnh báo cửa sổ ngữ cảnh:** prompt dài hơn `llm_num_ctx` bị Ollama cắt **phần đầu** — đúng chỗ chứa dữ liệu công ty. Giao diện hiện cảnh báo vàng "Ngữ cảnh đã chạm trần" trong bảng thời gian khi việc này xảy ra. Gặp cảnh báo thì giảm *Trần ký tự tài liệu*, đừng tăng `num_ctx` vô tội vạ (tốn RAM).
>
> **Cạm bẫy:** dòng cài đặt trong CSDL luôn thắng giá trị mặc định trong mã nguồn. Sau khi nâng cấp, nếu một tham số "không chịu đổi", có thể còn dòng cũ trong bảng `app_settings` — dùng nút **Về mặc định** để xoá dòng đó.

### ChatGPT làm việc song song — soát đầu ra · "Xem câu trả lời khác" (04/10/2026)

Câu trả lời chính **vẫn do Qwen trên máy chủ viết**. Hai việc phụ gọi model ngoài
(mặc định ChatGPT qua API OpenAI):

| Tính năng | Người dùng thấy | Ghi ở đâu |
|---|---|---|
| **Soát đầu ra** | Dưới câu trả lời: nút *Soát bằng ChatGPT* (hoặc tự chạy) → huy hiệu **ổn / cần xem lại / có sai sót**, bấm vào xem từng vấn đề + gợi ý sửa | `messages.ai_soat` |
| **Xem câu trả lời khác** | Nút *Xem câu trả lời khác* → khung riêng bên dưới, chữ chảy dần, có panel nguồn riêng; *Hỏi lại* / *Thu gọn* | `messages.ai_khac` |

**Bật (hai bước, mặc định đều TẮT):**

1. IT điền khoá vào `hds-ai/.env` rồi khởi động lại backend — Claude/trợ lý không điền khoá hộ:
   ```bash
   OPENAI_API_KEY=sk-...        # khoá dự án trên platform.openai.com, đặt hạn mức chi tiêu ở đó
   ```
   `COMPAT_BASE_URL` để `https://api.openai.com/v1` (mặc định). Đã trỏ `COMPAT_BASE_URL` sang
   DashScope/DeepSeek thì model `api:gpt-…` sẽ không gọi được — khi đó dùng model của nhà đó
   hoặc `claude:…` (cần `ANTHROPIC_API_KEY`).
2. Admin vào **Cài đặt AI → thẻ "ChatGPT làm việc song song"**: thẻ báo khoá đã có chưa, số lượt
   và chi phí ước tính tháng này; chọn chế độ rồi bấm *Lưu cài đặt ChatGPT*.

| Tham số | Mặc định | Ý nghĩa |
|---|---|---|
| `ai_soat_che_do` | `tat` | `tat` / `nut` (người dùng bấm) / `tu_dong` (soát ngay sau mỗi câu trả lời vừa viết) |
| `ai_soat_model` | `api:gpt-5-mini` | `api:<tên>` = OpenAI, `claude:<tên>` = Anthropic. OpenAI đổi tên model thường xuyên — gõ đúng tên đang bán |
| `ai_soat_effort` | `low` | Độ sâu suy nghĩ khi soát |
| `ai_soat_thay_doc_lai` | `false` | Khi soát **tự động**: bỏ lượt Qwen tự đọc lại câu dài (đỡ 30–60 giây). Chỉ bỏ khi lượt đó chắc chắn soát được |
| `ai_khac_bat` | `false` | Hiện nút "Xem câu trả lời khác" |
| `ai_khac_model` / `ai_khac_effort` | `api:gpt-5` / `medium` | Model trả lời khác |
| `ai_ngoai_che_dinh_danh` | `true` | Che CCCD/CMND, điện thoại, email, mã số thuế, số tài khoản, **tên khách trong bảng `clients`** trước khi gửi |
| `ai_ngoai_tran_luot_thang` | 500 | Trần lượt gọi mỗi tháng (soát + trả lời khác). 0 = không giới hạn. Hết lượt → nút báo 429 |
| `ai_ngoai_max_tokens` | 12000 | Trần token sinh ra mỗi lượt (gpt-5 tính cả phần suy nghĩ) |

**Dữ liệu nào rời máy chủ** — theo `cloud_scope` (dùng chung với nhánh API ngoài):

- Chỉ kênh nội bộ, chỉ câu trả lời trong hội thoại **của chính người bấm**.
- `law_only`: gửi câu hỏi + đoạn văn bản pháp luật/án lệ/bản án. Hồ sơ khách, tài liệu nội bộ,
  file đính kèm, dữ liệu công ty, bản tóm tắt hội thoại và các câu trả lời cũ trong lịch sử bị **bỏ
  khỏi phần gửi đi** (câu trả lời khác ghi rõ "không dựa trên …"). Câu trả lời đã **trích dẫn**
  nguồn ngoài phạm vi, hoặc dựa trên dữ liệu công ty (đếm nhân sự, vụ việc…) → **không soát**
  (huy hiệu khoá "Không gửi ChatGPT soát" kèm lý do) — gửi câu trả lời là gửi luôn nội dung nguồn.
- `plus_attachments`: thêm file người dùng tự đính kèm. `all_but_finance`: mọi thứ trừ công nợ.
- Công nợ/tài chính không bao giờ gửi. Không có đường lui về Qwen khi API hỏng — nút báo lỗi thật.
- Mỗi lượt gọi ghi vào **Nhật ký hệ thống** (`audit_log`, hành động `ai_soat` / `ai_khac`: model,
  thời gian, chi phí ước tính, số chỗ đã che) — đó cũng là nguồn đếm trần lượt tháng.

**Chi phí tham khảo** (giá OpenAI trong `app/models.py → OPENAI_PRICES`, sửa khi họ đổi giá):
một lượt soát gpt-5-mini ≈ 10–20 nghìn token vào + 1–2 nghìn ra → khoảng **0,5–1 cent**; một câu
trả lời khác gpt-5 ≈ 20–25 nghìn token vào + 3–6 nghìn ra (gồm phần suy nghĩ) → khoảng **6–9 cent**.

| Triệu chứng | Nguyên nhân / xử lý |
|---|---|
| Không thấy nút dưới câu trả lời | Chưa bật trong Cài đặt AI, hoặc `.env` chưa có khoá (thẻ cài đặt báo "chưa có") — sửa `.env` xong phải khởi động lại backend. Trình duyệt giữ cấu hình nút 60 giây |
| "API từ chối yêu cầu (HTTP 400)… model not found" | Tên model sai/đã ngừng bán → sửa `ai_soat_model` / `ai_khac_model` |
| "Model ngoài trả về rỗng" | gpt-5 tiêu hết trần token cho phần suy nghĩ → tăng `ai_ngoai_max_tokens` hoặc hạ độ sâu suy nghĩ |
| "API lỗi HTTP 401 / 429" từ OpenAI | Khoá sai / hết hạn mức chi tiêu trên tài khoản OpenAI (khác trần lượt tháng của HDS) |
| "Đã dùng hết N lượt…" | Trần `ai_ngoai_tran_luot_thang` — nâng trong Cài đặt AI |

Tham số `max_tokens`/`temperature` mà model suy luận của OpenAI không nhận, và lỗi "organization
must be verified to stream" được backend **tự sửa và gửi lại** (xem `models._sua_body_theo_loi`) —
không cần cấu hình gì.

---

### GPU 16GB: kiểm model có đang nằm trọn trên card không

Có GPU không có nghĩa Ollama đang dùng trọn nó. Ca kinh điển: `llm_num_ctx`
đặt to làm (trọng số + bộ nhớ ngữ cảnh KV) vượt VRAM → Ollama **lặng lẽ chẻ
model CPU/GPU**, tốc độ rơi từ vài chục token/giây xuống một chữ số — nhìn hệt
như máy không có GPU.

```bash
bash deploy/kiem-tra-gpu.sh
```

Đọc kết quả: mục 2 (`ollama ps`) cột PROCESSOR phải là **100% GPU**; mục 3 tốc
độ sinh ≥25 token/giây là mức GPU. Số liệu tham chiếu đo 09/2026 trên model cũ
qwen3:14b (card 16GB): `num_ctx=32768` cần ~9.3GB trọng số + ~10GB KV f16 = **vượt VRAM**; bật
nén KV (`OLLAMA_KV_CACHE_TYPE=q8_0` + `OLLAMA_FLASH_ATTENTION=1`, lệnh in sẵn
trong script) kéo về ~15.5GB — vừa khít. Model hiện hành Qwen3.8-27B (Q3_K_XL) có trọng
số lớn hơn nên càng dễ chẻ: luôn đo lại bằng script sau khi đổi model hay *Cửa sổ ngữ cảnh*;
vẫn chẻ thì hạ *Cửa sổ ngữ cảnh* trên web, trần ký tự tài liệu tự co theo.

### Nạp một lô lớn mà không muốn duyệt tay

**Từ 28/09/2026 không cần mục này trong vận hành thường:** tài liệu đọc sạch (tỉ lệ
chữ rác ≤ 20%) đã tự duyệt, kể cả PDF (xem 4.4). Hai biến dưới đây chỉ có tác dụng
khi admin đặt ngưỡng tự duyệt là *Tắt* (quay về chính sách 20/08 "mọi PDF chờ người
duyệt"). Khi đó, để nạp một lô văn bản **công khai** lớn (hàng trăm nghị định, án lệ
tải từ chinhphu.vn / toaan.gov.vn) mà chấp nhận rủi ro OCR để khỏi bấm duyệt hàng
trăm lần:

```bash
cd ~/hds-ai-full
AUTO_LEARN_AUTO_APPROVE=1 AUTO_LEARN_APPROVE_PDF=1 bash deploy/hoc-tu-thu-muc.sh
```

Đặt biến **ngay trước lệnh**, KHÔNG ghi vào `.env`: nó phải là quyết định của
một lượt chạy cụ thể chứ không lặng lẽ thành mặc định của hệ thống. Lượt chạy
sẽ in `TỰ DUYỆT — KỂ CẢ PDF` ở đầu để không ai chạy nhầm mà không biết.

Đòi **cả hai** biến: bật nhầm một cái không mở toang được.

> Đừng dùng cho hồ sơ khách hàng hay hồ sơ nhân sự — đó đúng là loại tài liệu
> mà bước duyệt tay sinh ra để bảo vệ.

### Chất lượng OCR bản scan

PDF scan và ảnh đi qua OCR trước khi vào kho. Với văn bản luật thì OCR sai một
chữ số là **sai căn cứ**, nên phần này đáng chỉnh:

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `INGEST_OCR_ENGINE` | `auto` | `auto` = dùng **PaddleOCR** nếu máy chủ đã cài, không thì tesseract. Đặt `tesseract` để ép về bản cũ, `paddle` để ép bản mới |
| `INGEST_OCR_DPI` | 400 | Cao hơn mức 300 tesseract khuyến nghị — giấy tờ VN nhiều dấu thanh nhỏ |
| `INGEST_OCR_DESKEW` | bật | Nắn trang nghiêng. Đặt giấy tay thường lệch 1-3°, chỉ 2° là dấu thanh dính vào dòng trên |
| `INGEST_OCR_BINARIZE` | bật | Nhị phân hoá **theo vùng** — cứu bản scan giấy ngả vàng / ánh sáng không đều, nơi ngưỡng toàn ảnh làm mất nửa trang |
| `INGEST_MAX_OCR_PAGES` | 200 | Trần số trang OCR mỗi file; vượt thì báo lỗi thay vì âm thầm cắt |

**Nâng lên PaddleOCR** (đọc tiếng Việt tốt hơn tesseract rõ rệt, chạy được CPU):

```bash
cd ~/hds-ai-full/hds-ai
.venv/bin/pip install paddleocr paddlepaddle
sudo systemctl restart hds-ai-backend
```

Cài xong là tự dùng, **không phải sửa cấu hình** (`auto` tự nhận). Gỡ ra thì tự
lùi về tesseract. Lượt OCR đầu tiên chậm hơn vì phải tải mô hình về.

Nếu PaddleOCR lỗi giữa chừng, hệ thống **tự lùi về tesseract cho các trang còn
lại** và in một dòng `[OCR] PaddleOCR lỗi … — lùi về tesseract` — đọc kém còn
hơn không đọc được gì.

> **Cách tốt nhất vẫn là tránh OCR:** cùng một văn bản luật thường có bản chữ
> thật (`.doc`/`.docx`) trên vbpl.vn hoặc chinhphu.vn. Bản chữ cho nội dung
> chính xác 100%, không rủi ro OCR nào. Chỉ OCR khi không còn cách khác.

---

## 10. BỘ CÔNG CỤ CHẨN ĐOÁN

| Script | Dùng khi | Lệnh |
|---|---|---|
| **kiem-tra-toc-do.sh** | Bot chậm, lỗi 524, "network error" | `bash deploy/kiem-tra-toc-do.sh` |
| **kiem-tra-vector.sh** | Bot nói "không có thông tin" với mọi câu | `sudo bash deploy/kiem-tra-vector.sh` |
| **soi-ho-so.sh** | Bot không biết gì về một người, dù hồ sơ có trong kho | `bash deploy/soi-ho-so.sh Mai` |
| **hoc-tu-thu-muc.sh** | Muốn quét kho ngay, không chờ 3 phút | `bash deploy/hoc-tu-thu-muc.sh` |
| **hoc-lai-file.sh** | Vài tài liệu OCR ra chữ rác | `bash deploy/hoc-lai-file.sh --hong --thu` rồi bỏ `--thu` |
| **hoc-lai-tu-dau.sh** | Đổi cách chia đoạn / kho vector hỏng (kho >100 nghìn tài liệu: mất nhiều ngày) | `sudo bash deploy/hoc-lai-tu-dau.sh --toi-hieu-se-xoa-het` |
| **sao-luu.sh** | Sao lưu / thử phục hồi / xem lịch (mục 7) | `bash deploy/sao-luu.sh --status` |

Ba script đầu **chỉ đọc, không sửa gì**, chạy lúc nào cũng an toàn.

`kiem-tra-toc-do.sh` in ra ước tính thời gian một câu hỏi đầy đủ. **>90 giây** là sẽ gặp lỗi 524 sau Cloudflare — script in sẵn 4 bước xử lý theo thứ tự (đổi model nhẹ hơn → giảm tham số ngữ cảnh → khai số luồng CPU → mua GPU).

`kiem-tra-vector.sh` kiểm 6 mục: kết nối + pgvector, chỉ mục tìm kiếm, số liệu kho, model tạo vector, thử một truy vấn thật, danh sách file **có trong kho nhưng không học được**.

> **Hai script `hoc-lai-*` XOÁ dữ liệu trong CSDL rồi học lại.** Chúng tự sao lưu trước, hỏi xác nhận (`XOA` / `DOC LAI`, đúng chữ hoa), giữ lại trạng thái đã duyệt và không đụng vào tệp gốc trong kho. Nhưng: chạy **ngoài giờ làm việc** (vài trăm tài liệu = vài giờ), trong lúc chạy bot không tra được các tài liệu đó, và tài liệu không còn tệp trong kho sẽ bị **bỏ qua** vì xoá là mất hẳn (script kiểm tra từng tệp trước khi xoá).

---

## 10b. TÍNH NĂNG HOÀN THIỆN GIAI ĐOẠN 1 (15/09/2026)

| Tính năng | Nằm đâu | Ghi chú vận hành |
|---|---|---|
| Khung chat nhúng website + form liên hệ | `hds-ai-assistant/public/embed/chat.html`, `hds-chat.js` → sau build nằm ở `https://<tên miền>/embed/` | Nhúng vào website HDS bằng `<script src="https://app.hdslaw.vn/embed/hds-chat.js" defer></script>`. Chỉ gọi `/api/chat/public` (30 câu/giờ/IP) và `/api/leads`. Khách để lại liên hệ → **Quản trị → Khách quan tâm** (admin/Ban QT). Bảng `leads`. |
| Nhật ký hệ thống trên web | **Quản trị → Nhật ký hệ thống** (admin/Ban QT), API `GET /audit` | Chỉ đọc; bảng `audit_log` có trigger cấm UPDATE/DELETE. |
| Lịch sử phiên bản tài liệu kho | Duyệt nhãn → sửa nội dung phải chọn **lý do** (luật thay đổi / rủi ro / yêu cầu khách / sửa OCR / khác); xem ở **Kho tài liệu đã học → Chi tiết → Lịch sử sửa nội dung**, so sánh, xuất Word track changes | Bảng `document_versions` (v1 = bản trích xuất ban đầu, tự cất ở lần sửa đầu). |
| So sánh phiên bản bản thảo | **Soạn tài liệu → So sánh phiên bản** (cần ≥ 2 phiên bản) | `GET /drafts/{id}/compare`, `/compare/export` → .docx có `w:ins`/`w:del` thật (Word: chấp nhận/từ chối). Mô-đun `app/so_sanh.py`, chỉ stdlib. |
| Kiểm tra mâu thuẫn pháp lý chạy nền | Thẻ **Kiểm tra mâu thuẫn pháp lý** ở tab Soạn tài liệu; tự chạy sau mỗi lần Sinh/Sửa; nút *Kiểm tra lại* | Bảng `draft_checks`; cài đặt `draft_check_auto` (1/0) ở Cài đặt AI. Mỗi lượt 1–3 phút model local (không ra ngoài). Mô-đun `app/kiem_tra_mau_thuan.py`. |
| Rà soát rủi ro theo danh mục điều khoản | **Kiểm tra pháp lý & mẫu → Rà soát rủi ro** (cần file đính kèm đọc xong) → bảng Đạt/Cảnh báo/Thiếu + đoạn luật trong kho + **Xuất báo cáo Word** | `POST /legal/ra-soat`; danh mục 10 loại hợp đồng + ngưỡng (lãi ≤ 20 %/năm, phạt ≤ 8 %, thử việc ≤ 60 ngày…) trong `app/ra_soat_rui_ro.py` — bổ sung loại mới bằng cách thêm vào `LOAI_HOP_DONG`. |
| Sao lưu tự động | `deploy/sao-luu.sh` + cron 02:30 | Xem mục 7. |

## 10c. SỬA LỖI TỪ BỘ CÂU HỎI MẪU (05/10/2026)

Đo bộ câu mẫu (`deploy/kiem-thu/BO_CAU_HOI_*.md`) trên máy chủ thật lộ ra 8 lỗi P1–P8; đã sửa và cập nhật máy chủ cùng ngày. Phần TÌM NGUỒN: 48/59 → **60/60** câu có đúng căn cứ, 56 câu ở [Nguồn 1–3] (trước sửa 27).

| Việc | Nằm đâu | Vận hành |
|---|---|---|
| **Luật nền + điều nền**: câu không nêu tên văn bản vẫn tìm KHOANH trong bộ luật nền của chủ đề (BLLĐ, BLDS, LTM, LDN, SHTT, BLTTDS, Luật Đầu tư, Luật Đất đai); điều nền theo bảng (thử việc → Điều 24–27 BLLĐ, phạt vi phạm → Điều 301 LTM…) luôn có mặt và đứng đầu | `app/luat_nen.py` — bảng `LUAT` (số hiệu ưu tiên, bản hợp nhất mới nhất trước), `CHU_DE`, `DIEU_NEN` | Có bản hợp nhất mới thì sửa số hiệu trong `LUAT` (đệm id 10 phút). Câu hay hỏi mà tìm trượt Điều → thêm một dòng `DIEU_NEN` + một test trong `tests/test_sua_loi_0510.py`. |
| **Nhãn hiệu lực** đọc từ chính câu "… hết hiệu lực kể từ…", "… thay thế…", "bãi bỏ…" trong văn bản đang phục vụ (danh sách dài sau dấu hai chấm, cấp dưới không khai tử cấp trên, bỏ chú thích của văn bản hợp nhất) | `app/van_ban.py` (bóc), `app/backfill_hieu_luc.py` (chạy lại cả kệ) | Sau khi nạp lô luật lớn: `set -a && . ./.env && set +a && .venv/bin/python -m app.backfill_hieu_luc --dry-run` (đếm + mẫu, không ghi) rồi bỏ `--dry-run`. Dùng chung khoá với bộ quét kho; không đụng nhãn người duyệt đặt tay. Kết quả 05/10: 24.219 hết hiệu lực, 2.371 hết một phần (trước: 11). |
| Cron hằng giờ `7 * * * * ~/cap-nhat-hieu-luc.sh` (tệp vbpl) | `deploy/cap-nhat-hieu-luc.sh` (nguồn), bản chạy ở `~/cap-nhat-hieu-luc.sh` | Từ 05/10 **không ghi đè** `het_hieu_luc` (tệp vbpl không có giá trị này, trước đó mỗi giờ hồi sinh luật đã chết). Sửa script thì chép lại vào `~` trên máy chủ. |
| Hỏi theo luật đã chết ("Luật Doanh nghiệp 2014") → câu trả lời mở đầu bằng ⚠ + văn bản thay thế; văn bản thay thế chỉ chen NGAY TRƯỚC văn bản cũ, không lên đầu nguồn | `app/rag.py` (`_van_ban_nhac_da_bi_thay`, khối "VĂN BẢN TRÚNG ĐÃ CHẾT") | — |
| **Ngăn công khai nội bộ**: lô *Hợp đồng Hoa Kỳ – SEC* mở cho mọi tài khoản nội bộ (trợ lý, DN-ĐT, SHTT…); mẫu HĐ của HDS vẫn theo ma trận | Cài đặt `thu_muc_cong_khai_noi_bo` (JSON danh sách tên thư mục, mặc định `["Hợp đồng Hoa Kỳ – SEC"]`) | Thêm một thư mục tài liệu công khai khác = thêm tên vào danh sách (bảng `app_settings`), hiệu lực sau ≤ 10 phút. Cổng khách KHÔNG dùng ngoại lệ này. |
| Câu hỏi hợp đồng Mỹ / tiếng Anh: ghim hợp đồng nêu tên bên ký (BOXABL…), lấy riêng trong lô SEC, lọc theo loại hợp đồng (thuê BĐS, NDA, li-xăng…) | `app/rag.py` (`_mau_nhac_ten`, `_ids_hop_dong_sec`, `_SEC_LOAI_HOP_DONG`), `app/company_context.py` (`DOC_SCOPE_WORDS`) | — |
| Sửa thuật ngữ dịch máy lô SEC ("Thỏa thuận Mật khẩu" → "Bảo mật", ghi chú jury trial / forum non conveniens) | `app/sua_thuat_ngu_sec.py` | Đã chạy 05/10 (47 đoạn). **Học lại lô SEC thì chạy lại**: `.venv/bin/python -m app.sua_thuat_ngu_sec`. |
| **Lỗ quyền (P8)**: đoạn liền kề của tài liệu bị khoá lọt vào câu trả lời (có từ 18/09) | `app/rag.py` (`_with_neighbours`, `loc_theo_quyen_mo` — nay fail-closed) | Không gỡ: đoạn của kho thiếu cột quyền bị CHẶN, không cho qua. |
| Đo lại phần tìm nguồn (không gọi model, ~3 giây/câu) | `deploy/kiem-thu/nguon/do_nguon.py` + `cau_hoi_mau.py` | Chép hai tệp vào `/tmp` rồi: `cd ~/hds-ai-full/hds-ai && set -a && . ./.env && set +a && PYTHONPATH=/tmp .venv/bin/python /tmp/do_nguon.py > /tmp/do.json`. Sinh lại tài liệu: `python deploy/kiem-thu/nguon/build_cau_hoi_mau.py deploy/kiem-thu`. |

---

## 11. TRIỆU CHỨNG → LỆNH XỬ LÝ

| Triệu chứng | Lệnh đầu tiên |
|---|---|
| **502 Bad Gateway** | `sudo systemctl restart hds-ai-backend` |
| **Trang trắng / 403** | Repo có nằm trong `/root/` không? Chuyển sang thư mục nhà của user (`~/hds-ai-full`) |
| **Đăng nhập lỗi 500** | `journalctl -u hds-ai-backend -n 40` — thường thiếu biến trong `.env` |
| **Đăng nhập được nhưng hỏi AI lỗi** | `curl -s http://localhost:11434/api/tags` — Ollama tắt hoặc chưa `ollama pull` |
| **Chậm / lỗi 524** | `bash deploy/kiem-tra-toc-do.sh` |
| **Chữ hiện một cục thay vì chảy dần** | `grep -n "proxy_buffering" /etc/nginx/sites-available/hds-ai` — thiếu thì thêm `proxy_buffering off;` vào `location /api/` |
| **Update xong mà "vẫn lỗi cũ"** | So dấu bản build ở chân khung chat với dòng `Đã build bản …` của update.sh; khác nhau → Ctrl+Shift+R (mục 6) |
| **Bot không trả lời từ bất kỳ tài liệu nào** | `sudo bash deploy/kiem-tra-vector.sh` |
| **Tài liệu có nhưng bot không dùng** | Xem **Quản trị → Duyệt nhãn tài liệu** — gần như luôn là chưa duyệt |
| **File trong kho không được học** | **Quản trị → Kho tài liệu đã học** → thẻ đỏ/vàng, kèm lý do từng file |
| **Bản scan luôn "không học được"** | `tesseract --list-langs \| grep vie` — thiếu thì `sudo apt install -y tesseract-ocr-vie poppler-utils` rồi `sudo bash deploy/update.sh` |
| **Chữ OCR ra ký tự rác (Å Ø ƒ Ð)** | `bash deploy/hoc-lai-file.sh --hong --thu` rồi chạy thật |
| **Model nạp lại mỗi câu hỏi** | `ollama ps` — phải thấy **cả hai** model thường trú; không đủ RAM thì đổi model nhỏ hơn |
| **GPU có mà chạy CPU** | `nvidia-smi`; `sudo ubuntu-drivers autoinstall && sudo reboot` |
| **`psql: No such file or directory`** | Postgres nằm trong Docker: `docker exec -i hds-postgres psql -U hds -d hdsai` |
| **HTTPS không cấp được** | DNS chưa trỏ đúng, hoặc cổng 80 đóng; `sudo certbot --nginx -d <domain>` |
| **Bảng `ingest_failures` không tồn tại** | Máy chưa chạy migration mới: `sudo bash deploy/update.sh` |
| **Nghi lộ dữ liệu chéo giữa khách** | `cd hds-ai && .venv/bin/python -m tests.test_security` |
| **Câu trả lời chậm bất thường** | `sudo journalctl -u hds-ai-backend -n 200 \| grep CHAM` |

Log ở đâu:

```bash
journalctl -u hds-ai-backend -f            # backend
journalctl -u hds-ai-quet-kho.service -n 40  # lần quét kho gần nhất
docker logs hds-postgres --tail 50         # cơ sở dữ liệu
tail -f /var/log/nginx/error.log           # nginx
journalctl -u ollama -n 50                 # model
```

---

## 12. VIỆC ĐỊNH KỲ

> Hằng đêm 02:30 `sao-luu.sh --cron` tự chạy (nếu đã `--install-cron`). Hằng tháng: `bash deploy/sao-luu.sh --restore-test` và chép một bản dump ra máy khác.

**Hằng ngày (2 phút)** — mở **Quản trị → Tổng quan**:
- Ô **"Thiếu chủ sở hữu"** phải bằng **0**. Khác 0 là có hồ sơ khách chưa gán chủ → xử lý ngay.
- **Chờ duyệt nhãn** không nên dồn quá lâu.
- **Quét kho tài liệu** (trong *Kho tài liệu đã học*): "Quét lần cuối" phải trong vòng 3 phút; và kiểm hai danh sách **"đang phục vụ vừa rơi lại hàng chờ duyệt"** và **"không còn tệp trong thư mục"**.

**Hằng tuần**
```bash
df -h                                  # ổ đĩa còn trống — dưới 100GB thì lo ổ mới
sudo bash deploy/kiem-tra-vector.sh    # kho vector còn khoẻ
bash deploy/sao-luu.sh --status        # nơi lưu, bản CSDL mới nhất, lượt chạy gần nhất (rc=0), dung lượng
```

**Hằng tháng**
- Thử phục hồi một bản dump sang CSDL tạm — **bản sao lưu chưa từng thử phục hồi thì chưa phải bản sao lưu**.
- `cd hds-ai && .venv/bin/python -m tests.test_security` — kiểm tra cách ly dữ liệu khách.
- Xoá bản sao lưu cũ, dọn `hds-ai/data/work/` nếu phình.
- Máy dùng Cloudflare Tunnel: `systemctl status cloudflared` (chứng chỉ do Cloudflare lo). Máy dùng certbot: `sudo certbot certificates`.

**Khi có bản cập nhật**: `cd ~/hds-ai-full && sudo bash deploy/update.sh` (mục 6 — script tự kéo mã từ GitHub).

---

## 13. CẤM KỴ — LÀM LÀ MẤT DỮ LIỆU

| Đừng bao giờ | Vì sao |
|---|---|
| `docker compose down -v` | Cờ `-v` **xoá volume `pgdata`** — mất toàn bộ tri thức, hội thoại, người dùng |
| Đổi `EMBED_MODEL` (bge-m3) trên kho đã có dữ liệu | Mọi vector cũ thành vô nghĩa, phải học lại từ đầu (hàng giờ) |
| Sửa `EMBED_DIM` mà không sửa cột `vector(1024)` | Backend chết ngay khi tạo vector |
| Chạy `setup.sh --ghi-de-nginx` trên máy đang chạy | Viết lại nginx từ mẫu — mất cấu hình Tunnel/certbot sửa tay (có `.bak` để khôi phục) |
| Chạy `go-public.sh` / `certbot --nginx` trên máy dùng Cloudflare Tunnel | Thêm chuyển hướng HTTPS vào nginx, tunnel mất đường vào (mục 5) |
| Xoá bất cứ thứ gì trong `hds-ai/data/raw/` | Đây là **kho — bản gốc duy nhất** từ khi bỏ Drive; không còn Google giữ hộ |
| Khai lại `DRIVE_FOLDER_ID` trong `.env` | Đường Drive đã bỏ; bộ quét kho dừng (`[DỪNG] .env vẫn còn DRIVE_FOLDER_ID`) |
| Chạy `hoc-lai-*.sh` trong giờ làm việc | Tài liệu không tra được suốt quá trình chạy |
| Đặt repo trong `/root/` | nginx không đọc được → 403 |
| Điền `CORS_ORIGINS` cho cùng một máy chủ | Không cần thiết và mở rộng bề mặt tấn công |
| Sửa `VITE_API_BASE_URL` thành URL tuyệt đối | Mỗi lần đổi tên miền phải build lại, sinh lỗi CORS |
| Commit `.env`, `credentials/`, `*.dump` lên git | Lộ mật khẩu CSDL và toàn bộ hồ sơ khách |
| Chạy backend với nhiều `--workers` | Van chống spam kênh công khai đếm theo tiến trình, nhân worker là nhân hạn mức |

---

## 14. PHỤ LỤC

### 14.1 Các khoá quan trọng trong `hds-ai/.env`

```bash
# Cơ sở dữ liệu — setup.sh sinh ngẫu nhiên, ĐỪNG sửa tay khi đã có dữ liệu
DB_HOST=localhost   DB_PORT=5432   DB_NAME=hdsai   DB_USER=hds
DB_PASSWORD=<sinh ngẫu nhiên>          # mật khẩu chủ sở hữu CSDL
APP_DB_PASSWORD=<sinh ngẫu nhiên>      # tài khoản ứng dụng (bị RLS ràng buộc)

# Model
OLLAMA_URL=http://localhost:11434
LLM_MODEL=hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q3_K_XL   # web ghi đè được ở Cài đặt AI
EMBED_MODEL=bge-m3                     # ★ KHÔNG ĐỔI
EMBED_DIM=1024                         # ★ phải khớp cột vector(1024)
OLLAMA_KEEP_ALIVE=30m

# Kho tài liệu
DATA_LIB=./data/raw                    # thư mục kho (bỏ trống = dùng DATA_RAW)
AUTO_LEARN_AUTO_APPROVE=0              # chỉ dùng khi ngưỡng tự duyệt = Tắt; mặc định tự duyệt khi rác ≤ 20%

# Đường dẫn dữ liệu
DATA_RAW=./data/raw
DATA_WORK=./data/work

# Bảo mật
JWT_SECRET=<64 ký tự ngẫu nhiên>       # đổi = mọi người phải đăng nhập lại
TOKEN_HOURS=12
CORS_ORIGINS=                          # ★ để trống với cài đặt một máy chủ
MAX_UPLOAD_MB=50
PUBLIC_RATE_MAX=30                     # câu hỏi/giờ/IP ở kênh công khai
LOGIN_RATE_MAX=10                      # lượt đăng nhập SAI / 5 phút / IP (từ 03/10 chỉ đếm lượt sai)
API_DOCS=0                             # 1 = mở /docs, /redoc, /openapi.json (chỉ bật khi tích hợp, tắt lại sau)

# Model ngoài (tuỳ chọn) — ChatGPT soát / câu trả lời khác, nhánh API ngoài
OPENAI_API_KEY=                        # khoá OpenAI; trống = không nút ChatGPT nào hiện
COMPAT_BASE_URL=https://api.openai.com/v1
ANTHROPIC_API_KEY=                     # chỉ khi dùng model claude:…
```

> **Từ 03/10/2026 (kiểm thử nghiệm thu):** `/api/docs` và `/api/openapi.json` **tắt mặc định** (sơ đồ API là
> thông tin trinh sát); `/api/stats` cần đăng nhập nội bộ; `/api/health` gọi từ Internet chỉ trả bốn cờ
> đúng/sai (`database`, `ollama`, `llm`, `embed`) — gọi thẳng trên máy chủ `curl http://127.0.0.1:8000/health`
> vẫn ra đủ tên model. Tài khoản đang dùng **mật khẩu tạm** bị máy chủ trả 403 ở mọi API trừ
> `/auth/me` và `/auth/change-password` cho tới khi đổi mật khẩu.

### 14.2 Cổng và tên cố định

| Thứ | Giá trị |
|---|---|
| nginx | 80 (Cloudflare Tunnel trỏ vào `localhost:80`; 443 chỉ khi dùng certbot) |
| Backend | 127.0.0.1:8000 |
| PostgreSQL | **127.0.0.1**:5432 (container `hds-postgres`, volume `hds-ai_pgdata`) |
| Ollama | 11434 |
| Cấu hình nginx | `/etc/nginx/sites-available/hds-ai` |
| Unit backend | `hds-ai-backend.service` |
| Unit quét kho | `hds-ai-quet-kho.service` + `.timer` |
| Đường ra Internet | `cloudflared.service` (Cloudflare Tunnel) |

> **Postgres chỉ nghe trên 127.0.0.1 (từ 03/10/2026).** Trước đó `docker-compose.yml` ghi `"5432:5432"` = mở ra mọi
> địa chỉ; Docker tự thêm luật iptables nên **ufw không chặn được** cổng publish của container. Backend chạy cùng
> máy nên không ảnh hưởng. Cần mở CSDL từ máy khác thì đi đường hầm SSH:
> `ssh -L 5432:127.0.0.1:5432 pc@<máy chủ>` rồi nối `localhost:5432`.
>
> **Bộ nhớ Postgres (từ 04/10/2026)** đặt trong `docker-compose.yml` (`command:`): `shared_buffers=8GB`,
> `effective_cache_size=20GB`, `random_page_cost=1.1` (ổ NVMe), `work_mem=16MB`. Trước đó là mặc định của image
> (128 MB) trong khi chỉ mục vector đã 15 GB. Kiểm tra: `docker exec hds-postgres psql -U hds -d hdsai -c "show shared_buffers"`.
> Máy chủ ít RAM hơn 24 GB thì hạ `shared_buffers` xuống ~25% RAM rồi `docker compose up -d postgres`.
>
> **Tìm từ khoá dưới RLS:** `schema.sql` đánh dấu `ts_match_vq` là LEAKPROOF để Postgres dùng được chỉ mục
> GIN `idx_chunks_fts` cho tài khoản ứng dụng. Thiếu bước này mỗi lượt tìm từ khoá quét tuần tự 2 triệu đoạn
> (3–15 giây). Kiểm tra: `select proleakproof from pg_proc where proname='ts_match_vq'` phải ra `t`.
> Dựng CSDL mới hoặc nâng bản Postgres thì chạy lại `schema.sql` (update.sh tự làm). Kiểm tra: `docker port hds-postgres` phải ra
> `5432/tcp -> 127.0.0.1:5432`. Áp cấu hình mới cho máy đã chạy: `cd hds-ai && docker compose up -d postgres`
> (tạo lại container, dữ liệu nằm trong volume nên không mất; mất kết nối vài giây — **đừng chạy lúc 02:30–03:00**
> khi sao lưu CSDL đang chạy).

### 14.3 Tài liệu liên quan trong `deploy/`

| File | Nội dung |
|---|---|
| [HUONG_DAN_NHAN_VIEN.md](HUONG_DAN_NHAN_VIEN.md) | Sổ tay người dùng cuối |
| [CAU_TRUC_KHO.md](CAU_TRUC_KHO.md) | **Cây thư mục kho chuẩn** (bản chính thức), ổ mạng Samba, đặt kho ở ổ khác, sự cố bộ quét |
| [LUU_TRU_DU_LIEU.md](LUU_TRU_DU_LIEU.md) | Dữ liệu nằm ở đâu, sơ đồ luồng, sao lưu |
| [API_KHACH_HANG.md](API_KHACH_HANG.md) | Khoá API cho khách, ma trận gói dịch vụ |
| [API_TICH_HOP.md](API_TICH_HOP.md) | API tích hợp CRM (v1, khoá `hdsi_`) + HDS Work theo vụ việc (v2) |
| [NHAP_NHAN_SU.md](NHAP_NHAN_SU.md) | Nhập sổ nhân sự từ CSV/Excel |
| [README.md](README.md) | Ghi chú kỹ thuật chi tiết hơn |

### 14.4 Bàn giao — checklist cho người tiếp quản

- [ ] Truy cập SSH máy chủ + quyền sudo
- [ ] Bản chép `hds-ai/.env` cất nơi an toàn
- [ ] Tài khoản admin trên web (đã đổi khỏi mật khẩu tạm; `python -m app.ra_soat_tai_khoan` không còn dòng nào cần sửa)
- [ ] Biết thư mục kho nằm ở đâu (`DATA_LIB`) và ai quản trị ổ mạng Samba
- [ ] Tài khoản Cloudflare (tunnel + tên miền) và nhà cung cấp tên miền
- [ ] Biết bản sao lưu nằm ở đâu và **đã thử phục hồi ít nhất một lần**
- [ ] Đã chạy qua một lượt: `kiem-tra-vector.sh`, `kiem-tra-toc-do.sh`, `test_security`
- [ ] Đã đọc mục 13 (cấm kỵ)
