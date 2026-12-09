"""mcp_hds.py — Cổng MCP (Model Context Protocol) cho trợ lý AI bên ngoài (08/12/2026).

MCP là chuẩn để một ứng dụng chat có AI (Javis OS, Claude Desktop, Cursor…) gọi
"công cụ" của hệ thống khác. Cổng này cho ứng dụng đó ba công cụ CHỈ ĐỌC:

  hoi_dap_luat   hỏi đáp có trích nguồn — Qwen trên máy chủ HDS soạn câu trả lời
  tim_tai_lieu   tìm đoạn liên quan trong kho, trả tên tài liệu + trích đoạn
  doc_tai_lieu   đọc nội dung chữ của một tài liệu tìm được (theo trang ký tự)

PHẠM VI = TÀI LIỆU NỘI BỘ DÙNG CHUNG (chủ dự án chốt 08/12/2026): kệ dùng chung
của kênh HDS Work (luật, bản án, án lệ, mẫu HĐ, thư mẫu) + quy trình nội bộ, với
điều kiện KHÔNG gắn khách nào. Không bao giờ: hồ sơ khách, hợp đồng/hồ sơ vụ, hồ
sơ nhân sự, công nợ. Lý do hẹp như vậy: ứng dụng gọi thường chạy model đám mây
(OpenAI…), nên mọi chữ cổng này trả ra là đã RỜI máy chủ.

Ba lớp chặn, lớp nào hỏng cũng đóng:
  1. RLS mức `work` (schema.sql) — kệ dùng chung + đúng danh sách id quy trình
     đặt qua db.pham_vi; mất danh sách thì chỉ còn kệ dùng chung.
  2. `tai_lieu_trong_pham_vi` — kiểm lại ở Python (client_id, mức, loại).
  3. `rag.can_open_doc` / `rag.loc_theo_quyen_mo` theo ma trận quyền của vai
     MCP_VAI (mặc định chuyên viên); không đọc được ma trận → chặn hết.

CHẾ ĐỘ TOÀN QUYỀN — quyền khoá `mcp:full` (chủ dự án chốt 09/12/2026, sau khi đã
được nêu rủi ro: "cứ làm full đi"; Javis tự kiểm tài khoản nhân viên và lọc sau).
Đọc như Ban QT: mọi phòng, hồ sơ khách, hồ sơ nhân sự — TRỪ công nợ (vẫn chặn ở
RLS + can_open_doc). Bù lại: khoá `mcp:full` BẮT BUỘC có danh sách IP (router
chặn 403 nếu trống) và mọi lần tìm/đọc ghi nhật ký kèm id tài liệu. Phạm vi lúc
này do Javis chịu trách nhiệm — máy chủ không biết ai ở đầu bên kia.

Giao thức: "Streamable HTTP" của MCP ở dạng tối giản, KHÔNG phiên — mỗi POST
một (hoặc một lô) tin JSON-RPC 2.0, trả JSON; không mở luồng SSE (GET → 405, đúng
chuẩn cho máy chủ không đẩy tin). Viết tay thay vì thư viện `mcp` để không thêm
phụ thuộc vào máy chủ production; phần giao thức là hàm THUẦN, test không cần CSDL.
"""
from __future__ import annotations

import os
import sys
import threading
import time

from app import db, tich_hop
from app.tich_hop import LoiTichHop

TEN_MAY_CHU = "hds-ai"
PHIEN_BAN_MAY_CHU = "1.0"
# Mới nhất trước. Client xin bản nào có trong danh sách thì trả đúng bản đó;
# xin bản lạ thì trả bản mới nhất (client tự quyết có nói tiếp không — theo chuẩn).
PHIEN_BAN_HO_TRO = ("2025-06-18", "2025-03-26", "2024-11-05")

# Kệ ngoài kệ dùng chung của HDS Work. Chỉ thêm loại KHÔNG chứa dữ liệu khách/nhân
# sự; `other`, `advisory`, `contract`… cố ý đứng ngoài: thiếu nhãn khách không có
# nghĩa là không phải tài liệu của khách.
KE_THEM = frozenset({"quy_trinh"})
KE_MCP = frozenset(db.KE_CHUNG_HDS_WORK) | KE_THEM
MUC_DUOC_DOC = frozenset({"public", "internal"})
# Toàn quyền: mọi loại trong CHECK của documents.doc_type (schema.sql) trừ công nợ.
LOAI_TOAN_QUYEN = frozenset({"law", "ban_an", "an_le", "mau_hd", "nhan_hieu", "thu_mau",
                             "quy_trinh", "ho_so_ns", "ho_so_kh", "advisory", "filing",
                             "contract", "other"})
VAI_TOAN_QUYEN = "ban_qt"
QUYEN_TOAN = "mcp:full"

# Vai dùng để soi ma trận access_rules: cổng này đọc được KHÔNG HƠN một người có
# vai đó. Mặc định chuyên viên; muốn hẹp hơn đặt MCP_VAI=tro_ly trong .env.
MCP_VAI = os.getenv("MCP_VAI", "chuyen_vien").strip() or "chuyen_vien"
MCP_PHONG = [p.strip() for p in os.getenv("MCP_PHONG", "").split(",") if p.strip()]
TRAN_KY_TU_DOC = int(os.getenv("MCP_TRAN_KY_TU_DOC", "30000"))
MAC_DINH_KY_TU_DOC = 8000
TRAN_KET_QUA_TIM = 20
TRAN_ID_KE_THEM = int(os.getenv("MCP_TRAN_ID_KE_THEM", "20000"))

def danh_sach_cong_cu(toan_quyen: bool = False) -> list:
    """Mô tả công cụ khác nhau theo chế độ để model của ứng dụng gọi biết kho có gì."""
    ke = LOAI_TOAN_QUYEN if toan_quyen else KE_MCP
    pham_vi = ("toàn bộ kho HDS (văn bản pháp luật, bản án, mẫu, quy trình, hồ sơ khách, hợp đồng, "
               "hồ sơ nhân sự; trừ công nợ)" if toan_quyen else
               "kho tài liệu nội bộ dùng chung của HDS (văn bản pháp luật, bản án, án lệ, "
               "mẫu hợp đồng, thư mẫu, quy trình nội bộ)")
    return [
    {
        "name": "hoi_dap_luat",
        "description": (
            "Hỏi trợ lý pháp lý HDS (chạy trên máy chủ HDS) một câu hỏi về pháp luật Việt Nam, "
            "thủ tục, mẫu văn bản hoặc quy trình nội bộ. Trả câu trả lời đã soạn kèm danh sách "
            "nguồn [Nguồn n] (số hiệu văn bản, điều, trang). Dùng cho mọi câu hỏi pháp lý; "
            "giữ nguyên số hiệu và trích dẫn khi trình bày lại, không tự bổ sung từ trí nhớ."),
        "inputSchema": {
            "type": "object",
            "properties": {"question": {"type": "string",
                                        "description": "Câu hỏi, giữ nguyên ý người dùng"}},
            "required": ["question"],
        },
    },
    {
        "name": "tim_tai_lieu",
        "description": (
            f"Tìm trong {pham_vi} theo từ khoá hoặc ý nghĩa. Trả danh sách tài liệu: "
            "document_id, tên, loại, số hiệu, đoạn trích. Dùng document_id với doc_tai_lieu "
            "để đọc thêm."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Nội dung cần tìm"},
                "doc_type": {"type": "string", "enum": sorted(ke),
                             "description": "Chỉ tìm một loại (law = văn bản pháp luật, "
                                            "ban_an = bản án, an_le = án lệ, mau_hd = mẫu hợp đồng, "
                                            "thu_mau = thư mẫu, quy_trinh = quy trình nội bộ, "
                                            "ho_so_kh = hồ sơ khách, contract = hợp đồng, "
                                            "ho_so_ns = hồ sơ nhân sự, filing = hồ sơ nộp, "
                                            "advisory = tư vấn, nhan_hieu = nhãn hiệu)"},
                "limit": {"type": "integer", "minimum": 1, "maximum": TRAN_KET_QUA_TIM,
                          "description": "Số tài liệu tối đa (mặc định 8)"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "doc_tai_lieu",
        "description": (
            "Đọc nội dung chữ của một tài liệu theo document_id lấy từ tim_tai_lieu. Tài liệu "
            "dài trả từng phần: gọi lại với offset = next_offset để đọc tiếp."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "document_id": {"type": "integer"},
                "offset": {"type": "integer", "minimum": 0,
                           "description": "Vị trí ký tự bắt đầu (mặc định 0)"},
                "max_chars": {"type": "integer", "minimum": 500, "maximum": TRAN_KY_TU_DOC,
                              "description": f"Số ký tự tối đa (mặc định {MAC_DINH_KY_TU_DOC})"},
            },
            "required": ["document_id"],
        },
    },
    ]


CONG_CU = danh_sach_cong_cu(False)
TEN_CONG_CU = frozenset(c["name"] for c in CONG_CU)


# ---------------------------------------------------------------------------
# Phần THUẦN — giao thức JSON-RPC / MCP
# ---------------------------------------------------------------------------
def _loi_rpc(ma_id, code: int, thong_diep: str) -> dict:
    return {"jsonrpc": "2.0", "id": ma_id, "error": {"code": code, "message": thong_diep}}


def chon_phien_ban(xin: str | None) -> str:
    return xin if xin in PHIEN_BAN_HO_TRO else PHIEN_BAN_HO_TRO[0]


def ket_qua_chu(chu: str, loi: bool = False) -> dict:
    return {"content": [{"type": "text", "text": chu}], "isError": bool(loi)}


def xu_ly_mot(tin, goi_cong_cu, cong_cu=None) -> dict | None:
    """Một tin JSON-RPC → tin trả lời; None với notification (không có id).

    `goi_cong_cu(ten, args) -> str` làm việc thật. LoiTichHop trong công cụ là lỗi
    người dùng: trả `isError` để model đọc được và sửa lời gọi (chuẩn MCP), không
    phải lỗi giao thức. Lỗi khác cũng vậy nhưng không lộ chi tiết nội bộ."""
    if not isinstance(tin, dict) or tin.get("jsonrpc") != "2.0" or not isinstance(tin.get("method"), str):
        return _loi_rpc(tin.get("id") if isinstance(tin, dict) else None, -32600, "Tin JSON-RPC không hợp lệ")
    ma_id = tin.get("id")
    la_thong_bao = "id" not in tin
    phuong_thuc = tin["method"]
    tham_so = tin.get("params") or {}
    if not isinstance(tham_so, dict):
        return None if la_thong_bao else _loi_rpc(ma_id, -32602, "params phải là object")

    if la_thong_bao:
        # notifications/initialized, notifications/cancelled… — không có gì để trả.
        return None
    if phuong_thuc == "initialize":
        return {"jsonrpc": "2.0", "id": ma_id, "result": {
            "protocolVersion": chon_phien_ban(tham_so.get("protocolVersion")),
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": TEN_MAY_CHU, "version": PHIEN_BAN_MAY_CHU},
            "instructions": ("Kho pháp lý nội bộ HDS (chỉ đọc). Câu hỏi pháp luật: gọi hoi_dap_luat. "
                             "Cần văn bản gốc: tim_tai_lieu rồi doc_tai_lieu. Trích dẫn đúng số hiệu, "
                             "điều khoản như công cụ trả về."),
        }}
    if phuong_thuc == "ping":
        return {"jsonrpc": "2.0", "id": ma_id, "result": {}}
    if phuong_thuc == "tools/list":
        return {"jsonrpc": "2.0", "id": ma_id, "result": {"tools": cong_cu or CONG_CU}}
    if phuong_thuc == "tools/call":
        ten = tham_so.get("name")
        args = tham_so.get("arguments") or {}
        if ten not in TEN_CONG_CU:
            return _loi_rpc(ma_id, -32602, f"Không có công cụ '{ten}'")
        if not isinstance(args, dict):
            return _loi_rpc(ma_id, -32602, "arguments phải là object")
        try:
            kq = ket_qua_chu(goi_cong_cu(ten, args))
        except LoiTichHop as e:
            kq = ket_qua_chu(str(e), loi=True)
        except Exception as e:  # noqa: BLE001
            print(f"[mcp] {ten} lỗi: {type(e).__name__}: {e}", file=sys.stderr)
            kq = ket_qua_chu("Máy chủ HDS gặp lỗi khi chạy công cụ, thử lại sau ít phút.", loi=True)
        return {"jsonrpc": "2.0", "id": ma_id, "result": kq}
    return _loi_rpc(ma_id, -32601, f"Không hỗ trợ phương thức '{phuong_thuc}'")


def xu_ly(goi, goi_cong_cu, cong_cu=None):
    """Một tin hoặc một lô (mảng). Trả None khi không có gì để trả (toàn notification)."""
    if isinstance(goi, list):
        if not goi:
            return _loi_rpc(None, -32600, "Lô rỗng")
        ra = [r for r in (xu_ly_mot(t, goi_cong_cu, cong_cu) for t in goi) if r is not None]
        return ra or None
    return xu_ly_mot(goi, goi_cong_cu, cong_cu)


# ---------------------------------------------------------------------------
# Phần THUẦN — phạm vi và trình bày
# ---------------------------------------------------------------------------
def tai_lieu_trong_pham_vi(doc: dict) -> bool:
    """Lớp 2: tài liệu nội bộ dùng chung. Thiếu trường nào cũng là KHÔNG."""
    return (doc.get("client_id") is None
            and doc.get("access_level") in MUC_DUOC_DOC
            and doc.get("doc_type") in KE_MCP
            and doc.get("doc_type") != "cong_no"
            and doc.get("approved", True) is True
            and doc.get("active", True) is not False)


def toan_quyen(khoa: dict | None) -> bool:
    return tich_hop.co_quyen(khoa, QUYEN_TOAN)


def tai_lieu_toan_quyen(doc: dict) -> bool:
    """Chế độ toàn quyền: mọi tài liệu đã duyệt, còn dùng — TRỪ công nợ."""
    return (doc.get("doc_type") != "cong_no"
            and doc.get("approved", True) is True
            and doc.get("active", True) is not False)


def cat_doan(chu: str, offset: int, so_ky_tu: int) -> tuple[str, int | None]:
    """(phần chữ, offset kế tiếp hoặc None khi hết)."""
    offset = max(0, int(offset or 0))
    so_ky_tu = max(500, min(int(so_ky_tu or MAC_DINH_KY_TU_DOC), TRAN_KY_TU_DOC))
    phan = chu[offset:offset + so_ky_tu]
    ke_tiep = offset + so_ky_tu
    return phan, (ke_tiep if ke_tiep < len(chu) else None)


def _so_nguyen(v, ten: str, mac_dinh=None) -> int:
    if v is None:
        if mac_dinh is None:
            raise LoiTichHop(f"Thiếu '{ten}'")
        return mac_dinh
    try:
        return int(v)
    except (TypeError, ValueError):
        raise LoiTichHop(f"'{ten}' phải là số nguyên") from None


def trinh_bay_nguon(nguon_ds: list) -> str:
    dong = []
    for x in nguon_ds or []:
        phan = [x.get("title") or "(không tên)"]
        if x.get("doc_number"):
            phan.append(f"số hiệu {x['doc_number']}")
        if x.get("article"):
            phan.append(str(x["article"]))
        if x.get("page"):
            phan.append(f"trang {x['page']}")
        dong.append(f"[Nguồn {x.get('n')}] " + " — ".join(phan))
    return "\n".join(dong)


def trinh_bay_tim(ket_qua: list) -> str:
    if not ket_qua:
        return "Không tìm thấy tài liệu phù hợp trong phạm vi được đọc."
    dong = []
    for i, d in enumerate(ket_qua, 1):
        dau = f"{i}. [document_id {d['document_id']}] {d['title']} ({d['doc_type']})"
        if d.get("so_hieu"):
            dau += f" — số hiệu {d['so_hieu']}"
        if d.get("client_name"):
            dau += f" — khách: {d['client_name']}"
        vi_tri = ", ".join(v for v in (d.get("section_title"), f"trang {d['page']}" if d.get("page") else None) if v)
        dong.append(dau + (f"\n   Vị trí: {vi_tri}" if vi_tri else "") + f"\n   Trích: {d['excerpt']}")
    return "\n".join(dong)


# ---------------------------------------------------------------------------
# Phần chạm CSDL
# ---------------------------------------------------------------------------
_DEM_ID = {"at": 0.0, "ids": frozenset()}
_DEM_ID_LOCK = threading.Lock()


def id_ke_them() -> frozenset:
    """id các tài liệu ở KE_THEM (quy trình) đủ điều kiện dùng chung. Đi qua RLS
    mức `work` bằng danh sách này. Đệm 5 phút; lỗi → rỗng (chỉ còn kệ dùng chung)."""
    now = time.time()
    with _DEM_ID_LOCK:
        if now - _DEM_ID["at"] < 300:
            return _DEM_ID["ids"]
    try:
        # admin=True bỏ qua RLS nên mọi điều kiện phạm vi phải nằm trong WHERE.
        with db.session(role="internal", admin=True) as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT id FROM documents
                                WHERE client_id IS NULL AND doc_type = ANY(%s)
                                  AND access_level IN ('public','internal')
                                  AND approved AND label_verified AND coalesce(active, true)
                                ORDER BY id DESC LIMIT %s""",
                            (sorted(KE_THEM), TRAN_ID_KE_THEM))
                ids = frozenset(r[0] for r in cur.fetchall())
    except Exception as e:  # noqa: BLE001
        print(f"[mcp] không đọc được danh sách quy trình, chỉ dùng kệ chung: {e}", file=sys.stderr)
        return frozenset()
    with _DEM_ID_LOCK:
        _DEM_ID.update({"at": now, "ids": ids})
    return ids


def _mo_duoc(doc: dict, rules, full: bool = False) -> bool:
    from app import rag
    if full:
        # Ban QT: can_open_doc vẫn chặn công nợ khi can_finance=False.
        return tai_lieu_toan_quyen(doc) and rag.can_open_doc(
            VAI_TOAN_QUYEN, [], True, doc, can_finance=False)
    return tai_lieu_trong_pham_vi(doc) and rag.can_open_doc(
        MCP_VAI, [], False, doc, can_finance=False, rules=rules, dept_codes=MCP_PHONG)


def _nhat_ky(khoa: dict, hanh_dong: str, chi_tiet: dict):
    try:
        with db.session(role="internal", admin=True) as conn:
            db.audit(conn, None, hanh_dong, "mcp", khoa.get("id"),
                     {"khoa_id": khoa.get("id"), "nguon": khoa.get("nguon"), **chi_tiet})
    except Exception as e:  # noqa: BLE001 — mất nhật ký không làm hỏng câu trả lời, nhưng phải để dấu
        print(f"[mcp] KHÔNG ghi được nhật ký {hanh_dong}: {type(e).__name__}: {e}", file=sys.stderr)


def hoi_dap_luat(khoa: dict, args: dict) -> str:
    from app import rag, tich_hop_hoi
    cau_hoi = tich_hop_hoi.kiem_cau_hoi(args.get("question"))
    nguon = khoa["nguon"]
    if toan_quyen(khoa):
        # Kênh nội bộ như Ban QT trên web, can_finance=False: RLS giấu công nợ.
        # user_id None: các luồng tạo file/soạn nháp cần chủ nên không chạy.
        conv = tich_hop_hoi._mo_hoi_thoai(nguon, "internal", "mcp", cau_hoi)
        kq = rag.answer(cau_hoi, "internal", conversation_id=conv, dept_ids=[],
                        is_banqt=True, can_finance=False, role=VAI_TOAN_QUYEN)
        nguon_ds = tich_hop_hoi._doi_nguon(kq.get("sources"), nguon, "work")
        _nhat_ky(khoa, "mcp_hoi", {"conversation_id": conv, "so_nguon": len(nguon_ds),
                                   "toan_quyen": True})
        chu = (kq.get("answer") or "").strip() or "Trợ lý không trả lời được câu này."
        ds = trinh_bay_nguon(nguon_ds)
        return chu + (f"\n\nNguồn:\n{ds}" if ds else "")
    conv = tich_hop_hoi._mo_hoi_thoai(nguon, "work", "mcp", cau_hoi)
    # ho_so_ids rỗng: không chạy lượt "tìm riêng trong hồ sơ vụ" trên hàng nghìn
    # quy trình — chúng vẫn được lượt tìm chung nhặt ra nhờ RLS cho phép.
    with db.pham_vi(id_ke_them(), moi_vu=False, hr_access=False, ho_so_ids=frozenset()):
        kq = rag.answer(cau_hoi, "work", conversation_id=conv, is_banqt=False, can_finance=False)
    nguon_ds = tich_hop_hoi._doi_nguon(kq.get("sources"), nguon, "work")
    _nhat_ky(khoa, "mcp_hoi", {"conversation_id": conv, "so_nguon": len(nguon_ds)})
    chu = (kq.get("answer") or "").strip() or "Trợ lý không trả lời được câu này."
    ds = trinh_bay_nguon(nguon_ds)
    return chu + (f"\n\nNguồn:\n{ds}" if ds else "")


def tim_tai_lieu(khoa: dict, args: dict) -> str:
    from app import rag
    query = str(args.get("query") or "").strip()
    if len(query) < 2:
        raise LoiTichHop("Thiếu nội dung cần tìm ('query')")
    if len(query) > 2000:
        raise LoiTichHop("'query' dài quá 2.000 ký tự")
    full = toan_quyen(khoa)
    ke = LOAI_TOAN_QUYEN if full else KE_MCP
    loai = args.get("doc_type")
    if loai is not None and loai not in ke:
        raise LoiTichHop("doc_type phải là một trong: " + ", ".join(sorted(ke)))
    so_tl = max(1, min(_so_nguyen(args.get("limit"), "limit", 8), TRAN_KET_QUA_TIM))
    if full:
        doan = rag.retrieve(query, "internal", dept_ids=[], is_banqt=True, can_finance=False,
                            top_k=so_tl * 3, max_per_document=2,
                            doc_types=[loai] if loai else sorted(LOAI_TOAN_QUYEN))
        doan, _ = rag.loc_theo_quyen_mo(doan, VAI_TOAN_QUYEN, [], True, can_finance=False)
        doan = [c for c in doan if _mo_duoc(c, None, full=True)]
    else:
        with db.pham_vi(id_ke_them(), moi_vu=False, hr_access=False):
            doan = rag.retrieve(query, "work", top_k=so_tl * 3, max_per_document=2,
                                doc_types=[loai] if loai else sorted(KE_MCP))
        rules = rag.load_access_rules()
        doan = [c for c in doan if tai_lieu_trong_pham_vi(c)]
        doan, _ = rag.loc_theo_quyen_mo(doan, MCP_VAI, [], False, can_finance=False,
                                        dept_codes=MCP_PHONG, rules=rules)
    ket_qua, da_co = [], set()
    for c in doan:
        if c["document_id"] in da_co:
            continue
        da_co.add(c["document_id"])
        ket_qua.append({"document_id": c["document_id"], "title": c.get("title"),
                        "doc_type": c.get("doc_type"), "so_hieu": c.get("so_hieu"),
                        "section_title": c.get("section_title"), "page": c.get("page_number"),
                        "client_name": c.get("client_name") if full else None,
                        "excerpt": " ".join((c.get("content") or "").split())[:600]})
        if len(ket_qua) >= so_tl:
            break
    _nhat_ky(khoa, "mcp_tim", {"tai_lieu": [d["document_id"] for d in ket_qua],
                               "toan_quyen": full})
    return trinh_bay_tim(ket_qua)


def doc_tai_lieu(khoa: dict, args: dict) -> str:
    from app import rag
    doc_id = _so_nguyen(args.get("document_id"), "document_id")
    offset = _so_nguyen(args.get("offset"), "offset", 0)
    so_ky_tu = _so_nguyen(args.get("max_chars"), "max_chars", MAC_DINH_KY_TU_DOC)
    full = toan_quyen(khoa)
    khong_co = LoiTichHop(f"Không có tài liệu {doc_id} trong phạm vi được đọc", 404)
    with db.pham_vi(id_ke_them() if not full else (), moi_vu=False, hr_access=False):
        # Dùng chung: mức `work` — RLS chỉ trả dòng trong phạm vi. Toàn quyền: mức
        # nội bộ như Ban QT, can_finance=False nên RLS vẫn giấu công nợ.
        phien = (db.session(role="internal", dept_ids=[], is_banqt=True, can_finance=False)
                 if full else db.session(role="work"))
        with phien as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT d.id, d.title, d.doc_type, d.client_id, d.access_level,
                                      d.department_id, d.approved, coalesce(d.active, true),
                                      d.so_hieu, cl.name
                                 FROM documents d LEFT JOIN clients cl ON cl.id = d.client_id
                                WHERE d.id=%s""", (doc_id,))
                r = cur.fetchone()
                if not r:
                    raise khong_co
                doc = {"id": r[0], "title": r[1], "doc_type": r[2], "client_id": r[3],
                       "access_level": r[4], "department_id": r[5], "approved": r[6],
                       "active": r[7], "so_hieu": r[8], "client_name": r[9]}
                if not _mo_duoc(doc, None if full else rag.load_access_rules(), full=full):
                    raise khong_co
                cur.execute("""SELECT content FROM chunks WHERE document_id=%s
                                ORDER BY chunk_index LIMIT 5000""", (doc_id,))
                chu = "\n\n".join((x[0] or "").strip() for x in cur.fetchall())
    phan, ke_tiep = cat_doan(chu, offset, so_ky_tu)
    _nhat_ky(khoa, "mcp_doc", {"document_id": doc_id, "offset": offset, "so_ky_tu": len(phan),
                               "toan_quyen": full})
    dau = f"{doc['title']} ({doc['doc_type']})" + (f" — số hiệu {doc['so_hieu']}" if doc.get("so_hieu") else "")
    if full and doc.get("client_name"):
        dau += f" — khách: {doc['client_name']}"
    duoi = (f"\n\n[Còn tiếp — gọi lại với offset={ke_tiep}; tổng {len(chu):,} ký tự]"
            if ke_tiep is not None else "\n\n[Hết tài liệu]")
    return f"{dau}\nKý tự {offset:,}–{offset + len(phan):,}:\n\n{phan}{duoi}"


def tao_goi_cong_cu(khoa: dict, kiem_tan_suat_hoi=None):
    """Hàm goi_cong_cu cho xu_ly(), gắn với khoá đang gọi."""
    def goi(ten: str, args: dict) -> str:
        if ten == "hoi_dap_luat":
            if kiem_tan_suat_hoi:
                kiem_tan_suat_hoi()
            return hoi_dap_luat(khoa, args)
        if ten == "tim_tai_lieu":
            return tim_tai_lieu(khoa, args)
        if ten == "doc_tai_lieu":
            return doc_tai_lieu(khoa, args)
        raise LoiTichHop(f"Không có công cụ '{ten}'")
    return goi

