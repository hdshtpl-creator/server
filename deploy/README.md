# Triển khai HDS AI — một máy chủ, một lệnh

Toàn bộ hệ thống chạy trên **một máy chủ Ubuntu**:

```
Trình duyệt ──HTTPS──▶ Cloudflare Tunnel ──▶ nginx :80 ──▶ /        → giao diện tĩnh (React build)
                                                      └▶ /api/*   → FastAPI (127.0.0.1:8000)
                                                                     ├─ PostgreSQL + pgvector (Docker)
                                                                     └─ Ollama (127.0.0.1:11434, GPU)
```

Vì giao diện và API cùng một tên miền nên **không cần CORS, không dính mixed-content**.
Máy chủ HDS ra Internet qua **Cloudflare Tunnel** (HTTPS do Cloudflare cấp, không mở cổng router) —
xem mục *Đưa ra Internet* bên dưới.

## Yêu cầu máy chủ

- **Ubuntu 22.04 / 24.04**, quyền `sudo`.
- **GPU NVIDIA 16 GB VRAM** (máy chủ HDS: RTX 5060 Ti 16 GB). Model mặc định
  `hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q3_K_XL` (Qwen3.8-27B) + `bge-m3` để tạo vector; đổi model ở
  Quản trị → Cài đặt AI (biến `LLM_MODEL` trong `.env` chỉ là giá trị khởi đầu). Không có GPU vẫn chạy được
  nhưng mỗi câu trả lời chậm hàng phút.
- Đặt mã nguồn ở thư mục nhà của user chạy dịch vụ — máy chủ HDS: `/home/pc/hds-ai-full` (`~/hds-ai-full`).
  **Đừng** đặt trong `/root/` (nginx không đọc được).
- Không cần mở cổng 80/443 khi dùng Cloudflare Tunnel; chỉ cần máy ra được Internet.

Máy chủ tự cài giúp bạn: Docker, Node.js 20, nginx, certbot, thư viện Python. Bạn không phải cài tay.

## Cài đặt (chạy một lần)

```bash
git clone <repo-cua-ban> hds-ai-full
cd hds-ai-full
sudo bash deploy/setup.sh
```

Script sẽ hỏi **tên miền** và **email** — máy dùng Cloudflare Tunnel thì **Enter để bỏ trống**
(nginx nghe cổng 80 nội bộ, tunnel trỏ vào đó, không chạy certbot). Muốn khỏi bị hỏi, điền trước:

```bash
cp deploy/deploy.env.example deploy/deploy.env
nano deploy/deploy.env          # DOMAIN và LETSENCRYPT_EMAIL (để trống nếu dùng Tunnel)
sudo bash deploy/setup.sh
```

Xong, script tự làm hết: sinh mật khẩu ngẫu nhiên, dựng CSDL, nạp schema, chạy backend bằng systemd,
build giao diện, cấu hình nginx (đã có cấu hình nginx thì **giữ nguyên**, không ghi đè), và cấp HTTPS nếu
có tên miền. Seed chỉ tạo **một tài khoản admin** với mật khẩu tạm ngẫu nhiên (in ra cuối, bắt đổi ở lần
đăng nhập đầu) — không còn tài khoản mẫu; tài khoản nhân viên tạo ở Quản trị → Người dùng.

## Đưa mã lên máy chủ — chỉ qua GitHub

Đường duy nhất: **máy phát triển → GitHub → máy chủ `git pull`**. Không chép tay (`scp`, tar, patch) lên
máy chủ: cây trên máy chủ lệch GitHub thì lần `git pull` sau xung đột và `update.sh` chạy trên mã không ai
biết rõ. Cập nhật khi có mã mới — **một câu lệnh**, chạy trên máy chủ:

```bash
cd ~/hds-ai-full && sudo bash deploy/update.sh
```

`update.sh` tự kéo mã (`git fetch` + `git merge --ff-only origin/main` — không cần `git pull` trước), cài
thư viện, **chạy unit test ngay trên máy chủ**, đồng bộ schema, build lại giao diện rồi khởi động lại
backend. Máy chủ lệch nhánh với GitHub (có sửa tay) thì script dừng và in lệnh xem phần lệch — hỏi người
phụ trách mã trước khi `git reset --hard origin/main`.

`.env` (chứa bí mật) và `dist/` (build) đều được `.gitignore` loại khỏi GitHub — `.env` nằm sẵn trên máy
chủ, giao diện được build lại trên máy chủ.

## Đưa ra Internet + tên miền

**Máy chủ HDS đang dùng Cách A — Cloudflare Tunnel** (dịch vụ `cloudflared` chạy trên máy, nginx chỉ nghe
cổng 80 nội bộ, không certbot). Các cách còn lại chỉ dành cho máy KHÔNG dùng Tunnel. Đừng chạy
`go-public.sh` hay `certbot` trên máy đang có Tunnel: chúng đổi cấu hình nginx sang 443/chuyển hướng HTTPS
và có thể làm tunnel mất đường vào (`go-public.sh` nay tự dừng khi thấy `cloudflared`).

Với máy mới, trước tiên kiểm tra máy chủ có IP công khai thật hay không (chạy trên server):

```bash
curl -s https://ifconfig.me; echo          # IP mà Internet nhìn thấy
ip -4 addr show | grep inet                 # IP trên card mạng của máy
```

Nếu IP ở card mạng là dạng **riêng tư** (`192.168.x`, `10.x`, `172.16–31.x`, `100.64–127.x`)
hoặc khác với `ifconfig.me`, nghĩa là máy **nằm sau NAT/CGNAT** — rất phổ biến với cáp
quang doanh nghiệp ở VN. Khi đó không thể "trỏ A record thẳng vào máy" được.

### Cách A — Cloudflare Tunnel (đang dùng; khuyến nghị cho máy vật lý sau NAT)

Miễn phí, tự có HTTPS, dùng tên miền riêng, **không cần IP công khai, không mở cổng router**.
Chỉ cần máy ra được Internet.

1. Có sẵn tên miền (vd `hdslaw.vn`). Tạo tài khoản **Cloudflare** (free) → Add site →
   `hdslaw.vn` → đổi **nameserver** ở nhà cung cấp tên miền sang cặp Cloudflare cho.
2. Cloudflare dashboard → **Zero Trust → Networks → Tunnels → Create a tunnel** →
   chọn **Cloudflared** → đặt tên (vd `hds`). Nó hiện một lệnh cài kèm token — copy chạy
   trên server:
   ```bash
   # ví dụ (lệnh thật lấy từ dashboard, đã kèm token của bạn):
   curl -L https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb -o cloudflared.deb
   sudo dpkg -i cloudflared.deb
   sudo cloudflared service install <TOKEN-TỪ-DASHBOARD>
   ```
3. Vẫn trong tunnel đó → **Public Hostname → Add**:
   - Subdomain + Domain = `<tên-miền>` muốn dùng
   - Service: **HTTP** → `localhost:80`
4. Xong. `https://<tên-miền>` chạy, HTTPS tự động. Chạy `setup.sh` **để trống tên miền**
   (nginx nghe cổng 80 nội bộ, tunnel trỏ vào đó) — **không** dùng certbot.

### Cách B — IP công khai thật (VPS, hoặc ISP cấp IP tĩnh + mở cổng)

Chỉ khả thi khi `ifconfig.me` = IP máy và bạn mở được cổng 80/443 ra Internet
(VPS thuê thì có sẵn; máy văn phòng thì phải xin ISP cấp **IP tĩnh công khai** + NAT
port-forward 80,443 trên router về máy).

1. Tạo bản ghi **A**: `<tên-miền> → <IP công khai>`. Kiểm tra: `dig +short <tên-miền>`.
2. Chạy `sudo bash deploy/setup.sh` và điền tên miền — certbot tự cấp HTTPS. (Nếu chạy
   trước khi DNS kịp trỏ: sau đó `sudo certbot --nginx -d <tên-miền>`.)

### Cách C — `go-public.sh` (máy sau router gia đình, KHÔNG dùng Tunnel)

```bash
sudo bash deploy/go-public.sh                         # chỉ tên tạm hds-ai.<ip>.sslip.io
sudo bash deploy/go-public.sh <tên-miền> <email>      # kèm tên miền thật đã trỏ bản ghi A
```

Script dò IP công khai, thử mở cổng 80/443 trên router qua UPnP (không được thì in 2 dòng port-forward cần
thêm tay), gắn tên tạm `hds-ai.<ip>.sslip.io` (DNS công cộng tự trỏ theo IP, không cần sửa DNS) rồi xin HTTPS
Let's Encrypt. Chạy lại nhiều lần an toàn.

Chưa cần tên miền vẫn dùng được ngay qua `http://<IP nội bộ hoặc Tailscale>`.

### Máy chủ truy cập qua Tailscale (IP dạng 100.x, không có IP công khai)

Let's Encrypt công khai **không cấp được** cho máy chỉ có trong Tailscale. Hai lựa chọn:

- **Dùng HTTP qua Tailscale (đơn giản nhất):** chạy `setup.sh`, để trống tên miền. Truy
  cập `http://<tailscale-ip>` (vd `http://100.x.y.z`). Lưu lượng đã được Tailscale
  mã hoá sẵn nên HTTP trong mạng này là chấp nhận được cho dùng nội bộ.
- **Muốn HTTPS + tên đẹp:** dùng Tailscale Serve (cần bật HTTPS trong bảng điều khiển
  Tailscale › DNS › MagicDNS + HTTPS Certificates):
  ```bash
  sudo tailscale serve --bg 80          # đưa nginx (cổng 80) ra HTTPS của Tailscale
  ```
  Địa chỉ sẽ là `https://<tên-máy>.<tailnet>.ts.net`. Khi đó **không** chạy certbot.

Muốn dùng tên miền công ty thật với HTTPS Let's Encrypt thì máy chủ
phải có **IP công khai** và mở cổng 80/443 ra Internet — không thể chỉ nằm trong Tailscale.

### Đặt giao diện trên một VPS riêng (tuỳ chọn, 19/11/2026)

Tài liệu, CSDL, AI vẫn ở máy chủ văn phòng; VPS chỉ giữ giao diện tĩnh (vài MB) và gọi API của
máy chủ qua HTTPS. Bản giao diện trên máy chủ vẫn chạy song song — khung chat nhúng website
(`/embed/`) và API tích hợp vẫn dùng tên miền của máy chủ.

1. Máy phát triển: `cd hds-ai-assistant && HDS_API=https://<tên miền máy chủ AI> npm run build:vps`
   → thư mục `dist-vps/` (đã có `.htaccess` cho Apache, đã bỏ `embed/`).
2. VPS: tạo site tĩnh cho tên miền giao diện, bật SSL, chép nội dung `dist-vps/` vào thư mục gốc.
3. Máy chủ văn phòng: thêm `CORS_ORIGINS=https://<tên miền giao diện trên VPS>` vào `hds-ai/.env`
   (nhiều tên ngăn bằng dấu phẩy) rồi `sudo systemctl restart hds-ai-backend` — thiếu dòng này trình duyệt
   chặn mọi lời gọi API.

Máy chủ văn phòng tắt hay mất mạng thì trang trên VPS vẫn mở nhưng không đăng nhập/hỏi được.
Tải tệp vẫn đi qua Cloudflare về máy chủ nên giới hạn 100 MB/lượt của Cloudflare giữ nguyên.

## Ollama (phần Hỏi đáp AI)

Đăng nhập và toàn bộ khu Quản trị chạy được **không cần Ollama**. Riêng phần hỏi đáp AI cần nó:

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q3_K_XL   # model trả lời (≈ vừa GPU 16 GB)
ollama pull bge-m3                                       # model tạo vector
```

Model 14b/8b đời trước đã xoá khỏi máy chủ (02/11/2026). Đổi model ở Quản trị → Cài đặt AI; model nhìn ảnh
cho web ĐKKD (`qwen2.5vl:7b`) là tuỳ chọn — xem [DOC_GIAY_TO_DKKD.md](DOC_GIAY_TO_DKKD.md).

## Dạy bot học tài liệu (train)

Kho tài liệu nằm **trên đĩa máy chủ** — `hds-ai/data/raw/` (hoặc thư mục khai ở `DATA_LIB` trong
`hds-ai/.env`); Google Drive đã bỏ từ 27/08/2026. Bot tự học **mỗi file mới hoặc vừa sửa** trong kho:
bộ quét `app.local_learn` chạy mỗi **3 phút** qua `deploy/hoc-tu-thu-muc.sh`. File vào kho bằng nút tải lên
trên web (Quản trị → Tổng quan → Kho tài liệu), ổ mạng Samba trỏ vào kho, hoặc CRM gửi qua API tích hợp.
Tên thư mục chính là nhãn phân loại + mức truy cập.

| Tài liệu | Nội dung |
|---|---|
| [**CAU_TRUC_KHO.md**](CAU_TRUC_KHO.md) | **Cây thư mục kho chuẩn**, quy tắc đặt tên, ổ mạng, sự cố bộ quét — làm cái này trước |
| [LUU_TRU_DU_LIEU.md](LUU_TRU_DU_LIEU.md) | Sơ đồ luồng dữ liệu, dữ liệu AI nằm ở đâu, sao lưu |
| [API_KHACH_HANG.md](API_KHACH_HANG.md) | Cấp khoá API cho khách, phạm vi 3 gói Free/Plus/Pro |
| [API_TICH_HOP.md](API_TICH_HOP.md) | API tích hợp CRM (v1, khoá `hdsi_`) và HDS Work theo vụ việc (v2) |

```bash
bash deploy/hoc-tu-thu-muc.sh --dry-run          # xem sẽ học gì
bash deploy/hoc-tu-thu-muc.sh                    # học một lượt
bash deploy/hoc-tu-thu-muc.sh --install-cron     # tự quét mỗi 3 phút (không cần root)
```

Kiểm thử nghiệm thu cho tester: [kiem-thu/KICH_BAN_KIEM_THU.md](kiem-thu/KICH_BAN_KIEM_THU.md)
(+ sổ ghi kết quả `kiem-thu/KICH_BAN_KIEM_THU.xlsx`, file đầu vào mẫu `kiem-thu/du-lieu-mau/`).

### Kiểm tra kho đã học có ổn không

```bash
bash deploy/kiem-tra-vector.sh
```

Chỉ đọc và báo cáo, không sửa gì. Nó trả lời: pgvector đã cài chưa, chỉ mục
còn không, có đoạn nào thiếu vector không, model tạo vector còn chạy không, và
**tệp nào có trong kho mà chưa học được**.

### Bot nói "không có thông tin" về một người, dù giấy tờ nằm sẵn trong kho

Gần như luôn là **giấy tờ vào kho nhưng không có chữ** (bản scan mờ, PDF nhiều
cột, thiếu công cụ OCR), chứ không phải tìm kiếm sai. Soi thẳng bộ hồ sơ đó:

```bash
bash deploy/soi-ho-so.sh Mai
```

Mỗi giấy tờ hiện ra kèm số ký tự đọc được. Dòng đỏ = gần như không có chữ →
script tự kiểm tra luôn `tesseract`, gói tiếng Việt và `poppler` trên máy chủ
rồi in lệnh cài nếu thiếu. Muốn xem bot thật sự đọc được gì trong một giấy tờ:

```bash
bash deploy/soi-ho-so.sh Mai --xem 137
```

Chạy không kèm tên để liệt kê tất cả các bộ hồ sơ đang có.

**Giấy tờ có chữ nhưng là chữ hỏng.** Bản scan mờ hoặc có nền hoa văn (CCCD,
bằng cấp) cho ra ký tự vụn kiểu `bai bel La n Å l Å _ ¬ s ,ã bô`. Bot **không**
dùng những đoạn như vậy làm căn cứ nữa — nó nhận ra và nói thẳng là chưa đọc
được file, thay vì suy đoán. Để đọc lại cho tử tế:

```bash
bash deploy/hoc-lai-file.sh --hong        # CHỈ file đọc hỏng — nên dùng
bash deploy/hoc-lai-file.sh --pdf --thu   # xem trước: tất cả PDF, chưa xoá gì
bash deploy/hoc-lai-file.sh --pdf         # đọc lại toàn bộ PDF
bash deploy/hoc-lai-file.sh --bo Mai      # một bộ hồ sơ nhân sự
bash deploy/hoc-lai-file.sh 567 573       # theo mã tài liệu
```

`--hong` tự tìm file có chữ hỏng: bản trích xuất mang cảnh báo, hoặc nội dung
chứa chữ của bảng mã khác (Å, Ø, ƒ, Ð) — thứ gần như không bao giờ có trong hồ
sơ tiếng Việt thật. Đây là lựa chọn nên dùng: nó bỏ qua các PDF vốn đã đọc tốt,
nên nhanh hơn `--pdf` rất nhiều và không làm xáo trộn phần kho đang chạy ổn.

Trước khi xoá, script luôn sao lưu hai bảng `documents`/`chunks`, in danh sách
và bắt gõ xác nhận. Trạng thái duyệt được ghi nhớ rồi **trả lại cho những file
lần này đọc sạch**; file scan mang cảnh báo vẫn phải qua người duyệt vì nội
dung đã khác đi. Tài liệu không có tệp trong kho (đính kèm trong chat) được bỏ
qua — xoá chúng là mất hẳn, không có nguồn nào để học lại.

Thêm `--thu` để chỉ xem danh sách và ước lượng khối lượng. Chạy `--pdf` trên
kho lớn có thể mất hàng giờ (mỗi đoạn tạo lại vector, bản scan còn phải OCR
400 dpi), nên làm ngoài giờ và cân nhắc `nohup`/`tmux`.

Bộ đọc hiện tại dùng 400 dpi kèm xám hoá + kéo giãn tương phản, thường cứu được
phần lớn bản scan kém. Nếu vẫn hỏng thì bản gốc quá mờ: thay bản scan rõ hơn
vào kho, hoặc vào Quản trị → Duyệt nhãn tài liệu → "Đối chiếu bản gốc ↔ AI đọc"
gõ tay phần quan trọng.

### Tệp có trong kho nhưng bot không đọc được

Xem ở **Quản trị → Kho tài liệu đã học**, khối đỏ trên cùng. Mỗi dòng ghi rõ
tên tệp, vị trí trong kho, lý do, **cách sửa**, và đã thử bao nhiêu lần.

Khối này giữ lỗi cho tới khi tệp học được — khác báo cáo "lần quét gần nhất"
vốn chỉ hiện những tệp vừa được đụng tới. Trước đây một tệp hỏng từ ba lần quét
trước sẽ biến mất khỏi báo cáo (lần sau nó không đổi nên không được học lại) và
không ai biết là kho đang thiếu.

### Cách bot cắt đoạn tài liệu

Đoạn **không có kích thước cố định**. Thứ tự ưu tiên khi cắt:

1. **Tiêu đề mục** — `Điều 5`, `CHƯƠNG II`, `1.1.`, dòng viết hoa toàn bộ, dòng
   ngắn kết thúc bằng dấu hai chấm. Đây là ranh giới do chính tác giả đặt ra.
2. **Câu trọn vẹn** — không bao giờ cắt giữa câu. Viết tắt tiếng Việt (`NĐ.`,
   `TP.`, `ông.`) không bị hiểu nhầm là hết câu.
3. **Chỗ chuyển ý** — mục dài hơn ngân sách thì tìm điểm ngắt ở chỗ hai bên
   dùng chung ít từ nhất, tức chỗ chủ đề chuyển.

Nhờ vậy một sơ yếu lý lịch một trang giữ nguyên một đoạn, còn một bộ luật thì
tách theo từng Điều. Văn bản luật (`doc_type=law`) đi theo nhánh riêng, mỗi đoạn
mang sẵn số hiệu văn bản + Chương/Mục/Điều.

Khi tra cứu, đoạn khớp nhất được kèm thêm **đoạn liền trước và liền sau** để câu
trả lời không bị cụt ở chỗ ý vắt sang đoạn kế (điều kiện ở đoạn này, ngoại lệ ở
đoạn sau).

### Học lại toàn bộ từ đầu

Cần khi vừa đổi cách tách đoạn, hoặc nghi kho vector bị lỗi:

```bash
sudo bash deploy/hoc-lai-tu-dau.sh --toi-hieu-se-xoa-het
```

Thiếu cờ xác nhận thì script không xoá gì. Nó tự sao lưu hai bảng `documents`/`chunks` trước khi xoá,
hỏi xác nhận thêm lần nữa, rồi chạy bộ quét kho học lại từ `data/raw` (`DATA_LIB`). **Tệp gốc trong kho
không bị đụng tới**; lịch sử hội thoại, ghi chú, bản nháp, khách hàng, vụ việc cũng giữ nguyên.
**Kho hiện hơn 100 nghìn tài liệu (khoảng 2 triệu đoạn): học lại mất NHIỀU NGÀY** và id tài liệu đổi hết
— chỉ làm khi thật cần, báo trước cho người dùng. Lỗi đọc vài tệp thì dùng `hoc-lai-file.sh` ở trên.

## Soạn tài liệu từ mẫu (tab Soạn tài liệu + lệnh chat)

Ba đường tạo một bản nháp giấy tờ (HĐLĐ, quyết định, thư…), đều ra **DOCX tải
được ngay** — chỗ thiếu dữ liệu tự đánh dấu `[CẦN BỔ SUNG: …]`:

1. **Từ chat** (nhân viên nội bộ):
   - `tạo hợp đồng lao động cho Ngân` → bám **mẫu chuẩn** trong ngăn
     `4. HỢP ĐỒNG MẪU` / `6. THƯ MẪU - BIỂU MẪU`, điền dữ liệu đã xác minh
     của Ngân (sổ nhân sự + hồ sơ trong `8. HỒ SƠ NHÂN SỰ/Ngân/`).
   - `tạo hợp đồng lao động cho Ngân như của Nhi` → bám đúng bản của Nhi
     làm mẫu, thay thông tin cá nhân.
   - Thiếu mẫu/hồ sơ thì bot nói rõ thiếu gì và thả file vào thư mục nào.
2. **Tab Soạn tài liệu → Tạo bản nháp**: chọn mẫu, chọn nguồn, bấm Sinh nội
   dung. Nút **"Tự điền từ hồ sơ"** nhận CCCD / sơ yếu lý lịch / CV
   (PDF, **ảnh chụp**, DOCX) — hệ thống OCR rồi bóc họ tên, ngày sinh, số
   CCCD, địa chỉ… điền sẵn vào biểu mẫu (file bóc xong bỏ, không vào kho).
3. **Điền chỗ trống**: mở bản nháp → nút "Điền chỗ trống (N)" liệt kê từng
   `[CẦN BỔ SUNG]` để gõ giá trị, lưu thành phiên bản mới rồi **Tải DOCX**.

Bản nháp chưa phê duyệt vẫn tải được (để in ra điền tiếp); trạng thái nháp ghi
trong file và header `X-Draft-Status`. Phê duyệt mới khoá phiên bản.

## Bot trả lời chậm / lỗi 524

```bash
bash deploy/kiem-tra-toc-do.sh
```

Script báo GPU hay CPU, model có nằm sẵn trong bộ nhớ không, và **đo tốc độ thật**
của máy chủ (đọc bao nhiêu token/giây, viết bao nhiêu token/giây), rồi ước tính
một câu hỏi sẽ mất bao lâu. Trên 100 giây là Cloudflare cắt → lỗi 524.

Công thức chi phối mọi thứ:

```
thời gian trả lời ≈ (số token prompt ÷ tốc độ đọc) + (số token đáp ÷ tốc độ viết)
```

Trong đó **độ dài prompt là thứ chỉnh được ngay** ở web → Quản trị → Cài đặt AI →
Tham số (`Trần ký tự tài liệu`, `Số đoạn tham chiếu`, `Số lượt hỏi-đáp cũ`), còn
tốc độ đọc/viết là do phần cứng.

Lượng tài liệu đã học **không** nằm trong công thức: tra cứu vector luôn trả về
đúng `top_k` đoạn, nên kho phình từ 100 lên 1 triệu tài liệu cũng không làm câu
trả lời chậm thêm.

### Trả lời chảy dần (streaming)

Khung chat hiện chữ ngay khi model viết ra, thay vì chờ xong cả bài. Không làm
máy nhanh hơn một mili-giây nào, nhưng đổi hẳn cảm giác chờ — và **chấm dứt lỗi
524**, vì Cloudflare tính giờ từ byte đầu tiên của phản hồi chứ không phải byte
cuối.

Đường đi: `POST /chat/stream` (Server-Sent Events) → nginx → Cloudflare → trình
duyệt. Mắt xích dễ hỏng nhất là **nginx gom phản hồi**; `deploy/update.sh` tự vá
`proxy_buffering off` vào cấu hình cũ, có sao lưu và tự hoàn tác nếu `nginx -t`
báo sai.

Kiểm tra streaming có thật sự tới trình duyệt không:

```bash
curl -N -X POST https://<tên-miền>/api/chat/stream \
  -H "Authorization: Bearer <token>" -H 'Content-Type: application/json' \
  -d '{"question":"thời hiệu khởi kiện là bao lâu"}'
```

Chữ phải hiện dần từng dòng `data: {...}`. Nếu im lặng rồi đổ ra một lượt thì
còn chỗ nào đó đang đệm — kiểm `proxy_buffering` trong
`/etc/nginx/sites-available/hds-ai`.

Ba kênh cũ (`/chat/internal`, `/chat/portal`, `/chat/public`) vẫn giữ nguyên, trả
một cục như trước — dành cho khách gọi qua API.

**Cái bẫy prefill (đã xử lý).** Ngay cả khi streaming, vẫn có một khoảng lặng dài
NGAY SAU khi hiện nguồn trích dẫn: model đang ĐỌC toàn bộ prompt (prefill) — prompt dài
(nhiều đoạn tham chiếu) hoặc Ollama lỡ rơi về CPU (GPU lỗi, xem `kiem-tra-toc-do.sh`) thì mất cả trăm giây
mà không đẩy byte nào ra. Cloudflare thấy kết nối im quá
~100 giây liền cắt → "network error" trước khi có chữ. `/chat/stream` gửi "nhịp
tim" vô hình mỗi 15 giây trong quãng này để giữ kết nối sống. Nếu vẫn thấy network
error sau khi hiện nguồn, kiểm tra `proxy_read_timeout` (phải ≥ 320s) và bảo đảm
`proxy_buffering off` — nginx gom byte thì nhịp tim cũng bị chặn.

### Nạp lại model — cái bẫy hay bị bỏ sót

Mỗi câu hỏi dùng **hai** model: `bge-m3` hiểu câu hỏi, rồi model kia viết câu trả
lời. Nếu bộ nhớ không chứa nổi cả hai, Ollama đẩy cái này ra để nạp cái kia — và
lặp lại ở câu sau. Khi đó `keep_alive` đặt bao lâu cũng vô nghĩa. Mục 4 của script
kiểm tra đúng điều này.

Ứng dụng gửi `keep_alive=30m` mỗi lần gọi nên model nằm lại 30 phút sau lần dùng
cuối. Muốn giữ lâu hơn (máy dư RAM), đặt biến môi trường trước khi chạy backend:

```bash
OLLAMA_KEEP_ALIVE=-1   # giữ mãi, chỉ nên dùng khi RAM chứa được cả hai model
```

Trong ô chọn model ở khung chat, `●` là model đang nằm sẵn (trả lời được ngay),
`○` là model phải nạp từ ổ cứng trước.

Trong khung chat, bấm vào con số thời gian cạnh mỗi câu trả lời để xem thời gian
đi vào chặng nào — dòng **Nạp model** chính là chi phí nạp lại. Xem lại các câu
chậm đã qua:

```bash
sudo journalctl -u hds-ai-backend -n 200 | grep CHAM
```

## Cập nhật khi có mã mới

```bash
cd ~/hds-ai-full && sudo bash deploy/update.sh
```

Xem mục *Đưa mã lên máy chủ — chỉ qua GitHub* ở trên.

## Vận hành

| Việc | Lệnh |
| --- | --- |
| Trạng thái backend | `systemctl status hds-ai-backend` |
| Xem log backend | `journalctl -u hds-ai-backend -f` |
| Khởi động lại backend | `sudo systemctl restart hds-ai-backend` |
| Log CSDL | `docker compose -f hds-ai/docker-compose.yml logs` |
| Đổi mật khẩu / bí mật | sửa `hds-ai/.env` rồi `sudo systemctl restart hds-ai-backend` |

## Bí mật sinh tự động

`deploy/setup.sh` sinh sẵn `hds-ai/.env` với mật khẩu CSDL và `JWT_SECRET` ngẫu nhiên
(không có mật khẩu nào nằm trong mã nguồn). Chạy lại script **không** xoay lại các bí mật
đã có. Muốn tạo lại toàn bộ từ đầu (xoá cả dữ liệu):

```bash
cd hds-ai && docker compose down -v && rm -f .env && cd ..
sudo bash deploy/setup.sh
```

## Xử lý sự cố nhanh

- **Trang trắng / 403**: mã nguồn có nằm trong `/root/` không? Chuyển sang thư mục nhà của user (`~/hds-ai-full`).
- **Hỏi đáp AI báo lỗi**: Ollama chưa chạy hoặc chưa `ollama pull` model.
- **Đăng nhập lỗi 500**: xem `journalctl -u hds-ai-backend -n 40` — thường do `.env` thiếu biến.
- **Web không vào được từ Internet** (máy dùng Tunnel): `systemctl status cloudflared`; nginx phải nghe cổng 80
  nội bộ (`curl -I http://localhost`). Máy không dùng Tunnel mà HTTPS không cấp được: DNS chưa trỏ đúng IP;
  sửa xong chạy `sudo certbot --nginx -d <tên-miền>`.
- **502 Bad Gateway**: backend chưa lên; `sudo systemctl restart hds-ai-backend`.
