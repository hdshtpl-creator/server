"""master_khach.py — Bộ nhập "Master Data khách hàng" (04/12/2026).

Vì sao có (yêu cầu chủ dự án 30/11–04/12/2026): mỗi khách có một bảng Excel
tổng hợp (ĐKKD, cổ đông, nhân sự, SHTT, giấy phép, hợp đồng, vụ việc, dịch vụ
HDS, mẫu hợp đồng, nghĩa vụ định kỳ, rủi ro, nhật ký). Học tệp đó như một tài
liệu thường thì AI chỉ thấy vài đoạn rời, dễ trích nhầm dòng đã bị thay thế,
không đếm được hạn — và tệp vượt cửa sổ prompt của model local (32k token)
ngay ở khách cỡ vừa. Nên tệp được ĐỌC CÓ CẤU TRÚC vào CSDL:

  * Nguồn gốc vẫn là tệp Excel trong thư mục khách. Ở đây chỉ là bản đọc vào;
    mỗi lần nhập THAY TOÀN BỘ dòng của khách (không có hai nơi cùng sửa).
  * Dòng 2 mỗi tab là khoá cột, dòng 3 là cờ nạp AI (Có / Không / Mật). Cờ
    trống hay lạ coi là "Mật" — hỏng theo hướng ĐÓNG.
  * Cột công thức KHÔNG lưu: trạng thái, hạn kế tiếp, số ngày còn lại được tính
    lại bằng Python theo ngày HỎI (`tinh`), vì giá trị Excel lưu sẵn đứng yên ở
    ngày người ta bấm lưu.
  * Cột "Mật" (CCCD, lương…) lưu riêng ở `du_lieu_mat`, không bao giờ vào prompt;
    xem / xuất được chỉ khi `co_quyen_xem_mat` (tạm thời: admin — chủ dự án sẽ
    đặt quyền sau, 04/12/2026).
  * AI nhận một THẺ TỔNG QUAN đã lọc (`the_ai`): chỉ cột cờ "Có", chỉ dòng còn
    hiệu lực, hạn đã tính sẵn — thay vì cả bảng.

Bảng mdk_* không có RLS (như clients): nơi gọi phải tự lọc khách theo phòng.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

from app import db

log = logging.getLogger("hds.master_khach")

CO_HOP_LE = {"Có", "Không", "Mật"}
TAB_KHONG_NHAP = {"0_Huong_Dan", "00_Tom_Tat", "DM"}
TAB_TOM_TAT = "00_Tom_Tat"
MAX_DONG_MOI_TAB = 5000
MAX_KICH_THUOC = 30 * 1024 * 1024
LAM_MOI_GIAY = 120          # mỗi khách kiểm tệp tối đa một lần / 2 phút
MAX_THE_AI = 9000           # ký tự thẻ tổng quan cho MỘT khách
SAP_HET_HAN_NGAY = 90

# Nhãn ô luật sư viết ở tab Tóm tắt (so theo chữ không dấu, đầu nhãn).
NHAN_TOM_TAT = {
    "luat su phu trach chinh": "ls_chinh",
    "tom tat tinh hinh phap ly": "tom_tat",
    "diem nong hien tai": "diem_nong",
    "viec khach can lam": "viec_90",
    "ngay cap nhat tom tat": "ngay_tom_tat",
}


class LoiMaster(Exception):
    """Tệp không phải Master Data hoặc không đọc được — thông điệp đưa thẳng cho người dùng."""


def co_quyen_xem_mat(user: dict | None) -> bool:
    """Ai xem / xuất được cột Mật. Chủ dự án (04/12/2026) chọn LƯU đủ và sẽ đặt
    quyền sau; trong lúc chờ, chỉ admin — mặc định đóng."""
    return bool(user) and user.get("role") == "admin"


# ---------------------------------------------------------------
# Kiểu cột lấy từ mẫu (nguồn duy nhất của cấu trúc)
# ---------------------------------------------------------------
def _kieu_tu_mau() -> dict:
    from app import master_khach_mau as mau
    out = {}
    for ten, _mota, cols, _rows in mau.TABS:
        out[ten] = {c[1]: c[4] for c in cols}
    return out


_KIEU = None


def kieu_cot(tab: str, key: str) -> str:
    global _KIEU
    if _KIEU is None:
        _KIEU = _kieu_tu_mau()
    return (_KIEU.get(tab) or {}).get(key, "")


def _fold(s) -> str:
    s = unicodedata.normalize("NFD", str(s or ""))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return " ".join(s.replace("đ", "d").replace("Đ", "d").lower().split())


# ---------------------------------------------------------------
# Ngày tháng — chép đúng công thức trong tệp mẫu
# ---------------------------------------------------------------
def _ngay(v) -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()[:10]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def _cong_thang(d: date, n: int) -> date:
    """EDATE của Excel: cộng n tháng, ngày cuối tháng thì kẹp về cuối tháng."""
    import calendar
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _so_thang_tron(tu: date, den: date) -> int:
    """DATEDIF(tu, den, "m"): số tháng TRÒN từ tu tới den (tu <= den)."""
    m = (den.year - tu.year) * 12 + den.month - tu.month
    if den.day < tu.day:
        m -= 1
    return max(m, 0)


def _so(v) -> float | None:
    if v in (None, ""):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _han_tu_gia_han(het: date, ky: int, hom_nay: date) -> date:
    """Hạn kế tiếp của HĐ tự gia hạn đã quá hạn gốc: kỳ nhỏ nhất ≥ hôm nay."""
    k = -(-_so_thang_tron(het, hom_nay) // ky)          # làm tròn lên
    han = _cong_thang(het, ky * k)
    if han < hom_nay:
        han = _cong_thang(het, ky * (k + 1))
    return han


def _ngay_hang_nam(nam: int, thang: int, ngay: int) -> date:
    import calendar
    return date(nam, thang, min(ngay, calendar.monthrange(nam, thang)[1]))


def tinh(d: dict, hom_nay: date | None = None) -> dict:
    """Các cột tự tính của MỘT dòng, theo ngày hỏi. Nhận diện loại dòng theo
    KHOÁ CỘT có mặt (không theo tên tab — người dùng có thể đổi tên tab)."""
    hn = hom_nay or date.today()
    out = {}

    if d.get("ma_thuc_the"):
        het = _ngay(d.get("ngay_het_han"))
        han = None
        if "ngay_het_han" in d or "ngay_hieu_luc" in d:
            han = het
            ky = int(_so(d.get("ky_gia_han")) or 0)
            if (het and d.get("tu_gia_han") == "Có" and d.get("da_tu_choi") != "Có"
                    and ky > 0 and het < hn):
                han = _han_tu_gia_han(het, ky, hn)
            out["han_ke_tiep"] = han.isoformat() if han else None
            if d.get("tu_gia_han") == "Có" and d.get("da_tu_choi") != "Có" and han:
                bt = int(_so(d.get("bao_truoc")) or 0)
                out["han_tu_choi"] = (han - timedelta(days=bt)).isoformat()
            if "ngay_nop" in d and het:            # văn bằng SHTT
                out["mo_gia_han"] = _cong_thang(het, -6).isoformat()
        if d.get("bi_thay_the_boi"):
            tt = "Đã thay thế"
        elif d.get("tinh_trang_duyet") == "Chờ duyệt":
            tt = "Chờ duyệt"
        elif d.get("ngay_cham_dut") not in (None, ""):
            tt = "Hết hiệu lực"
        elif han is None:
            tt = "Đang hiệu lực"
        elif han < hn:
            tt = "Hết hiệu lực"
        elif (han - hn).days <= SAP_HET_HAN_NGAY:
            tt = "Sắp hết hạn"
        else:
            tt = "Đang hiệu lực"
        out["trang_thai"] = tt
        if han and tt not in ("Đã thay thế", "Hết hiệu lực"):
            out["con_ngay"] = (han - hn).days
        gp = _ngay(d.get("gpld_het"))
        if gp:
            out["gpld_con"] = (gp - hn).days

    if "ma_vv" in d:
        h = _ngay(d.get("han_xu_ly"))
        if h and d.get("tt_vv") not in ("Hoàn thành", "Đã đóng"):
            con = (h - hn).days
            out["con_ngay"] = con
            out["canh_bao"] = "Quá hạn" if con < 0 else ("Sắp đến hạn" if con <= 7 else "")

    if "ma_mau" in d and "ngay_ra_soat" in d:
        rs = _ngay(d.get("ngay_ra_soat"))
        ck = int(_so(d.get("chu_ky")) or 0)
        if rs and ck > 0:
            h = _cong_thang(rs, ck)
            out["han_ra_soat"] = h.isoformat()
            if d.get("tt_mau") != "Ngừng dùng":
                out["con_ngay"] = (h - hn).days

    if "ma_nv" in d:
        h = None
        if d.get("chu_ky") == "Hằng năm":
            th, ng = int(_so(d.get("thang_han")) or 0), int(_so(d.get("ngay_han")) or 0)
            if 1 <= th <= 12 and 1 <= ng <= 31:
                h = _ngay_hang_nam(hn.year, th, ng)
                if h < hn:
                    h = _ngay_hang_nam(hn.year + 1, th, ng)
                lan = _ngay(d.get("lan_nop"))
                if not lan:
                    out["ky_truoc"] = "Chưa ghi nhận"
                else:
                    moc = _cong_thang(_cong_thang(h, -12), -3)
                    out["ky_truoc"] = "Có" if lan >= moc else "Không - kiểm tra"
        else:
            h = _ngay(d.get("han_tay"))
        if h:
            out["han_ke_tiep"] = h.isoformat()
            out["con_ngay"] = (h - hn).days

    if "ma_rr" in d:
        md, kn = _so(d.get("muc_do")), _so(d.get("kha_nang"))
        if md is not None and kn is not None:
            diem = int(md * kn)
            out["diem"] = diem
            out["xep_hang"] = "Cao" if diem >= 6 else ("Trung bình" if diem >= 3 else "Thấp")
        if d.get("tt_rr") and d.get("tt_rr") != "Đã đóng":
            rs = _ngay(d.get("ngay_ra_soat"))
            if not rs or (hn - rs).days > 90:
                out["can_ra_soat"] = "Cần rà soát"
        h = _ngay(d.get("han_xu_ly"))
        if h and d.get("tt_rr") not in ("Đã đóng", "Chấp nhận rủi ro"):
            out["con_ngay"] = (h - hn).days
    return out


# Nhãn các cột tự tính (giao diện + xuất Excel).
NHAN_TU_TINH = {
    "trang_thai": "Trạng thái hiệu lực (tính hôm nay)", "han_ke_tiep": "Hạn kế tiếp",
    "han_tu_choi": "Hạn gửi văn bản từ chối gia hạn", "con_ngay": "Còn (ngày)",
    "mo_gia_han": "Mở nộp gia hạn từ ngày", "gpld_con": "GPLĐ còn (ngày)",
    "canh_bao": "Cảnh báo hạn", "han_ra_soat": "Hạn rà soát kế tiếp",
    "ky_truoc": "Kỳ trước đã nộp?", "diem": "Điểm", "xep_hang": "Xếp hạng",
    "can_ra_soat": "Cần rà soát lại",
}


# ---------------------------------------------------------------
# Đọc tệp
# ---------------------------------------------------------------
def _la_dong_co(row) -> bool:
    vals = [v for v in (row or ()) if v not in (None, "")]
    return len(vals) >= 3 and all(str(v).strip() in CO_HOP_LE for v in vals)


def la_tep_master(path) -> bool:
    """Tệp có phải Master Data không: ≥2 tab có dòng 2 chứa 'ma_kh' và dòng 3
    toàn cờ Có/Không/Mật. Nhận theo CẤU TRÚC, không theo tên tệp."""
    p = Path(path)
    if p.suffix.lower() not in (".xlsx", ".xlsm") or p.name.startswith("~$"):
        return False
    try:
        if p.stat().st_size > MAX_KICH_THUOC:
            return False
        from openpyxl import load_workbook
        wb = load_workbook(str(p), read_only=True, data_only=False, keep_links=False)
    except Exception:
        return False
    try:
        dem = 0
        for ws in wb.worksheets:
            rows = list(ws.iter_rows(min_row=1, max_row=3, values_only=True))
            if len(rows) == 3 and "ma_kh" in [str(v).strip() for v in rows[1] if v] \
                    and _la_dong_co(rows[2]):
                dem += 1
                if dem >= 2:
                    return True
        return False
    finally:
        wb.close()


def _gia_tri(tab, key, v, canh_bao, vi_tri):
    """Chuẩn hoá một ô nhập tay theo kiểu cột trong mẫu."""
    if v is None:
        return None
    kieu = kieu_cot(tab, key)
    if isinstance(v, str):
        v = v.strip()
        if v == "":
            return None
    if kieu == "dt":
        if isinstance(v, datetime):
            return v.isoformat(sep=" ", timespec="seconds")
        return str(v)
    if kieu == "d" or isinstance(v, (datetime, date)):
        d = _ngay(v)
        if d:
            return d.isoformat()
        canh_bao.append(f"{vi_tri}: '{v}' không phải ngày (cần yyyy-mm-dd) — giữ nguyên chữ, "
                        "không dùng để tính hạn.")
        return str(v)
    if kieu in ("m", "n", "p"):
        so = _so(v)
        if so is None:
            canh_bao.append(f"{vi_tri}: '{v}' không phải số.")
            return str(v)
        return int(so) if kieu in ("m", "n") and so == int(so) else so
    # Cột chữ (mã số, CCCD…): số mà Excel đã nuốt số 0 đầu thì cảnh báo.
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        s = str(int(v)) if float(v) == int(v) else str(v)
        if key in ("mst",) and len(s) in (9, 12):
            canh_bao.append(f"{vi_tri}: mã số {s} lưu dạng SỐ nên mất số 0 đầu — đã thêm lại; "
                            "định dạng cột thành Văn bản.")
            s = "0" + s
        return s
    return v if isinstance(v, str) else str(v)


def _ma_dong(d: dict) -> str | None:
    pb = d.get("phien_ban")
    if d.get("ma_thuc_the"):
        return f"{d['ma_thuc_the']}-v{int(_so(pb) or 1)}"
    for k in ("ma_vv", "ma_dv", "ma_nv", "ma_rr", "ma_log"):
        if d.get(k):
            return str(d[k])
    if d.get("ma_mau"):
        return f"{d['ma_mau']}-v{int(_so(pb) or 1)}"
    return None


def doc_tep(path) -> dict:
    """Đọc tệp → {tabs:{tab:{cot:[…], dong:[…]}}, tom_tat:{…}, canh_bao:[…], ma_kh:[…]}.
    Ném LoiMaster nếu không phải Master Data."""
    p = Path(path)
    if not la_tep_master(p):
        raise LoiMaster("Tệp không đúng cấu trúc Master Data (thiếu dòng khoá cột / cờ nạp AI). "
                        "Tải mẫu mới ở màn Hồ sơ khách.")
    from openpyxl import load_workbook
    wb = load_workbook(str(p), read_only=True, data_only=False, keep_links=False)
    canh_bao, tabs, tom_tat, ma_kh = [], {}, {}, set()
    try:
        for ws in wb.worksheets:
            ten = ws.title
            if ten == TAB_TOM_TAT:
                for r in ws.iter_rows(min_row=1, max_row=200, max_col=2, values_only=True):
                    nhan, gt = (r + (None, None))[:2]
                    k = next((v for n, v in NHAN_TOM_TAT.items() if _fold(nhan).startswith(n)), None)
                    if k and gt not in (None, "") and not str(gt).startswith("="):
                        tom_tat[k] = _ngay(gt).isoformat() if isinstance(gt, (date, datetime)) else str(gt).strip()
                continue
            if ten in TAB_KHONG_NHAP:
                continue
            rows = ws.iter_rows(values_only=True)
            dau = []
            for r in rows:
                dau.append(r)
                if len(dau) == 3:
                    break
            if len(dau) < 3 or not _la_dong_co(dau[2]) or "ma_kh" not in [str(v).strip() for v in dau[1] if v]:
                if ws.max_row and ws.max_row > 1:
                    canh_bao.append(f"Tab '{ten}': không có dòng khoá cột / cờ nạp AI — bỏ qua.")
                continue
            nhan, khoa, co = dau
            cot, cong_thuc = [], set()
            for i, k in enumerate(khoa):
                if not k:
                    continue
                k = str(k).strip()
                f = str(co[i]).strip() if i < len(co) and co[i] is not None else ""
                if f not in CO_HOP_LE:
                    f = "Mật"            # cờ trống / lạ: đóng
                if kieu_cot(ten, k).startswith("F:"):
                    cong_thuc.add(k)
                cot.append({"i": i, "key": k, "nhan": str(nhan[i]) if i < len(nhan) and nhan[i] else k,
                            "co": f})
            dong, thay = {}, 0
            for so_dong, r in enumerate(rows, start=4):
                if so_dong - 3 > MAX_DONG_MOI_TAB:
                    canh_bao.append(f"Tab '{ten}': quá {MAX_DONG_MOI_TAB} dòng — phần sau bỏ qua.")
                    break
                d, mat = {}, {}
                for c in cot:
                    v = r[c["i"]] if c["i"] < len(r) else None
                    if isinstance(v, str) and v.startswith("="):
                        cong_thuc.add(c["key"])
                    if c["key"] in cong_thuc:
                        continue
                    gt = _gia_tri(ten, c["key"], v, canh_bao, f"{ten}!dòng {so_dong} ({c['nhan']})")
                    if gt is None:
                        continue
                    (mat if c["co"] == "Mật" else d)[c["key"]] = gt
                if not d and not mat:
                    continue
                md = _ma_dong(d)
                if not md:
                    canh_bao.append(f"{ten}!dòng {so_dong}: thiếu mã (mã thực thể / mã bản ghi) — bỏ qua dòng.")
                    continue
                if d.get("ma_kh"):
                    ma_kh.add(d["ma_kh"])
                if md in dong:
                    thay += 1
                dong[md] = {"ma_dong": md, "du_lieu": d, "mat": mat or None}
            if thay:
                canh_bao.append(f"Tab '{ten}': {thay} mã bản ghi bị trùng — giữ dòng nằm dưới cùng.")
            tabs[ten] = {"cot": [{k: c[k] for k in ("key", "nhan", "co")} for c in cot
                                 if c["key"] not in cong_thuc],
                         "dong": list(dong.values())}
    finally:
        wb.close()
    if len(ma_kh) > 1:
        canh_bao.append("Tệp có nhiều Mã KH khác nhau: " + ", ".join(sorted(ma_kh))
                        + " — mỗi thư mục khách chỉ nên một khách.")
    return {"tabs": tabs, "tom_tat": tom_tat, "canh_bao": canh_bao, "ma_kh": sorted(ma_kh)}


def _md5(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for khoi in iter(lambda: f.read(1 << 20), b""):
            h.update(khoi)
    return h.hexdigest()


# ---------------------------------------------------------------
# Lưu
# ---------------------------------------------------------------
def nhap(client_id: int, path, user_id=None, khoa_kho: str | None = None,
         ep: bool = False) -> dict:
    """Đọc tệp và THAY toàn bộ dòng Master Data của khách. Cùng checksum với
    lần nhập gần nhất thì bỏ qua (trừ ep=True)."""
    p = Path(path)
    md5 = _md5(p)
    st = p.stat()
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT id, checksum FROM mdk_nhap WHERE client_id = %s
                           ORDER BY id DESC LIMIT 1""", (client_id,))
            cu = cur.fetchone()
            if cu and cu[1] == md5 and not ep:
                cur.execute("UPDATE mdk_nhap SET kich_thuoc=%s, mtime=%s WHERE id=%s",
                            (st.st_size, st.st_mtime, cu[0]))
                return {"bo_qua": True, "nhap_id": cu[0]}
    ket = doc_tep(p)
    so_dong = sum(len(t["dong"]) for t in ket["tabs"].values())
    cot = {ten: t["cot"] for ten, t in ket["tabs"].items()}
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO mdk_nhap (client_id, ten_tep, khoa_kho, checksum, kich_thuoc,
                                                 mtime, so_dong, canh_bao, cot, tom_tat, user_id)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s) RETURNING id""",
                        (client_id, p.name, khoa_kho, md5, st.st_size, st.st_mtime, so_dong,
                         json.dumps(ket["canh_bao"], ensure_ascii=False),
                         json.dumps(cot, ensure_ascii=False),
                         json.dumps(ket["tom_tat"], ensure_ascii=False), user_id))
            nhap_id = cur.fetchone()[0]
            cur.execute("DELETE FROM mdk_dong WHERE client_id = %s", (client_id,))
            for ten, t in ket["tabs"].items():
                for d in t["dong"]:
                    cur.execute("""INSERT INTO mdk_dong (client_id, tab, ma_dong, du_lieu, du_lieu_mat, nhap_id)
                                   VALUES (%s,%s,%s,%s::jsonb,%s::jsonb,%s)""",
                                (client_id, ten, d["ma_dong"],
                                 json.dumps(d["du_lieu"], ensure_ascii=False),
                                 json.dumps(d["mat"], ensure_ascii=False) if d["mat"] else None,
                                 nhap_id))
        db.audit(conn, user_id, "master_khach_nhap", "clients", client_id,
                 {"tep": p.name, "so_dong": so_dong, "canh_bao": len(ket["canh_bao"])})
    return {"bo_qua": False, "nhap_id": nhap_id, "so_dong": so_dong,
            "canh_bao": ket["canh_bao"], "tabs": {k: len(v["dong"]) for k, v in ket["tabs"].items()}}


# ---------------------------------------------------------------
# Tìm tệp trong thư mục khách + tự làm mới
# ---------------------------------------------------------------
_TM = {"at": 0.0, "map": {}}
_TM_LOCK = threading.Lock()
_LAN_KIEM: dict[int, float] = {}


def _ban_do_thu_muc() -> dict:
    """{MÃ KHÁCH viết hoa: thư mục} — dựng từ tên thư mục như bộ quét kho, nhớ 5 phút."""
    with _TM_LOCK:
        if time.time() - _TM["at"] < 300 and _TM["map"]:
            return _TM["map"]
        from app import auto_learn, kho
        m = {}
        for goc in kho.thu_muc_goc_khach():
            for d in goc.iterdir():
                if not d.is_dir():
                    continue
                code, _ten = auto_learn._client_code_and_name(d.name)
                if code:
                    m.setdefault(str(code).upper(), d)
        _TM.update(at=time.time(), map=m)
        return m


def tim_tep(thu_muc: Path) -> Path | None:
    """Tệp Master Data trong thư mục khách (tối đa 2 tầng con). Nhiều tệp thì
    ưu tiên tên có chữ 'master', rồi tệp sửa gần nhất."""
    ung_vien = []
    goc_sau = len(thu_muc.parts)
    for duong, con, tep in os.walk(thu_muc):
        if len(Path(duong).parts) - goc_sau >= 2:
            con[:] = []
        con[:] = [c for c in con if not c.startswith((".", "_"))]
        for f in tep:
            if f.lower().endswith((".xlsx", ".xlsm")) and not f.startswith("~$"):
                ung_vien.append(Path(duong) / f)
    ung_vien.sort(key=lambda x: ("master" not in _fold(x.name), -x.stat().st_mtime))
    for p in ung_vien[:20]:
        if la_tep_master(p):
            return p
    return None


def lam_moi(client_id: int, code: str | None, ep: bool = False, user_id=None) -> dict | None:
    """Nhập lại nếu tệp Master Data trong thư mục khách đổi. Gọi trước khi đọc
    (thẻ AI, màn hồ sơ). Không có tệp thì trả None, dữ liệu cũ giữ nguyên."""
    now = time.time()
    if not ep and now - _LAN_KIEM.get(client_id, 0) < LAM_MOI_GIAY:
        return None
    _LAN_KIEM[client_id] = now
    if not code:
        return None
    thu_muc = _ban_do_thu_muc().get(str(code).upper())
    if not thu_muc:
        return None
    tep = tim_tep(thu_muc)
    if not tep:
        return None
    st = tep.stat()
    if not ep:
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT kich_thuoc, mtime, ten_tep FROM mdk_nhap WHERE client_id = %s
                               ORDER BY id DESC LIMIT 1""", (client_id,))
                cu = cur.fetchone()
        if cu and cu[0] == st.st_size and cu[1] is not None and abs(cu[1] - st.st_mtime) < 1 \
                and cu[2] == tep.name:
            return None
    from app import kho
    try:
        khoa = "local:" + kho.rel_cua(tep)
    except Exception:
        khoa = None
    return nhap(client_id, tep, user_id=user_id, khoa_kho=khoa, ep=ep)


def lam_moi_an_toan(client_id, code):
    """Như lam_moi nhưng không làm hỏng câu trả lời: lỗi thì ghi log, dùng bản đã nhập."""
    try:
        return lam_moi(client_id, code)
    except Exception as exc:          # noqa: BLE001
        log.warning("Không làm mới được Master Data khách %s: %s", client_id, exc)
        return None


def chay_an_toan(cur, fn, *a, mac_dinh=None, **kw):
    """Chạy một hàm đọc mdk_* trên con trỏ của NGƯỜI KHÁC trong SAVEPOINT: lỗi
    (vd CSDL chưa chạy schema mới) chỉ lùi phần này. Không được rollback cả
    giao dịch — set_config quyền (app.role, app.dept_ids…) của db.session nằm
    trong đó, lùi là mất ngữ cảnh quyền cho mọi truy vấn sau."""
    cur.execute("SAVEPOINT mdk_doc")
    try:
        kq = fn(cur, *a, **kw)
    except Exception as exc:          # noqa: BLE001
        cur.execute("ROLLBACK TO SAVEPOINT mdk_doc")
        log.warning("Đọc Master Data lỗi (%s): %s", getattr(fn, "__name__", fn), exc)
        return mac_dinh
    cur.execute("RELEASE SAVEPOINT mdk_doc")
    return kq


# ---------------------------------------------------------------
# Đọc ra
# ---------------------------------------------------------------
def doc(cur, client_id: int, xem_mat: bool = False, hom_nay: date | None = None) -> dict | None:
    """Toàn bộ Master Data đã nhập của một khách, kèm cột tự tính. None nếu chưa nhập."""
    cur.execute("""SELECT id, ten_tep, khoa_kho, so_dong, canh_bao, cot, tom_tat, created_at
                   FROM mdk_nhap WHERE client_id = %s ORDER BY id DESC LIMIT 1""", (client_id,))
    n = cur.fetchone()
    if not n:
        return None
    cur.execute("""SELECT tab, ma_dong, du_lieu, du_lieu_mat FROM mdk_dong
                   WHERE client_id = %s ORDER BY tab, ma_dong""", (client_id,))
    tabs = {}
    for tab, ma, dl, mat in cur.fetchall():
        dl = _json(dl)
        dong = dict(dl)
        dong.update(tinh(dl, hom_nay))
        dong["ma_dong"] = ma
        if xem_mat and mat:
            dong.update(_json(mat))
        tabs.setdefault(tab, []).append(dong)
    cot = _json(n[5]) or {}
    if not xem_mat:
        cot = {t: [c for c in cs if c["co"] != "Mật"] for t, cs in cot.items()}
    return {"nhap": {"id": n[0], "ten_tep": n[1], "khoa_kho": n[2], "so_dong": n[3],
                     "luc": n[7].isoformat() if n[7] else None},
            "canh_bao": _json(n[4]) or [], "tom_tat": _json(n[6]) or {},
            "cot": cot, "tabs": tabs, "nhan_tu_tinh": NHAN_TU_TINH}


def _json(v):
    if v is None:
        return None
    return json.loads(v) if isinstance(v, str) else v


def _cot_ai(cot: dict, tab: str) -> set:
    return {c["key"] for c in cot.get(tab, []) if c["co"] == "Có"}


# ---------------------------------------------------------------
# Thẻ tổng quan cho AI
# ---------------------------------------------------------------
def _hien_hanh(dongs):
    return [d for d in dongs if d.get("trang_thai") not in ("Đã thay thế", "Hết hiệu lực")]


def _ngay_vn(s) -> str:
    d = _ngay(s)
    return d.strftime("%d/%m/%Y") if d else (str(s) if s else "?")


def _han(d) -> str:
    h = d.get("han_ke_tiep")
    if not h:
        return "không thời hạn"
    con = d.get("con_ngay")
    return f"hạn {_ngay_vn(h)}" + (f" (còn {con} ngày)" if con is not None and con >= 0 else "")


def the_ai(cur, client_id: int, budget: int = MAX_THE_AI, hom_nay: date | None = None) -> list:
    """Thẻ tổng quan dạng dòng chữ cho prompt — CHỈ cột cờ 'Có', không bao giờ cột Mật."""
    m = doc(cur, client_id, xem_mat=False, hom_nay=hom_nay)
    if not m:
        return []
    cot, tabs = m["cot"], m["tabs"]

    def lay(tab, d, k):
        return d.get(k) if k in _cot_ai(cot, tab) or k in NHAN_TU_TINH else None

    L = [f"- MASTER DATA KHÁCH (bảng tổng hợp có cấu trúc, tệp '{m['nhap']['ten_tep']}', "
         f"nhập {str(m['nhap']['luc'])[:10]}; trạng thái và số ngày tính theo hôm nay; "
         "chỉ liệt kê bản ĐANG HIỆU LỰC trừ khi ghi 'lịch sử'):"]
    tt = m["tom_tat"]
    if tt.get("tom_tat"):
        L.append(f"  · Tóm tắt của luật sư ({_ngay_vn(tt.get('ngay_tom_tat')) if tt.get('ngay_tom_tat') else 'chưa ghi ngày'}): {tt['tom_tat']}")
    if tt.get("diem_nong"):
        L.append(f"  · Điểm nóng: {tt['diem_nong']}")
    if tt.get("viec_90"):
        L.append(f"  · Việc khách cần làm trong 90 ngày: {tt['viec_90']}")
    if tt.get("ls_chinh"):
        L.append(f"  · Luật sư phụ trách chính: {tt['ls_chinh']}")

    def tab_co(key):
        """Tab đầu tiên có cột `key` (người dùng có thể đổi tên tab)."""
        for t, cs in cot.items():
            if any(c["key"] == key for c in cs):
                return t
        return None

    t = tab_co("ten_vn")
    if t:
        dk = sorted(tabs.get(t, []), key=lambda d: _so(d.get("phien_ban")) or 0)
        hh = [d for d in dk if d.get("trang_thai") == "Đang hiệu lực"]
        if hh:
            d = hh[-1]
            bits = [lay(t, d, "ten_vn")]
            for k, nh in (("mst", "MST"), ("loai_hinh", None), ("von_dieu_le", "vốn điều lệ"),
                          ("ddtpl_ten", "người đại diện"), ("tru_so", "trụ sở"),
                          ("lan_thay_doi", "thay đổi ĐKKD lần")):
                v = lay(t, d, k)
                if v not in (None, ""):
                    if k == "von_dieu_le" and isinstance(v, (int, float)):
                        v = f"{v:,.0f} đ".replace(",", ".")
                    bits.append(f"{nh} {v}" if nh else str(v))
            L.append("  · ĐKKD hiện hành: " + "; ".join(b for b in bits if b))
        if len(dk) > 1:
            ls = [f"v{int(_so(d.get('phien_ban')) or 0)} từ {_ngay_vn(d.get('ghi_tu'))}: "
                  f"{lay(t, d, 'noi_dung_thay_doi') or ''}".strip() for d in dk]
            L.append("  · Lịch sử ĐKKD: " + " → ".join(ls))

    t = tab_co("ty_le")
    if t:
        hh = [d for d in tabs.get(t, []) if d.get("trang_thai") == "Đang hiệu lực"]
        if hh:
            ds = []
            for d in hh:
                tl = _so(lay(t, d, "ty_le"))
                ds.append(f"{lay(t, d, 'ten')} ({lay(t, d, 'vai_tro') or ''}"
                          + (f", {tl * 100:.2f}%" if tl else "") + ")")
            L.append(f"  · Cổ đông / quản trị đang hiệu lực ({len(hh)}): " + "; ".join(ds))
        cu = [d for d in tabs.get(t, []) if d.get("trang_thai") == "Đã thay thế"]
        if cu:
            L.append("  · Lịch sử sở hữu (bản đã thay thế): " + "; ".join(
                f"{lay(t, d, 'ten')} {(_so(lay(t, d, 'ty_le')) or 0) * 100:.2f}% đến {_ngay_vn(d.get('ghi_den'))}"
                for d in cu))

    t = tab_co("so_hd")
    if t:
        dongs = tabs.get(t, [])
        hh = _hien_hanh(dongs)
        L.append(f"  · Hợp đồng: {len(hh)} còn hiệu lực / {len(dongs)} dòng"
                 f" ({sum(1 for d in hh if d.get('trang_thai') == 'Sắp hết hạn')} sắp hết hạn):")
        for d in sorted(hh, key=lambda x: x.get("han_ke_tiep") or "9999"):
            s = (f"    - {lay(t, d, 'so_hd') or d['ma_dong']} {lay(t, d, 'ten_hd') or ''} — đối tác "
                 f"{lay(t, d, 'doi_tac') or '?'}; {d.get('trang_thai')}, {_han(d)}")
            if d.get("han_tu_choi"):
                s += f"; TỰ GIA HẠN, hạn gửi văn bản từ chối {_ngay_vn(d['han_tu_choi'])}"
            for k, nh in (("gia_tri", "giá trị"), ("tranh_chap", "tranh chấp"), ("nghia_vu", "nghĩa vụ chính")):
                v = lay(t, d, k)
                if v not in (None, ""):
                    s += f"; {nh} {f'{v:,.0f} đ'.replace(',', '.') if isinstance(v, (int, float)) else v}"
            L.append(s)

    for key, nhan, ten_k in (("so_gp", "Giấy phép con", "ten_gp"), ("so_vb", "Sở hữu trí tuệ", "ten_ts")):
        t = tab_co(key)
        if t:
            hh = _hien_hanh(tabs.get(t, []))
            if hh:
                L.append(f"  · {nhan} còn hiệu lực ({len(hh)}): " + "; ".join(
                    f"{lay(t, d, ten_k) or d['ma_dong']} — {d.get('trang_thai')}, {_han(d)}" for d in hh))

    t = tab_co("chuc_danh")
    if t:
        hh = _hien_hanh(tabs.get(t, []))
        ql = [d for d in hh if lay(t, d, "la_quan_ly") == "Có"]
        sap = [d for d in hh if d.get("trang_thai") == "Sắp hết hạn"]
        if hh:
            s = f"  · Nhân sự đang theo dõi: {len(hh)}"
            if ql:
                s += "; quản lý: " + "; ".join(f"{lay(t, d, 'ho_ten')} ({lay(t, d, 'chuc_danh')})" for d in ql)
            if sap:
                s += "; HĐLĐ sắp hết hạn: " + "; ".join(f"{lay(t, d, 'ho_ten')} {_han(d)}" for d in sap)
            L.append(s)

    t = tab_co("ma_nv")
    if t:
        for d in tabs.get(t, []):
            L.append(f"  · Nghĩa vụ định kỳ: {lay(t, d, 'noi_dung')} — {lay(t, d, 'chu_ky') or ''}, "
                     f"hạn kế tiếp {_ngay_vn(d.get('han_ke_tiep'))}"
                     + (f"; kỳ trước đã nộp: {d['ky_truoc']}" if d.get("ky_truoc") else ""))

    t = tab_co("ma_vv")
    if t:
        mo = [d for d in tabs.get(t, []) if lay(t, d, "tt_vv") not in ("Hoàn thành", "Đã đóng")]
        tong = len(tabs.get(t, []))
        L.append(f"  · Vụ việc / công văn: {tong} dòng, {len(mo)} đang mở"
                 + (":" if mo else ""))
        for d in mo:
            L.append(f"    - {d['ma_dong']} {lay(t, d, 'trich_yeu') or ''} — {lay(t, d, 'tt_vv') or ''}"
                     + (f", hạn {_ngay_vn(lay(t, d, 'han_xu_ly'))} {d.get('canh_bao') or ''}" if lay(t, d, "han_xu_ly") else ""))

    t = tab_co("ma_rr")
    if t:
        mo = [d for d in tabs.get(t, []) if lay(t, d, "tt_rr") not in ("Đã đóng",)]
        if mo:
            L.append(f"  · Rủi ro pháp lý đang theo dõi ({len(mo)}):")
            for d in sorted(mo, key=lambda x: -(x.get("diem") or 0)):
                L.append(f"    - {d['ma_dong']} [{d.get('xep_hang') or '?'}] {lay(t, d, 'mo_ta') or ''}"
                         f" — {lay(t, d, 'tt_rr') or ''}; {lay(t, d, 'xac_nhan') or ''}"
                         + (f"; biện pháp: {lay(t, d, 'bien_phap')}" if lay(t, d, "bien_phap") else ""))

    t = tab_co("ma_dv")
    if t:
        dv = tabs.get(t, [])
        if dv:
            L.append(f"  · Dịch vụ HDS đã / đang cung cấp ({len(dv)}): " + "; ".join(
                f"{lay(t, d, 'loai_dv') or ''}: {lay(t, d, 'pham_vi') or ''} "
                f"({_ngay_vn(lay(t, d, 'tu_ngay'))}–{_ngay_vn(lay(t, d, 'den_ngay'))}, {lay(t, d, 'tt_dv') or ''})"
                for d in dv))

    t = tab_co("ten_mau")
    if t:
        mau = [d for d in tabs.get(t, []) if lay(t, d, "tt_mau") != "Ngừng dùng"]
        if mau:
            L.append(f"  · Mẫu hợp đồng khách đang dùng ({len(mau)}): " + "; ".join(
                f"{lay(t, d, 'ten_mau')} v{int(_so(lay(t, d, 'phien_ban')) or 1)} ({lay(t, d, 'ben_soan') or ''})"
                + (f", hạn rà soát {_ngay_vn(d.get('han_ra_soat'))}" if d.get("han_ra_soat") else "")
                + (" — QUÁ HẠN RÀ SOÁT" if (d.get("con_ngay") or 0) < 0 else "")
                for d in mau))

    out, dai = [], 0
    for i, dong in enumerate(L):
        if dai + len(dong) > budget:
            out.append(f"  · (Thẻ đã cắt bớt {len(L) - i} dòng vì giới hạn ngữ cảnh — "
                       "nói rõ và mời hỏi cụ thể hơn.)")
            break
        out.append(dong)
        dai += len(dong)
    return out


# ---------------------------------------------------------------
# Hạn sắp tới — xuyên mọi khách người hỏi được thấy
# ---------------------------------------------------------------
LOAI_HAN = {
    "han_ke_tiep": "Hết hạn", "han_tu_choi": "Hạn gửi từ chối gia hạn",
    "han_xu_ly": "Hạn xử lý", "han_ra_soat": "Hạn rà soát mẫu", "gpld_het": "GPLĐ hết hạn",
}


def han_sap_toi(cur, client_ids: list, so_ngay: int = 90, hom_nay: date | None = None) -> list:
    """Các mốc trong `so_ngay` ngày tới (và việc đã quá hạn còn mở) của các khách
    cho trước. client_ids PHẢI là danh sách đã lọc theo quyền của người hỏi."""
    if not client_ids:
        return []
    hn = hom_nay or date.today()
    cur.execute("""SELECT d.client_id, c.name, c.code, d.tab, d.ma_dong, d.du_lieu
                   FROM mdk_dong d JOIN clients c ON c.id = d.client_id
                   WHERE d.client_id = ANY(%s)""", (list(client_ids),))
    out = []
    for cid, ten_kh, code, tab, ma, dl in cur.fetchall():
        dl = _json(dl)
        tt = tinh(dl, hn)
        trang = tt.get("trang_thai")
        if trang in ("Đã thay thế", "Hết hiệu lực"):
            continue
        mo_ta = (dl.get("ten_hd") or dl.get("ten_gp") or dl.get("ten_ts") or dl.get("ho_ten")
                 or dl.get("trich_yeu") or dl.get("noi_dung") or dl.get("ten_mau") or dl.get("mo_ta") or "")
        moc = []
        if dl.get("ma_thuc_the") and tt.get("han_ke_tiep"):
            moc.append(("han_ke_tiep", tt["han_ke_tiep"]))
        if tt.get("han_tu_choi"):
            moc.append(("han_tu_choi", tt["han_tu_choi"]))
        if dl.get("gpld_het"):
            moc.append(("gpld_het", dl["gpld_het"]))
        if "ma_vv" in dl and "con_ngay" in tt:
            moc.append(("han_xu_ly", dl.get("han_xu_ly")))
        if "ma_nv" in dl and tt.get("han_ke_tiep"):
            moc.append(("han_ke_tiep", tt["han_ke_tiep"]))
        if "ma_mau" in dl and tt.get("han_ra_soat") and "con_ngay" in tt:
            moc.append(("han_ra_soat", tt["han_ra_soat"]))
        if "ma_rr" in dl and "con_ngay" in tt:
            moc.append(("han_xu_ly", dl.get("han_xu_ly")))
        for loai, h in moc:
            d = _ngay(h)
            if not d:
                continue
            con = (d - hn).days
            qua_han_mo = con < 0 and ("ma_vv" in dl or "ma_rr" in dl or loai == "han_ra_soat")
            if 0 <= con <= so_ngay or qua_han_mo:
                out.append({"client_id": cid, "client_name": ten_kh, "client_code": code,
                            "tab": tab, "ma_dong": ma, "mo_ta": mo_ta,
                            "loai": "Nghĩa vụ định kỳ" if "ma_nv" in dl and loai == "han_ke_tiep"
                            else LOAI_HAN.get(loai, loai),
                            "han": d.isoformat(), "con_ngay": con, "trang_thai": trang})
        if "ma_nv" in dl and tt.get("ky_truoc") == "Không - kiểm tra":
            out.append({"client_id": cid, "client_name": ten_kh, "client_code": code, "tab": tab,
                        "ma_dong": ma, "mo_ta": mo_ta, "loai": "Kỳ trước chưa nộp?",
                        "han": None, "con_ngay": None, "trang_thai": None})
    out.sort(key=lambda x: (x["con_ngay"] is None, x["con_ngay"] if x["con_ngay"] is not None else 0))
    return out


def khoi_han_ai(cur, client_ids: list, so_ngay: int = 90, limit: int = 30) -> list:
    """Khối chữ cho prompt khi câu hỏi hỏi chung về hạn / sắp hết hạn."""
    ds = han_sap_toi(cur, client_ids, so_ngay)
    if not ds:
        return [f"### Hạn theo Master Data khách: không có mốc nào trong {so_ngay} ngày tới "
                "(chỉ tính khách đã có bảng Master Data)."]
    L = [f"### Hạn theo Master Data khách ({len(ds)} mốc trong {so_ngay} ngày tới hoặc đã quá hạn"
         + (f", liệt kê {limit} mốc gần nhất" if len(ds) > limit else "") + "):"]
    for x in ds[:limit]:
        con = x["con_ngay"]
        khi = ("đã quá " + str(-con) + " ngày" if con is not None and con < 0
               else (f"còn {con} ngày" if con is not None else "cần kiểm tra"))
        L.append(f"  · {x['client_name']}" + (f" [{x['client_code']}]" if x["client_code"] else "")
                 + f" — {x['loai']}: {x['mo_ta'] or x['ma_dong']}"
                 + (f", {_ngay_vn(x['han'])}" if x["han"] else "") + f" ({khi})")
    return L


# ---------------------------------------------------------------
# Xuất Excel
# ---------------------------------------------------------------
def xuat_excel(cur, client_id: int, out, xem_mat: bool = False, ten_khach: str = "") -> bool:
    """Ghi bản xuất (giá trị, không công thức; cột tự tính theo hôm nay). Cột Mật
    chỉ có khi xem_mat. Trả False nếu khách chưa có Master Data."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    m = doc(cur, client_id, xem_mat=xem_mat)
    if not m:
        return False
    wb = Workbook()
    ws = wb.active
    ws.title = "Tom_Tat"
    ws.append(["Khách", ten_khach])
    ws.append(["Tệp nguồn", m["nhap"]["ten_tep"]])
    ws.append(["Nhập lúc", m["nhap"]["luc"]])
    ws.append(["Xuất ngày", date.today().isoformat()])
    ws.append(["Gồm cột Mật", "Có" if xem_mat else "Không"])
    for k, v in m["tom_tat"].items():
        ws.append([k, v])
    for c in ("A", "B"):
        ws.column_dimensions[c].width = 40 if c == "A" else 90
    dam = Font(name="Arial", bold=True, color="FFFFFF")
    nen = PatternFill("solid", fgColor="1F2A44")
    # JSONB không giữ thứ tự khoá: xếp lại theo số đầu tên tab như tệp gốc.
    def _so_tab(t):
        dau = t.split("_", 1)[0]
        return (int(dau) if dau.isdigit() else 999, t)

    for tab in sorted(m["cot"], key=_so_tab):
        cs = m["cot"][tab]
        s = wb.create_sheet(tab[:31])
        dongs = m["tabs"].get(tab, [])
        tu_tinh = [k for k in NHAN_TU_TINH if any(k in d for d in dongs)]
        keys = [c["key"] for c in cs] + tu_tinh
        s.append([c["nhan"] for c in cs] + [NHAN_TU_TINH[k] for k in tu_tinh])
        for c in s[1]:
            c.font, c.fill = dam, nen
        for d in dongs:
            s.append([d.get(k) for k in keys])
        s.freeze_panes = "A2"
    wb.save(out)
    return True


def nhap_tat_ca(ep: bool = False) -> dict:
    """Quét thư mục của MỌI khách có mã, nhập tệp Master Data nào mới / đổi.
    Dùng lần đầu sau deploy và cho cron (để danh sách hạn toàn công ty không
    phải chờ ai mở từng khách)."""
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, code FROM clients WHERE code IS NOT NULL ORDER BY id")
            khach = cur.fetchall()
    dem = {"khach": len(khach), "nhap": 0, "khong_doi": 0, "khong_co_tep": 0, "loi": 0}
    for cid, code in khach:
        _LAN_KIEM.pop(cid, None)
        try:
            kq = lam_moi(cid, code, ep=ep)
        except Exception as exc:          # noqa: BLE001
            dem["loi"] += 1
            log.warning("Master Data khách %s [%s]: %s", cid, code, exc)
            continue
        if kq is None:
            dem["khong_co_tep"] += 1
        elif kq.get("bo_qua"):
            dem["khong_doi"] += 1
        else:
            dem["nhap"] += 1
    return dem


if __name__ == "__main__":       # python -m app.master_khach [--ep]
    import sys
    logging.basicConfig(level=logging.INFO)
    print(json.dumps(nhap_tat_ca(ep="--ep" in sys.argv), ensure_ascii=False))
