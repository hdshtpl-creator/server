"""
ky_nang.py — SKILL: quy trình làm việc HDS tự soạn, người dùng CHỌN ngay dưới
khung "Kiểm tra pháp lý" để AI đọc và làm theo (yêu cầu chủ dự án 24/11/2026).

Dùng chung bảng analysis_methods với "Mẫu phương pháp" có sẵn, không thêm bảng:
hai thứ là một — một cái tên và các bước phải làm. Khác nhau ở cách được gọi:
  · ô tích "Mẫu phương pháp" trong Hội thoại AI: hệ thống TỰ ĐOÁN mẫu gần câu hỏi
    (rag.find_method), không chắc thì bỏ qua trong im lặng;
  · skill chọn tay: ĐÚNG skill đó được áp, không đoán. Không mở được skill thì lượt
    hỏi báo lỗi chứ không lặng lẽ trả lời thường — người dùng tưởng AI đã làm theo.

Skill là CHỈ DẪN cho AI (khác hồ sơ, file đính kèm — chỉ là dữ liệu), nên chỉ người
có quyền duyệt mới được thêm/sửa, và nội dung đọc từ tệp luôn qua ô soạn cho người
xem lại trước khi lưu. Gỡ = đặt approved=false: vai hds_app không có quyền DELETE
trên bảng này, mà gỡ mềm thì bật lại được.
"""
import json
import re
from pathlib import Path

from app import db

MAX_TEN = 120
# Skill nằm trong system prompt, ăn vào cùng cửa sổ 32K token với hồ sơ và luật.
# 12.000 ký tự ≈ 4–5 nghìn token: đủ cho một quy trình dài, còn chỗ cho tài liệu.
MAX_NOI_DUNG = 12_000
DUOI_TEP = {".md", ".txt", ".docx"}


class LoiKyNang(ValueError):
    """Lỗi nghiệp vụ nói thẳng cho người dùng (400)."""


def chuan_hoa(ten: str, noi_dung: str) -> tuple[str, str]:
    ten = " ".join((ten or "").split()).strip()
    noi_dung = (noi_dung or "").replace("\r\n", "\n").replace("\x00", "").strip()
    if len(ten) < 2:
        raise LoiKyNang("Tên skill cần ít nhất 2 ký tự")
    if len(ten) > MAX_TEN:
        raise LoiKyNang(f"Tên skill dài quá {MAX_TEN} ký tự")
    if not noi_dung:
        raise LoiKyNang("Nội dung skill không được để trống")
    if len(noi_dung) > MAX_NOI_DUNG:
        raise LoiKyNang(f"Nội dung skill dài {len(noi_dung):,} ký tự, vượt giới hạn "
                        f"{MAX_NOI_DUNG:,}. Rút gọn hoặc tách thành nhiều skill.")
    return ten, noi_dung


# ---------------------------------------------------------------------------
# Lưu trữ
# ---------------------------------------------------------------------------
def danh_sach() -> list[dict]:
    """Mọi skill, kể cả đã gỡ (approved=false) — trang quản lý cần để bật lại."""
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id,case_type,steps,approved FROM analysis_methods ORDER BY id DESC")
            rows = cur.fetchall()
    return [{"id": r[0], "case_type": r[1], "steps": r[2], "approved": bool(r[3])}
            for r in rows]


def lay(skill_id) -> dict | None:
    """Skill ĐANG BẬT để áp cho một lượt hỏi; None nếu không còn. Lỗi CSDL ném ra
    ngoài: thà báo lỗi còn hơn trả lời như chưa từng chọn skill."""
    if not skill_id:
        return None
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id,case_type,steps FROM analysis_methods "
                        "WHERE id=%s AND approved", (int(skill_id),))
            row = cur.fetchone()
    if not row:
        return None
    return {"id": row[0], "case_type": row[1], "steps": row[2], "chon_tay": True}


def _vector(ten: str, noi_dung: str) -> str:
    from app.models import embed
    return json.dumps(embed(f"{ten}. {noi_dung}"))


def tao(ten: str, noi_dung: str, user_id) -> int:
    ten, noi_dung = chuan_hoa(ten, noi_dung)
    vec = _vector(ten, noi_dung)      # gọi model — làm TRƯỚC khi mở giao dịch
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO analysis_methods (case_type,steps,created_by,approved,embedding)
                           VALUES (%s,%s,%s,true,%s) RETURNING id""",
                        (ten, noi_dung, user_id, vec))
            mid = cur.fetchone()[0]
        db.audit(conn, user_id, "add_method", "analysis_methods", mid, {"case_type": ten})
    return mid


def sua(skill_id: int, user_id, ten=None, noi_dung=None, bat=None) -> bool:
    """Sửa nội dung và/hoặc bật–gỡ. False nếu không có skill này."""
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT case_type,steps FROM analysis_methods WHERE id=%s",
                        (int(skill_id),))
            cu = cur.fetchone()
    if not cu:
        return False
    cot, gia_tri, chi_tiet = [], [], {}
    if ten is not None or noi_dung is not None:
        ten_moi, nd_moi = chuan_hoa(ten if ten is not None else cu[0],
                                    noi_dung if noi_dung is not None else cu[1])
        if (ten_moi, nd_moi) != (cu[0], cu[1]):
            cot += ["case_type=%s", "steps=%s", "embedding=%s"]
            gia_tri += [ten_moi, nd_moi, _vector(ten_moi, nd_moi)]
            # Nhật ký giữ bản CŨ: skill đổi là cách AI làm việc đổi theo, phải
            # truy được trước đó nó được dặn gì.
            chi_tiet = {"ten_cu": cu[0], "noi_dung_cu": cu[1], "ten_moi": ten_moi}
    if bat is not None:
        cot.append("approved=%s")
        gia_tri.append(bool(bat))
        chi_tiet["bat"] = bool(bat)
    if not cot:
        return True
    with db.session(role="internal", admin=True) as conn:
        with conn.cursor() as cur:
            cur.execute("UPDATE analysis_methods SET " + ", ".join(cot)
                        + ", updated_at=now() WHERE id=%s", (*gia_tri, int(skill_id)))
        db.audit(conn, user_id, "update_method", "analysis_methods", int(skill_id), chi_tiet)
    return True


# ---------------------------------------------------------------------------
# Đọc skill từ tệp (.md kiểu SKILL.md, .txt, .docx)
# ---------------------------------------------------------------------------
_RE_DAU_YAML = re.compile(r"\A﻿?\s*---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.DOTALL)
_RE_TIEU_DE = re.compile(r"^\s{0,3}#\s+(.+?)\s*#*\s*$", re.MULTILINE)


def tach_tep(text: str, ten_tep: str = "") -> tuple[str, str]:
    """(tên, nội dung) từ chữ của một tệp. Hàm thuần.

    Tệp SKILL.md có khối đầu `name:` / `description:` giữa hai dòng ---: lấy name
    làm tên, đưa description lên đầu nội dung (nó nói khi nào dùng skill). Không có
    thì lấy tiêu đề "# …" đầu tiên, rồi tới tên tệp."""
    text = (text or "").replace("\r\n", "\n").replace("﻿", "")
    ten = mo_ta = ""
    m = _RE_DAU_YAML.match(text)
    if m:
        for dong in m.group(1).split("\n"):
            khoa, co, gia = dong.partition(":")
            gia = gia.strip().strip("\"'")
            if not co or dong[:1].isspace() or not gia or gia in (">", "|", ">-", "|-"):
                continue
            if khoa.strip().lower() == "name":
                ten = gia
            elif khoa.strip().lower() == "description":
                mo_ta = gia
        text = text[m.end():]
    if not ten:
        td = _RE_TIEU_DE.search(text)
        ten = td.group(1).strip() if td else Path(ten_tep or "").stem
    noi_dung = text.strip()
    if mo_ta:
        noi_dung = f"Khi nào dùng: {mo_ta}\n\n{noi_dung}".strip()
    return " ".join(ten.split())[:MAX_TEN], noi_dung


def doc_tep(path: Path, ten_tep: str) -> dict:
    """Đọc một tệp skill để điền vào ô soạn (CHƯA lưu)."""
    from app import ingest
    if Path(ten_tep).suffix.lower() not in DUOI_TEP:
        raise LoiKyNang("Chỉ nhận tệp " + ", ".join(sorted(DUOI_TEP)))
    try:
        ket = ingest.extract_text_with_metadata(path, allowed=DUOI_TEP)
    except ingest.ExtractionError as e:
        raise LoiKyNang(f"Không đọc được «{ten_tep}»: {e}") from e
    ten, noi_dung = tach_tep(ket.text, ten_tep)
    if not noi_dung:
        raise LoiKyNang(f"«{ten_tep}» không có nội dung chữ")
    # Quá dài vẫn trả để người dùng thấy và tự rút gọn; ô soạn chặn lúc lưu.
    return {"ten": ten, "noi_dung": noi_dung[:MAX_NOI_DUNG * 4],
            "qua_dai": len(noi_dung) > MAX_NOI_DUNG, "gioi_han": MAX_NOI_DUNG}


# ---------------------------------------------------------------------------
# Đưa skill vào prompt
# ---------------------------------------------------------------------------
def dang_chon(method) -> dict | None:
    """`method` của rag.prepare có phải skill người dùng CHỌN TAY không."""
    return method if (method or {}).get("chon_tay") else None


_RE_LAM_THEO_SKILL = re.compile(
    r"(?:làm|thực hiện|chạy|áp dụng|dùng)\s+(?:theo\s+)?(?:đúng\s+)?(?:quy trình\s+)?skill\b",
    re.IGNORECASE)


def cau_lenh(question: str, skill: dict | None) -> str:
    """Câu người dùng gõ, bỏ cụm gọi skill ("làm theo skill «Rà soát bộ hồ sơ vay»").

    Chỉ để dò LỆNH TẠO BỘ FILE: "làm … bộ hồ sơ" trong cụm đó là tên skill, không
    phải lệnh — không bỏ thì bot tạo file thay vì rà soát. Lệnh thật ở phần còn lại
    ("làm theo skill rồi tạo bộ hồ sơ") vẫn nhận ra."""
    if not skill:
        return question
    cau = re.sub(re.escape(skill["case_type"]), " ", question or "", flags=re.IGNORECASE)
    cau = _RE_LAM_THEO_SKILL.sub(" ", cau)
    return re.sub(r"[«»\"“”]", " ", cau).strip()


def khoi_he_thong(skill: dict) -> str:
    """Khối nối vào cuối system prompt — nơi model nhỏ nghe theo chắc nhất."""
    return ("\n\nSKILL ĐANG ÁP DỤNG: «" + skill["case_type"] + "»\n"
            "Người dùng đã chọn skill này cho lượt hỏi. Làm lần lượt ĐỦ các bước, đúng "
            "thứ tự, đúng cách trình bày và đúng loại kết quả mà skill yêu cầu. Skill "
            "quy định khác phần trình bày ở trên thì theo skill; riêng quy tắc về căn "
            "cứ, trích dẫn [Nguồn n] và không suy đoán ở trên luôn giữ nguyên. Bước nào "
            "thiếu dữ kiện thì vẫn ghi tên bước đó và nói rõ đang thiếu dữ kiện gì.\n"
            "===== NỘI DUNG SKILL =====\n" + (skill["steps"] or "").strip()
            + "\n===== HẾT SKILL =====")


def nhac_cuoi(skill: dict) -> str:
    """Một dòng nhắc ngay trước khi model viết: hồ sơ và luật dài hàng chục nghìn ký
    tự nằm giữa system prompt và chỗ này, không nhắc thì model nhỏ quên skill."""
    return ("LÀM THEO SKILL «" + skill["case_type"] + "» trong phần chỉ dẫn: đi hết các "
            "bước của skill theo thứ tự và trả về đúng kết quả skill yêu cầu.\n")


def khoi_yeu_cau(skill: dict | None) -> str:
    """Khối cho luồng tạo bộ file (doc_factory) — ở đó skill là YÊU CẦU của người
    dùng, không phải dữ liệu."""
    if not skill:
        return ""
    return ("### SKILL NGƯỜI DÙNG CHỌN — «" + skill["case_type"] + "» (làm theo quy trình "
            "này)\n" + (skill["steps"] or "").strip())


def dong_nhac(steps: str, hien_thi: str) -> str:
    """Dòng của skill có nhắc tên văn bản `hien_thi` — dùng làm câu tìm trong chính
    văn bản đó ("Bước 2: đối chiếu Điều 472 BLDS 2015…" tìm đúng Điều 472)."""
    can = " ".join((hien_thi or "").lower().split())
    for dong in (steps or "").split("\n"):
        if can and can in " ".join(dong.lower().split()):
            return " ".join(dong.split())[:300]
    return ""


def canh_bao_khong_nguon(text: str, skill: dict | None, trang_thai: str) -> str:
    """Chân trang khi bài làm theo skill có đoạn không dẫn được nguồn.

    Lượt thường LƯỢC các đoạn đó (validate_grounding). Với skill thì không lược
    được: "soạn thư gửi khách", "lập danh sách việc cần làm" là thứ người dùng yêu
    cầu đích danh, lược đi là mất kết quả. Đổi lại phải nói thẳng để người đọc kiểm."""
    if not skill or trang_thai not in ("partial", "uncited") or not (text or "").strip():
        return text
    return (text + "\n\n---\n*⚠ Trình bày theo skill «" + skill["case_type"] + "»: đoạn "
            "nào không có [Nguồn n] là chưa đối chiếu được với tài liệu — kiểm tra "
            "trước khi dùng.*")
