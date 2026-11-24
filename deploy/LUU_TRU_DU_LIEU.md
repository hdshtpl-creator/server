# Dữ liệu AI nằm ở đâu trên máy chủ

Ba nơi lưu chính, mỗi nơi một vai trò. Hiểu đúng các chỗ này là biết cần sao lưu gì, xoá gì
khi hết chỗ, và mất gì nếu ổ cứng hỏng.

| Nơi lưu | Đường dẫn | Chứa gì | Sao lưu? |
|---|---|---|---|
| **Kho tài liệu** | `hds-ai/data/raw/` (hoặc `DATA_LIB`) | **BẢN GỐC DUY NHẤT** của mọi tài liệu công ty: tệp thả qua ổ mạng, tải lên web, CRM gửi qua API | **BẮT BUỘC** — `sao-luu.sh` rsync hằng đêm |
| **Thùng đã gỡ + phiên bản cũ** | `hds-ai/data/_da_go/`, `hds-ai/data/_phien_ban/` (`DATA_DA_GO`, `DATA_PHIEN_BAN`) | Tệp admin bấm Gỡ; bản cũ trước khi CRM ghi đè/đổi tên | **BẮT BUỘC** — `sao-luu.sh` cộng dồn |
| **PostgreSQL** | Docker volume `pgdata` | Vector, nhãn, hội thoại, cài đặt, phân quyền | **BẮT BUỘC** — `sao-luu.sh` pg_dump hằng đêm |
| **Ollama** | `/usr/share/ollama/.ollama/models` | Mô hình Qwen3.8-27B (`hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q3_K_XL`), `bge-m3` | Không — tải lại được |

> Google Drive đã bỏ từ 27/08/2026: không còn bản nào trên Drive, không còn kho mirror
> `/data/archive/`. Thư mục kho trên máy chủ chính là bản gốc — mất nó (và không có bản sao
> lưu) là mất hồ sơ thật. Kho lớn (~70 GB) nên đặt trên ổ gắn thêm khi ổ gốc chật — xem
> [CAU_TRUC_KHO.md](CAU_TRUC_KHO.md) mục "Đặt kho ở ổ khác".

Ngoài ra `data/work/` chứa hàng tạm tự sinh lại được: `preview/` (bản PDF xem trước
của file Office, sinh khi người dùng bấm Xem trước), `template_fills/` (file tạo từ
chat — điền mẫu / tạo bộ file, tự dọn sau 7 ngày) và `chat_uploads/` (bản .docx gốc
của file đính kèm hội thoại, làm khuôn cho "Tạo bộ file", xoá theo file tạm).
Xoá cả thư mục cũng không mất gì.

---

## 1. Luồng nạp dữ liệu vào bộ nhớ AI

```mermaid
flowchart TB
    subgraph NGUON["NGUỒN DỮ LIỆU"]
        KHO["Kho trên máy chủ<br/><i>data/raw — ổ mạng Samba</i>"]
        UPL["Web app → Tải lên vào kho<br/><i>POST /kho/tai-len</i>"]
        CRM["CRM / HDS Work<br/><i>API tích hợp v1/v2</i>"]
        FB["Hội thoại chat<br/><i>+ nút báo cáo chất lượng</i>"]
    end

    KHO -->|"app.local_learn<br/>(hoc-tu-thu-muc.sh)<br/>quét mỗi 3 phút<br/>chỉ file mới/đã sửa"| EXT
    CRM -->|"ghi vào thư mục khách<br/>học nền"| EXT
    UPL -->|"lưu vào đúng<br/>thư mục kho"| EXT
    FB -->|"admin duyệt<br/>POST /feedback/{id}/review"| PROMO

    EXT["<b>Trích văn bản</b><br/>pdfplumber · python-docx<br/>OCR tesseract-vie cho bản scan"]
    EXT --> CHUNK
    CHUNK["<b>Chia đoạn</b><br/>theo tiêu đề mục &amp; câu trọn vẹn, ~320 từ<br/>văn bản luật: cắt theo Điều"]
    CHUNK --> EMB
    PROMO["<b>Nạp câu trả lời đã duyệt</b><br/>HỎI + TRẢ LỜI → 1 tài liệu"]
    PROMO --> EMB
    EMB["<b>Tạo vector</b><br/>Ollama bge-m3 → 1024 chiều"]

    EMB --> PG
    EXT -.->|"giữ bản gốc"| FS

    FS[("<b>Hệ tệp</b><br/>data/raw/")]
    PG[("<b>PostgreSQL + pgvector</b><br/>documents · chunks")]
```

**Điểm cần nhớ:** bản gốc tệp ở hệ tệp, còn *tri thức* mà AI dùng để trả lời nằm ở
bảng `chunks` trong PostgreSQL. Mất PostgreSQL là **mất toàn bộ tri thức**.
**Từ 27/08/2026 (bỏ Google Drive) `data/raw/` là BẢN GỐC DUY NHẤT của mọi tài liệu**
— tuyệt đối không xoá: mất nó là mất hồ sơ thật của khách, AI chỉ còn các đoạn trích.

---

## 2. Luồng trả lời một câu hỏi

```mermaid
flowchart LR
    Q["Người dùng hỏi<br/><i>POST /chat/internal</i>"]
    Q --> QE["Tạo vector câu hỏi<br/>bge-m3"]
    QE --> SEARCH

    SEARCH["<b>Tìm đoạn gần nhất</b><br/>chunks · cosine · HNSW<br/>top_k (cài đặt được)"]
    RLS{{"<b>RLS ở tầng CSDL</b><br/>app.role · app.client_id<br/>app.dept_ids · app.is_banqt"}}
    SEARCH --- RLS

    SEARCH --> BUILD
    SET[("app_settings<br/><i>phong cách tư vấn</i>")] -.->|"prompt_internal<br/>llm_temperature"| BUILD
    MTH[("analysis_methods<br/><i>mẫu phương pháp</i>")] -.->|"khi bật use_method"| BUILD
    TMP[("temp_files<br/><i>file dùng xong bỏ</i>")] -.->|"khi bật use_temp"| BUILD

    BUILD["<b>Dựng prompt</b><br/>tài liệu tham khảo + phong cách"]
    BUILD --> LLM["<b>Ollama Qwen3.8-27B</b><br/><i>(GPU 16 GB)</i>"]
    LLM --> ANS["Câu trả lời<br/>+ nguồn trích dẫn"]
    ANS --> MSG[("messages<br/><i>lưu lịch sử</i>")]
```

**RLS (Row-Level Security) là chốt an toàn thật.** Câu lệnh tìm kiếm **không** có điều kiện
lọc quyền — chính CSDL từ chối trả về đoạn mà người hỏi không được xem. Dù code ứng dụng
có lỗi, khách A vẫn không thấy hồ sơ khách B.

---

## 3. Vòng tự học từ hội thoại

```mermaid
flowchart LR
    U["Mọi vai đang chat"] -->|"bấm 👍/👎 + ghi chú<br/>POST /feedback"| FBT[("answer_feedback<br/>status=pending")]
    FBT -->|"chỉ admin xem<br/>GET /feedback/pending"| AD["Admin duyệt"]
    AD -->|"apply<br/>(sửa lại nếu cần)"| KB[("documents + chunks<br/><i>thành tri thức</i>")]
    AD -->|"reject"| X["Đóng báo cáo<br/><i>không nạp gì</i>"]
```

Người dùng thường **không** có quyền nạp gì vào bộ nhớ AI — họ chỉ báo cáo. Mọi thứ vào
tri thức đều qua tay admin. Đây là chỗ chất lượng bot tăng dần theo thời gian.

---

## 4. Chi tiết bảng trong PostgreSQL

| Nhóm | Bảng | Vai trò |
|---|---|---|
| **Tri thức** | `documents` | 1 dòng / tài liệu: tiêu đề, loại, mức truy cập, chủ sở hữu, tóm tắt |
| | `chunks` | Đoạn văn bản + **vector 1024 chiều** — thứ AI thật sự dùng để trả lời |
| | `document_versions` | Lịch sử sửa nội dung tài liệu |
| **Hội thoại** | `conversations`, `messages` | Lịch sử chat, nguồn trích dẫn, độ trễ |
| | `answer_feedback` | Báo cáo chất lượng của người dùng |
| | `temp_files` | File "dùng xong bỏ" — tự xoá sau 6 giờ |
| **Nghiệp vụ** | `clients`, `matters`, `client_profiles` | Khách hàng, vụ việc, hồ sơ 360° |
| | `analysis_methods` | Mẫu phương pháp phân tích (dạy AI cách làm) |
| **Phân quyền** | `users`, `departments`, `user_departments` | Người dùng, phòng ban, một người nhiều phòng |
| | `access_rules` | Ma trận quyền: loại tài liệu × cấp × phòng |
| **Hệ thống** | `app_settings` | Phong cách tư vấn, bản đồ thư mục kho (`drive_map`), tham số AI |
| | `audit_log` | Nhật ký mọi thao tác — không sửa/xoá được |

---

## 5. Sao lưu

Phải sao lưu **cả PostgreSQL lẫn kho `data/raw/`** (và `_da_go`, `_phien_ban`) — cả ba đều
**BẮT BUỘC**, từ 27/08/2026 không còn bản nào nằm ở nơi khác. Công cụ chính thức: `bash deploy/sao-luu.sh --install-cron` (02:30 hằng đêm, giữ 3
bản CSDL + đồng bộ kho, `--status` để xem, `--restore-test` để thử phục hồi) — xem
HUONG_DAN_IT.md. Hai lệnh dưới đây chỉ là cách làm tay khi cần.

```bash
# Sao lưu (đặt lịch cron hằng đêm)
docker exec hds-postgres pg_dump -U hds -Fc hdsai > ~/backup/hdsai_$(date +%F).dump
```

```bash
# Phục hồi
docker exec -i hds-postgres pg_restore -U hds -d hdsai --clean --if-exists < backup.dump
```

> Bản dump **chứa toàn bộ hồ sơ khách hàng**. Đặt ở thư mục quyền 700, không đưa lên
> GitHub (`.gitignore` đã chặn `*.dump`), và cân nhắc mã hoá nếu chép ra ổ ngoài.

**Hết chỗ đĩa?** Xoá được: `data/work/` (file tạm). **Không bao giờ** xoá `data/raw/`
(bản gốc duy nhất) hay volume `pgdata`. Thư mục sao lưu `~/hds-backup` đang nằm cùng ổ —
chuyển sang ổ ngoài (đặt `HDS_BACKUP_DIR`) thay vì xoá bớt bản sao.
