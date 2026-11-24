"""tich_hop_hoi.py — Hỏi AI qua HDS Work: nhân viên và khách (API v2, 04/11/2026).

Hai kênh riêng `work` và `work_khach` thay vì dùng lại `internal` / `portal`:
  · `internal` có sẵn soạn nháp, tạo file, khối dữ liệu công ty, bảng quân số —
    đều đọc bằng mức thấy mọi khách, lọc đoạn văn không chặn được chúng;
  · `portal` thấy MỌI tài liệu của khách, còn cổng HDS Work chỉ được thấy tài
    liệu đã chia sẻ còn hạn.
Mọi nhánh trong rag.prepare so `channel == "internal"` nên kênh mới mặc định đứng
ngoài; chỗ nào cần mới thêm vào. RLS của hai mức này (schema.sql) là ranh giới.

Chạy model nội bộ, không qua API ngoài: cloud_enabled_for() không có hai kênh này
trong danh sách cho phép, tài liệu vụ không rời máy chủ.
"""
from __future__ import annotations

import os
import sys

from app import db, tich_hop, tich_hop_vu_viec as vu
from app.tich_hop import LoiTichHop

TRAN_CAU_HOI = int(os.getenv("MAX_QUESTION_CHARS", "20000"))
_CHO_MOI_NGUOI = tich_hop.GioiHanDongThoi(toi_da=2)
LOAI_THEO_KE = {"law": "law", "ban_an": "judgment", "an_le": "judgment",
                "mau_hd": "template", "thu_mau": "template", "ho_so_ns": "employee_document"}


# ---------------------------------------------------------------------------
# Phần THUẦN
# ---------------------------------------------------------------------------
def kiem_cau_hoi(cau_hoi: str) -> str:
    s = (cau_hoi or "").strip()
    if not s:
        raise LoiTichHop("Câu hỏi không được để trống")
    if len(s) > TRAN_CAU_HOI:
        raise LoiTichHop(f"Câu hỏi dài quá giới hạn {TRAN_CAU_HOI:,} ký tự", 413)
    return s


def chon_anh_xa(dong: list, cac_vu=None) -> dict | None:
    """Một tệp có thể thuộc nhiều vụ (hai external_id cùng khoá kho). Trả về mã ở
    vụ người hỏi được dùng: không được để lộ tên vụ họ không tham gia."""
    if not dong:
        return None
    if cac_vu is not None:
        for d in dong:
            if d.get("case_id") in cac_vu:
                return d
    return dong[0]


def nguon_en(e: dict, ax: dict | None, kenh: str) -> dict:
    """Một nguồn của câu trả lời theo khuôn API. `n` khớp [Nguồn n] trong câu."""
    out = {"n": e.get("n")}
    if e.get("da_xoa"):
        return out | {"kind": "removed", "title": e.get("title")}
    ke = e.get("doc_type")
    loai = LOAI_THEO_KE.get(ke)
    if e.get("kind") not in (None, "document"):
        loai = "user_provided"
    elif loai is None:
        loai = "shared_document" if kenh == "work_khach" else "case_document"
    out.update({"kind": loai, "title": e.get("title"), "page": e.get("page_number"),
                "excerpt": e.get("quote")})
    if e.get("so_hieu"):
        out["doc_number"] = e["so_hieu"]
    if e.get("section_title"):
        out["article"] = e["section_title"]
    if ax:
        out.update({"external_id": ax.get("ma_ngoai"), "case_id": ax.get("case_id"),
                    "file_name": ax.get("ten_file")})
    return out


def duoc_xem_nguon(e: dict, pv: dict, kenh: str) -> bool:
    """Nguồn trong lịch sử còn được xem không: so theo khoá kho (id tài liệu đổi mỗi
    lần học lại). Rút khỏi vụ, bỏ chia sẻ, hết hạn → nguồn và trích đoạn bị ẩn."""
    if e.get("da_xoa") or e.get("kind") not in (None, "document"):
        return True
    if e.get("drive_file_id") and e["drive_file_id"] in (pv.get("khoa_kho") or ()):
        return True
    ke = e.get("doc_type")
    if kenh == "work_khach":
        return ke == "law"
    if ke in db.KE_CHUNG_HDS_WORK and not e.get("client_name"):
        return True
    return bool(pv.get("moi_vu")) and bool(e.get("client_name"))


# ---------------------------------------------------------------------------
# Nguồn → mã bên HDS Work
# ---------------------------------------------------------------------------
def _anh_xa_theo_khoa(nguon: str, keys: list) -> dict:
    if not keys:
        return {}
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT khoa_kho, ma_ngoai, case_id, ten_file FROM tich_hop_tai_lieu
                            WHERE nguon=%s AND khoa_kho=ANY(%s) AND trang_thai <> 'da_go'
                            ORDER BY created_at""", (nguon, list(keys)))
            out: dict = {}
            for k, m, c, t in cur.fetchall():
                out.setdefault(k, []).append({"ma_ngoai": m, "case_id": c, "ten_file": t})
    return out


def _doi_nguon(evidence: list, nguon: str, kenh: str, cac_vu=None) -> list:
    bang = _anh_xa_theo_khoa(nguon, sorted({e["drive_file_id"] for e in evidence or []
                                            if e.get("drive_file_id")}))
    return [nguon_en(e, chon_anh_xa(bang.get(e.get("drive_file_id")), cac_vu), kenh)
            for e in evidence or []]


# ---------------------------------------------------------------------------
# Hội thoại: chủ là (nguồn, người bên HDS Work), không phải users.id
# ---------------------------------------------------------------------------
def _hoi_thoai_cua(nguon: str, kenh: str, nguoi: str, conversation_id: int, client_id=None) -> int:
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT id FROM conversations
                            WHERE id=%s AND channel=%s AND nguon_ngoai=%s AND nguoi_ngoai=%s
                              AND client_id IS NOT DISTINCT FROM %s""",
                        (conversation_id, kenh, nguon, nguoi, client_id))
            r = cur.fetchone()
    if not r:
        raise LoiTichHop("Không có hội thoại này của người hỏi", 404)
    return r[0]


def _mo_hoi_thoai(nguon: str, kenh: str, nguoi: str, cau_hoi: str, conversation_id=None,
                  client_id=None) -> int:
    if conversation_id:
        return _hoi_thoai_cua(nguon, kenh, nguoi, conversation_id, client_id)
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO conversations
                               (user_id, channel, client_id, title, nguon_ngoai, nguoi_ngoai)
                           VALUES (NULL,%s,%s,%s,%s,%s) RETURNING id""",
                        (kenh, client_id, cau_hoi[:80], nguon, nguoi))
            return cur.fetchone()[0]


def _ghi_nhat_ky(khoa, kenh, nguoi, conv, nguon_ds, cac_vu=None):
    try:
        with db.session(role="internal", admin=True) as conn:
            db.audit(conn, None, "tich_hop_hoi", "conversation", conv,
                     {"khoa_id": khoa.get("id"), "nguon": khoa.get("nguon"), "kenh": kenh,
                      "nguoi": nguoi, "cac_vu": list(cac_vu or [])[:200],
                      "tai_lieu": [x["external_id"] for x in nguon_ds if x.get("external_id")]})
    except Exception as e:  # noqa: BLE001 — nhật ký hỏng không được làm mất câu trả lời
        # …nhưng không nuốt im: đây là dấu vết bên thứ ba hỏi trên tài liệu nào.
        print(f"[tich_hop_hoi] KHÔNG ghi được nhật ký hỏi đáp: {type(e).__name__}: {e}",
              file=sys.stderr)


# ---------------------------------------------------------------------------
# Hỏi
# ---------------------------------------------------------------------------
def hoi_nhan_vien(khoa: dict, username: str, cau_hoi: str, case_id: str | None = None,
                  conversation_id: int | None = None) -> dict:
    from app import rag
    nguon = khoa["nguon"]
    cau_hoi = kiem_cau_hoi(cau_hoi)
    pv = vu.pham_vi_nhan_vien(nguon, username, case_id)
    ten = pv["username"]
    with _CHO_MOI_NGUOI.giu(f"{nguon}:{ten}"):
        conv = _mo_hoi_thoai(nguon, "work", ten, cau_hoi, conversation_id)
        with db.pham_vi(pv["doc_ids"], moi_vu=pv["moi_vu"], hr_access=pv["hr_access"],
                        ho_so_ids=frozenset(pv["ho_so_ids"])):
            kq = rag.answer(cau_hoi, "work", conversation_id=conv, is_banqt=pv["hr_access"],
                            can_finance=pv["can_finance"])
    nguon_ds = _doi_nguon(kq.get("sources"), nguon, "work", pv["case_ids"])
    _ghi_nhat_ky(khoa, "work", ten, conv, nguon_ds, pv["case_ids"])
    return {"cau_tra_loi": kq.get("answer"), "nguon_ds": nguon_ds, "conversation_id": conv,
            "username": ten}


def hoi_khach(khoa: dict, customer_id: str, portal_user: str, cau_hoi: str,
              conversation_id: int | None = None) -> dict:
    from app import rag
    nguon = khoa["nguon"]
    cau_hoi = kiem_cau_hoi(cau_hoi)
    ten = tich_hop.chuan_hoa_username(portal_user)
    pv = vu.pham_vi_khach(nguon, customer_id)
    with _CHO_MOI_NGUOI.giu(f"{nguon}:kh:{ten}"):
        conv = _mo_hoi_thoai(nguon, "work_khach", ten, cau_hoi, conversation_id, pv["client_id"])
        with db.pham_vi(pv["doc_ids"]):
            kq = rag.answer(cau_hoi, "work_khach", client_id=pv["client_id"], conversation_id=conv)
    nguon_ds = _doi_nguon(kq.get("sources"), nguon, "work_khach")
    _ghi_nhat_ky(khoa, "work_khach", ten, conv, nguon_ds)
    return {"cau_tra_loi": kq.get("answer"), "nguon_ds": nguon_ds, "conversation_id": conv,
            "portal_user": ten}


# ---------------------------------------------------------------------------
# Lịch sử — chỉ lưu ở kho; HDS Work đọc lại để hiển thị
# ---------------------------------------------------------------------------
def _chu_hoi_thoai(nguon: str, username: str | None, customer_id: str | None,
                   portal_user: str | None) -> tuple:
    """(kênh, người, client_id, phạm vi hiện tại của người đó)."""
    if username:
        pv = vu.pham_vi_nhan_vien(nguon, username)
        return "work", pv["username"], None, pv
    if customer_id and portal_user:
        pv = vu.pham_vi_khach(nguon, customer_id)
        return "work_khach", tich_hop.chuan_hoa_username(portal_user), pv["client_id"], pv
    raise LoiTichHop("Cần username, hoặc customer_id cùng portal_user")


def danh_sach_hoi_thoai(nguon: str, username: str | None = None, customer_id: str | None = None,
                        portal_user: str | None = None, offset: int = 0, limit: int = 50) -> dict:
    kenh, nguoi, client_id, _pv = _chu_hoi_thoai(nguon, username, customer_id, portal_user)
    dk = """c.channel=%s AND c.nguon_ngoai=%s AND c.nguoi_ngoai=%s
            AND c.client_id IS NOT DISTINCT FROM %s"""
    ps = [kenh, nguon, nguoi, client_id]
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute(f"SELECT count(*) FROM conversations c WHERE {dk}", ps)
            tong = cur.fetchone()[0]
            cur.execute(f"""SELECT c.id, c.title, count(m.id), coalesce(max(m.created_at), c.started_at)
                              FROM conversations c LEFT JOIN messages m ON m.conversation_id=c.id
                             WHERE {dk} GROUP BY c.id
                             ORDER BY 4 DESC OFFSET %s LIMIT %s""",
                        ps + [max(0, offset), max(1, limit)])
            items = [{"conversation_id": r[0], "title": r[1], "message_count": r[2],
                      "updated_at": tich_hop._iso(r[3])} for r in cur.fetchall()]
    return {"items": items, "total": tong, "offset": offset, "limit": limit}


def noi_dung_hoi_thoai(nguon: str, conversation_id: int, username: str | None = None,
                       customer_id: str | None = None, portal_user: str | None = None) -> dict:
    kenh, nguoi, client_id, pv = _chu_hoi_thoai(nguon, username, customer_id, portal_user)
    conv = _hoi_thoai_cua(nguon, kenh, nguoi, conversation_id, client_id)
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT role, content, evidence, created_at FROM messages
                            WHERE conversation_id=%s ORDER BY id""", (conv,))
            hang = cur.fetchall()
    cac_vu = pv.get("case_ids")
    bang = _anh_xa_theo_khoa(nguon, sorted({e["drive_file_id"] for r in hang for e in (r[2] or [])
                                            if isinstance(e, dict) and e.get("drive_file_id")}))
    tin = []
    for role, content, evidence, luc in hang:
        item = {"role": role, "content": content, "created_at": tich_hop._iso(luc)}
        if role == "assistant":
            ds = [e for e in (evidence or []) if isinstance(e, dict)]
            con = [e for e in ds if duoc_xem_nguon(e, pv, kenh)]
            item["sources"] = [nguon_en(e, chon_anh_xa(bang.get(e.get("drive_file_id")), cac_vu), kenh)
                               for e in con]
            item["hidden_sources"] = len(ds) - len(con)
        tin.append(item)
    return {"conversation_id": conv, "nguoi": nguoi, "kenh": kenh, "messages": tin}
