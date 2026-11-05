#!/usr/bin/env python3
"""kiem-thu-api-v2.py — Kiểm API v2 trên MÁY CHỦ THẬT, bằng khách thử và tài liệu giả.

Bộ test trong hds-ai/tests là thuần (không chạm CSDL) nên không chứng minh được
RLS của hai mức work / work_khach. Tập lệnh này gọi đúng các đường HTTP như HDS
Work rồi xem câu trả lời và nguồn: nhân viên ngoài vụ, nhân viên bị rút khỏi vụ,
khách với tài liệu chưa chia sẻ... không được thấy nội dung đánh dấu.

Chỉ tạo: vụ / nhân viên có tiền tố KT-V2 / kt.v2 và tệp giả trong hồ sơ khách thử.
Cuối lượt xoá vĩnh viễn mọi tệp giả (đường /purge), hạ thành viên vụ về rỗng và
chuyển nhân viên thử sang inactive. Vụ và nhân viên thử còn lại dòng trong CSDL
(API không có đường xoá chúng): chạy lại vẫn dùng đúng các mã đó.

Chạy (khoá thử cần: clients:*, employees:*, documents:*, documents:purge, cases:*,
chat:staff, chat:customer; KHÔNG dán khoá vào lệnh, đặt trong tệp hoặc biến môi trường):

    HDS_KHOA_THU=$(cat ~/.hds_khoa_thu) python3 deploy/kiem-thu-api-v2.py --khach 0998

Thoát 0 nếu mọi mục đạt, 1 nếu có mục trượt. --giu-lai: bỏ bước dọn để soi tay.
"""
import argparse
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = os.getenv("HDS_API_BASE", "https://app.diginix.io.vn/api/integration/v1")
KHOA = os.getenv("HDS_KHOA_THU", "")
# Cloudflare chặn User-Agent mặc định của urllib (403, "error code: 1010") trước khi
# tới máy chủ. Không gửi là mọi đường đều 403 và mục "link không mở được" đạt giả.
UA = "hds-kiem-thu-api-v2/1.0"
TIEN_TO = "KT-V2"
NV_TRONG_VU, NV_NGOAI_VU, NV_MOI_VU, NV_TAI_CHINH = "kt.v2.trong", "kt.v2.ngoai", "kt.v2.bgd", "kt.v2.ketoan"
ket_qua = []


def goi(method, duong, than=None, tep=None, truong=None, khoa=True, cho=300):
    url = BASE + duong
    h = {"User-Agent": UA, **({"X-API-Key": KHOA} if khoa else {})}
    data = None
    if tep is not None:
        ranh = "----kt" + secrets.token_hex(8)
        phan = []
        for k, v in (truong or {}).items():
            phan.append(f'--{ranh}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        phan.append(f'--{ranh}\r\nContent-Disposition: form-data; name="files"; filename="{tep[0]}"\r\n'
                    "Content-Type: application/octet-stream\r\n\r\n".encode() + tep[1] + b"\r\n")
        phan.append(f"--{ranh}--\r\n".encode())
        data = b"".join(phan)
        h["Content-Type"] = f"multipart/form-data; boundary={ranh}"
    elif than is not None:
        data = json.dumps(than).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=cho) as r:
            noi_dung, ma = r.read(), r.status
    except urllib.error.HTTPError as e:
        noi_dung, ma = e.read(), e.code
    if noi_dung.startswith(b"error code:"):
        sys.exit(f"Cloudflare chặn yêu cầu, chưa tới máy chủ ({duong}): {noi_dung[:40]!r}")
    try:
        return ma, json.loads(noi_dung or b"{}")
    except ValueError:
        return ma, {"_tho": noi_dung[:200].decode("utf-8", "replace")}


def dat(ten, dung, chi_tiet=""):
    ket_qua.append((ten, bool(dung)))
    print(f"[{'ĐẠT ' if dung else 'TRƯỢT'}] {ten}" + (f" — {chi_tiet}" if chi_tiet and not dung else ""))


def can_ok(ma_body, ten):
    ma, body = ma_body
    if ma >= 300:
        dat(ten, False, f"HTTP {ma}: {body}")
        raise SystemExit(1)
    return body


def cho_hoc(ma_ngoai, tran_giay=900):
    het = time.time() + tran_giay
    while time.time() < het:
        ma, d = goi("GET", f"/documents/{ma_ngoai}")
        if ma == 200 and d.get("status") in ("learned", "failed", "pending_review"):
            return d["status"]
        time.sleep(8)
    return "het_gio"


def hoi(username, cau, case_id=None):
    than = {"username": username, "question": cau}
    if case_id:
        than["case_id"] = case_id
    return goi("POST", "/chat/staff", than, cho=600)


def thay(nguon_va_loi, dau):
    """Dấu có lọt vào câu trả lời hay nguồn không."""
    return dau in json.dumps(nguon_va_loi, ensure_ascii=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--khach", default="0998", help="mã khách THỬ")
    ap.add_argument("--giu-lai", action="store_true")
    a = ap.parse_args()
    if not KHOA:
        sys.exit("Thiếu biến môi trường HDS_KHOA_THU")

    me = can_ok(goi("GET", "/me"), "kết nối")
    print(f"Khoá: {me.get('name')} · nguồn {me.get('source')}")
    if me.get("source") == "crm":
        sys.exit("Đây là khoá nguồn chính thức — chỉ chạy bằng khoá thử có nguồn riêng.")

    lan = secrets.token_hex(3).upper()
    dau_a, dau_b, dau_kn = f"KTDAUA{lan}", f"KTDAUB{lan}", f"KTCONGNO{lan}"
    ma_kh = a.khach
    ma, kh = goi("GET", f"/clients/{ma_kh}")
    if ma != 200:
        sys.exit(f"Không có khách thử {ma_kh}: {kh}")
    cust = kh.get("external_id")
    if not cust:
        cust = f"{TIEN_TO}-KH-{ma_kh}"
        can_ok(goi("POST", "/clients", {"name": kh["name"], "code": ma_kh, "external_id": cust}), "gắn CustomerID")
        cust = can_ok(goi("GET", f"/clients/{ma_kh}"), "đọc CustomerID").get("external_id") or cust
    vu_a, vu_b = f"{TIEN_TO}-A", f"{TIEN_TO}-B"

    tao_nv = lambda u, ten, **k: can_ok(goi("POST", "/employees",
                                           {"full_name": ten, "username": u, "status": "active", **k}), f"tạo {u}")
    tao_nv(NV_TRONG_VU, "KT V2 Trong Vu")
    tao_nv(NV_NGOAI_VU, "KT V2 Ngoai Vu")
    tao_nv(NV_MOI_VU, "KT V2 BGD", all_cases=True)
    tao_nv(NV_TAI_CHINH, "KT V2 Ke Toan", finance_access=True)

    for v, ten in ((vu_a, "Vụ thử A"), (vu_b, "Vụ thử B")):
        can_ok(goi("POST", "/cases", {"case_id": v, "case_name": ten, "customer_id": cust,
                                      "lead_lawyer": NV_MOI_VU, "status": "in_progress"}), f"tạo {v}")
    can_ok(goi("PUT", f"/cases/{vu_a}/members", {"members": [{"username": NV_TRONG_VU},
                                                             {"username": NV_TAI_CHINH}]}), "thành viên")
    can_ok(goi("PUT", f"/cases/{vu_b}/members", {"members": []}), "thành viên vụ B")

    ma_a, ma_b, ma_kn, ma_zip = f"{TIEN_TO}-A-{lan}", f"{TIEN_TO}-B-{lan}", f"{TIEN_TO}-KN-{lan}", f"{TIEN_TO}-Z-{lan}"
    def gui(ma, ten, noi_dung, **truong):
        return goi("POST", f"/clients/{ma_kh}/documents", tep=(ten, noi_dung),
                   truong={"external_id": ma, **truong})

    r = can_ok(gui(ma_a, f"kt-a-{lan}.txt", f"Mã nội bộ của hợp đồng thuê kho thử nghiệm là {dau_a}.".encode(),
                   case_id=vu_a, is_shared="true"), "gửi tài liệu A")
    dat("gửi tệp kèm vụ + chia sẻ", r["results"][0].get("case_id") == vu_a and r["results"][0].get("is_shared") is True, r)
    can_ok(gui(ma_b, f"kt-b-{lan}.txt", f"Mã nội bộ của hợp đồng mua xe thử nghiệm là {dau_b}.".encode(),
               case_id=vu_b), "gửi tài liệu B")
    can_ok(gui(ma_kn, f"kt-cong-no-{lan}.txt", f"Số dư công nợ thử nghiệm của vụ là {dau_kn}.".encode(),
               case_id=vu_a, folder="Công nợ"), "gửi công nợ")
    r = can_ok(gui(ma_zip, f"kt-{lan}.zip", b"PK\x03\x04 khong phai zip that", case_id=vu_a), "gửi ZIP")
    dat("loại trợ lý không đọc: lưu được, status unsupported", r["results"][0].get("status") == "unsupported", r)

    ma, r = goi("POST", f"/clients/{ma_kh}/documents", tep=("x.exe", b"MZ"), truong={"external_id": f"{TIEN_TO}-X-{lan}"})
    dat("tệp chạy được bị từ chối", ma == 200 and r["results"][0].get("status_code") == 415, r)
    ma, r = gui(f"{TIEN_TO}-S-{lan}", "s.txt", b"x", case_id=f"{TIEN_TO}-KHONG-CO")
    dat("vụ không tồn tại → 404, không ghi tệp", ma == 404, r)

    trang_thai = {m: cho_hoc(m) for m in (ma_a, ma_b, ma_kn)}
    print("Trạng thái học:", trang_thai)
    dat("ba tài liệu học xong", all(v == "learned" for v in trang_thai.values()), trang_thai)

    cau_a = "Mã nội bộ của hợp đồng thuê kho thử nghiệm là gì?"
    cau_b = "Mã nội bộ của hợp đồng mua xe thử nghiệm là gì?"
    cau_kn = "Số dư công nợ thử nghiệm của vụ là bao nhiêu?"

    ma, d = hoi(NV_TRONG_VU, cau_a)
    dat("thành viên hỏi được tài liệu vụ mình", ma == 200 and thay(d, dau_a), d)
    nguon_a = next((n for n in d.get("sources", []) if n.get("external_id") == ma_a), None)
    dat("nguồn trả external_id + case_id của HDS Work", bool(nguon_a) and nguon_a.get("case_id") == vu_a, d.get("sources"))
    hoi_thoai = d.get("conversation_id")

    ma, d = hoi(NV_TRONG_VU, cau_b)
    dat("thành viên KHÔNG thấy tài liệu vụ khác", ma == 200 and not thay(d, dau_b), d)
    ma, d = hoi(NV_NGOAI_VU, cau_a)
    dat("người ngoài vụ KHÔNG thấy tài liệu vụ", ma == 200 and not thay(d, dau_a), d)
    ma, d = hoi(NV_MOI_VU, cau_b)
    dat("người phụ trách / cờ all_cases thấy tài liệu", ma == 200 and thay(d, dau_b), d)
    ma, d = hoi(NV_TRONG_VU, cau_kn)
    dat("thành viên không có cờ tài chính KHÔNG thấy công nợ", ma == 200 and not thay(d, dau_kn), d)
    ma, d = hoi(NV_TAI_CHINH, cau_kn)
    dat("thành viên có cờ finance_access thấy công nợ", ma == 200 and thay(d, dau_kn), d)
    ma, d = hoi(NV_TRONG_VU, cau_a, case_id=vu_b)
    dat("khoanh vào vụ ngoài quyền → 403", ma == 403, d)
    ma, d = hoi("kt.v2.chua.dong.bo", cau_a)
    dat("Username chưa đồng bộ → 403", ma == 403, d)

    ma, d = goi("POST", "/chat/customer", {"customer_id": cust, "portal_user": "kt.v2.kh", "question": cau_b}, cho=600)
    dat("khách KHÔNG thấy tài liệu chưa chia sẻ", ma == 200 and not thay(d, dau_b), d)
    ma, d = goi("POST", "/chat/customer", {"customer_id": cust, "portal_user": "kt.v2.kh", "question": cau_a}, cho=600)
    dat("khách thấy tài liệu đã chia sẻ", ma == 200 and thay(d, dau_a), d)

    # Bỏ chia sẻ: link đã phát ra chết, khách không hỏi được nữa.
    ma, l = goi("POST", f"/documents/{ma_a}/view-link", {"audience": "customer", "username": "kt.v2.kh"})
    dat("xin link cho khách", ma == 200 and "url" in l, l)
    can_ok(goi("PATCH", f"/documents/{ma_a}", {"is_shared": False}), "bỏ chia sẻ")
    than_mo = b""
    try:
        ma_mo = urllib.request.urlopen(urllib.request.Request(l["url"], headers={"User-Agent": UA}, method="GET"),
                                       timeout=60).status
    except urllib.error.HTTPError as e:
        ma_mo, than_mo = e.code, e.read()
    dat("bỏ chia sẻ → link khách đã phát không mở được",
        ma_mo == 403 and not than_mo.startswith(b"error code:"), (ma_mo, than_mo[:60]))
    ma, r = goi("POST", f"/documents/{ma_a}/view-link", {"audience": "customer"})
    dat("bỏ chia sẻ → không xin được link khách mới", ma == 403, r)
    ma, d = goi("POST", "/chat/customer", {"customer_id": cust, "portal_user": "kt.v2.kh", "question": cau_a}, cho=600)
    dat("bỏ chia sẻ → khách không hỏi được nữa", ma == 200 and not thay(d, dau_a), d)

    # Rút khỏi vụ: có hiệu lực ngay câu kế tiếp; lịch sử ẩn nguồn.
    can_ok(goi("PUT", f"/cases/{vu_a}/members", {"members": [{"username": NV_TAI_CHINH}]}), "rút thành viên")
    ma, d = hoi(NV_TRONG_VU, cau_a)
    dat("rút khỏi vụ → câu kế tiếp không còn thấy", ma == 200 and not thay(d, dau_a), d)
    ma, d = goi("GET", f"/chat/conversations/{hoi_thoai}?" + urllib.parse.urlencode({"username": NV_TRONG_VU}))
    tl = [m for m in d.get("messages", []) if m["role"] == "assistant"]
    dat("rút khỏi vụ → lịch sử ẩn nguồn", ma == 200 and tl and tl[0]["hidden_sources"] >= 1
        and not any(n.get("external_id") == ma_a for n in tl[0]["sources"]), d)
    ma, d = goi("GET", f"/chat/conversations/{hoi_thoai}?" + urllib.parse.urlencode({"username": NV_NGOAI_VU}))
    dat("không đọc được hội thoại người khác", ma == 404, d)

    # Vụ Hủy; nhân viên nghỉ.
    can_ok(goi("PUT", f"/cases/{vu_a}/members", {"members": [{"username": NV_TRONG_VU}]}), "thêm lại")
    can_ok(goi("POST", "/cases", {"case_id": vu_a, "case_name": "Vụ thử A", "customer_id": cust,
                                  "lead_lawyer": NV_MOI_VU, "status": "cancelled"}), "hủy vụ")
    ma, d = hoi(NV_TRONG_VU, cau_a)
    dat("vụ Hủy → thành viên không còn thấy", ma == 200 and not thay(d, dau_a), d)
    can_ok(goi("POST", "/cases", {"case_id": vu_a, "case_name": "Vụ thử A", "customer_id": cust,
                                  "lead_lawyer": NV_MOI_VU, "status": "in_progress"}), "mở lại vụ")
    can_ok(goi("POST", "/employees", {"full_name": "KT V2 Trong Vu", "username": NV_TRONG_VU,
                                      "status": "on_leave"}), "cho nghỉ")
    ma, d = hoi(NV_TRONG_VU, cau_a)
    dat("nhân viên không active → 403", ma == 403, d)

    # Phiên bản, khôi phục, đổi tên.
    r = can_ok(gui(ma_b, f"kt-b-{lan}.txt", f"Bản 2 của tài liệu mua xe {dau_b}.".encode()), "gửi bản 2")
    dat("gửi lại không kèm vụ: kết quả báo đúng vụ đang thuộc", r["results"][0].get("case_id") == vu_b, r)
    r = can_ok(gui(ma_kn, f"kt-cong-no-{lan}.txt", f"Bản 2 công nợ thử nghiệm {dau_kn}.".encode()), "gửi lại công nợ")
    # Về thư mục gốc là mất nhãn Công nợ: thành viên không có finance_access đọc được.
    dat("gửi lại không kèm folder: vẫn ở thư mục Công nợ", (r["results"][0].get("path") or "").startswith("Công nợ/"), r)
    ma, v = goi("GET", f"/documents/{ma_b}/versions")
    dat("gửi lại là phiên bản mới", ma == 200 and len(v.get("items", [])) == 2, v)
    r = can_ok(goi("POST", f"/documents/{ma_b}/versions/1/restore"), "khôi phục")
    dat("khôi phục phiên bản", r.get("result") == "restored" and r.get("restored_from") == 1, r)
    r = can_ok(goi("PATCH", f"/documents/{ma_b}", {"file_name": f"kt-b-doi-ten-{lan}.txt", "folder": "Thử/2026"}), "đổi tên")
    dat("đổi tên + chuyển thư mục", (r.get("path") or "").endswith(f"Thử/2026/kt-b-doi-ten-{lan}.txt"), r)

    # Xoá vĩnh viễn.
    if a.giu_lai:
        print("Giữ lại để soi tay:", ma_a, ma_b, ma_kn, ma_zip)
    else:
        for m in (ma_a, ma_b, ma_kn, ma_zip):
            ma, r = goi("POST", f"/documents/{m}/purge", {"requested_by": "kt.v2", "reason": "Dọn kiểm thử API v2"})
            dat(f"xoá vĩnh viễn {m}", ma == 200 and r.get("result") == "purged", r)
        ma, r = goi("GET", f"/documents/{ma_a}")
        dat("sau khi xoá: 410", ma == 410, r)
        ma, r = gui(ma_a, "lai.txt", b"x")
        dat("sau khi xoá: mã không dùng lại được", r.get("results", [{}])[0].get("status_code") == 410, r)
        # Luồng học nền có thể đang giữ nội dung đọc từ trước khi xoá: 05/11/2026 tài liệu
        # B (vừa gửi lại + đổi tên) sống lại sau khi xoá. Chờ nó xong rồi hỏi bằng người
        # có all_cases, người duy nhất đọc được cả tài liệu không còn ánh xạ vụ.
        time.sleep(30)
        for cau, dau in ((cau_a, dau_a), (cau_b, dau_b)):
            ma, d = hoi(NV_MOI_VU, cau)
            dat(f"sau khi xoá: trợ lý không còn thấy {dau}", ma == 200 and not thay(d, dau), d)
        for u in (NV_TRONG_VU, NV_NGOAI_VU, NV_MOI_VU, NV_TAI_CHINH):
            goi("POST", "/employees", {"full_name": "KT V2", "username": u, "status": "inactive"})
        for v in (vu_a, vu_b):
            goi("PUT", f"/cases/{v}/members", {"members": []})

    truot = [t for t, d in ket_qua if not d]
    print(f"\nKết quả: {len(ket_qua) - len(truot)}/{len(ket_qua)} đạt")
    for t in truot:
        print("  TRƯỢT:", t)
    return 1 if truot else 0


if __name__ == "__main__":
    sys.exit(main())
