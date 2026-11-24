# -*- coding: utf-8 -*-
"""Che tên khách hàng / đường dẫn hồ sơ khách trong kết quả chạy thật trước khi
lưu vào báo cáo (repo đẩy lên GitHub). Câu trả lời lấy từ máy chủ thật nên lẫn tên
hồ sơ khách (nguồn "[KH: …]", đường dẫn "9. HỒ SƠ KHÁCH HÀNG/…", danh sách hồ
sơ khách của câu M13.2).

Từ 11/11/2026 kết quả chạy thật (JSON, run.log, xlsx sinh từ JSON) KHÔNG còn nằm
trong git mà ở data/kiem-thu-ket-qua/ (đã gitignore) — xem nguon/README.md.

    python deploy/kiem-thu/nguon/che_du_lieu_khach.py data/kiem-thu-ket-qua/ket_qua_cau_hoi_mau_0510.json
    python deploy/kiem-thu/nguon/che_du_lieu_khach.py data/kiem-thu-ket-qua/do_nguon_0510_sau.json
"""
import json
import re
import sys

_KH = re.compile(r"\[KH:[^\]]*\]")
# Bỏ qua chỗ đã che: trình sinh báo cáo che lại mỗi lần đọc, không được thêm ")" mỗi lượt.
_DUONG_DAN = re.compile(r"9\. HỒ SƠ KHÁCH HÀNG/(?!… \(đã che\))[^)\n]*", re.I)
_NGOAC = re.compile(r"\(HỒ SƠ KHÁCH HÀNG — [^)]*\)", re.I)

# Loại tài liệu mà TIÊU ĐỀ chính là tên tệp hồ sơ khách/nhân sự. Bản trước chỉ che
# phần trong [KH:…] và giữ tên tệp phía sau — mà tên tệp mang tên người, tên công ty,
# mã vụ (rà soát 10/11/2026, mục B3). Nên thay CẢ tiêu đề; văn bản luật, bản án, mẫu
# hợp đồng giữ nguyên vì số hiệu văn bản là thứ người chấm cần đọc.
LOAI_HO_SO = ("ho_so_kh", "filing", "other", "ho_so_ns")
NHAN_CHE = "[hồ sơ khách — đã che]"
_DAU_DO_NGUON = re.compile(r"^(%s): " % "|".join(LOAI_HO_SO))


def che(text: str) -> str:
    if not text:
        return text
    text = _KH.sub("[KH: …]", text)
    text = _DUONG_DAN.sub("9. HỒ SƠ KHÁCH HÀNG/… (đã che)", text)
    return _NGOAC.sub("(HỒ SƠ KHÁCH HÀNG — …)", text)


def che_danh_sach(text: str) -> str:
    """Câu trả lời liệt kê kho (tên từng hồ sơ khách): giữ dòng đầu + dòng tổng."""
    dong = (text or "").splitlines()
    giu = [d for d in dong if not d.lstrip().startswith("- ")]
    n = len(dong) - len(giu)
    if n:
        giu.insert(1, f"[… {n} dòng tên hồ sơ khách đã che khi lưu báo cáo …]")
    return "\n".join(giu)


def _ten_tep(title: str) -> str:
    return _KH.sub("", title or "").strip()


def che_ten_trong(text: str, ten: set) -> str:
    """Model hay chép nguyên tên tệp nguồn vào câu trả lời — che luôn ở đó."""
    if not text:
        return text
    for t in sorted(ten, key=len, reverse=True):
        text = text.replace(t, NHAN_CHE)
    return text


def che_ban_ghi(rec: dict, la_danh_sach_khach=False) -> dict:
    ten = set()
    for s in rec.get("nguon") or []:
        if s.get("doc_type") in LOAI_HO_SO:
            t = _ten_tep(s.get("title"))
            # Tên quá ngắn ("Giấy") thay vào văn xuôi sẽ phá câu trả lời mà không che được ai.
            if len(t) >= 8 and t != NHAN_CHE:
                ten.add(t)
            s["title"] = NHAN_CHE
            # Tiêu đề mục của hồ sơ khách là câu chữ hợp đồng khách — cũng không giữ.
            if s.get("section_title"):
                s["section_title"] = "…"
            for k in ("attachment_name", "file_name", "path"):
                if s.get(k):
                    s[k] = NHAN_CHE
        elif s.get("title"):
            s["title"] = che(s["title"])
    if rec.get("answer"):
        a = che_danh_sach(rec["answer"]) if la_danh_sach_khach else rec["answer"]
        rec["answer"] = che(che_ten_trong(a, ten))
    if rec.get("ban_nhap") and rec["ban_nhap"].get("noi_dung"):
        rec["ban_nhap"]["noi_dung"] = che(che_ten_trong(rec["ban_nhap"]["noi_dung"], ten))
    return rec


def che_do_nguon(rec: dict) -> dict:
    """do_nguon_*.json: mỗi câu có 'dau' = ["<doc_type>: <tiêu đề>", …]."""
    rec["dau"] = [(_DAU_DO_NGUON.match(d).group(1) + ": " + NHAN_CHE) if _DAU_DO_NGUON.match(d or "") else che(d)
                  for d in (rec.get("dau") or [])]
    return rec


def che_tep(kq: dict) -> dict:
    if "cau" in kq:
        for nhom in ("cau", "truoc_sua_0610"):
            for ma, rec in (kq.get(nhom) or {}).items():
                che_ban_ghi(rec, la_danh_sach_khach=(ma == "M13.2"))
    else:
        for rec in kq.values():
            if isinstance(rec, dict) and "dau" in rec:
                che_do_nguon(rec)
    return kq


def main(path):
    kq = che_tep(json.load(open(path, encoding="utf-8")))
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(kq, f, ensure_ascii=False, indent=1)
    print("đã che", path)


if __name__ == "__main__":
    for p in sys.argv[1:]:
        main(p)
