# Cấu trúc kho tài liệu chuẩn cho HDS AI

Kho tài liệu nằm trên **đĩa máy chủ** (`~/hds-ai-full/hds-ai/data/raw/`, hoặc thư mục khai ở `DATA_LIB`
trong `hds-ai/.env`). Google Drive đã bỏ từ 27/08/2026; tên tệp này trước là `CAU_TRUC_DRIVE.md`
(đổi 11/11/2026) — cây thư mục và quy tắc đặt tên không đổi.

Bám theo phong cách đánh số tiếng Việt bạn đang dùng (`1. HỒ SƠ KHÁCH HÀNG`,
`Văn bản pháp luật`) và 4 nhóm nguồn trong *260725. HDS. Nguồn tài liệu pháp luật*.

**Tên thư mục CHÍNH LÀ nhãn phân loại + mức bảo mật.** Thả file đúng chỗ là xong —
không phải vào web bấm gì. Bot chuẩn hoá tên trước khi so khớp (bỏ số thứ tự, bỏ dấu,
hạ chữ thường) nên `1. VĂN BẢN PHÁP LUẬT` = `Văn bản pháp luật` = `van ban phap luat`.
**Đánh số lại thư mục không làm hỏng gì.**

---

## Cây thư mục đầy đủ

Thư mục gốc là chính thư mục kho (`data/raw/` hoặc `DATA_LIB`); các ngăn đánh số nằm ngay bên trong.

```
hds-ai/data/raw/  (hoặc DATA_LIB)         ← gốc kho trên máy chủ
│
├── 1. VĂN BẢN PHÁP LUẬT/                  → law · CÔNG KHAI
│   ├── 1.1 Luật - Bộ luật/                  (nguồn: chinhphu.vn, vbpl.vn)
│   ├── 1.2 Nghị định/
│   ├── 1.3 Thông tư/
│   ├── 1.4 Nghị quyết - Quyết định/
│   └── 1.5 Văn bản hợp nhất/
│
├── 2. BẢN ÁN - ÁN LỆ/                     → NỘI BỘ
│   ├── 2.1 Án lệ/                         → an_le   (anle.toaan.gov.vn)
│   └── 2.2 Bản án/                        → ban_an  (congbobanan.toaan.gov.vn)
│
├── 3. HỢP ĐỒNG MẪU/                       → mau_hd · NỘI BỘ
│   ├── 3.1 Doanh nghiệp - Đầu tư/           (lawinsider, moj.gov.vn, bvntd.gov.vn)
│   ├── 3.2 Thương mại/
│   ├── 3.3 Lao động/
│   ├── 3.4 Đất đai - Xây dựng/
│   └── 3.5 Sở hữu trí tuệ/
│       ▸ File .docx trong kệ này (và kệ 5) hiện được ở menu "Tạo file mẫu" của
│         tab Kiểm tra pháp lý trên web — AI thay thông tin chủ thể vào ĐÚNG
│         file gốc, giữ nguyên định dạng. Muốn điền chính xác tuyệt đối, đặt
│         chỗ trống dạng {{ten_ben_a}}, {{mst_ben_a}}, {{dia_chi_ben_a}}…
│         ngay trong file mẫu; không đặt thì AI tự tìm chuỗi cần thay và luôn
│         trả bảng đối chiếu để luật sư kiểm tra.
│
├── 4. QUAN ĐIỂM PHÁP LÝ/                  → advisory · NỘI BỘ
│   ├── 4.1 Nghiên cứu - Trao đổi/           (moj.gov.vn, danchuphapluat.vn)
│   ├── 4.2 Hướng dẫn nghiệp vụ/             (phapdien.moj.gov.vn)
│   └── 4.3 Ý kiến pháp lý HDS/              (bản do HDS soạn)
│
├── 5. THƯ MẪU - BIỂU MẪU/                 → thu_mau · NỘI BỘ
│   ├── 5.1 Thư tư vấn mẫu/
│   ├── 5.2 Đơn - Tờ khai/
│   └── 5.3 Biểu mẫu nội bộ/
│
├── 6. QUY TRÌNH NỘI BỘ/                   → quy_trinh · NỘI BỘ
│   ├── 6.1 Quy trình tiếp nhận vụ việc/
│   ├── 6.2 Quy trình tố tụng/
│   └── 6.3 Quy trình ĐKKD/
│
├── 7. NHÃN HIỆU - SHTT/                   → nhan_hieu · NỘI BỘ
│   ├── 7.1 Dữ liệu nhãn hiệu/
│   └── 7.2 Hướng dẫn đăng ký/
│
├── 8. HỒ SƠ NHÂN SỰ/                      → ho_so_ns · NỘI BỘ (hạn chế)
│
└── 9. HỒ SƠ KHÁCH HÀNG/                   → access_level = client
    │
    ├── [SUNGROUP] Tập đoàn SunGroup/      ← BẮT BUỘC có [MÃ_KHÁCH]
    │   ├── 1. Thông tin khách hàng/       → ho_so_kh   ★ FILE TỔNG HỢP
    │   ├── 2. Dự án - Vụ việc/
    │   │   ├── [M-2026-001] Tái cấu trúc vốn SunPhuQuoc/   ← tự gắn vụ việc
    │   │   └── [M-2026-014] Thuê đất thương mại/
    │   ├── 3. Hợp đồng/                   → contract
    │   ├── 4. Thư tư vấn/                 → advisory
    │   ├── 5. Hồ sơ nộp cơ quan/          → filing
    │   └── 6. Công nợ - Tài chính/        → cong_no  🔒 HẠN CHẾ
    │
    └── [VINAPHARMA] Công ty CP Vinapharma/
        └── ...
```

---

## Hai thư mục đặc biệt trong hồ sơ khách

**★ `1. Thông tin khách hàng/` — file tổng hợp, bot luôn đọc**

Đây là nơi bạn viết tổng quan về khách: dịch vụ đã dùng, mức phí, diễn biến hợp
tác, lưu ý riêng. Khác mọi tài liệu khác ở một điểm quan trọng:

> Khi câu hỏi nhắc tới khách này, bot **luôn nạp nguyên file tổng hợp** vào ngữ
> cảnh — không phụ thuộc vào việc tìm kiếm ngữ nghĩa có bắt được hay không.

Vì vậy hỏi *"khách SUNGROUP đã dùng dịch vụ gì, phí bao nhiêu"* là chắc chắn ra,
kể cả khi diễn đạt lệch so với chữ trong file. Các loại tài liệu khác thì vẫn
theo cơ chế tìm kiếm thông thường.

Chỉ kênh **nội bộ** được nạp file này. Cổng khách hàng không bao giờ thấy nó —
đây là tài liệu làm việc của HDS, không phải bản gửi khách.

**🔒 `6. Công nợ - Tài chính/` — chỉ người được cấp quyền**

Tài liệu trong thư mục này nhận nhãn `cong_no` và bị **chặn ở tầng CSDL**
(Row-Level Security), không phải chỉ ẩn trên giao diện. Người chưa được cấp
quyền thì:

- tra cứu không ra, kể cả hỏi vòng vo hay hỏi khéo;
- không thấy trong danh sách tài liệu, không tải về được;
- bot không hề biết tài liệu đó tồn tại nên không thể nhắc tới.

Cấp quyền: **Quản trị → Người dùng → nút "Không xem công nợ"** để bật thành
"Xem được công nợ". Vai `admin` luôn có sẵn. **Ban QT không tự động có** — phải
cấp như người khác, vì tài chính là nhóm dữ liệu tách riêng khỏi quyền xem
phòng ban.

Nếu bạn muốn cả công ty đọc được công nợ thì cứ để chung trong
`1. Thông tin khách hàng/`, đừng dùng thư mục này.

---

## Ba quy tắc bắt buộc

**1. Thư mục khách phải mang mã khách ở đầu tên — chấp nhận hai kiểu:**

- **Số đầu tên** (≥3 chữ số): `1729. Công ty Cổ phần Đại Hữu` → mã khách = `1729`.
  Hợp với cách HDS đang đánh mã khách sẵn.
- **Ngoặc vuông**: `[SUNGROUP] Tập đoàn SunGroup` → mã khách = `SUNGROUP`.

Bot tự tách mã, và **tự tạo bản ghi khách** nếu chưa có (lấy tên từ thư mục, để
trống phòng phụ trách — admin gán sau nếu cần). Không tách được mã (tên không có
số đầu cũng không có ngoặc) → **bot bỏ qua** để tránh gắn nhầm hồ sơ sang khách khác.

> Mã ở đây phải là **mã định danh khách**, không phải số thứ tự sắp xếp. `1729`,
> `1696` là mã khách — đúng. Còn `1.`, `2.` (một chữ số) bị coi là số thứ tự mục,
> không phải mã.

**2. Vụ việc: ngoặc vuông `[MÃ] Tên` HOẶC quy ước số `1572. Tên vụ việc`**

Đặt trong `2. Dự án/` (hoặc `2. Dự án - Vụ việc/`). Nhận cả ba kiểu tên:

- `[M-2026-001] Tái cấu trúc vốn`
- `1572. Thành lập mới Công ty TNHH Học viện Ngôn ngữ Hoa Hạ`
- `160426. 1593. Thành lập mới CÔNG TY TNHH AGENT PRO` (ngày + mã — bot ưu tiên
  cụm số đứng sát tên, tức `1593`)

Mã khớp mã vụ việc trong hệ thống → tài liệu tự gắn đúng vụ việc, hiện lên trong
Hồ sơ khách 360°. Không có mã / chưa tạo vụ việc trong web cũng không sao, chỉ là
không tự gắn — **tạo vụ việc trên web với đúng mã số đó rồi chạy lại bộ quét kho
(`bash deploy/hoc-tu-thu-muc.sh`) là gắn lại được**.

Năm thư mục con chuẩn trong mỗi dự án được gán loại tự động:

| Thư mục con | Loại giấy tờ |
|---|---|
| `1. Tài liệu khách hàng cung cấp/` | khác (`other`) |
| `2. Hồ sơ soạn thảo/` | hồ sơ nộp (`filing`) |
| `3. Hồ sơ hoàn thiện/` | hồ sơ nộp (`filing`) |
| `4. Hợp đồng dịch vụ/` | hợp đồng (`contract`) |
| `5. Kết quả vụ việc/` | hồ sơ nộp (`filing`) |

Riêng `1. Thông tin khách hàng/` (hoặc `1. Tổng hợp thông tin khách hàng/`) giữ
loại `ho_so_kh` — chỉ file trong đó mới được GHIM làm "file tổng hợp luôn đọc".
Nhờ vậy giấy ủy quyền/hướng dẫn ký trong dự án không chen mất chỗ của file tổng hợp.

**3. Không để file trơ ở thư mục gốc**

File nằm ngoài các thư mục trên → bỏ qua kèm cảnh báo. Cứ chạy `--dry-run` để xem trước.

---

## Định dạng nhận được

| Nhận | Ghi chú |
|---|---|
| `.pdf` | PDF scan được **OCR tiếng Việt** tự động |
| `.docx` | Đọc cả bảng biểu |
| `.txt` `.md` | |
| `.xlsx` `.csv` | Giữ tên sheet/cột/dòng để tra cứu; sheet ẩn không được học tự động |
| `.jpg` `.jpeg` `.png` `.webp` `.tif` `.tiff` `.bmp` | Ảnh chụp giấy tờ (CCCD, sơ yếu…) — **OCR tiếng Việt**, luôn vào hàng chờ duyệt vì OCR có thể sai ký tự |

`.doc` cũ được chuyển bằng LibreOffice trên server; nếu chuyển lỗi, dashboard ghi mã lỗi
và giữ tài liệu cũ (nếu có). Nên lưu lại thành `.docx` để ổn định hơn.

File rỗng, file hỏng/đặt mật khẩu, PDF scan thiếu OCR, bảng tính quá lớn hoặc nội dung
quá ngắn đều được ghi rõ trong trạng thái đồng bộ. File có cảnh báo luôn vào hàng chờ
duyệt, kể cả khi đã bật tự duyệt.

Khi chia đoạn, bot giữ vị trí nguồn: số trang PDF, tiêu đề mục DOCX và tên sheet +
khoảng dòng XLSX/CSV. Phần trả lời có thể dùng các trường này để mở đúng nơi làm căn cứ,
thay vì chỉ dẫn về tên file chung chung.

Tên file nên giữ nguyên quy ước bạn đang dùng (`07_2022_QH15_458435.pdf`) — bot dùng tên
file làm tiêu đề tài liệu nên tên rõ ràng thì tra cứu dễ hơn.

---

## Thêm/đổi nhãn thư mục — không cần sửa code

Bản đồ *thư mục → nhãn* nằm trong **web: Quản trị → Cài đặt AI → Bản đồ thư mục**
(khoá `drive_map` — tên khoá giữ từ thời Drive, nay áp cho kho trên máy chủ). Muốn thêm thư mục `10. HỢP ĐỒNG QUỐC TẾ` chỉ cần thêm một dòng:

```json
{
  "categories": {
    "hợp đồng quốc tế": { "doc_type": "contract", "access_level": "internal" }
  }
}
```

Khoá viết thường không dấu cũng được — hệ thống chuẩn hoá cả hai bên trước khi so.

Các `doc_type` hợp lệ: `law` `ban_an` `an_le` `mau_hd` `contract` `advisory` `filing`
`nhan_hieu` `thu_mau` `quy_trinh` `ho_so_ns` `ho_so_kh` `cong_no` `other`.
`access_level`: `public` `internal` `client`.

`cong_no` là loại duy nhất bị chặn thêm một lớp theo quyền từng người — đặt nhãn
này cho thư mục nào là thư mục đó thành vùng hạn chế.

---

## Vận hành

Bộ học là `app.local_learn`, gọi qua `deploy/hoc-tu-thu-muc.sh`. Lịch quét mỗi **3 phút** (cron của user
chạy backend, hoặc systemd timer) — hai lịch không dùng song song: `--install-timer` tự gỡ dòng cron,
`--install-cron` từ chối khi đã có timer.

```bash
cd ~/hds-ai-full
bash deploy/hoc-tu-thu-muc.sh --dry-run        # xem sẽ học file nào, nhãn gì — không ghi gì
bash deploy/hoc-tu-thu-muc.sh                  # học thật một lượt
bash deploy/hoc-tu-thu-muc.sh --install-cron   # tự quét mỗi 3 phút (không cần root)
crontab -l                                     # thấy dòng "*/3 … --cron"
tail -n 40 hds-ai/data/quet_kho.log            # lượt quét gần nhất
tail hds-ai/data/quet_kho_lich_su.log          # một dòng tổng kết mỗi lượt
```

Lượt đầu băm md5 cả kho; từ lượt sau bộ quét dùng đệm `hds-ai/data/.quet_kho_md5.json` nên chỉ đọc tệp
**mới hoặc vừa sửa**. Sửa nội dung một tệp trong kho → lượt quét sau tự thay bản cũ bằng bản mới. Kiểm tra trên
web: **Quản trị → Kho tài liệu đã học** → thẻ trạng thái *“Quét kho tài liệu trên máy chủ”*, “Quét lần cuối”
phải trong vòng 3 phút.

> **Nâng cấp 08/2026 — cần học lại kho một lần.** Bộ nạp đã đổi ba điểm:
> (1) Excel được đọc theo **giá trị đã tính** thay vì công thức thô (`=G14*8%`);
> (2) tự nhận **dòng tiêu đề cột** của báo cáo có dòng tên báo cáo phía trên;
> (3) mỗi đoạn được nhúng **dòng danh tính** (tên tài liệu, loại, khách sở hữu)
> để bot không nhầm hồ sơ của khách với dữ liệu của chính HDS.
> Tài liệu học TRƯỚC nâng cấp chưa có các cải tiến này — chạy
> `sudo bash deploy/hoc-lai-tu-dau.sh` một lần (ngoài giờ làm việc) để học lại.

Từ 28/09/2026: file mới **tự duyệt khi máy đọc sạch** (tỉ lệ chữ rác ≤ 20%, chỉnh ở
*Cài đặt AI → Tự duyệt tài liệu mới*); đọc kém hơn thì chờ người duyệt. Biến dưới đây
chỉ còn tác dụng khi ngưỡng đặt *Tắt* (chính sách cũ):

```env
AUTO_LEARN_AUTO_APPROVE=1
```

Biến cũ vẫn tương thích: `AUTO_LEARN_REVIEW=1` là chờ duyệt,
`AUTO_LEARN_REVIEW=0` là tự duyệt. Không nên đặt đồng thời hai biến; biến mới được ưu tiên.

> ⚠ Thư mục kho là **bản gốc duy nhất** của tài liệu công ty (không còn Drive giữ hộ).
> Sao lưu bằng `deploy/sao-luu.sh` là **bắt buộc** — xem [LUU_TRU_DU_LIEU.md](LUU_TRU_DU_LIEU.md)
> và HUONG_DAN_IT.md mục 7.

---

## Ổ mạng cho nhân viên thả file (Samba)

Ngoài nút tải lên trên web (*Quản trị → Tổng quan → Kho tài liệu*), nhân viên có thể thả file qua ổ mạng trỏ
thẳng vào thư mục kho:

```bash
sudo apt-get install -y samba
sudo nano /etc/samba/smb.conf
```

Thêm vào cuối file (đổi `path` nếu kho khai ở `DATA_LIB`):

```ini
[KhoTaiLieu]
   path = /home/pc/hds-ai-full/hds-ai/data/raw
   browseable = yes
   read only = no
   valid users = @hdsstaff
   create mask = 0664
   directory mask = 0775
   # Xoá nhầm còn cứu được — thay cho thùng rác của Drive
   vfs objects = recycle
   recycle:repository = .thung-rac/%U
   recycle:keeptree = yes
   recycle:versions = yes
```

```bash
sudo groupadd hdsstaff
sudo useradd -M -s /usr/sbin/nologin ten.nhanvien && sudo usermod -aG hdsstaff ten.nhanvien
sudo smbpasswd -a ten.nhanvien          # đặt mật khẩu truy cập ổ mạng
sudo chgrp -R hdsstaff /home/pc/hds-ai-full/hds-ai/data/raw
sudo chmod -R g+rw /home/pc/hds-ai-full/hds-ai/data/raw
sudo systemctl restart smbd
```

Nhân viên nối ổ trên Windows: `\\<IP máy chủ>\KhoTaiLieu` → chuột phải *Map network drive*.

> Thư mục `.thung-rac` do Samba tạo bắt đầu bằng dấu chấm nên **bộ quét tự bỏ qua** — file xoá nhầm nằm đó
> sẽ không bị học lại. Thư mục `uploads/` bên trong kho là nơi hệ thống cất file tải lên qua web; bộ quét bỏ
> qua nó — **đừng để nhân viên thả tài liệu vào đó**.

---

## Đặt kho ở ổ khác

Cách gọn nhất là mount ổ mới **vào đúng chỗ cũ** (`~/hds-ai-full/hds-ai/data/raw`) — khi đó không phải sửa gì.
Muốn đổi đường dẫn thì:

```bash
cd ~/hds-ai-full && bash deploy/hoc-tu-thu-muc.sh --remove-cron   # tạm dừng lịch quét (timer: sudo … --remove-timer)
rsync -a ~/hds-ai-full/hds-ai/data/raw/ /mnt/data2/kho/
nano ~/hds-ai-full/hds-ai/.env      # DATA_LIB=/mnt/data2/kho
```

Đường dẫn cũ còn trong cột `source_path` của tài liệu đã học — cập nhật để nút **Tải về / Xem trước** không hỏng
(sao lưu CSDL trước):

```bash
docker exec -i hds-postgres psql -U hds -d hdsai -c \
  "UPDATE documents SET source_path = replace(source_path, '/home/pc/hds-ai-full/hds-ai/data/raw', '/mnt/data2/kho') WHERE source_path LIKE '/home/pc/hds-ai-full/hds-ai/data/raw%';"
```

Danh tính tài liệu là đường dẫn TƯƠNG ĐỐI trong kho nên đổi gốc không làm bộ quét học lại. Rào an toàn của nút
Tải về đọc cả `DATA_LIB` lẫn `DATA_RAW` (`local_learn.allowed_roots()`). Sửa `.env` xong **bắt buộc khởi động lại
backend** (biến chỉ đọc lúc khởi động), rồi kiểm tra:

```bash
sudo systemctl restart hds-ai-backend
cd ~/hds-ai-full/hds-ai && .venv/bin/python -c "from app.local_learn import allowed_roots; print(allowed_roots())"
```

Rồi sửa `path` trong `smb.conf` (nếu dùng ổ mạng) và bật lại lịch quét.

---

## Xử lý sự cố bộ quét

### Tài liệu còn trong kho tri thức nhưng KHÔNG còn tệp

Log lượt quét ghi *“N tài liệu còn trong kho tri thức nhưng KHÔNG còn tệp trong thư mục”* — thường do ai đó xoá
file khỏi ổ mạng. Bot vẫn trả lời bằng nội dung đã học (bộ quét chỉ báo, không tự xoá). Muốn bot dùng bản mới
nhất: đưa tệp trở lại đúng thư mục. Muốn gỡ hẳn: **Quản trị → Tổng quan → Kho tài liệu → nút Gỡ** (admin; tài liệu
ngừng được dùng ngay, tệp chuyển sang `data/_da_go/`, nhật ký ghi lại). Không có web thì gỡ bằng SQL — dùng
`active=false` thay vì `DELETE` để lịch sử hội thoại cũ không hỏng và còn đường bật lại:

```bash
docker exec -i hds-postgres psql -U hds -d hdsai -c \
  "UPDATE documents SET active=false WHERE id=123;"
```

### Kho có bản trùng (`[DỪNG] … danh tính đã bị bản ghi khác chiếm`)

Hai bản ghi cùng trỏ một tệp — thường do một lượt quét chạy trước khi gắn lại danh tính. Đếm bản trùng:

```bash
docker exec -i hds-postgres psql -U hds -d hdsai -c "
  SELECT source_path, count(*) FROM documents
   WHERE source_path IS NOT NULL GROUP BY source_path HAVING count(*) > 1;"
```

Giữ bản mang danh tính `local:` (bản khớp với tệp trên đĩa), xoá bản cũ mang mã Drive — **sao lưu CSDL trước**:

```bash
docker exec -i hds-postgres psql -U hds -d hdsai -c "
  DELETE FROM documents d
   WHERE d.drive_file_id IS NOT NULL
     AND d.drive_file_id NOT LIKE 'local:%'
     AND EXISTS (SELECT 1 FROM documents x
                  WHERE x.source_path = d.source_path
                    AND x.drive_file_id LIKE 'local:%');"
```

Chunks tự xoá theo. Sau đó chạy `bash deploy/hoc-tu-thu-muc.sh --dry-run` để xác nhận.

### Bộ quét báo dừng

| Thông báo | Nghĩa | Xử lý |
|---|---|---|
| `[DỪNG] N tài liệu vẫn mang danh tính Drive` | Chưa gắn lại danh tính sau khi bỏ Drive | `bash deploy/hoc-tu-thu-muc.sh --chuyen-doi` |
| `[DỪNG] Kho chỉ thấy N tệp trong khi đã học M` | Ổ chưa mount hoặc mất quyền đọc | `mount \| grep <đường dẫn>`, kiểm tra quyền |
| `[DỪNG] .env vẫn còn DRIVE_FOLDER_ID` | `.env` còn khai báo Drive cũ | Xoá dòng `DRIVE_FOLDER_ID` khỏi `hds-ai/.env` |
| `N tài liệu đang phục vụ vừa rơi lại hàng chờ duyệt` | File sửa nội dung và bản mới đọc lỗi quá ngưỡng (tỉ lệ rác > 20%) | Vào **Duyệt nhãn tài liệu** duyệt lại |

---

## Thứ tự làm khi dựng kho mới

1. Tạo cây thư mục ở trên trong `hds-ai/data/raw/` (chưa cần đủ file, cứ có khung trước).
2. Trên web: tạo **khách hàng** + **vụ việc** với mã đúng như tên thư mục `[MÃ]`.
3. Thả vài file mỗi loại — nên có: 2–3 văn bản luật, 1 hợp đồng mẫu, 1 án lệ, 1 hồ sơ khách.
4. `bash deploy/hoc-tu-thu-muc.sh --dry-run` → soát nhãn có đúng không.
5. Chạy thật, rồi vào chat hỏi thử — câu trả lời phải kèm **nguồn trích dẫn** đúng file đó.
6. Bật lịch quét: `bash deploy/hoc-tu-thu-muc.sh --install-cron`.
