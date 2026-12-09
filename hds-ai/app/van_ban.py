"""van_ban.py — Danh tính và quan hệ của VĂN BẢN QUY PHẠM PHÁP LUẬT.

Với hãng luật, hai câu hỏi phải trả lời được về BẤT KỲ văn bản nào trong kho:

1. **Nó là gì?** — loại văn bản, số hiệu, trích yếu (tên đầy đủ), ngày ban
   hành, ngày hiệu lực. Trước module này, kho chỉ biết tên file.
2. **Nó liên hệ thế nào với các văn bản khác?** — thay thế ai, bị ai thay thế,
   sửa đổi ai, hướng dẫn ai, căn cứ vào đâu. Trước module này, mỗi văn bản là
   một hòn đảo: luật 2012 đã chết và luật 2019 thay nó nằm cạnh nhau mà bộ tra
   cứu không phân biệt được — trả lời bằng luật chết mà mọi chốt kiểm đều
   xanh, vì nội dung trích đúng từng chữ.

NGUYÊN TẮC THIẾT KẾ:

- **Khoá bền là SỐ HIỆU, không phải documents.id.** Mỗi lần file được học lại,
  auto_learn XOÁ bản ghi documents cũ rồi INSERT bản mới với id MỚI (xem
  learn_one). Bảng quan hệ khoá theo id sẽ bốc hơi im lặng sau mỗi lần sửa
  file; khoá theo số hiệu thì sống mãi. Đổi lại, muốn ra documents.id phải
  JOIN qua ``lower(so_hieu)`` lúc đọc — rẻ, đã có chỉ mục.
- **Bóc danh tính chỉ soi PHẦN ĐẦU** (cùng nguyên tắc với document_citation):
  thân văn bản đầy số hiệu của văn bản KHÁC do dẫn chiếu. Ngược lại, bóc
  QUAN HỆ phải đọc cả thân bài (điều khoản thi hành "thay thế Nghị định số…"
  nằm cuối văn bản) — nhưng phải bám vào CỤM ĐỘNG TỪ đi kèm, không được nhặt
  mọi số hiệu xuất hiện.
- **Bóc trượt không phải lỗi.** Văn bản không phải luật không có số hiệu —
  đó là chuyện bình thường. Mọi hàm ở đây trả None/rỗng khi không thấy,
  KHÔNG thêm warning vào extraction (warning làm safe_approved chặn duyệt
  tự động cả kho — xem chú thích ingest_file).
- **Máy chỉ đánh dấu chiều XẤU đi.** Tự động chỉ đặt 'het_hieu_luc' /
  'het_hieu_luc_mot_phan' khi có văn bản thay thế/sửa đổi NẰM TRONG KHO;
  không bao giờ tự khẳng định 'con_hieu_luc' — vắng bằng chứng không phải
  bằng chứng (nghị định bãi bỏ có thể đơn giản là chưa được đưa vào kho).
  'con_hieu_luc' chỉ do người duyệt đặt tay, và giá trị người đặt tay không
  bị máy ghi đè.

Hàm bóc là hàm THUẦN (chuỗi vào, dict ra) để test không cần CSDL; hàm ghi/đọc
nhận cursor từ bên gọi để module này không phải import app.db.
"""
import re
import unicodedata
from datetime import date

# Trạng thái hiệu lực — phải khớp CHECK constraint trong sql/schema.sql và
# EFFECT_STATUS trong frontend constants.ts.
TRANG_THAI_HIEU_LUC = (
    "chua_ro",                # mặc định: chưa kiểm tra được — nói thật, đừng đoán
    "con_hieu_luc",           # người duyệt xác nhận tay
    "het_hieu_luc_mot_phan",  # đã bị sửa đổi, bổ sung
    "het_hieu_luc",           # đã bị thay thế / bãi bỏ
)

# Loại quan hệ — chiều đọc: <văn bản nguồn> LOẠI <văn bản đích>.
# "A thay_the B" nghĩa là A thay thế B (B chết). Phải khớp CHECK constraint
# và RELATION_TYPES trong frontend.
LOAI_QUAN_HE = ("thay_the", "bai_bo", "sua_doi_bo_sung", "huong_dan",
                "hop_nhat", "can_cu", "lien_quan")

# Nhãn tiếng Việt dùng chung cho prompt/HTML — một nguồn sự thật.
LOAI_QUAN_HE_VN = {
    "thay_the": "thay thế",
    "bai_bo": "bãi bỏ",
    "sua_doi_bo_sung": "sửa đổi, bổ sung",
    "huong_dan": "quy định chi tiết / hướng dẫn",
    "hop_nhat": "hợp nhất",
    "can_cu": "căn cứ",
    "lien_quan": "liên quan",
}

# Loại văn bản, xếp DÀI TRƯỚC NGẮN để "BỘ LUẬT" không bị "LUẬT" ăn mất,
# "THÔNG TƯ LIÊN TỊCH" không bị "THÔNG TƯ" ăn mất. "BẢN ÁN" cho kệ 2.2:
# bản án cũng có số hiệu theo cùng khuôn (58/2023/HNG-ST) và cần trích
# dẫn được là "Bản án số …".
_LOAI = ("VĂN BẢN HỢP NHẤT", "BỘ LUẬT", "THÔNG TƯ LIÊN TỊCH", "PHÁP LỆNH",
         "NGHỊ ĐỊNH", "NGHỊ QUYẾT", "THÔNG TƯ", "QUYẾT ĐỊNH", "CHỈ THỊ",
         "CÔNG ĐIỆN", "CÔNG VĂN", "BẢN ÁN", "LUẬT")
_LOAI_RX = "|".join(re.escape(x) for x in _LOAI)

# Số hiệu văn bản QPPL: 45/2019/QH14, 15/2020/NĐ-CP, 01/2021/TT-BXD…
# Chừa \s* quanh dấu / cho chữ OCR bị giãn.
RE_SO_HIEU = re.compile(r"\b(\d{1,4}\s*/\s*\d{4}\s*/\s*[A-ZĐ][A-ZĐ0-9\-]*)")

_RE_NGAY_CHU = re.compile(r"ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})",
                          re.IGNORECASE)
_RE_NGAY_SO = re.compile(r"ngày\s+(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})",
                         re.IGNORECASE)

# Số hiệu dạng KHÔNG có năm ở giữa: công văn (1234/BTC-TCT), quyết định cá biệt
# (05/QĐ-UBND). Chỉ nhận sau chữ "Số:" — dạng này quá lỏng để quét tự do.
_RE_SO_KHAC = re.compile(
    r"\bS[ốô]\s*:\s*(\d{1,5}\s*/\s*[A-ZĐ][A-ZĐ0-9\-]*(?:\s*/\s*[A-ZĐ][A-ZĐ0-9\-]*)?)")

# ---- Danh tính từ TÊN FILE ------------------------------------------------
# Bản .docx tải từ thuvienphapluat/chinhphu.vn thường KHÔNG có dòng "Số: …":
# phần đầu bắt đầu thẳng "NGHỊ ĐỊNH / Quy định chi tiết… / Căn cứ Luật … số
# 63/2025/QH15". Kiểm 65 văn bản trong kho 06/09/2026: 9/15 văn bản cốt lõi
# bóc từ chữ ra None, 2 bóc NHẦM số của văn bản dẫn chiếu, và nhãn đoạn cũ
# ghi "Nghị Định số 63/2025/QH15" cho Nghị định 96/2026 — bot dẫn sai số hiệu
# là chép đúng nhãn sai này. Tên file do người quản trị đặt ("Nghị-định-96-
# 2026-NĐ-CP", "58-2026-ND-CP_13022026") lại mang đúng số hiệu, đôi khi cả
# ngày ban hành — với văn bản luật, đó là nguồn danh tính đáng tin nhất.
_RE_TEN_FILE_SO = re.compile(
    r"(?<![\dA-Za-z])(\d{1,4})-(\d{4})-([A-ZĐ][A-ZĐ0-9]*(?:-[A-ZĐ][A-ZĐ0-9]*)*)")
# Số hiệu không có năm ở giữa: "09-CD-TTg_03022025", "67-VBHN-VPQH".
_RE_TEN_FILE_SO_KHONG_NAM = re.compile(
    r"(?<![\dA-Za-z])(\d{1,5})-([A-ZĐ]{2,}[A-ZĐ0-9]*(?:-[A-ZĐ][A-ZĐa-z0-9]*)*)(?=[_.\s]|$)")
_RE_TEN_FILE_NGAY = re.compile(r"_(\d{2})(\d{2})(\d{4})(?:\D|$)")
# Tên file gõ không dấu ("ND-CP") → ký hiệu chuẩn ("NĐ-CP") để khoá quan hệ
# khớp với số hiệu bóc từ chữ của văn bản khác.
# Chữ Kirin trùng hình chữ Latin (hoa + thường) — xem chuan_hoa_so_hieu.
_KIRIN_SANG_LATIN = str.maketrans("АВЕКМНОРСТХУаеорсхук", "ABEKMHOPCTXYaeopcxyk")
_ASCII_SANG_DAU = {"ND": "NĐ", "QD": "QĐ", "CD": "CĐ", "HDTP": "HĐTP",
                   "HDND": "HĐND", "BKHDT": "BKHĐT", "BGDDT": "BGDĐT", "BTP": "BTP"}
_LOAI_TU_TIEN_TO = (("van ban hop nhat", "Văn bản hợp nhất"), ("bo luat", "Bộ luật"),
                    ("phap lenh", "Pháp lệnh"), ("nghi dinh", "Nghị định"),
                    ("thong tu lien tich", "Thông tư liên tịch"), ("thong tu", "Thông tư"),
                    ("nghi quyet", "Nghị quyết"), ("quyet dinh", "Quyết định"),
                    ("chi thi", "Chỉ thị"), ("cong dien", "Công điện"), ("luat", "Luật"))
_LOAI_TU_DUOI = (("VBHN", "Văn bản hợp nhất"), ("NĐ-CP", "Nghị định"), ("TTLT", "Thông tư liên tịch"),
                 ("TT-", "Thông tư"), ("NQ-", "Nghị quyết"), ("QĐ-", "Quyết định"),
                 ("CĐ-", "Công điện"), ("CT-", "Chỉ thị"), ("QH", "Luật"))


def _chuan_ky_hieu(ky_hieu: str) -> str:
    return "-".join(_ASCII_SANG_DAU.get(p, p) for p in ky_hieu.split("-"))


def danh_tinh_tu_ten_file(ten_file) -> dict:
    """{so_hieu, loai_van_ban, loai_tin_cay, ngay_ban_hanh} đọc từ tên file.

    Không đọc được thì mọi khoá là None — KHÔNG raise. `loai_tin_cay`:
    'tien_to' khi tên file mở đầu bằng loại ("Nghị-định-…"), 'duoi' khi chỉ
    đoán từ ký hiệu ("…-NĐ-CP"); tiền tố là người đặt tay, đáng tin hơn chữ
    trong văn bản; đuôi thì chỉ dùng khi chữ không nói gì.
    """
    out = {"so_hieu": None, "loai_van_ban": None, "loai_tin_cay": None,
           "ngay_ban_hanh": None}
    ten = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", (ten_file or "").strip())
    if not ten:
        return out
    m = _RE_TEN_FILE_SO.search(ten)
    if m:
        out["so_hieu"] = f"{m.group(1)}/{m.group(2)}/{_chuan_ky_hieu(m.group(3).upper())}"
    else:
        m = _RE_TEN_FILE_SO_KHONG_NAM.search(ten)
        if m:
            out["so_hieu"] = f"{m.group(1)}/{_chuan_ky_hieu(m.group(2))}"
    dau = _fold(ten).replace("-", " ").replace("_", " ")
    for tien_to, loai in _LOAI_TU_TIEN_TO:
        if dau.startswith(tien_to + " "):
            out["loai_van_ban"], out["loai_tin_cay"] = loai, "tien_to"
            break
    if not out["loai_van_ban"] and out["so_hieu"]:
        duoi = out["so_hieu"].split("/", 1)[1] if "/" in out["so_hieu"] else ""
        duoi = duoi.split("/", 1)[-1] if duoi[:4].isdigit() else duoi
        for ky, loai in _LOAI_TU_DUOI:
            if duoi.startswith(ky) or (ky == "QH" and re.match(r"QH\d", duoi)):
                out["loai_van_ban"], out["loai_tin_cay"] = loai, "duoi"
                break
    d = _RE_TEN_FILE_NGAY.search(ten)
    if d:
        out["ngay_ban_hanh"] = _lam_ngay(d.group(1), d.group(2), d.group(3))
    return out

# Dòng dẫn chiếu văn bản KHÁC — số hiệu trên các dòng này không bao giờ là số
# hiệu của chính văn bản đang đọc.
_DONG_DAN_CHIEU = re.compile(r"^\s*(Căn\s+cứ|Theo\s+đề\s+nghị|Xét\s+đề\s+nghị|"
                             r"Thực\s+hiện|Để\s+thực\s+hiện)\b", re.IGNORECASE)

HEAD_CHARS = 4000       # cùng cửa sổ với document_citation — danh tính nằm ở đầu

# Bộ đọc Word bọc đoạn kiểu Heading thành "[Mục: …]" (ingest._extract_docx).
# Bộ luật Dân sự .docx đặt TỪNG ĐIỀU là Heading → "[Mục: Điều 6. Áp dụng tương
# tự pháp luật]": bộ cắt theo Điều chỉ nhận 1/917 điều, cả Bộ luật thành 229
# mảnh vô danh mang nhãn "Điều 274 — phần k/229" (kiểm kho 06/09/2026). Với
# văn bản luật, nhãn Heading chỉ là cách trình bày — mở ra trước khi bóc/cắt.
_RE_NHAN_MUC_WORD = re.compile(r"^[ \t]*\[Mục:\s*(.+?)\]\s*$", re.MULTILINE | re.IGNORECASE)


def mo_nhan_muc(text: str) -> str:
    """'[Mục: Điều 6. Áp dụng tương tự pháp luật]' → 'Điều 6. Áp dụng tương tự pháp luật'."""
    return _RE_NHAN_MUC_WORD.sub(lambda m: m.group(1), text or "")


def chuan_hoa_so_hieu(so: str) -> str:
    """'45 / 2019 / qh14' → '45/2019/QH14' — khoá so khớp giữa các văn bản.

    Chữ Kirin trông y hệt chữ Latin được đổi về Latin: chinhphu.vn đăng
    "436/2026/NĐ-CР" với "Р" Kirin (gặp 09/12/2026) — không đổi thì so số hiệu
    trượt, văn bản đã có trong kho bị coi là mới và tải trùng."""
    return re.sub(r"\s+", "", (so or "")).translate(_KIRIN_SANG_LATIN).upper()


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s.replace("đ", "d").replace("Đ", "D").lower()


def _lam_ngay(d, m, y):
    try:
        d, m, y = int(d), int(m), int(y)
        if not 1945 <= y <= 2100:
            return None
        return date(y, m, d)
    except ValueError:
        return None


def _tim_ngay(doan: str):
    """Ngày đầu tiên trong đoạn chữ, cả dạng chữ lẫn dạng số."""
    m = _RE_NGAY_CHU.search(doan) or _RE_NGAY_SO.search(doan)
    return _lam_ngay(*m.groups()) if m else None


def _la_lenh_cong_bo(so: str) -> bool:
    """'21/2015/L-CTN' — số Lệnh công bố luật của Chủ tịch nước."""
    return chuan_hoa_so_hieu(so).endswith("/L-CTN")


def _dong_loai(head: str):
    """(vị trí, loại hiển thị, phần còn lại trên dòng) của DÒNG tiêu đề loại văn bản.

    Tiêu đề loại đứng ĐẦU DÒNG và viết hoa ("BỘ LUẬT LAO ĐỘNG", "NGHỊ ĐỊNH") —
    chặt hơn regex \\b của document_citation, để "Căn cứ Luật…" giữa dòng
    không bị nhận nhầm là tiêu đề.

    Lưới đỡ: bản trích xuất trình bày lạ (PDF một cột, OCR dồn dòng) không có
    dòng tiêu đề nào đứng riêng. Khi đó vẫn nhận loại từ giữa dòng — nhưng bỏ
    các dòng dẫn chiếu ("Căn cứ Luật…") và KHÔNG lấy trích yếu, vì vị trí dòng
    là thứ duy nhất cho biết đâu là trích yếu. Thiếu lưới này thì trích dẫn
    của cả văn bản cụt còn "số 15/2020/NĐ-CP" — thụt lùi so với bản trước.
    """
    m = re.search(rf"^[ \t]*({_LOAI_RX})\b[ \t]*([^\n]*)$", head, re.MULTILINE)
    if m:
        # "BỘ LUẬT" → "Bộ luật": chỉ hoa chữ đầu, không title-case từng từ.
        return m.start(), m.group(1).capitalize(), (m.group(2) or "").strip()
    for line in head.split("\n"):
        if _DONG_DAN_CHIEU.match(line):
            continue
        m = re.search(rf"\b({_LOAI_RX}|{_LOAI_THUONG_RX})\b", line, re.IGNORECASE)
        if m:
            return None, re.sub(r"\s+", " ", m.group(1)).capitalize(), None
    return None, None, None


_DUNG_TRICH_YEU = re.compile(
    r"^\s*(Căn cứ|Theo đề nghị|Quốc hội ban hành|Chính phủ ban hành|"
    r"Điều\s+\d|Chương\s+[IVXLCDM\d]|Số\s*:|_{3,}|-{3,})", re.IGNORECASE)

# Câu định danh mở đầu MỌI văn bản hợp nhất: "Luật Sở hữu trí tuệ số
# 50/2005/QH11 ngày 29 tháng 11 năm 2005 của Quốc hội, có hiệu lực kể từ …,
# được sửa đổi, bổ sung bởi:". Bản Công báo đặt dòng "VĂN BẢN HỢP NHẤT - VĂN
# PHÒNG QUỐC HỘI" lên trước tiêu đề, _dong_loai vớ phải nó và trích yếu thành
# "Văn phòng quốc hội" (ba luật nạp 11/09/2026) — câu này đáng tin hơn.
_RE_CAU_DINH_DANH_VBHN = re.compile(
    r"^[ \t]*(Bộ luật|Luật|Pháp lệnh|Nghị định|Nghị quyết|Thông tư liên tịch|Thông tư)"
    r"\s+([^\n]{2,90}?)\s+số\s+(\d{1,4}/\d{4}/[A-ZĐ][A-ZĐ0-9\-]*)\s+ngày\s+\d",
    re.MULTILINE | re.IGNORECASE)


def _dinh_danh_hop_nhat(head: str):
    """(loại, trích yếu, số hiệu văn bản gốc) từ câu định danh của bản hợp nhất,
    hoặc (None, None, None)."""
    m = _RE_CAU_DINH_DANH_VBHN.search(head)
    if not m:
        return None, None, None
    loai = re.sub(r"\s+", " ", m.group(1)).strip()
    loai = loai[0].upper() + loai[1:].lower()
    ten = re.sub(r"\s+", " ", m.group(2)).strip(" ,.")
    return loai, ten, chuan_hoa_so_hieu(m.group(3))


def boc_metadata(text: str, ten_file=None) -> dict:
    """Danh tính văn bản từ phần mở đầu + ngày hiệu lực từ điều khoản thi hành.

    Trả dict với các khoá: so_hieu, loai_van_ban, trich_yeu, ngay_ban_hanh,
    ngay_hieu_luc (date hoặc None). Không thấy gì thì mọi khoá là None —
    KHÔNG raise, KHÔNG warning.

    ``ten_file`` (nếu có) là nguồn danh tính ƯU TIÊN cho số hiệu: xem chú
    thích trên danh_tinh_tu_ten_file. Khi chữ trong văn bản nêu một số KHÁC
    (văn bản hợp nhất: chữ mang số của luật gốc, tên file mang số VBHN) thì
    số trong chữ giữ ở ``so_hieu_trong_van_ban`` để trích dẫn và ghi quan hệ
    hợp nhất.
    """
    text = mo_nhan_muc(text or "")
    head = text[:HEAD_CHARS]
    out = {"so_hieu": None, "loai_van_ban": None, "trich_yeu": None,
           "ngay_ban_hanh": None, "ngay_hieu_luc": None}

    # --- Số hiệu: ưu tiên dòng "Số: …" (chắc chắn là của CHÍNH văn bản). Bắt
    # buộc có dấu hai chấm: "Thông tư số 03/2021/TT-BKHĐT" giữa câu là văn bản
    # KHÁC được nhắc tới (ca thật: Thông tư 55/2026 bị gán số 03/2021). ---
    m = re.search(r"\bS[ốô]\s*:\s*(\d{1,4}\s*/\s*\d{4}\s*/\s*[A-ZĐ][A-ZĐ0-9\-]*)",
                  head)
    # Lệnh công bố của Chủ tịch nước ("Lệnh số 21/2015/L-CTN về việc công bố
    # Luật") in trước luật trong Công báo: số của Lệnh không phải số của luật
    # (BLTTDS 92/2015/QH13 bị dẫn thành "số 21/2015/L-CTN", 11/09/2026).
    if m and _la_lenh_cong_bo(m.group(1)):
        m = None
    if not m:
        # Công văn / quyết định cá biệt không có năm ở giữa (1234/BTC-TCT).
        # Không có nhánh này thì văn bản như vậy rơi xuống lưới quét tự do và
        # vơ nhầm số hiệu ở dòng "Căn cứ Nghị định số …" — tức ghi số hiệu của
        # MỘT VĂN BẢN KHÁC vào chính nó, mà quan hệ lại khoá theo số hiệu.
        m = _RE_SO_KHAC.search(head)
    if not m:
        # Lưới cuối: quét tự do nhưng BỎ các dòng dẫn chiếu, và chỉ nhận số
        # đứng GẦN ĐẦU DÒNG (dòng tiêu đề "Luật Doanh nghiệp số 59/2020/QH14").
        # Số nằm sâu trong câu ("Thông tư này thay thế Thông tư số 03/2021/…")
        # là văn bản KHÁC — ca thật 06/09/2026: Thông tư 55/2026 bị gán số
        # 03/2021/TT-BKHĐT của thông tư nó thay thế.
        for line in head.split("\n"):
            if _DONG_DAN_CHIEU.match(line):
                continue
            m = RE_SO_HIEU.search(line)
            if not m:
                continue
            if _la_lenh_cong_bo(m.group(1)):
                m = None
                continue
            truoc = _c(line[:m.start()])
            if m.start() > 25 or re.search(r"thay thế|bãi bỏ|sửa đổi|hướng dẫn|hợp nhất",
                                           truoc):
                m = None
                continue
            break
    if m:
        out["so_hieu"] = chuan_hoa_so_hieu(m.group(1))

    # --- Loại + trích yếu: dòng tiêu đề loại và (các) dòng ngay sau nó ---
    vi_tri, loai, cung_dong = _dong_loai(head)
    # Bản hợp nhất (Công báo): tiêu đề "VĂN BẢN HỢP NHẤT - VĂN PHÒNG QUỐC HỘI"
    # đứng trước tên luật — lấy loại/trích yếu/số gốc từ câu định danh.
    vbhn_loai, vbhn_ten, vbhn_so = (None, None, None)
    if loai == "Văn bản hợp nhất" or re.search(r"VĂN BẢN HỢP NHẤT", head[:1500]):
        vbhn_loai, vbhn_ten, vbhn_so = _dinh_danh_hop_nhat(head)
    if vbhn_loai:
        loai, cung_dong, vi_tri = vbhn_loai, vbhn_ten, None
    if loai:
        out["loai_van_ban"] = loai
        dong_sau = []
        # Số hiệu hay nằm CÙNG DÒNG tiêu đề ("NGHỊ ĐỊNH số 145/2020/NĐ-CP") —
        # bỏ nó ra khỏi trích yếu, không thì trích dẫn thành "Nghị định số
        # 145/2020/NĐ-CP số 145/2020/NĐ-CP".
        if cung_dong:
            cung_dong = RE_SO_HIEU.sub("", cung_dong)
            cung_dong = re.sub(r"\bs[ốô]\s*:?\s*$", "", cung_dong.strip(),
                               flags=re.IGNORECASE).strip(" -–—:,.")
        if vbhn_ten:
            dong_sau.append(vbhn_ten)
        elif cung_dong and not _DUNG_TRICH_YEU.match(cung_dong):
            dong_sau.append(cung_dong)
        elif vi_tri is None:
            pass          # nhận loại từ giữa dòng: vị trí dòng không đáng tin
        else:
            for line in head[vi_tri:].split("\n")[1:6]:
                line = line.strip()
                if not line:
                    if dong_sau:
                        break               # hết khối trích yếu
                    continue
                if _DUNG_TRICH_YEU.match(line) or RE_SO_HIEU.search(line):
                    break
                dong_sau.append(line)
                if sum(len(x) for x in dong_sau) > 220:
                    break
        trich_yeu = re.sub(r"\s+", " ", " ".join(dong_sau)).strip(" .")
        if trich_yeu:
            # "LAO ĐỘNG" → "Lao động"; trích yếu thường (mixed-case) giữ nguyên.
            if trich_yeu.isupper():
                trich_yeu = trich_yeu.capitalize()
            out["trich_yeu"] = trich_yeu[:300]

    # --- Ngày ban hành ---
    # Ưu tiên 1: ngày đi LIỀN SAU số hiệu của chính văn bản ("Bản án số:
    # 58/2023/HNGĐ-ST. Ngày: 29/9/2023") — đây là dạng của bản án/quyết định.
    if out["so_hieu"] and m:
        ke_ben = head[m.end():m.end() + 90]
        d = re.search(r"[Nn]gày\s*:?\s*(?:(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})"
                      r"|(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}))", ke_ben)
        if d:
            g = [x for x in d.groups() if x]
            out["ngay_ban_hanh"] = _lam_ngay(*g)
    # Ưu tiên 2: DÒNG ĐỊA DANH của văn bản QPPL — "Hà Nội, ngày 20 tháng 11
    # năm 2019" đứng một mình trên dòng. Soi theo dòng chứ không quét cả khối:
    # dấu phẩy giữa câu có ở khắp nơi, và một câu dẫn chiếu như "…Quyết định
    # hoãn phiên toà số 37/2023/QĐST-HNGĐ, ngày 25/8/2023" cũng khớp — tức lấy
    # ngày của MỘT VĂN BẢN KHÁC làm ngày ban hành của chính mình (ca thật trên
    # bản án 58/2023/HNGĐ-ST).
    if not out["ngay_ban_hanh"]:
        for line in head.split("\n"):
            d = re.match(r"^\s*[^\d,\n]{2,50},\s*"
                         r"(?:ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})"
                         r"|ngày\s+(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}))"
                         r"\s*\.?\s*$", line, re.IGNORECASE)
            if d:
                out["ngay_ban_hanh"] = _lam_ngay(*[x for x in d.groups() if x])
                break

    # --- Ngày hiệu lực: "… này có hiệu lực (thi hành) (kể) từ ngày …" —
    # nằm ở điều khoản thi hành cuối văn bản. Ưu tiên câu có chữ "này"
    # (nói về CHÍNH văn bản); không có thì lấy câu nằm ở nửa sau văn bản. ---
    ung_vien = []
    for m in re.finditer(
            r"có\s+hiệu\s+lực(?:\s+thi\s+hành)?(?:\s+kể)?\s+từ\s+ngày\s+"
            r"((?:\d{1,2}\s+tháng\s+\d{1,2}\s+năm\s+\d{4})|(?:\d{1,2}[/.\-]\d{1,2}[/.\-]\d{4}))",
            text, re.IGNORECASE):
        ngay = _tim_ngay("ngày " + m.group(1))
        if not ngay:
            continue
        co_nay = "này" in _c(text[max(0, m.start() - 50):m.start()])
        ung_vien.append((co_nay, m.start(), ngay))
    for co_nay, pos, ngay in ung_vien:
        if co_nay:
            out["ngay_hieu_luc"] = ngay
            break
    else:
        for co_nay, pos, ngay in ung_vien:
            if pos > len(text) * 0.5:
                out["ngay_hieu_luc"] = ngay
                break

    # --- Tên file: số hiệu thắng chữ; loại thắng khi là tiền tố đặt tay hoặc
    # khi chữ chỉ đoán được giữa dòng; ngày ban hành bù khi chữ không có. ---
    tf = danh_tinh_tu_ten_file(ten_file)
    if vbhn_so:
        # Số của luật gốc trong câu định danh THẮNG lưới quét tự do: "Luật Cán
        # bộ, công chức số 22/2008/QH12" dài quá 25 ký tự nên lưới bỏ qua rồi
        # vớ "1. Luật số 36/2009/QH12" ở danh sách sửa đổi ngay dưới. Trích
        # dẫn phải là "Luật … số 22/2008/QH12 (văn bản hợp nhất 25/VBHN-VPQH)".
        out["so_hieu"] = vbhn_so
    if tf["so_hieu"]:
        if out["so_hieu"] and out["so_hieu"] != tf["so_hieu"]:
            out["so_hieu_trong_van_ban"] = out["so_hieu"]
        out["so_hieu"] = tf["so_hieu"]
    if tf["loai_van_ban"]:
        hop_nhat = tf["loai_van_ban"] == "Văn bản hợp nhất"
        if hop_nhat:
            # Loại hiển thị vẫn là loại của văn bản gốc ("Luật Doanh nghiệp…"),
            # chỉ đánh dấu để trích dẫn ghi thêm "(văn bản hợp nhất …)".
            out["hop_nhat"] = True
            if not out["loai_van_ban"]:
                out["loai_van_ban"] = tf["loai_van_ban"]
        elif (not out["loai_van_ban"] or tf["loai_tin_cay"] == "tien_to"
              or vi_tri is None):
            out["loai_van_ban"] = tf["loai_van_ban"]
    if not out["ngay_ban_hanh"] and tf["ngay_ban_hanh"]:
        out["ngay_ban_hanh"] = tf["ngay_ban_hanh"]
    return out


def _c(s: str) -> str:
    """Hạ chuẩn NFC để 'này' gõ kiểu telex/VNI đều so được."""
    return unicodedata.normalize("NFC", s or "").lower()


def _phan_so_hieu(meta: dict, so_hieu=None) -> list:
    """Phần số hiệu của tên/trích dẫn. Văn bản hợp nhất: số của văn bản gốc
    đứng trước, số VBHN trong ngoặc — đúng cách luật sư dẫn ("Luật Doanh
    nghiệp số 59/2020/QH14 (văn bản hợp nhất 67/VBHN-VPQH)")."""
    so = so_hieu or meta.get("so_hieu")
    goc = meta.get("so_hieu_trong_van_ban")
    # Chỉ ghi "(văn bản hợp nhất …)" khi tên file THẬT là VBHN; số trong chữ
    # khác số tên file vì lý do khác (Công báo in số Lệnh công bố, dẫn chiếu)
    # thì tên file thắng, không bịa ra một bản hợp nhất.
    if goc and so and goc != so and meta.get("hop_nhat"):
        return ["số " + goc, f"(văn bản hợp nhất {so})"]
    if meta.get("hop_nhat") and so:
        return [f"(văn bản hợp nhất {so})"]
    return ["số " + so] if so else []


def trich_dan(text: str, ten_file=None) -> str:
    """Trích dẫn đầy đủ theo chuẩn hành nghề: 'Bộ luật Lao động số 45/2019/QH14'.

    Đây là chuỗi được gắn vào TỪNG đoạn (nằm trong content, được embed) — vì
    vậy trích yếu quá dài (nghị định 'quy định chi tiết một số điều của…')
    thì lược khỏi trích dẫn, chỉ giữ loại + số; tên đầy đủ vẫn nằm ở
    documents.trich_yeu và đoạn mở đầu.

    Trả CHUỖI RỖNG khi không đọc được loại văn bản, để bên gọi
    (ingest.document_citation) còn dùng lưới đỡ cũ: một trích dẫn cụt kiểu
    "số 15/2020/NĐ-CP" trông như có kết quả nhưng lại chặn mất đường lùi.
    """
    meta = boc_metadata(text, ten_file=ten_file)
    if not meta["loai_van_ban"]:
        return ""
    parts = [meta["loai_van_ban"]]
    if meta["trich_yeu"] and len(meta["trich_yeu"]) <= 60:
        parts.append(meta["trich_yeu"])
    parts += _phan_so_hieu(meta)
    return " ".join(parts).strip()


def ten_day_du(meta: dict, so_hieu=None) -> str:
    """Tên hiển thị đầy đủ từ metadata: 'Nghị định quy định chi tiết… số 15/2020/NĐ-CP'."""
    parts = []
    if meta.get("loai_van_ban"):
        parts.append(meta["loai_van_ban"])
    if meta.get("trich_yeu"):
        parts.append(meta["trich_yeu"])
    parts += _phan_so_hieu(meta, so_hieu)
    return " ".join(parts).strip()


# Tên file bản án tải về từ cổng công bố: "01463_2112066_số 03 ngày 26022026
# của Tòa án nhân dân khu vực 1 - Đồng Nai, tỉnh Đồng Nai (08.05.2026)" — mã
# đánh số tải về đứng đầu, ngày tuyên dính liền, ngày đăng cổng trong ngoặc.
_RE_MA_TAI_VE = re.compile(r"^\d{3,6}_\d{4,}_")
_RE_NGAY_DINH = re.compile(r"\bngày\s+(\d{2})(\d{2})((?:19|20)\d{2})\b", re.IGNORECASE)
_RE_NGAY_DANG = re.compile(r"\s*\(\d{2}\.\d{2}\.\d{4}\)\s*$")
_RE_SO_DAU = re.compile(r"^số\s+\S+", re.IGNORECASE)


def loai_ban_an(so_hieu=None, loai=None) -> str:
    """'Bản án' / 'Quyết định' / 'Án lệ' — đọc ký hiệu trong số hiệu trước, vì
    `loai_van_ban` bóc từ nội dung bản án hay trúng 'Bộ luật' ở dòng căn cứ."""
    if loai in ("Bản án", "Quyết định", "Án lệ"):
        return loai
    s = (so_hieu or "").upper()
    if s.endswith("/AL"):
        return "Án lệ"
    if "QĐ" in s or "QD" in s:
        return "Quyết định"
    return "Bản án"


def ten_hien_thi_ban_an(title, so_hieu=None, loai=None) -> str:
    """Tên pháp lý của bản án từ tên file tải về.

    '01463_2112066_số 03 ngày 26022026 của TAND khu vực 1 - Đồng Nai (08.05.2026)'
    → 'Bản án số 03/2026/KDTM-ST ngày 26/02/2026 của TAND khu vực 1 - Đồng Nai'.
    Model đọc tên file nguyên xi thì chép luôn mã tải về vào câu trả lời
    ("Bản án số 01463_2112066_số 03…", chạy thử 08/09/2026). Số hiệu lấy từ
    metadata vì tên file mất dấu '/'. Tên không theo khuôn thì trả nguyên,
    chỉ bỏ mã tải về nếu có."""
    t = _RE_MA_TAI_VE.sub("", (title or "").strip())
    t = _RE_NGAY_DANG.sub("", t)
    t = _RE_NGAY_DINH.sub(r"ngày \1/\2/\3", t)
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return title or ""
    if _RE_SO_DAU.match(t):
        if so_hieu:
            t = _RE_SO_DAU.sub(lambda _m: f"số {so_hieu}", t, count=1)
        t = f"{loai_ban_an(so_hieu, loai)} {t}"
    return t


# ---------------------------------------------------------------------------
# Quan hệ giữa các văn bản
# ---------------------------------------------------------------------------
_LOAI_THUONG_RX = (r"(?:Bộ\s+luật|Luật|Pháp\s+lệnh|Nghị\s+định|Nghị\s+quyết|"
                   r"Thông\s+tư\s+liên\s+tịch|Thông\s+tư|Quyết\s+định|"
                   r"Chỉ\s+thị|Hiến\s+pháp|Văn\s+bản\s+hợp\s+nhất)")

# Cửa sổ chữ sau một cụm mốc — đủ ôm danh sách "các Nghị định số A, số B và
# số C ngày …", nhưng không tràn sang câu sau.
_CUA_SO = 400


def _cat_cau(doan: str) -> str:
    """Cắt đoạn tại điểm kết câu đầu tiên ('. ', xuống dòng đôi, hoặc dòng dẫn chiếu).

    Dòng "Căn cứ …" mở một mệnh đề mới: không cắt ở đó thì cụm "hướng dẫn thuế"
    ở trích yếu vơ luôn số hiệu của dòng "Căn cứ Nghị định số …" ngay dưới.
    """
    m = re.search(r"\.\s+[A-ZĐ0-9]|\n\s*\n"
                  r"|\n\s*(?:Căn\s+cứ|Theo\s+đề\s+nghị|Xét\s+đề\s+nghị)\b",
                  doan, re.IGNORECASE)
    return doan[:m.start() + 1] if m else doan


def _so_hieu_trong(doan: str, bo_qua=None) -> list:
    bo_qua = chuan_hoa_so_hieu(bo_qua or "")
    ra, seen = [], set()
    for m in RE_SO_HIEU.finditer(doan):
        so = chuan_hoa_so_hieu(m.group(1))
        if so and so != bo_qua and so not in seen:
            seen.add(so)
            ra.append(so)
    return ra


def _ten_dich_trong(doan: str):
    """Tên văn bản đích khi câu không nêu số hiệu ('…của Luật Xây dựng')."""
    m = re.match(rf"\s*({_LOAI_THUONG_RX}[^,;.\n(]{{0,90}}?)"
                 rf"(?=\s+ngày|\s+số|\s*[,;.(\n]|$)", doan, re.IGNORECASE)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else None


def _ds_sau_hai_cham(doan: str, so_hieu_minh=None) -> list:
    """Số hiệu ĐẦU của từng mục trong danh sách "…: a) Nghị định số X …; b) …".

    Danh sách khai tử của nghị định hướng dẫn có khi 10–20 mục dài cả nghìn ký
    tự (Nghị định 145/2020/NĐ-CP khai tử 9 nghị định, NĐ 27/2014 ở mục h) — cửa
    sổ cố định 600 ký tự chỉ đọc được vài mục đầu (05/10/2026). Đọc tới hết
    khoản (đoạn trống, "Điều N." hoặc khoản số kế tiếp), mỗi mục lấy số hiệu
    đầu tiên có tên loại văn bản đứng trước — số hiệu nhắc trong phần mô tả
    của mục ("… sửa đổi Nghị định số Y") không phải chủ ngữ."""
    het = re.search(r"\n\s*\n|\bĐiều\s+\d+[a-z]?\.|(?:^|\s)\d{1,2}\.\s+[A-ZĐ]", doan[:6000])
    ds = doan[:het.start()] if het else doan[:6000]
    ra = []
    for muc in re.split(r";|\n", ds):
        lm = re.search(_LOAI_THUONG_RX, muc, re.IGNORECASE)
        so_m = RE_SO_HIEU.search(muc, lm.end()) if lm else None
        if not so_m or so_m.start() - lm.end() > 150:
            continue
        # "b) Điều 1 Nghị định số 41/2022/NĐ-CP …" — chỉ một phần hết hiệu lực.
        if re.search(r"\b(?:Điều|khoản|điểm|Chương|Mục|Phụ\s+lục)\s+\d", muc[:lm.start()],
                     re.IGNORECASE):
            continue
        so = chuan_hoa_so_hieu(so_m.group(1))
        if so and so != chuan_hoa_so_hieu(so_hieu_minh or "") and so not in ra:
            ra.append(so)
    return ra


# "… của Bộ luật Tố tụng dân sự số 92/2015/QH13 ĐÃ ĐƯỢC SỬA ĐỔI, BỔ SUNG một số
# điều THEO Bộ luật số 45/2019/QH14, Luật số 59/2020/QH14…; Luật Tố tụng hành
# chính số 93/2015/QH13 đã được…" — danh sách sau "đã được sửa đổi … theo" là các
# văn bản TỪNG sửa văn bản đích, không phải văn bản bị sửa lần này. Nhặt cả câu
# thì Luật 85/2025/QH15 (sửa luật tố tụng) thành "sửa Bộ luật Lao động" và "sửa
# Luật Doanh nghiệp": mọi câu BLLĐ/LDN mang ghi chú "đã được sửa đổi bởi Luật
# 85/2025" và văn bản đích bị hạ nhãn hiệu lực (09/12/2026, kiểm qua Javis).
# Bỏ từ cụm bị động tới hết vế (dấu ";") — vế sau là văn bản đích kế tiếp.
_RE_DA_DUOC_SUA = re.compile(
    r"(?:đã\s+)?(?:được|bị)\s+sửa\s+đổi[^;]*", re.IGNORECASE)


def bo_ds_da_sua_truoc(doan: str) -> str:
    """Xoá các vế "đã được sửa đổi, bổ sung … theo <danh sách>" khỏi đoạn."""
    return _RE_DA_DUOC_SUA.sub(" ", doan or "")


def boc_quan_he(text: str, so_hieu_minh=None) -> list:
    """Quan hệ mà VĂN BẢN NÀY tuyên bố với văn bản khác, bóc từ chính lời văn.

    Trả list dict {loai, so_hieu_dich, ten_dich} — so_hieu_dich có thể None
    khi văn bản đích chỉ được nêu tên ("Căn cứ Luật Tổ chức Chính phủ ngày…").
    Ưu tiên quan hệ mạnh: một văn bản vừa bị "thay thế" vừa xuất hiện ở dòng
    "Căn cứ" thì chỉ giữ thay_the.

    Bẫy đã lường: thân văn bản đầy số hiệu DẪN CHIẾU vô hại — chỉ số hiệu
    đứng trong cửa sổ ngay sau cụm động từ ("thay thế", "bãi bỏ", "sửa đổi,
    bổ sung một số điều của…") và có TÊN LOẠI văn bản đứng trước mới được nhặt.
    """
    text = mo_nhan_muc(text or "")
    head = text[:HEAD_CHARS]
    ra, da_co = [], set()

    def them(loai, so_dich=None, ten=None):
        khoa = (so_dich or "") or _fold(ten or "")
        if not khoa or khoa in da_co:
            return
        if so_dich and so_hieu_minh and so_dich == chuan_hoa_so_hieu(so_hieu_minh):
            return
        da_co.add(khoa)
        ra.append({"loai": loai, "so_hieu_dich": so_dich, "ten_dich": ten})

    # --- 1. thay thế / bãi bỏ — điều khoản thi hành, quét CẢ THÂN BÀI ---
    for m in re.finditer(r"thay\s+thế|bãi\s+bỏ", text, re.IGNORECASE):
        loai = "thay_the" if _c(m.group(0)).startswith("thay") else "bai_bo"
        truoc = _c(text[max(0, m.start() - 30):m.start()])
        # CÂU BỊ ĐỘNG — "Nghị định này ĐƯỢC thay thế bởi Nghị định 145/2020":
        # chủ ngữ là CHÍNH văn bản này, văn bản nêu sau là kẻ thay thế. Ghi
        # theo chiều xuôi ở đây là ĐẢO NGƯỢC quan hệ — máy sẽ khai tử đúng
        # văn bản đang còn hiệu lực và giữ văn bản đã chết. Bỏ qua: bản thay
        # thế khi vào kho sẽ tự khai "thay thế X" theo chiều đúng.
        if re.search(r"(được|bị)\s*$", truoc):
            continue
        # "… thay thế / bãi bỏ các văn bản sau: a) …; b) …" — đọc trọn danh sách.
        m_ds = re.match(r"[^.:;\n]{0,120}:", text[m.end():m.end() + 130])
        if m_ds and not re.search(r"\b(?:Điều|khoản|điểm|cụm\s+từ|phù\s+hợp)\b",
                                  m_ds.group(0), re.IGNORECASE):
            for so in _ds_sau_hai_cham(text[m.end() + m_ds.end():], so_hieu_minh):
                them(loai, so_dich=so)
            continue
        cua_so = _cat_cau(text[m.end():m.end() + _CUA_SO])
        dau_so = RE_SO_HIEU.search(cua_so)
        if not dau_so:
            continue
        # CÂU CHƯƠNG TRÌNH, không phải mệnh lệnh: "rà soát … để bãi bỏ, sửa đổi,
        # bổ sung, ban hành văn bản mới PHÙ HỢP VỚI quy định của Bộ luật tố tụng
        # dân sự số 92/2015/QH13" (Nghị quyết 103/2015/QH13) từng được ghi thành
        # "bãi bỏ BLTTDS" và khai tử một bộ luật đang có hiệu lực (05/10/2026).
        if (re.match(r"\s*,\s*(?:sửa\s+đổi|bổ\s+sung|ban\s+hành|thay\s+thế|bãi\s+bỏ)",
                     text[m.end():m.end() + 40], re.IGNORECASE)
                or re.search(r"phù\s+hợp\s+với|ban\s+hành\s+văn\s+bản|văn\s+bản\s+mới|"
                             r"theo\s+quy\s+định\s+của|đề\s+nghị|kiến\s+nghị",
                             cua_so[:dau_so.start()], re.IGNORECASE)):
            continue
        # "bãi bỏ Điều 5 của Nghị định X", "thay thế cụm từ … tại khoản 2 Điều 3
        # Nghị định X" = sửa MỘT PHẦN, không phải khai tử. Soi cả đoạn từ động
        # từ tới số hiệu, không chỉ ngay đầu cửa sổ: mốc Điều/khoản/cụm từ hay
        # đứng giữa câu.
        if re.search(r"\b(Điều|khoản|điểm|cụm\s+từ|Chương|Mục|Phụ\s+lục)\b",
                     cua_so[:dau_so.start()], re.IGNORECASE):
            loai = "sua_doi_bo_sung"
        # CHỐT: phải có tên loại văn bản giữa động từ và số hiệu đầu tiên —
        # "thay thế phương án 05/2019/BC" trong một báo cáo thì bỏ qua.
        if not re.search(_LOAI_THUONG_RX, cua_so[:dau_so.start()], re.IGNORECASE):
            continue
        for so in _so_hieu_trong(cua_so, bo_qua=so_hieu_minh):
            them(loai, so_dich=so)

    # --- 1b. "<Văn bản X số Y> hết hiệu lực kể từ ngày …" — cách điều khoản thi
    # hành của LUẬT khai tử luật cũ (Điều 689 BLDS 2015, Điều 217 LDN 2020, Luật
    # Đất đai 2024…). Trước 05/10/2026 không bóc dạng này: 3.834 văn bản luật có
    # câu đó mà cả kho chỉ 11 văn bản mang nhãn "hết hiệu lực" — Luật Đất đai
    # 2013 vẫn hiện "còn hiệu lực". Chủ ngữ đứng TRƯỚC cụm, lấy số hiệu ĐẦU TIÊN
    # của câu (các luật sửa đổi kể sau "đã được sửa đổi, bổ sung theo…" không
    # chết theo). Danh sách đứng SAU ("… hết hiệu lực: a) Nghị định số …") thì
    # nhặt cả danh sách.
    for m in re.finditer(r"hết\s+hiệu\s+lực(?!\s+(?:một\s+phần|thi\s+hành\s+một\s+phần))",
                         text, re.IGNORECASE):
        dau_cau = max(text.rfind(". ", 0, m.start()), text.rfind("\n", 0, m.start()),
                      text.rfind(";", 0, m.start()), text.rfind(":", 0, m.start()))
        # TRỌN câu (tối đa 1.500 ký tự): danh sách luật sửa đổi "đã được sửa
        # đổi, bổ sung theo Luật số A, Luật số B, …" có khi dài hơn 400 ký tự —
        # cắt ngắn là mất chủ ngữ thật và nhặt nhầm một luật sửa đổi (Luật Đầu
        # tư 2025 từng "thay thế" Luật Bảo vệ môi trường 72/2020/QH14).
        truoc = text[dau_cau + 1:m.start()][-1500:]
        sau = text[m.end():m.end() + 600]
        # "Luật này có hiệu lực từ ngày Nghị quyết số X hết hiệu lực" — X chỉ
        # là mốc thời gian; "không / chưa / vẫn chưa hết hiệu lực" — phủ định.
        if (re.search(r"từ\s+ngày[^,;]{0,160}$", truoc, re.IGNORECASE)
                or re.search(r"(?:không|chưa)\s*$", _c(truoc[-20:]))):
            continue
        # Chủ ngữ = tên loại văn bản ĐẦU TIÊN không phải "<loại> này", có số
        # hiệu theo sát (≤ 150 ký tự) và không có mốc Điều/khoản xen giữa —
        # "Kể từ ngày Thông tư này có hiệu lực, Quyết định số X hết hiệu lực".
        chu_ngu = None
        for lm in re.finditer(_LOAI_THUONG_RX, truoc, re.IGNORECASE):
            if re.match(r"\s+này\b", truoc[lm.end():], re.IGNORECASE):
                continue
            # "… theo Luật số X", "… bởi Nghị định số Y" — văn bản sửa đổi, không
            # phải văn bản hết hiệu lực.
            if re.search(r"\b(?:theo|bởi|tại)\s*$", truoc[max(0, lm.start() - 15):lm.start()],
                         re.IGNORECASE):
                continue
            so_m = RE_SO_HIEU.search(truoc, lm.end())
            if not so_m or so_m.start() - lm.end() > 150:
                continue
            if re.search(r"\b(?:Điều|khoản|điểm|Chương|Mục|Phụ\s+lục)\s+\d",
                         truoc[max(0, lm.start() - 60):so_m.start()], re.IGNORECASE):
                break          # "Điều 5 của Nghị định X hết hiệu lực" — một phần
            chu_ngu = (lm, so_m)
            break
        if chu_ngu:
            lm, so_m = chu_ngu
            them("thay_the", so_dich=chuan_hoa_so_hieu(so_m.group(1)),
                 ten=_ten_dich_trong(truoc[lm.start():]))
            continue
        m_ds = re.match(r"[^.:;\n]{0,120}:", sau)
        if m_ds:
            for so in _ds_sau_hai_cham(text[m.end() + m_ds.end():], so_hieu_minh):
                them("thay_the", so_dich=so)

    # --- 2. sửa đổi, bổ sung — thường nằm ngay TIÊU ĐỀ văn bản sửa đổi ---
    for m in re.finditer(r"sửa\s+đổi,?\s+bổ\s+sung\s+(?:một\s+số\s+điều\s+của\s+)?",
                         head, re.IGNORECASE):
        # "được sửa đổi, bổ sung bởi …" — bị động, xem chú thích ở mục 1.
        if re.search(r"(được|bị)\s*$", _c(head[max(0, m.start() - 30):m.start()])):
            continue
        cua_so = bo_ds_da_sua_truoc(_cat_cau(head[m.end():m.end() + _CUA_SO]))
        # Câu chương trình ("… bãi bỏ, sửa đổi, bổ sung, ban hành văn bản mới phù
        # hợp với quy định của Bộ luật …") — xem chú thích ở mục 1.
        if re.search(r"^\s*,|ban\s+hành\s+văn\s+bản|văn\s+bản\s+mới|phù\s+hợp\s+với|đề\s+nghị",
                     cua_so[:(RE_SO_HIEU.search(cua_so).start() if RE_SO_HIEU.search(cua_so)
                              else len(cua_so))], re.IGNORECASE):
            continue
        cac_so = _so_hieu_trong(cua_so, bo_qua=so_hieu_minh)
        if cac_so:
            if re.search(_LOAI_THUONG_RX, cua_so[:RE_SO_HIEU.search(cua_so).start()],
                         re.IGNORECASE):
                for so in cac_so:
                    them("sua_doi_bo_sung", so_dich=so)
        else:
            ten = _ten_dich_trong(cua_so)
            if ten:
                them("sua_doi_bo_sung", ten=ten)

    # --- 3. quy định chi tiết / hướng dẫn thi hành — trích yếu nghị định/thông tư ---
    for m in re.finditer(r"(?:quy\s+định\s+chi\s+tiết|hướng\s+dẫn)"
                         r"(?:\s+và\s+[\wà-ỹ\s]{0,30}?)?(?:\s+thi\s+hành)?"
                         r"\s+(?:một\s+số\s+điều\s+(?:và\s+[\wà-ỹ\s]{0,40}?)?của\s+)?",
                         head, re.IGNORECASE):
        cua_so = _cat_cau(head[m.end():m.end() + _CUA_SO])
        dau_so = RE_SO_HIEU.search(cua_so)
        if dau_so and re.search(_LOAI_THUONG_RX, cua_so[:dau_so.start()],
                                re.IGNORECASE):
            for so in _so_hieu_trong(cua_so, bo_qua=so_hieu_minh):
                them("huong_dan", so_dich=so)
        else:
            ten = _ten_dich_trong(cua_so)
            if ten:
                them("huong_dan", ten=ten)

    # --- 4. căn cứ — các dòng "Căn cứ …" ở phần mở đầu ---
    for line in head.split("\n"):
        line = line.strip()
        if not re.match(r"Căn\s+cứ\b", line, re.IGNORECASE):
            continue
        cac_so = _so_hieu_trong(line, bo_qua=so_hieu_minh)
        if cac_so:
            for so in cac_so:
                them("can_cu", so_dich=so)
        else:
            ten = _ten_dich_trong(re.sub(r"^Căn\s+cứ\s+", "", line,
                                         flags=re.IGNORECASE))
            if ten:
                them("can_cu", ten=ten)
    return _loc_thu_bac(ra, so_hieu_minh)


def cap_van_ban(so_hieu):
    """Thứ bậc pháp lý suy từ số hiệu: 1 Quốc hội · 2 UBTVQH · 3 Chính phủ /
    Thủ tướng · 4 bộ, ngành · 5 HĐND / UBND · None không rõ (kể cả VBHN)."""
    s = (so_hieu or "").upper()
    if not s or "VBHN" in s:
        return None
    if "UBTVQH" in s:
        return 2
    if re.search(r"/QH\d*$|/NQ-QH|QH\d+$", s):
        return 1
    if re.search(r"NĐ-CP|/CP$|NQ-CP|QĐ-TTG|QĐ-TT$|CT-TTG|/TTG$", s):
        return 3
    if "HĐND" in s or "UBND" in s:
        return 5
    if re.search(r"/TT(?:LT)?-|/QĐ-B|/QĐ-NHNN|/TT-NHNN|/CT-B", s):
        return 4
    return None


def _loc_thu_bac(ra, so_hieu_minh):
    """Bỏ quan hệ thay thế / bãi bỏ KHÔNG THỂ có thật (05/10/2026):
      · văn bản hợp nhất không có hiệu lực bãi bỏ — chú thích của nó trích lại
        điều khoản thi hành của luật khác ("… hết hiệu lực"), nhặt từ đó là
        khai tử nhầm (06/VBHN-VPQH từng "thay thế" Luật Đầu tư 61/2020/QH14);
      · văn bản cấp dưới không khai tử văn bản cấp trên — một quyết định UBND
        từng được ghi "bãi bỏ" Luật Đất đai 31/2024/QH15."""
    minh = (so_hieu_minh or "").upper()
    if "VBHN" in minh:
        return [q for q in ra if q["loai"] not in ("thay_the", "bai_bo")]
    cap_minh = cap_van_ban(minh)
    if not cap_minh:
        return ra
    giu = []
    for q in ra:
        cap_dich = cap_van_ban(q.get("so_hieu_dich"))
        if q["loai"] in ("thay_the", "bai_bo") and cap_dich and cap_dich < cap_minh:
            continue
        giu.append(q)
    return giu


# ---------------------------------------------------------------------------
# Ghi / đọc CSDL — nhận cursor từ bên gọi, module này không mở kết nối
# ---------------------------------------------------------------------------
def ghi_quan_he(cur, so_hieu_nguon: str, ten_nguon: str, quan_he: list):
    """Ghi lại toàn bộ quan hệ TỰ ĐỘNG của một văn bản (xoá bản auto cũ trước).

    Chỉ đụng hàng nguon='auto' — quan hệ admin thêm tay (nguon='manual')
    không bị lượt học lại quét mất.
    """
    so_hieu_nguon = chuan_hoa_so_hieu(so_hieu_nguon)
    if not so_hieu_nguon:
        return 0
    cur.execute("DELETE FROM van_ban_quan_he "
                "WHERE lower(so_hieu_nguon)=lower(%s) AND nguon='auto'",
                (so_hieu_nguon,))
    n = 0
    for q in quan_he or []:
        if q.get("loai") not in LOAI_QUAN_HE:
            continue
        if not (q.get("so_hieu_dich") or q.get("ten_dich")):
            continue
        cur.execute(
            """INSERT INTO van_ban_quan_he
                 (so_hieu_nguon, ten_nguon, loai, so_hieu_dich, ten_dich, nguon)
               SELECT %s,%s,%s,%s,%s,'auto'
                WHERE NOT EXISTS (
                  SELECT 1 FROM van_ban_quan_he
                   WHERE lower(so_hieu_nguon)=lower(%s) AND loai=%s
                     AND lower(coalesce(so_hieu_dich,''))=lower(coalesce(%s,''))
                     AND lower(coalesce(ten_dich,''))=lower(coalesce(%s,'')))""",
            (so_hieu_nguon, ten_nguon, q["loai"], q.get("so_hieu_dich"),
             q.get("ten_dich"), so_hieu_nguon, q["loai"],
             q.get("so_hieu_dich"), q.get("ten_dich")))
        n += cur.rowcount
    return n


def cap_nhat_hieu_luc(cur, so_hieu_dich=None) -> int:
    """Hạ trạng thái hiệu lực theo bảng quan hệ — CHỈ chiều xấu đi, CHỈ khi
    văn bản nguồn (bản thay thế/sửa đổi) đang thật sự nằm trong kho.

    'con_hieu_luc' do người đặt tay không bị đè: máy chỉ đụng 'chua_ro' (và
    nâng 'het_hieu_luc_mot_phan' lên 'het_hieu_luc' khi có bản thay thế hẳn).
    Truyền ``so_hieu_dich`` (list) để chỉ cập nhật đúng các văn bản vừa bị
    nhắc tới; None là quét cả kho (dành cho backfill).
    """
    ds = [chuan_hoa_so_hieu(s).lower() for s in (so_hieu_dich or []) if s] or None
    tong = 0
    cur.execute(
        """UPDATE documents d SET trang_thai_hieu_luc='het_hieu_luc'
            WHERE d.doc_type='law' AND d.so_hieu IS NOT NULL
              AND coalesce(d.trang_thai_hieu_luc,'chua_ro')
                  IN ('chua_ro','het_hieu_luc_mot_phan')
              AND (%s::text[] IS NULL OR lower(d.so_hieu)=ANY(%s))
              AND EXISTS (SELECT 1 FROM van_ban_quan_he q
                            JOIN documents s
                              ON lower(s.so_hieu)=lower(q.so_hieu_nguon)
                             AND s.doc_type='law' AND coalesce(s.active,true)
                             -- Cùng điều kiện với van_ban_moi_hon: một tài liệu
                             -- CHƯA DUYỆT không được quyền khai tử văn bản đang
                             -- phục vụ. Thiếu vế này thì kho đánh dấu "hết hiệu
                             -- lực" mà không kéo nổi bản thay thế vào nguồn.
                             AND s.approved AND s.label_verified
                             -- Văn bản không tự thay thế chính nó (bóc trượt
                             -- so_hieu_minh thì chốt trong boc_quan_he không chạy).
                             AND lower(q.so_hieu_nguon) <> lower(q.so_hieu_dich)
                             -- Bản thay thế CHƯA tới ngày có hiệu lực thì văn bản
                             -- cũ vẫn đang áp dụng (09/12/2026: bộ lấy văn bản mới
                             -- hằng ngày đưa vào kho nghị định ban hành hôm nay, hiệu
                             -- lực sau 45 ngày — trước đây văn bản cũ bị gắn "hết
                             -- hiệu lực" ngay hôm đó). Tới ngày thì
                             -- ap_hieu_luc_den_han() hạ nhãn.
                             AND (s.ngay_hieu_luc IS NULL OR s.ngay_hieu_luc <= current_date)
                           WHERE q.loai IN ('thay_the','bai_bo')
                             AND lower(q.so_hieu_dich)=lower(d.so_hieu))""",
        (ds, ds))
    tong += cur.rowcount
    cur.execute(
        """UPDATE documents d SET trang_thai_hieu_luc='het_hieu_luc_mot_phan'
            WHERE d.doc_type='law' AND d.so_hieu IS NOT NULL
              AND coalesce(d.trang_thai_hieu_luc,'chua_ro')='chua_ro'
              AND (%s::text[] IS NULL OR lower(d.so_hieu)=ANY(%s))
              AND EXISTS (SELECT 1 FROM van_ban_quan_he q
                            JOIN documents s
                              ON lower(s.so_hieu)=lower(q.so_hieu_nguon)
                             AND s.doc_type='law' AND coalesce(s.active,true)
                             -- Cùng điều kiện với van_ban_moi_hon: một tài liệu
                             -- CHƯA DUYỆT không được quyền khai tử văn bản đang
                             -- phục vụ. Thiếu vế này thì kho đánh dấu "hết hiệu
                             -- lực" mà không kéo nổi bản thay thế vào nguồn.
                             AND s.approved AND s.label_verified
                             -- Văn bản không tự thay thế chính nó (bóc trượt
                             -- so_hieu_minh thì chốt trong boc_quan_he không chạy).
                             AND lower(q.so_hieu_nguon) <> lower(q.so_hieu_dich)
                             -- Bản thay thế CHƯA tới ngày có hiệu lực thì văn bản
                             -- cũ vẫn đang áp dụng (09/12/2026: bộ lấy văn bản mới
                             -- hằng ngày đưa vào kho nghị định ban hành hôm nay, hiệu
                             -- lực sau 45 ngày — trước đây văn bản cũ bị gắn "hết
                             -- hiệu lực" ngay hôm đó). Tới ngày thì
                             -- ap_hieu_luc_den_han() hạ nhãn.
                             AND (s.ngay_hieu_luc IS NULL OR s.ngay_hieu_luc <= current_date)
                           WHERE q.loai='sua_doi_bo_sung'
                             AND lower(q.so_hieu_dich)=lower(d.so_hieu))""",
        (ds, ds))
    tong += cur.rowcount
    return tong


def ap_hieu_luc_den_han(cur, so_ngay: int = 7) -> int:
    """Hạ nhãn những văn bản mà bản thay thế / sửa đổi VỪA tới ngày có hiệu lực.

    cap_nhat_hieu_luc bỏ qua bản thay thế chưa có hiệu lực; không ai học lại văn
    bản đúng ngày đó nên phải có lượt định kỳ (bộ lấy văn bản mới gọi mỗi ngày).
    Soi lùi `so_ngay` ngày để một hôm máy chủ tắt không làm sót."""
    cur.execute(
        """SELECT DISTINCT q.so_hieu_dich
             FROM van_ban_quan_he q
             JOIN documents s ON lower(s.so_hieu)=lower(q.so_hieu_nguon)
                  AND s.doc_type='law' AND coalesce(s.active,true)
            WHERE q.loai IN ('thay_the','bai_bo','sua_doi_bo_sung')
              AND q.so_hieu_dich IS NOT NULL
              AND s.ngay_hieu_luc BETWEEN current_date - %s::int AND current_date""",
        (int(so_ngay),))
    dich = [r[0] for r in cur.fetchall() if r[0]]
    n = cap_nhat_hieu_luc(cur, dich) if dich else 0
    # Văn bản tự ghi ngày hết hiệu lực vừa tới ngày (app/sua_dieu.py, 09/12/2026).
    from app import sua_dieu
    cur.execute("SAVEPOINT het_han_tu_ghi")
    try:
        n += sua_dieu.ap_het_han_tu_ghi(cur)
        cur.execute("RELEASE SAVEPOINT het_han_tu_ghi")
    except Exception:  # noqa: BLE001 — cột chưa có (schema chưa chạy): bỏ qua
        cur.execute("ROLLBACK TO SAVEPOINT het_han_tu_ghi")
    return n


def _sau_hoc_sua_dieu(cur, text: str, meta: dict, doc_id=None):
    """Sửa đổi theo Điều + ngày tự hết hạn (app/sua_dieu.py, 09/12/2026).

    Trong SAVEPOINT: đây là phần tăng cường — bảng chưa có (schema chưa chạy)
    hay lời văn lạ làm bộ bóc lỗi thì việc học văn bản vẫn phải xong."""
    from app import sua_dieu   # import muộn: sua_dieu import van_ban
    cur.execute("SAVEPOINT sau_hoc_sua_dieu")
    try:
        # Bản hợp nhất: chú thích "Điều này được sửa đổi theo …" và lời văn của
        # các luật sửa đổi chép lại không phải lệnh sửa của CHÍNH nó.
        dong = []
        if "VBHN" not in (meta["so_hieu"] or "").upper():
            dong = sua_dieu.boc_sua_dieu(text, so_hieu_minh=meta["so_hieu"])
            sua_dieu.ghi_sua_dieu(cur, meta["so_hieu"], ten_day_du(meta), dong)
        if dong:
            sua_dieu.cap_nhat_het_han_theo_sua(cur, {d["so_hieu_goc"] for d in dong})
        if doc_id:
            het = sua_dieu.boc_ngay_het_hieu_luc(text, meta.get("ngay_hieu_luc"))
            # Chính văn bản này cũng có thể đã bị sửa khoản hiệu lực (gia hạn).
            rows = sua_dieu.doc_sua_dieu(cur, [meta["so_hieu"]]) if het else []
            sua_dieu.ghi_ngay_het_hieu_luc(cur, doc_id, sua_dieu.ngay_het_sau_sua(het, rows))
        cur.execute("RELEASE SAVEPOINT sau_hoc_sua_dieu")
    except Exception as e:  # noqa: BLE001 — tăng cường, không chặn việc học
        cur.execute("ROLLBACK TO SAVEPOINT sau_hoc_sua_dieu")
        print(f"[CẢNH BÁO] Không bóc được sửa đổi theo Điều ({meta.get('so_hieu')}): "
              f"{type(e).__name__}: {e}")


def xu_ly_sau_hoc(cur, doc_type: str, text: str, meta: dict, doc_id=None):
    """Việc chung sau khi một văn bản luật vào kho: ghi quan hệ + hạ hiệu lực
    + sửa đổi theo Điều + ngày tự hết hạn (cần ``doc_id``).

    Gọi từ learn_one/ingest_file TRONG cùng transaction ghi documents.
    Trả (số quan hệ ghi, số văn bản bị hạ trạng thái).
    """
    if doc_type != "law" or not (meta or {}).get("so_hieu"):
        return 0, 0
    quan_he = boc_quan_he(text, so_hieu_minh=meta["so_hieu"])
    # Văn bản hợp nhất: tên file mang số VBHN, chữ mang số luật gốc → ghi quan
    # hệ hợp nhất để tra "67/VBHN-VPQH là bản hợp nhất của luật nào".
    goc = meta.get("so_hieu_trong_van_ban")
    if goc and goc != meta["so_hieu"]:
        quan_he.append({"loai": "hop_nhat", "so_hieu_dich": goc, "ten_dich": None})
    n_qh = ghi_quan_he(cur, meta["so_hieu"], ten_day_du(meta), quan_he)
    dich = [q["so_hieu_dich"] for q in quan_he if q.get("so_hieu_dich")]
    n_ha = cap_nhat_hieu_luc(cur, dich) if dich else 0
    # Chiều ngược: văn bản VỪA VÀO KHO có thể chính là văn bản đã bị một bản
    # mới hơn (vào kho trước đó) tuyên thay thế — soi lại chính nó.
    n_ha += cap_nhat_hieu_luc(cur, [meta["so_hieu"]])
    _sau_hoc_sua_dieu(cur, text, meta, doc_id)
    return n_qh, n_ha


# Cột SELECT dùng chung cho hai chiều đọc quan hệ — đổi ở một chỗ.
_QH_COT = """q.id, q.loai, q.nguon, q.ghi_chu, q.so_hieu_nguon, q.ten_nguon,
             q.so_hieu_dich, q.ten_dich,
             d.id, d.title, d.trich_yeu, d.loai_van_ban,
             d.trang_thai_hieu_luc, d.doc_type, d.access_level,
             d.client_id, d.department_id"""


def doc_quan_he(cur, so_hieu: str) -> dict:
    """Quan hệ HAI CHIỀU của một số hiệu, kèm văn bản đối ứng nếu có trong kho.

    ``xuoi``  — văn bản này nói về ai (nó thay thế/sửa đổi/căn cứ văn bản nào).
    ``nguoc`` — ai nói về văn bản này (nó bị ai thay thế/sửa đổi/hướng dẫn).
    Văn bản đối ứng chọn bằng LATERAL (bản duyệt mới nhất) vì một số hiệu có
    thể trùng giữa bản cũ/bản OCR lại. Người gọi TỰ chịu trách nhiệm lọc
    quyền hiển thị (can_open_doc/mask_title) trước khi trả ra ngoài.
    """
    so = chuan_hoa_so_hieu(so_hieu)
    if not so:
        return {"xuoi": [], "nguoc": []}

    def _rows(sql, arg):
        cur.execute(sql, (arg,))
        ra = []
        for r in cur.fetchall():
            ra.append({
                "id": r[0], "loai": r[1], "nguon": r[2], "ghi_chu": r[3],
                "so_hieu_nguon": r[4], "ten_nguon": r[5],
                "so_hieu_dich": r[6], "ten_dich": r[7],
                "doc": None if r[8] is None else {
                    "document_id": r[8], "title": r[9], "trich_yeu": r[10],
                    "loai_van_ban": r[11], "trang_thai_hieu_luc": r[12],
                    "doc_type": r[13], "access_level": r[14],
                    "client_id": r[15], "department_id": r[16]},
            })
        return ra

    lateral = """LEFT JOIN LATERAL (
                   SELECT * FROM documents dd
                    WHERE lower(dd.so_hieu)=lower({khoa})
                      AND coalesce(dd.active,true)
                    ORDER BY dd.approved DESC, dd.id DESC LIMIT 1
                 ) d ON true"""
    xuoi = _rows(
        f"""SELECT {_QH_COT} FROM van_ban_quan_he q
            {lateral.format(khoa='q.so_hieu_dich')}
            WHERE lower(q.so_hieu_nguon)=lower(%s)
            ORDER BY array_position(ARRAY['thay_the','bai_bo','sua_doi_bo_sung',
                     'huong_dan','hop_nhat','can_cu','lien_quan'], q.loai), q.id""",
        so)
    nguoc = _rows(
        f"""SELECT {_QH_COT} FROM van_ban_quan_he q
            {lateral.format(khoa='q.so_hieu_nguon')}
            WHERE lower(q.so_hieu_dich)=lower(%s)
            ORDER BY array_position(ARRAY['thay_the','bai_bo','sua_doi_bo_sung',
                     'huong_dan','hop_nhat','can_cu','lien_quan'], q.loai), q.id""",
        so)
    return {"xuoi": xuoi, "nguoc": nguoc}


def van_ban_moi_hon(cur, so_hieu_list) -> list:
    """Các văn bản TRONG KHO đã thay thế / sửa đổi những số hiệu này.

    Dùng cho bộ tra cứu: nguồn trúng là luật đã chết → kéo bản mới vào prompt.
    Trả [{document_id, title, ten, loai, so_hieu_cu, so_hieu, ngay_ban_hanh,
    ngay_hieu_luc}].
    """
    ds = [chuan_hoa_so_hieu(s).lower() for s in (so_hieu_list or []) if s]
    if not ds:
        return []
    cur.execute(
        """SELECT DISTINCT ON (d.id, q.so_hieu_dich)
                  d.id, d.title, q.ten_nguon, q.loai, q.so_hieu_dich,
                  d.trich_yeu, d.loai_van_ban, d.so_hieu, d.ngay_ban_hanh,
                  d.ngay_hieu_luc
             FROM van_ban_quan_he q
             JOIN documents d ON lower(d.so_hieu)=lower(q.so_hieu_nguon)
                  AND d.doc_type='law' AND coalesce(d.active,true)
                  AND d.approved AND d.label_verified
            WHERE q.loai IN ('thay_the','bai_bo','sua_doi_bo_sung')
              AND lower(q.so_hieu_dich)=ANY(%s)
            ORDER BY d.id, q.so_hieu_dich""",
        (ds,))
    ra = []
    for r in cur.fetchall():
        ten = r[2] or ten_day_du({"loai_van_ban": r[6], "trich_yeu": r[5]},
                                 so_hieu=r[7]) or r[1]
        ra.append({"document_id": r[0], "title": r[1], "ten": ten,
                   "loai": r[3], "so_hieu_cu": chuan_hoa_so_hieu(r[4] or ""),
                   "so_hieu": r[7], "ngay_ban_hanh": r[8], "ngay_hieu_luc": r[9]})
    return ra
