# Bộ chạy kiểm thử TỰ ĐỘNG trên máy chủ (02/10, cập nhật 03/10/2026)

Chạy toàn bộ ca API (TK, PQ, CH, KT, RR, ST, BM, KHO, DN, TH, WEB, KH, API, QT, HT, PNF, CHUA, MOI1, MOI3)
và 40 kịch bản HDS **trên máy chủ thật**, gọi thẳng `127.0.0.1:8000`. Kết quả từng lượt (từ 11/11/2026
nằm ở `data/kiem-thu-ket-qua/tu_dong/` trên máy phát triển, ngoài git — xem `../README.md`):

| Thư mục | Lượt | Ca chức năng | 40 KB (máy chấm, 30 câu có số Điều) |
|---|---|---|---|
| `ket_qua_0210/` | 02/10 trước đợt sửa | 148 ca: 114 ĐẠT · 18 KHÔNG ĐẠT · 16 BỎ QUA | 8 ĐÚNG · 13 MỘT PHẦN · 9 SAI |
| `ket_qua_0310/` | 03/10 sau đợt sửa | 154 ca: 143 ĐẠT · 1 KHÔNG ĐẠT · 10 BỎ QUA | 14 ĐÚNG · 9 MỘT PHẦN · 7 SAI |

## Chuẩn bị trên máy chủ (user pc)
```bash
mkdir -p /tmp/kt/in && chmod 700 /tmp/kt
cp deploy/kiem-thu/nguon/tu_dong/*.py deploy/kiem-thu/nguon/kb_cases.py deploy/kiem-thu/nguon/kb40.json /tmp/kt/
cp deploy/kiem-thu/du-lieu-mau/*.docx deploy/kiem-thu/du-lieu-mau/*.txt deploy/kiem-thu/nguon/tu_dong/in_them/* /tmp/kt/in/
# EN01_service_agreement.txt chỉ còn ở du-lieu-mau/ (bản trong in_them/ trùng từng byte, bỏ 11/11/2026)
```
`kt_lib.mint()` ký JWT bằng `app.auth.make_token` ngay trên máy chủ (đọc JWT_SECRET từ `.env`, không in ra) —
vì vậy phải chạy từ thư mục `hds-ai` bằng `.venv` của backend.

## Bộ câu hỏi mẫu 05/10 (chạy thật, có sinh câu trả lời)
`kt_cau_hoi_mau.py` gửi 112 câu của `cau_hoi_mau.py` + 24 tình huống KB qua API (tài khoản thử kt.banqt / kt.troly,
kênh website), M6.x hỏi tiếp trong hội thoại câu gốc, M12.x tải tệp mẫu từ `deploy/kiem-thu/du-lieu-mau`:
```bash
mkdir -p /tmp/kt_mau && chmod 700 /tmp/kt_mau
cp deploy/kiem-thu/nguon/tu_dong/{kt_cau_hoi_mau.py,kt_lib.py} deploy/kiem-thu/nguon/{cau_hoi_mau.py,kb_cases.py,kb40.json} /tmp/kt_mau/
cd ~/hds-ai-full/hds-ai && KT_DIR=/tmp/kt_mau .venv/bin/python /tmp/kt_mau/kt_cau_hoi_mau.py chay   # ~1,5 giờ, chạy lại được
KT_DIR=/tmp/kt_mau .venv/bin/python /tmp/kt_mau/kt_cau_hoi_mau.py don    # xoá hội thoại/nháp thử, khoá tài khoản
```
Về máy dev: chép `cau_hoi_mau_kq.json` → `data/kiem-thu-ket-qua/ket_qua_cau_hoi_mau_0510.json` (ngoài git), **che tên khách**
(`python deploy/kiem-thu/nguon/che_du_lieu_khach.py <tệp>`) rồi chấm vào `nguon/cham_cau_hoi_mau_0510.json` và sinh
`python deploy/kiem-thu/nguon/build_ket_qua_cau_hoi_mau.py deploy/kiem-thu`. Xoá `/tmp/kt_mau` trên máy chủ sau khi chép.
Kiểm tiến trình bằng `pgrep -fa "^.venv/bin/python /tmp/kt_mau"` — `pgrep -f "kt_cau_hoi_mau.py chay"` qua SSH khớp
luôn chính lệnh SSH.

## Chạy
Chạy NỀN qua một script, tách khỏi phiên SSH (`nohup setsid`), để đứt SSH không giết lượt chạy:
```bash
cat > /tmp/kt/chay.sh <<'EOS'
#!/usr/bin/env bash
cd ~/hds-ai-full/hds-ai
rm -f /tmp/kt/ket_qua.json /tmp/kt/kb40_ket_qua.json; : > /tmp/kt/run.log
KT_WEB=https://<tên-miền> KT_DIR=/tmp/kt exec .venv/bin/python /tmp/kt/kt_run.py all     # ~1 giờ 45 ca + ~55 phút 40 KB
EOS
chmod +x /tmp/kt/chay.sh && nohup setsid /tmp/kt/chay.sh > /tmp/kt/nohup.out 2>&1 < /dev/null &
tail -f /tmp/kt/run.log
```
Chạy lại chọn lọc: `KT_DIR=/tmp/kt KT_CHI=CH-01,RR-03 .venv/bin/python /tmp/kt/kt_run.py CH RR`.
Dọn: `KT_DIR=/tmp/kt .venv/bin/python /tmp/kt/kt_run.py cleanup` (xoá hội thoại/nháp/lead → gỡ tài liệu thử → KHOÁ tài khoản ở cuối).
Rồi về máy phát triển:
chép `/tmp/kt/*.json` + `run.log` về `data/kiem-thu-ket-qua/tu_dong/ket_qua_<ddmm>/` rồi
`python deploy/kiem-thu/nguon/dien_ket_qua.py data/kiem-thu-ket-qua/tu_dong/ket_qua_<ddmm> deploy/kiem-thu <ngày> <build> [<thư mục json lượt trước>]`
(tham số cuối sinh mục *So với lượt chạy trước*). Bản md vào `deploy/kiem-thu/`, bản xlsx toàn văn vào `data/kiem-thu-ket-qua/`.

## Lưu ý (bẫy đã gặp)
- `KT_WEB` (địa chỉ web công khai) bắt buộc cho các ca kiểm từ Internet (WEB-07, HT-02, HT-04); thiếu thì ca đó báo lỗi rõ. `KT_LLM_MODEL` đổi model mong đợi của HT-01 (mặc định Qwen3.8-27B).
- **Không khởi động lại backend khi bộ chạy đang chạy**: mọi ca phía sau nhận `Connection refused` (03/10 02:51
  làm hỏng cả lượt). `kt_run.py` nay bọc từng nhóm để một nhóm hỏng không dừng cả lượt, nhưng kết quả nhóm đó vẫn hỏng.
- Tài khoản thử còn cờ mật khẩu tạm bị máy chủ chặn (F-04) → `setup` tự đặt lại + đổi mật khẩu (`doi_mk_lan_dau`).
- TL2/TL3 (TK-05…TK-09) mang dấu lượt chạy (`kt.troly2.<ddHHMM>`) và IP của TK-04 đổi theo lượt — van đăng nhập giữ IP 5 phút.
- Tệp thử của DN-01/DN-02 mang dấu lượt chạy: tải lại đúng tệp đã duyệt ở lượt trước thì kho trả "nội dung không đổi".
- Dừng bộ chạy: `for p in $(pgrep -f "^.venv/bin/python /tmp/kt/kt_run"); do kill $p; done` — ĐỪNG `pkill -f "kt_run.py all"`
  qua SSH (giết luôn chính lệnh SSH chứa chuỗi đó).
- Mỗi "người dùng ảo" gửi `CF-Connecting-IP` riêng vì van đăng nhập / công khai đếm theo IP (cổng 8000 chỉ bind localhost). Từ 11/11/2026 backend không tin `X-Forwarded-For` nữa — chỉ nhận `CF-Connecting-IP` trên kết nối từ 127.0.0.1, đúng đường bộ chạy này đi.
- Khách thử A = `0999` (có sẵn), B = `0998` (thư mục tạo khi setup, để lại sau cleanup). Tài khoản thử `kt.*@hdslaw.vn` chỉ bị khoá, không xoá.
- Chấm 40 kịch bản chỉ sơ bộ theo số Điều; luật sư chấm lại ở sheet *Trả lời 40 KB (toàn văn)*.
