"""tich_hop_vu_viec.py — Vụ việc của HDS Work (API v2, 04/11/2026).

Đơn vị phân quyền đổi từ KHÁCH sang VỤ: nhân viên chỉ hỏi AI được trên tài liệu
của vụ mình tham gia. HDS Work đồng bộ vụ + thành viên + nhân viên sang đây, kho
tự tính quyền theo đúng Dự thảo 3 (HDS Work chỉ truyền Username).

Vụ là THUỘC TÍNH của tài liệu (cột case_id trên tich_hop_tai_lieu), không phải
tầng thư mục: chuyển vụ không đổi đường dẫn, không tạo phiên bản, không học lại.

Quy tắc ai được dùng vụ nào nằm ở duoc_dung_vu (thuần, test được không cần CSDL).
pham_vi_nhan_vien / pham_vi_khach tính lại ở MỖI câu hỏi: rút khỏi vụ, bỏ chia sẻ
hay hết hạn là có hiệu lực ngay từ câu kế tiếp.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from app import db, kho, tich_hop, xem_truoc
from app.local_learn import local_key
from app.tich_hop import LoiTichHop

TRANG_THAI_VU = ("draft", "in_progress", "on_hold", "completed", "cancelled", "closed")
# Bản sao lưu xoay vòng 3 lượt, mỗi đêm một lượt (deploy/sao-luu.sh).
SO_NGAY_HET_SAO_LUU = 3
GIO_VIET_NAM = timezone(timedelta(hours=7))


# ---------------------------------------------------------------------------
# Phần THUẦN
# ---------------------------------------------------------------------------
def chuan_hoa_trang_thai_vu(tt: str | None) -> str:
    s = (tt or "in_progress").strip().lower()
    if s not in TRANG_THAI_VU:
        raise LoiTichHop("status của vụ chỉ nhận: " + ", ".join(TRANG_THAI_VU))
    return s


def doc_moc_thoi_gian(s) -> datetime | None:
    """Mốc ISO 8601; thiếu múi giờ thì hiểu là giờ Việt Nam. Rỗng → None."""
    if s is None or str(s).strip() == "":
        return None
    try:
        t = datetime.fromisoformat(str(s).strip().replace("Z", "+00:00"))
    except ValueError:
        raise LoiTichHop(f"Mốc thời gian không đúng ISO 8601: {s}")
    return t if t.tzinfo else t.replace(tzinfo=GIO_VIET_NAM)


def doc_bool(v, ten: str = "is_shared") -> bool | None:
    """Trường form gửi chuỗi 'true'/'false'. Rỗng → None (không đổi)."""
    if v is None or isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s == "":
        return None
    if s in ("true", "1", "yes"):
        return True
    if s in ("false", "0", "no"):
        return False
    raise LoiTichHop(f"{ten} chỉ nhận true hoặc false")


def duoc_dung_vu(username: str, lead_lawyer: str | None, trang_thai: str, la_thanh_vien: bool) -> bool:
    """Nhân viên (đang active, cờ all_cases xét riêng) dùng được một vụ khi nào:
    người phụ trách chính luôn được; thành viên được trừ khi vụ đã Hủy."""
    if lead_lawyer and lead_lawyer == username:
        return True
    return bool(la_thanh_vien) and trang_thai != "cancelled"


def nhan_vien_duoc_hoi(trang_thai: str | None, active) -> bool:
    return bool(active) and trang_thai == "active"


def kiem_quyen_go(username: str) -> dict:
    """Nhân viên HDS Work được GỠ tài liệu (15/11/2026: "admin hoặc phân quyền cho
    nhân viên nào đó được xoá"): đã đồng bộ, đang làm việc, có cờ delete_access do
    HDS Work đặt (bật cho cả admin bên đó). Hỏng theo hướng đóng — thiếu một điều
    kiện nào là 403, không gỡ."""
    username = tich_hop.chuan_hoa_username(username)
    nv = tich_hop.nhan_vien_theo_username(username)
    if not nv:
        raise LoiTichHop(f"Username '{username}' chưa đồng bộ sang kho — gửi POST /employees trước", 403)
    if not nhan_vien_duoc_hoi(nv.get("trang_thai"), nv.get("active")):
        raise LoiTichHop(f"Nhân viên '{username}' không còn hoạt động", 403)
    if not nv.get("delete_access"):
        raise LoiTichHop(f"Nhân viên '{username}' không có quyền xoá tài liệu (delete_access)", 403)
    return nv


def chuan_hoa_thanh_vien(members) -> list:
    """[{username, role}] → danh sách khử trùng; sai định dạng là từ chối cả lô:
    bỏ sót một người trong danh sách thay thế là rút quyền người đó."""
    if not isinstance(members, list):
        raise LoiTichHop("members phải là một danh sách")
    gap = {}
    for m in members:
        if not isinstance(m, dict) or not m.get("username"):
            raise LoiTichHop("Mỗi thành viên cần có username")
        ten = tich_hop.chuan_hoa_username(m["username"])
        gap[ten] = (str(m.get("role") or "").strip()[:100] or None)
    return list(gap.items())


def ma_ho_so_cu(ma_khach: str, so: int) -> str:
    return f"HS-{ma_khach}-{so}"


def so_lon_nhat_ho_so_cu(ma_khach: str, cac_ma) -> int:
    khuon = re.compile(rf"^HS-{re.escape(ma_khach)}-(\d+)$")
    so = [int(m.group(1)) for m in map(khuon.match, cac_ma or ()) if m]
    return max(so, default=0)


# ---------------------------------------------------------------------------
# Vụ việc
# ---------------------------------------------------------------------------
_COT_VU = ("case_id", "case_code", "case_name", "customer_id", "client_code", "lead_lawyer",
           "trang_thai", "created_at", "updated_at", "so_thanh_vien", "so_tai_lieu",
           "so_tai_lieu_da_hoc")
_SELECT_VU = """SELECT v.case_id, v.case_code, v.case_name, c.ma_ngoai, c.code, v.lead_lawyer,
                       v.trang_thai, v.created_at, v.updated_at,
                       (SELECT count(*) FROM tich_hop_thanh_vien_vu m
                         WHERE m.nguon=v.nguon AND m.case_id=v.case_id),
                       (SELECT count(*) FROM tich_hop_tai_lieu t
                         WHERE t.nguon=v.nguon AND t.case_id=v.case_id AND t.trang_thai <> 'da_go'),
                       (SELECT count(*) FROM tich_hop_tai_lieu t
                          JOIN documents d ON d.drive_file_id=t.khoa_kho
                         WHERE t.nguon=v.nguon AND t.case_id=v.case_id AND t.trang_thai <> 'da_go'
                           AND d.approved AND d.label_verified AND coalesce(d.active,true))
                  FROM tich_hop_vu_viec v JOIN clients c ON c.id=v.client_id"""


def _dong_vu(r) -> dict:
    d = dict(zip(_COT_VU, r))
    d["created_at"], d["updated_at"] = tich_hop._iso(d["created_at"]), tich_hop._iso(d["updated_at"])
    return d


def _khach_cua(cur, nguon: str, customer_id: str | None, client_code: str | None) -> tuple:
    """(client id, mã khách) theo CustomerID đã gửi ở đường 3, hoặc mã trong kho."""
    if client_code:
        cur.execute("SELECT id, code FROM clients WHERE upper(code)=upper(%s)",
                    (tich_hop.chuan_hoa_ma_khach(client_code),))
        khong_thay = f"Chưa có khách mã '{client_code}'"
    elif customer_id:
        cur.execute("SELECT id, code FROM clients WHERE ma_ngoai=%s AND nguon_ngoai=%s",
                    (str(customer_id).strip(), nguon))
        khong_thay = (f"Chưa có khách mang CustomerID '{customer_id}' — "
                      "gửi external_id ở POST /clients trước")
    else:
        raise LoiTichHop("Cần customer_id hoặc client_code")
    r = cur.fetchone()
    if not r:
        raise LoiTichHop(khong_thay, 404)
    return r[0], r[1]


def tao_vu(khoa: dict, case_id: str, case_name: str, customer_id: str | None = None,
           client_code: str | None = None, case_code: str | None = None,
           lead_lawyer: str | None = None, trang_thai: str | None = None) -> dict:
    """Tạo hoặc cập nhật một vụ theo case_id. Đổi khách của vụ đã có là 409: tài
    liệu của vụ đang nằm trong hồ sơ khách cũ, phải có quy trình riêng."""
    nguon = khoa["nguon"]
    case_id = tich_hop.chuan_hoa_ma_ngoai(case_id)
    case_name = " ".join((case_name or "").split())[:500]
    if not case_name:
        raise LoiTichHop("case_name trống")
    trang_thai = chuan_hoa_trang_thai_vu(trang_thai)
    lead = tich_hop.chuan_hoa_username(lead_lawyer) if lead_lawyer else None
    case_code = (case_code or "").strip()[:100] or None
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            client_id, _ma = _khach_cua(cur, nguon, customer_id, client_code)
            cur.execute("SELECT client_id FROM tich_hop_vu_viec WHERE nguon=%s AND case_id=%s",
                        (nguon, case_id))
            cu = cur.fetchone()
            if cu and cu[0] != client_id:
                raise LoiTichHop(f"Vụ '{case_id}' đang thuộc khách khác — không đổi khách của vụ được", 409)
            cur.execute("""INSERT INTO tich_hop_vu_viec
                               (nguon, case_id, case_code, case_name, client_id, lead_lawyer,
                                trang_thai, khoa_id)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                           ON CONFLICT (nguon, case_id) DO UPDATE
                             SET case_code=EXCLUDED.case_code, case_name=EXCLUDED.case_name,
                                 lead_lawyer=EXCLUDED.lead_lawyer, trang_thai=EXCLUDED.trang_thai,
                                 khoa_id=EXCLUDED.khoa_id, updated_at=now()""",
                        (nguon, case_id, case_code, case_name, client_id, lead, trang_thai,
                         khoa.get("id")))
        db.audit(conn, None, "tich_hop_luu_vu", None, None,
                 {"khoa_id": khoa.get("id"), "nguon": nguon, "case_id": case_id,
                  "trang_thai": trang_thai, "lead": lead})
    return xem_vu(nguon, case_id) | {"da_co": bool(cu)}


def xem_vu(nguon: str, case_id: str) -> dict:
    case_id = tich_hop.chuan_hoa_ma_ngoai(case_id)
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute(_SELECT_VU + " WHERE v.nguon=%s AND v.case_id=%s", (nguon, case_id))
            r = cur.fetchone()
            if not r:
                raise LoiTichHop(f"Không có vụ '{case_id}' — tạo bằng POST /cases trước", 404)
            cur.execute("""SELECT username, vai_tro FROM tich_hop_thanh_vien_vu
                            WHERE nguon=%s AND case_id=%s ORDER BY username""", (nguon, case_id))
            thanh_vien = [{"username": x[0], "vai_tro": x[1]} for x in cur.fetchall()]
    return _dong_vu(r) | {"thanh_vien": thanh_vien}


def danh_sach_vu(nguon: str, customer_id: str = "", client_code: str = "", trang_thai: str = "",
                 tu_luc: str = "", offset: int = 0, limit: int = 100) -> dict:
    dk, ps = ["v.nguon=%s"], [nguon]
    if customer_id:
        dk.append("c.ma_ngoai=%s")
        ps.append(customer_id.strip())
    if client_code:
        dk.append("upper(c.code)=upper(%s)")
        ps.append(tich_hop.chuan_hoa_ma_khach(client_code))
    if trang_thai:
        dk.append("v.trang_thai=%s")
        ps.append(chuan_hoa_trang_thai_vu(trang_thai))
    if tu_luc:
        dk.append("v.updated_at >= %s::timestamptz")
        ps.append(doc_moc_thoi_gian(tu_luc))
    where = " AND ".join(dk)
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute(f"""SELECT count(*) FROM tich_hop_vu_viec v JOIN clients c ON c.id=v.client_id
                             WHERE {where}""", ps)
            tong = cur.fetchone()[0]
            cur.execute(f"{_SELECT_VU} WHERE {where} ORDER BY v.updated_at DESC, v.case_id "
                        "OFFSET %s LIMIT %s", ps + [max(0, offset), max(1, limit)])
            items = [_dong_vu(r) for r in cur.fetchall()]
    return {"items": items, "tong": tong, "offset": offset, "limit": limit}


def dat_thanh_vien(khoa: dict, case_id: str, members) -> dict:
    """Thay TOÀN BỘ danh sách thành viên của vụ trong một giao dịch. Username chưa
    đồng bộ vẫn lưu (thứ tự gọi của HDS Work không được làm mất quyền) và được trả
    lại để HDS Work biết phải gửi nhân viên đó."""
    nguon = khoa["nguon"]
    case_id = tich_hop.chuan_hoa_ma_ngoai(case_id)
    ds = chuan_hoa_thanh_vien(members)
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM tich_hop_vu_viec WHERE nguon=%s AND case_id=%s FOR UPDATE",
                        (nguon, case_id))
            if not cur.fetchone():
                raise LoiTichHop(f"Không có vụ '{case_id}' — tạo bằng POST /cases trước", 404)
            cur.execute("DELETE FROM tich_hop_thanh_vien_vu WHERE nguon=%s AND case_id=%s",
                        (nguon, case_id))
            for ten, vai_tro in ds:
                cur.execute("""INSERT INTO tich_hop_thanh_vien_vu (nguon, case_id, username, vai_tro)
                               VALUES (%s,%s,%s,%s)""", (nguon, case_id, ten, vai_tro))
            cur.execute("UPDATE tich_hop_vu_viec SET updated_at=now() WHERE nguon=%s AND case_id=%s",
                        (nguon, case_id))
            ten_ds = [t for t, _ in ds]
            cur.execute("SELECT lower(username) FROM employees WHERE lower(username)=ANY(%s)", (ten_ds,))
            co = {r[0] for r in cur.fetchall()}
        db.audit(conn, None, "tich_hop_thanh_vien_vu", None, None,
                 {"khoa_id": khoa.get("id"), "nguon": nguon, "case_id": case_id, "thanh_vien": ten_ds})
    return {"case_id": case_id, "so_thanh_vien": len(ds),
            "username_chua_co": [t for t in ten_ds if t not in co]}


def kiem_vu_cua_khach(nguon: str, case_id: str, client_id) -> str:
    case_id = tich_hop.chuan_hoa_ma_ngoai(case_id)
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT client_id FROM tich_hop_vu_viec WHERE nguon=%s AND case_id=%s",
                        (nguon, case_id))
            r = cur.fetchone()
    if not r:
        raise LoiTichHop(f"Không có vụ '{case_id}' — tạo bằng POST /cases trước", 404)
    if r[0] != client_id:
        raise LoiTichHop(f"Vụ '{case_id}' thuộc khách khác với tài liệu này", 409)
    return case_id


# ---------------------------------------------------------------------------
# Thuộc tính tài liệu: vụ, chia sẻ
# ---------------------------------------------------------------------------
def ghi_thuoc_tinh(nguon: str, ma_ngoai: str, gia_tri: dict) -> None:
    """Ghi các cột trong gia_tri (case_id, is_shared, shared_expire_at, meta)."""
    cot = [c for c in ("case_id", "is_shared", "shared_expire_at", "meta") if c in gia_tri]
    if not cot:
        return
    vs = [json.dumps(gia_tri[c], ensure_ascii=False) if c == "meta" and gia_tri[c] is not None
          else gia_tri[c] for c in cot]
    gan = ", ".join(f"{c}=%s::jsonb" if c == "meta" else f"{c}=%s" for c in cot)
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute(f"""UPDATE tich_hop_tai_lieu SET {gan}, updated_at=now()
                             WHERE nguon=%s AND ma_ngoai=%s""", vs + [nguon, ma_ngoai])


def thuoc_tinh_luc_gui(nguon: str, client_id, case_id=None, is_shared=None, shared_expire_at=None) -> dict:
    """Kiểm trường vụ/chia sẻ của một lần gửi TRƯỚC khi ghi tệp nào: vụ sai thì cả
    lần gửi bị từ chối, không để lại tệp lạc ngoài vụ."""
    gia_tri = {}
    if case_id:
        gia_tri["case_id"] = kiem_vu_cua_khach(nguon, case_id, client_id)
    chia_se = doc_bool(is_shared)
    if chia_se is not None:
        gia_tri["is_shared"] = chia_se
    if shared_expire_at not in (None, ""):
        gia_tri["shared_expire_at"] = doc_moc_thoi_gian(shared_expire_at)
    return gia_tri


def _chu_cua(ax: dict, tao_thu_muc: bool = True) -> dict:
    ma_khach, ma_nv = tich_hop._ma_chu_cua(ax)
    if (ax.get("loai") or "khach") == "nhan_vien":
        return tich_hop.chu_nhan_vien(ma_nv, tao_thu_muc=tao_thu_muc)
    return tich_hop.chu_khach(ma_khach, tao_thu_muc=tao_thu_muc)


def _thu_muc_con_cua(ax: dict, chu: dict) -> str:
    return tich_hop._thu_muc_con_cua_khoa(ax.get("khoa_kho"), chu.get("thu_muc"))


TRUONG_SUA = ("case_id", "is_shared", "shared_expire_at", "folder", "file_name", "metadata")


def sua_thong_tin(khoa: dict, ma_ngoai: str, thay_doi: dict) -> dict:
    """Đổi thông tin tài liệu không phải gửi lại tệp. Chỉ khoá có trong thay_doi
    mới đổi. Vụ và chia sẻ chỉ ghi cột; đổi thư mục/tên tệp là chuyển tệp thật, lưu
    phiên bản và học lại vì nhãn (kể cả công nợ) suy từ đường dẫn."""
    nguon = khoa["nguon"]
    ax = tich_hop._anh_xa_hoac_404(nguon, ma_ngoai, khoa)
    ma_ngoai = ax["ma_ngoai"]
    la = [k for k in thay_doi if k not in TRUONG_SUA]
    if la:
        raise LoiTichHop("Trường không sửa được: " + ", ".join(sorted(la)))
    if not thay_doi:
        raise LoiTichHop("Không có trường nào để sửa")
    if ax.get("trang_thai") == "da_go":
        raise LoiTichHop("Tài liệu đã gỡ — khôi phục hoặc gửi lại trước khi sửa", 410)
    if (ax.get("loai") or "khach") != "khach" and {"case_id", "is_shared", "shared_expire_at"} & set(thay_doi):
        raise LoiTichHop("Hồ sơ nhân viên không thuộc vụ và không chia sẻ cho khách được")

    gia_tri = {}
    if "case_id" in thay_doi:
        gia_tri["case_id"] = (kiem_vu_cua_khach(nguon, thay_doi["case_id"], ax.get("client_id"))
                              if thay_doi["case_id"] else None)
    if "is_shared" in thay_doi:
        gia_tri["is_shared"] = bool(doc_bool(thay_doi["is_shared"]))
    if "shared_expire_at" in thay_doi:
        gia_tri["shared_expire_at"] = doc_moc_thoi_gian(thay_doi["shared_expire_at"])
    if "metadata" in thay_doi:
        if thay_doi["metadata"] is not None and not isinstance(thay_doi["metadata"], dict):
            raise LoiTichHop("metadata phải là một đối tượng JSON")
        gia_tri["meta"] = thay_doi["metadata"]

    if "folder" in thay_doi or "file_name" in thay_doi:
        p = tich_hop._tep_hien_tai(ax)
        if p is None:
            raise LoiTichHop("Tệp gốc không còn trên máy chủ", 410)
        chu = _chu_cua(ax)
        con_cu = _thu_muc_con_cua(ax, chu)
        con_moi = thay_doi.get("folder", con_cu) or ""
        ten_moi = tich_hop.ten_tep_an_toan(thay_doi.get("file_name") or p.name)
        if Path(ten_moi).suffix.lower() != p.suffix.lower():
            raise LoiTichHop(f"Đổi tên tệp phải giữ nguyên đuôi {p.suffix or '(không đuôi)'}")
        moi = "/".join(tich_hop.thu_muc_con_hop_le(con_moi))
        if (moi, ten_moi) != (con_cu, p.name):
            tich_hop.nhan_tai_lieu_chu(khoa, chu, ma_ngoai, ten_moi, p.read_bytes(),
                                       thu_muc_con=moi, gioi_han_mb=10 ** 6, doi_cho=True)
    ghi_thuoc_tinh(nguon, ma_ngoai, gia_tri)
    return tich_hop.trang_thai(nguon, ma_ngoai) | {"ok": True, "da_doi": sorted(thay_doi)}


def khoi_phuc(khoa: dict, ma_ngoai: str, so: int) -> dict:
    """Đưa một phiên bản cũ thành bản đang dùng. Đi lại đúng đường gửi tệp nên bản
    hiện tại được lưu thành phiên bản trước, và tệp được học lại."""
    nguon = khoa["nguon"]
    ax = tich_hop._anh_xa_hoac_404(nguon, ma_ngoai, khoa)
    ma_ngoai = ax["ma_ngoai"]
    p, ten, _md5 = tich_hop.tep_phien_ban(nguon, ma_ngoai, so, khoa)
    chu = _chu_cua(ax)
    r = tich_hop.nhan_tai_lieu_chu(khoa, chu, ma_ngoai, ten, p.read_bytes(),
                                   thu_muc_con=_thu_muc_con_cua(ax, chu), gioi_han_mb=10 ** 6)
    ket_qua = "khong_doi" if r.get("ket_qua") == "khong_doi" else "da_khoi_phuc"
    return tich_hop.trang_thai(nguon, ma_ngoai) | {"ok": True, "ket_qua": ket_qua, "khoi_phuc_tu": so}


# ---------------------------------------------------------------------------
# Hồ sơ cũ → vụ "Hồ sơ chung"
# ---------------------------------------------------------------------------
def gan_ho_so_cu(khoa: dict, case_id: str) -> dict:
    """Gắn MỌI tệp của khách chưa thuộc vụ nào vào vụ này. Gọi lặp lại vô hại. Tệp
    chưa có mã được đặt HS-<mã khách>-<số>; không phải tải lại tệp nào."""
    nguon = khoa["nguon"]
    case_id = tich_hop.chuan_hoa_ma_ngoai(case_id)
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT c.code FROM tich_hop_vu_viec v JOIN clients c ON c.id=v.client_id
                            WHERE v.nguon=%s AND v.case_id=%s""", (nguon, case_id))
            r = cur.fetchone()
    if not r:
        raise LoiTichHop(f"Không có vụ '{case_id}' — tạo bằng POST /cases trước", 404)
    ma_khach = r[0]
    chu = tich_hop.chu_khach(ma_khach, tao_thu_muc=False)
    ket = {"case_id": case_id, "client_code": ma_khach, "da_gan": 0, "ma_moi": 0, "bo_qua": 0}
    if chu.get("thu_muc") is None:
        return ket
    root, folder = kho.library_root(), chu["thu_muc"]
    tep = tich_hop.liet_ke_tep(chu, nguon, gioi_han=100000)["items"]
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT khoa_kho, ma_ngoai, case_id FROM tich_hop_tai_lieu
                            WHERE nguon=%s AND client_id=%s AND trang_thai <> 'da_go'""",
                        (nguon, chu["client_id"]))
            da_co = {x[0]: (x[1], x[2]) for x in cur.fetchall()}
            cur.execute("""SELECT ma_ngoai FROM tich_hop_tai_lieu WHERE nguon=%s AND ma_ngoai LIKE %s
                           UNION SELECT ma_ngoai FROM tich_hop_da_xoa WHERE nguon=%s AND ma_ngoai LIKE %s""",
                        (nguon, f"HS-{ma_khach}-%", nguon, f"HS-{ma_khach}-%"))
            so = so_lon_nhat_ho_so_cu(ma_khach, [x[0] for x in cur.fetchall()])
    for item in tep:
        key = local_key(root, folder / item["duong_dan"])
        if key in da_co:
            ma, vu = da_co[key]
            if vu is None:
                ghi_thuoc_tinh(nguon, ma, {"case_id": case_id})
                ket["da_gan"] += 1
            continue
        so += 1
        ma = ma_ho_so_cu(ma_khach, so)
        try:
            tich_hop.gan_ma(khoa, chu, item["duong_dan"], ma)
        except LoiTichHop:      # tệp chạy được, đường dẫn bị chặn — không làm hỏng cả khách
            ket["bo_qua"] += 1
            continue
        ghi_thuoc_tinh(nguon, ma, {"case_id": case_id})
        ket["da_gan"] += 1
        ket["ma_moi"] += 1
    with db.session(role="internal", admin=True) as conn:
        db.audit(conn, None, "tich_hop_gan_ho_so_cu", None, None,
                 {"khoa_id": khoa.get("id"), "nguon": nguon, **ket})
    return ket


# ---------------------------------------------------------------------------
# Phạm vi của một lượt hỏi
# ---------------------------------------------------------------------------
def pham_vi_nhan_vien(nguon: str, username: str, case_id: str | None = None) -> dict:
    """Danh sách tài liệu một nhân viên được dùng NGAY LÚC NÀY. case_id: thu hẹp
    vào đúng một vụ đang mở trên màn hình (vụ ngoài quyền → 403)."""
    username = tich_hop.chuan_hoa_username(username)
    nv = tich_hop.nhan_vien_theo_username(username)
    if not nv:
        raise LoiTichHop(f"Username '{username}' chưa đồng bộ sang kho — gửi POST /employees trước", 403)
    if not nhan_vien_duoc_hoi(nv.get("trang_thai"), nv.get("active")):
        raise LoiTichHop(f"Nhân viên '{username}' không còn hoạt động", 403)
    case_id = tich_hop.chuan_hoa_ma_ngoai(case_id) if case_id else None
    moi_vu = bool(nv.get("all_cases"))
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT v.case_id, v.lead_lawyer, v.trang_thai, m.username IS NOT NULL
                             FROM tich_hop_vu_viec v
                             LEFT JOIN tich_hop_thanh_vien_vu m
                                    ON m.nguon=v.nguon AND m.case_id=v.case_id AND m.username=%s
                            WHERE v.nguon=%s AND (v.lead_lawyer=%s OR m.username IS NOT NULL)""",
                        (username, nguon, username))
            cac_vu = [r[0] for r in cur.fetchall() if duoc_dung_vu(username, r[1], r[2], r[3])]
            if case_id:
                cur.execute("SELECT 1 FROM tich_hop_vu_viec WHERE nguon=%s AND case_id=%s",
                            (nguon, case_id))
                if not cur.fetchone():
                    raise LoiTichHop(f"Không có vụ '{case_id}'", 404)
                if not moi_vu and case_id not in cac_vu:
                    raise LoiTichHop(f"Nhân viên '{username}' không được dùng vụ '{case_id}'", 403)
                cac_vu = [case_id]
            cur.execute("""SELECT DISTINCT d.id, d.drive_file_id
                             FROM tich_hop_tai_lieu t
                             JOIN documents d ON d.drive_file_id=t.khoa_kho
                            WHERE t.nguon=%s AND t.case_id=ANY(%s) AND t.trang_thai <> 'da_go'
                              AND coalesce(d.active,true)""", (nguon, cac_vu))
            hang_vu = cur.fetchall()
            hang_ns = []
            # Hồ sơ nhân viên: không gộp vào câu hỏi đã khoanh trong một vụ.
            if not case_id:
                if nv.get("hr_access"):
                    cur.execute("""SELECT id, drive_file_id FROM documents
                                    WHERE doc_type='ho_so_ns' AND coalesce(active,true)""")
                    hang_ns = cur.fetchall()
                elif nv.get("thu_muc_ten"):
                    cur.execute("""SELECT id, drive_file_id FROM documents
                                    WHERE doc_type='ho_so_ns' AND coalesce(active,true)
                                      AND person_folder=%s""", (nv["thu_muc_ten"],))
                    hang_ns = cur.fetchall()
    hang = hang_vu + hang_ns
    # doc_ids = RLS cho phép đọc; ho_so_ids = lượt tìm riêng cho hồ sơ vụ. Tách vì
    # hồ sơ nhân sự chỉ nên vào nguồn khi câu hỏi về nhân sự (rag.prepare tự chèn),
    # không phải chiếm chỗ của hồ sơ vụ ở mọi câu hỏi của người có cờ hr_access.
    return {"username": username, "case_ids": cac_vu,
            "doc_ids": sorted({r[0] for r in hang}), "ho_so_ids": sorted({r[0] for r in hang_vu}),
            "khoa_kho": {r[1] for r in hang if r[1]},
            "moi_vu": moi_vu and not case_id, "hr_access": bool(nv.get("hr_access")) and not case_id,
            "can_finance": bool(nv.get("finance_access"))}


def pham_vi_khach(nguon: str, customer_id: str) -> dict:
    """Tài liệu đang chia sẻ, còn hạn của đúng một khách — không phải mọi tài liệu
    của khách đó: ghi chú, nhận định nội bộ của vụ không được vào câu trả lời."""
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            client_id, _ma = _khach_cua(cur, nguon, customer_id, None)
            cur.execute("""SELECT DISTINCT d.id, d.drive_file_id
                             FROM tich_hop_tai_lieu t
                             JOIN documents d ON d.drive_file_id=t.khoa_kho
                            WHERE t.nguon=%s AND t.client_id=%s AND t.trang_thai <> 'da_go'
                              AND t.is_shared
                              AND (t.shared_expire_at IS NULL OR t.shared_expire_at > now())
                              AND coalesce(d.active,true)""", (nguon, client_id))
            hang = cur.fetchall()
    return {"client_id": client_id, "doc_ids": sorted(r[0] for r in hang),
            "khoa_kho": {r[1] for r in hang if r[1]}}


# ---------------------------------------------------------------------------
# Xoá vĩnh viễn
# ---------------------------------------------------------------------------
def _xoa_tep(p: Path) -> int:
    try:
        p.unlink()
        return 1
    except FileNotFoundError:
        return 0


def _xoa_tep_cua_khoa(key: str, dem: dict) -> None:
    """Tệp gốc, bản xem trước PDF và bản trong thùng đã gỡ của một khoá kho."""
    rel = kho.rel_tu_khoa(key)
    if not rel:
        return
    try:
        p = kho.duong_dan_kho(rel)
    except kho.LoiKho:
        p = None
    if p is not None and p.is_file():
        pdf, _moi = xem_truoc._cache_pdf(p.resolve(), xem_truoc.khoa_cache(p))
        dem["previews"] += _xoa_tep(pdf)
        dem["files"] += _xoa_tep(p)
    thung = kho.thung_da_go() / rel
    if thung.parent.is_dir():
        # dich_da_go thêm hậu tố thời gian khi trùng tên: gỡ nhiều lần có nhiều bản.
        # Tên tệp do hệ thống sinh có dạng "ten [DOC-1].pdf": glob hiểu [..]
        # là lớp ký tự nên không khớp, bản đã gỡ nằm lại trên đĩa dù API báo
        # đã xoá vĩnh viễn. So tên bằng regex đã thoát ký tự, và chỉ nhận
        # đúng hậu tố thời gian (toàn chữ số) để không xoá nhầm tệp khác.
        mau = re.compile(re.escape(thung.stem) + r"__\d+" + re.escape(thung.suffix) + r"\Z")
        for q in thung.parent.iterdir():
            if mau.match(q.name):
                dem["files"] += _xoa_tep(q)
    dem["files"] += _xoa_tep(thung)


def _xoa_trong_csdl(cur, keys: list, dem: dict) -> None:
    """Bản ghi tài liệu + đoạn đã học + trích đoạn trong lịch sử hội thoại. Giữ số
    thứ tự nguồn: bỏ phần tử là vỡ ký hiệu [Nguồn n] trong câu trả lời cũ."""
    cur.execute("SELECT id FROM documents WHERE drive_file_id=ANY(%s)", (keys,))
    ids = [r[0] for r in cur.fetchall()]
    if ids:
        cur.execute("SELECT count(*) FROM chunks WHERE document_id=ANY(%s)", (ids,))
        dem["chunks"] += cur.fetchone()[0]
        cur.execute("UPDATE messages SET promoted_doc_id=NULL WHERE promoted_doc_id=ANY(%s)", (ids,))
        cur.execute("DELETE FROM documents WHERE id=ANY(%s)", (ids,))
    cur.execute("DELETE FROM ingest_failures WHERE drive_file_id=ANY(%s)", (keys,))
    # MỘT lệnh cho mọi khoá (11/11/2026): trước đây mỗi khoá một lượt UPDATE,
    # mỗi lượt quét lại cả bảng messages — xoá một bộ hồ sơ nhiều tệp là bấy
    # nhiêu lượt quét toàn bảng trong cùng giao dịch. chat_excerpts nay đếm theo
    # TIN NHẮN (một tin trích hai tệp của bộ chỉ tính một).
    hoi_thoai = set()
    if keys:
        cur.execute("""UPDATE messages m
                          SET evidence = (
                                SELECT jsonb_agg(CASE WHEN e->>'drive_file_id' = ANY(%s)
                                                 THEN jsonb_build_object('n', e->'n', 'kind', 'document',
                                                                         'da_xoa', true,
                                                                         'title', 'Tài liệu đã xoá vĩnh viễn')
                                                 ELSE e END ORDER BY t.ord)
                                  FROM jsonb_array_elements(m.evidence) WITH ORDINALITY t(e, ord))
                        WHERE m.evidence @> ANY(%s::jsonb[])
                    RETURNING m.conversation_id""",
                    (list(keys), [json.dumps([{"drive_file_id": k}]) for k in keys]))
        hang = cur.fetchall()
        dem["chat_excerpts"] += len(hang)
        hoi_thoai.update(r[0] for r in hang)
    if hoi_thoai:
        # Bản tóm tắt có thể đã chép lại nội dung tài liệu.
        cur.execute("""UPDATE conversations SET summary=NULL, summary_upto=0
                        WHERE id=ANY(%s)""", (sorted(hoi_thoai),))


def xoa_vinh_vien(khoa: dict, ma_ngoai: str, requested_by: str, reason: str) -> dict:
    """KHÔNG khôi phục được. Tệp còn mã ngoài khác dùng chung thì giữ lại tệp, chỉ
    bỏ mã này và các bản lưu của nó — xoá nốt là mất tài liệu của vụ kia. Xoá tệp
    trước CSDL: nửa chừng hỏng thì ánh xạ còn nguyên, gọi lại là xoá nốt; làm ngược
    lại thì tệp còn trên đĩa sẽ bị bộ quét học lại."""
    from app import tich_hop_su_kien
    nguon = khoa["nguon"]
    requested_by = (requested_by or "").strip()[:200]
    reason = (reason or "").strip()[:1000]
    if not requested_by or not reason:
        raise LoiTichHop("requested_by và reason là bắt buộc khi xoá vĩnh viễn")
    ax = tich_hop._anh_xa_hoac_404(nguon, ma_ngoai, khoa)
    ma_ngoai = ax["ma_ngoai"]
    dem = {"files": 0, "versions": 0, "previews": 0, "chunks": 0, "chat_excerpts": 0}
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT duong_dan_luu, khoa_kho FROM tich_hop_phien_ban
                            WHERE nguon=%s AND ma_ngoai=%s""", (nguon, ma_ngoai))
            ban_luu = cur.fetchall()
            keys = {ax["khoa_kho"]} | {r[1] for r in ban_luu if r[1]}
            cur.execute("""SELECT khoa_kho, ma_ngoai FROM tich_hop_tai_lieu
                            WHERE khoa_kho=ANY(%s) AND trang_thai <> 'da_go'
                              AND NOT (nguon=%s AND ma_ngoai=%s)""",
                        (sorted(keys), nguon, ma_ngoai))
            dung_chung = cur.fetchall()
    con_dung = {r[0] for r in dung_chung}
    keys_xoa = sorted(keys - con_dung)
    goc_ban_luu = tich_hop.thu_muc_phien_ban().resolve()
    for r in ban_luu:
        p = Path(r[0])
        try:
            p.resolve().relative_to(goc_ban_luu)
        except ValueError:
            continue
        dem["versions"] += _xoa_tep(p)
    thu_muc_ban = goc_ban_luu / nguon / ma_ngoai
    if thu_muc_ban.is_dir() and not any(thu_muc_ban.iterdir()):
        thu_muc_ban.rmdir()
    for key in keys_xoa:
        _xoa_tep_cua_khoa(key, dem)
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            if keys_xoa:
                _xoa_trong_csdl(cur, keys_xoa, dem)
            cur.execute("DELETE FROM tich_hop_phien_ban WHERE nguon=%s AND ma_ngoai=%s",
                        (nguon, ma_ngoai))
            cur.execute("DELETE FROM tich_hop_tai_lieu WHERE nguon=%s AND ma_ngoai=%s",
                        (nguon, ma_ngoai))
            cur.execute("""INSERT INTO tich_hop_da_xoa
                               (nguon, ma_ngoai, requested_by, reason, removed, khoa_id)
                           VALUES (%s,%s,%s,%s,%s::jsonb,%s) RETURNING purged_at""",
                        (nguon, ma_ngoai, requested_by, reason, json.dumps(dem), khoa.get("id")))
            luc = cur.fetchone()[0]
        db.audit(conn, None, "tich_hop_xoa_vinh_vien", None, None,
                 {"khoa_id": khoa.get("id"), "nguon": nguon, "ma_ngoai": ma_ngoai,
                  "requested_by": requested_by, "reason": reason, "removed": dem})
    kho.quen_dem()
    tich_hop_su_kien.them(nguon, "document.purged",
                          {"external_id": ma_ngoai, "case_id": ax.get("case_id"),
                           "purged_at": tich_hop._iso(luc)})
    return {"ok": True, "ket_qua": "da_xoa_vinh_vien", "ma_ngoai": ma_ngoai,
            "purged_at": tich_hop._iso(luc), "removed": dem,
            "tep_con_giu_cho": sorted({r[1] for r in dung_chung}),
            "backup_clear_after": (date.today() + timedelta(days=SO_NGAY_HET_SAO_LUU)).isoformat()}
