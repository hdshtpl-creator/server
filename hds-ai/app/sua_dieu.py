"""sua_dieu.py — Sửa đổi THEO TỪNG ĐIỀU và ngày văn bản TỰ HẾT HIỆU LỰC.

Quy tắc chủ dự án chốt 09/12/2026:
  * Văn bản trong kho là gốc. Không có văn bản sau thay thế / bãi bỏ / sửa đổi
    thì coi như còn hiệu lực — trừ khi chính nội dung ghi ngày hết hiệu lực.
  * Văn bản sau chỉ sửa vài ý thì ƯU TIÊN NỘI DUNG ĐÃ CẬP NHẬT thay bản gốc.

Ba phần:
1. ``boc_sua_dieu(text, so_hieu_minh)`` — đọc lời văn của văn bản SỬA ĐỔI
   ("Sửa đổi, bổ sung khoản 2 Điều 13 như sau: “…”", "Bãi bỏ Điều 12",
   "Thay thế cụm từ “A” bằng cụm từ “B” tại…") thành từng dòng: văn bản gốc nào,
   Điều/khoản/điểm nào, loại thay đổi, NGUYÊN VĂN nội dung mới.
   KHÔNG dùng model: nội dung mới lấy đúng chữ trong ngoặc kép của văn bản sửa
   đổi — Qwen viết lại điều luật là rủi ro sai chữ không chấp nhận được.
2. ``boc_ngay_het_hieu_luc(text)`` — "Nghị định này có hiệu lực … đến hết ngày
   31/12/2025", "Nghị quyết này hết hiệu lực kể từ ngày …", "… trong thời hạn
   05 năm kể từ ngày …". Trả NGÀY ĐẦU TIÊN văn bản không còn hiệu lực.
3. ``ap_dung_sua_dieu(items, rows, …)`` — hàm thuần chạy lúc trả lời: đoạn
   "Điều N" của văn bản gốc được thay/ghép nội dung đã sửa trước khi vào prompt.

Mọi thứ ở đây là PHẦN TĂNG CƯỜNG: đọc trượt thì văn bản vẫn được dùng như cũ
(kèm cảnh báo "đã được sửa đổi, bổ sung" của tầng trên), không chặn gì.
"""
import re
from datetime import date, timedelta

from app import van_ban

LOAI_SUA = ("sua_dieu", "sua_khoan", "sua_diem",
            "bo_sung_dieu", "bo_sung_khoan", "bo_sung_diem",
            "bai_bo_dieu", "bai_bo_khoan", "bai_bo_diem",
            "thay_cum_tu", "bo_cum_tu")

# Nội dung mới tối đa ghi vào bảng / ghép vào một đoạn — một Điều dài nhất của
# BLDS cỡ 6–7 nghìn ký tự; trần rộng hơn để không cắt cụt nội dung luật.
TRAN_NOI_DUNG = 20000
TRAN_GHEP = 6000

_Q_MO, _Q_DONG = "“", "”"
_RE_NHAN_DOAN = re.compile(r"^[ \t]*\[[^\]\n]{1,400}\][ \t]*$", re.MULTILINE)
_SO = r"\d{1,3}[a-zđ]?"
_CHU = r"[a-zđ]\d?"
_RE_NGAY = re.compile(r"(\d{1,2})\s*(?:tháng|/|-|\.)\s*(\d{1,2})\s*(?:năm|/|-|\.)\s*(\d{4})",
                      re.IGNORECASE)
_LOAI_NAY = (r"(?:Bộ\s+luật|Luật|Pháp\s+lệnh|Nghị\s+định|Nghị\s+quyết|"
             r"Thông\s+tư(?:\s+liên\s+tịch)?|Quyết\s+định|Chỉ\s+thị|Lệnh|Văn\s+bản)\s+này")


# ---------------------------------------------------------------------------
# Tiền xử lý: bỏ nhãn đoạn, che phần trong ngoặc kép
# ---------------------------------------------------------------------------
def lam_sach(text: str) -> str:
    """Toàn văn ghép từ chunks mang dòng nhãn "[Luật … — Điều 1 — phần 2/19]"
    giữa các đoạn — bỏ đi để lời văn liền mạch."""
    text = van_ban.mo_nhan_muc(text or "")
    text = _RE_NHAN_DOAN.sub("", text)
    # Bản trích từ Word mang dấu tiêu đề markdown "## Điều 1." (03/2022/QH15) —
    # không bỏ thì không nhận ra Điều của văn bản sửa đổi, mọi lệnh dồn về
    # văn bản đích đầu tiên.
    text = re.sub(r"(^|\s)#{1,6}[ \t]+", r"\1", text)
    # Dấu cách cứng của bản HTML: "của\xa0Điều 6\xa0như sau" (24/2026/QH16) — mẫu
    # "(?:của|tại)\s+Điều" thì khớp nhưng tách mục theo "\n"/" " thì trượt.
    return text.replace("\xa0", " ").replace(" ", " ").replace(" ", " ")


def che_ngoac_kep(text: str):
    """(khung, ds_nội_dung): mỗi khối “…” (cấp NGOÀI CÙNG) thành ⟦i⟧.

    Nội dung mới trong văn bản sửa đổi chứa đủ thứ trông như lệnh ("Điều 17.",
    "1. Sửa đổi…" của chính văn bản gốc) — phải che đi thì mới tách lệnh đúng.
    Văn bản không dùng ngoặc kép cong mà dùng ngoặc thẳng thì ghép cặp "…".
    """
    text = text or ""
    mo, dong = (_Q_MO, _Q_DONG) if _Q_MO in text else ('"', '"')
    ra, ds, i, n = [], [], 0, len(text)
    while i < n:
        j = text.find(mo, i)
        if j < 0:
            ra.append(text[i:])
            break
        ra.append(text[i:j])
        if mo == dong:
            k = text.find(dong, j + 1)
        else:
            sau, k, p = 1, -1, j + 1
            while p < n:
                if text[p] == mo:
                    sau += 1
                elif text[p] == dong:
                    sau -= 1
                    if sau == 0:
                        k = p
                        break
                p += 1
        if k < 0:                 # ngoặc mở không đóng — để nguyên phần còn lại
            ra.append(text[j:])
            break
        ra.append(f"⟦{len(ds)}⟧")
        ds.append(text[j + 1:k].strip())
        i = k + 1
    return "".join(ra), ds


def _q(khung_doan: str, ds: list) -> str:
    """Đưa nội dung ngoặc kép trở lại một mẩu khung (để in / ghi chú)."""
    return re.sub(r"⟦(\d+)⟧", lambda m: _Q_MO + ds[int(m.group(1))] + _Q_DONG, khung_doan)


def _ngay(s: str):
    m = _RE_NGAY.search(s or "")
    return van_ban._lam_ngay(*m.groups()) if m else None


# ---------------------------------------------------------------------------
# 1. Ngày tự hết hiệu lực
# ---------------------------------------------------------------------------
_SO_CHU = {"một": 1, "hai": 2, "ba": 3, "bốn": 4, "năm": 5, "sáu": 6, "bảy": 7,
           "tám": 8, "chín": 9, "mười": 10}


def _cong_thang(d: date, thang: int) -> date:
    y, m = divmod(d.month - 1 + thang, 12)
    y, m = d.year + y, m + 1
    for ngay in (d.day, 30, 29, 28):
        try:
            return date(y, m, ngay)
        except ValueError:
            continue
    return date(y, m, 28)


def _dau_cau(khung: str, pos: int) -> int:
    return max(khung.rfind(". ", 0, pos), khung.rfind("\n", 0, pos),
               khung.rfind(";", 0, pos), khung.rfind(":", 0, pos)) + 1


def _chu_ngu_toan_van(khung: str, m_start: int) -> bool:
    """Chủ ngữ "<loại> này" phải đứng đầu câu và KHÔNG có mốc Điều/khoản/điểm
    trước nó ("Khoản 3 Điều 5 Nghị định này hết hiệu lực…" chỉ là một phần),
    cũng không đứng sau "từ ngày" ("kể từ ngày Nghị định này có hiệu lực…" là
    mốc bắt đầu, không phải văn bản tự hết hạn)."""
    truoc = khung[_dau_cau(khung, m_start):m_start]
    if re.search(r"\b(?:Điều|khoản|điểm|Chương|Mục|Phụ\s+lục|quy\s+định\s+tại)\b",
                 truoc, re.IGNORECASE):
        return False
    if re.search(r"(?:từ|sau|trước)\s+(?:ngày|khi)\s*$", truoc, re.IGNORECASE):
        return False
    return len(truoc.strip()) <= 40


def boc_ngay_het_hieu_luc(text: str, ngay_hieu_luc=None):
    """Ngày ĐẦU TIÊN văn bản không còn hiệu lực theo chính lời văn của nó.

    "đến hết ngày D" / "đến ngày D" → D + 1; "hết hiệu lực (kể) từ ngày D" → D;
    "trong thời hạn N năm/tháng kể từ ngày D / ngày … này có hiệu lực" → D + N.
    Không thấy, hoặc chỉ MỘT PHẦN văn bản hết hạn → None.
    """
    if isinstance(ngay_hieu_luc, str):      # metadata từ form duyệt là chuỗi ISO
        try:
            ngay_hieu_luc = date.fromisoformat(ngay_hieu_luc[:10])
        except ValueError:
            ngay_hieu_luc = None
    khung, _ds = che_ngoac_kep(lam_sach(text))
    tim = []
    for m in re.finditer(_LOAI_NAY, khung, re.IGNORECASE):
        if not _chu_ngu_toan_van(khung, m.start()):
            continue
        cau = khung[m.end():m.end() + 260]
        het = re.search(r"[.;\n]", cau)
        cau = cau[:het.start()] if het else cau
        # "… thực hiện đến hết ngày D, trừ quy định tại khoản 1 Điều 3 …" (57/VBHN-VPQH):
        # chỉ hết hạn MỘT PHẦN. Bản PDF hay xuống dòng giữa câu nên soi tới dấu . ;
        ca_cau = re.split(r"[.;]", khung[m.end():m.end() + 400], maxsplit=1)[0]
        if re.search(r"\btrừ\s+(?:các\s+)?(?:quy\s+định|trường\s+hợp|Điều|khoản|điểm|nội\s+dung)",
                     ca_cau, re.IGNORECASE):
            continue
        # (b) "… này hết hiệu lực (thi hành) (kể) từ ngày D"
        mb = re.match(r"\s*(?:sẽ\s+)?hết\s+hiệu\s+lực(?:\s+thi\s+hành)?\s+(?:kể\s+)?(?:từ\s+)?ngày\s+(.{6,40})",
                      cau, re.IGNORECASE)
        if mb and _ngay(mb.group(1)):
            tim.append(_ngay(mb.group(1)))
            continue
        # (a) "… này có hiệu lực / được thực hiện / áp dụng … đến (hết) ngày D"
        ma = re.search(r"(?:có\s+hiệu\s+lực|được\s+(?:thực\s+hiện|áp\s+dụng)|áp\s+dụng|thực\s+hiện)"
                       r".{0,160}?đến\s+(?:hết\s+)?ngày\s+(.{6,40})", cau, re.IGNORECASE)
        if ma and _ngay(ma.group(1)):
            tim.append(_ngay(ma.group(1)) + timedelta(days=1))
            continue
        # (c) "… có hiệu lực (thi hành) trong (thời hạn) N năm/tháng kể từ ngày …"
        mc = re.search(r"có\s+hiệu\s+lực.{0,60}?trong\s+(?:thời\s+hạn\s+)?(?:\d+\s*\()?"
                       r"(\d+|một|hai|ba|bốn|năm|sáu|bảy|tám|chín|mười)\)?\s+(năm|tháng)"
                       r"\s+(?:kể\s+)?từ\s+ngày\s*(.{0,60})", cau, re.IGNORECASE)
        if mc:
            so = mc.group(1).lower()
            n = int(so) if so.isdigit() else _SO_CHU.get(so)
            goc = _ngay(mc.group(3)) or (ngay_hieu_luc if re.match(
                r"(?:\S+\s+){0,3}này\s+có\s+hiệu\s+lực|có\s+hiệu\s+lực", mc.group(3) or "",
                re.IGNORECASE) else None)
            if n and goc:
                tim.append(_cong_thang(goc, n * 12 if mc.group(2).lower() == "năm" else n))
    # (d) "Thời gian thực hiện / áp dụng: (Kể) từ ngày <loại> này có hiệu lực (thi
    # hành) đến hết ngày D" — nghị quyết miễn/giảm phí của HĐND (10/2025/NQ-HĐND).
    # Phải đứng ĐẦU câu/khoản: "Mức thu … thời gian thực hiện …" giữa câu là một
    # phần nội dung, không phải hạn của văn bản.
    for m in re.finditer(r"(?:^|\n|(?<=[.;:])\s|\d\.\s)Thời\s+(?:gian|hạn)\s+(?:thực\s+hiện|áp\s+dụng)\s*:?\s*"
                         r"(?:kể\s+)?từ\s+ngày\s+" + _LOAI_NAY + r"\s+có\s+hiệu\s+lực(?:\s+thi\s+hành)?"
                         r"\s+đến\s+(?:hết\s+)?ngày\s+(.{6,40})", khung, re.IGNORECASE):
        d = _ngay(m.group(1))
        if d:
            tim.append(d + timedelta(days=1))
    # Hết hạn TRƯỚC hoặc ĐÚNG ngày có hiệu lực là vô lý — thường OCR đọc sai năm
    # ("đến hết ngày 28/02/2021" của nghị quyết hiệu lực 2025). Không hạ nhãn theo
    # một con số đáng ngờ: thà coi còn hiệu lực (quy tắc chủ dự án 09/12/2026).
    if isinstance(ngay_hieu_luc, date):
        tim = [d for d in tim if d > ngay_hieu_luc]
    return min(tim) if tim else None


# ---------------------------------------------------------------------------
# 2. Bóc lệnh sửa đổi theo Điều
# ---------------------------------------------------------------------------
_RE_DIEU_VB_SUA = re.compile(r"(?:^|\n|(?<=[.:;]\s)|(?<=⟧\.\s)|(?<=⟧\s))Điều\s+(\d{1,3}[a-zđ]?)\s*[.:]\s")
_RE_MUC = re.compile(r"(?:^|(?<=\s))(\d{1,3})\.\s+(?=(?:Sửa|Bổ\s+sung|Bãi\s+bỏ|Thay|Bỏ|Điều|Khoản|"
                     r"Điểm|Tên|Đổi|Sắp\s+xếp|Hủy\s+bỏ|Huỷ\s+bỏ)\b)")
_RE_MUC_CON = re.compile(r"(?:^|(?<=\s))([a-zđ])\)\s+(?=(?:Sửa|Bổ\s+sung|Bãi\s+bỏ|Thay|Bỏ|Điều|"
                         r"Khoản|Điểm|Hủy\s+bỏ|Huỷ\s+bỏ)\b)")
_RE_TEN_VB = re.compile(r"(?:Bộ\s+luật|Luật|Pháp\s+lệnh|Nghị\s+định|Nghị\s+quyết|"
                        r"Thông\s+tư(?:\s+liên\s+tịch)?|Quyết\s+định)\b[^,;:.⟦]{0,120}?"
                        r"số\s+(\d{1,4}\s*/\s*\d{4}\s*/\s*[A-ZĐ][A-ZĐ0-9\-]*)", re.IGNORECASE)


def _fold(s):
    return re.sub(r"\s+", " ", van_ban._fold(s or "")).strip()


def _ds_van_ban_dich(khung_dau: str, so_hieu_minh=None) -> list:
    """[(số hiệu, tên đã fold)] các văn bản được nêu ở phần mở đầu/tiêu đề, bỏ
    danh sách "đã được sửa đổi … theo" (văn bản TỪNG sửa — xem van_ban)."""
    khung_dau = van_ban.bo_ds_da_sua_truoc(khung_dau)
    minh = van_ban.chuan_hoa_so_hieu(so_hieu_minh or "")
    ra = []
    for m in _RE_TEN_VB.finditer(khung_dau):
        so = van_ban.chuan_hoa_so_hieu(m.group(1))
        if so and so != minh and so not in [x[0] for x in ra]:
            ten = re.sub(r"\s+số\s*$", "", m.group(0)[:m.start(1) - m.start()]).strip()
            ra.append((so, _fold(ten)))
    return ra


def _chon_dich(dau_dieu: str, ds_dich: list, so_hieu_minh=None):
    """Văn bản gốc mà MỘT Điều của văn bản sửa đổi nhắm tới."""
    minh = van_ban.chuan_hoa_so_hieu(so_hieu_minh or "")
    for m in van_ban.RE_SO_HIEU.finditer(van_ban.bo_ds_da_sua_truoc(dau_dieu)):
        so = van_ban.chuan_hoa_so_hieu(m.group(1))
        if so and so != minh:
            return so
    ten = _fold(re.sub(r"^.*?(?:bổ\s+sung|sửa\s+đổi|bãi\s+bỏ)\s+(?:một\s+số\s+điều\s+)?(?:của\s+)?",
                       "", dau_dieu, flags=re.IGNORECASE | re.DOTALL))
    ten = re.split(r"\s+(?:nhu sau|nhu sau:)\b|:", ten)[0].strip()
    if ten:
        # "Luật Đầu tư" / "Luật Đầu tư công" / "Luật Đầu tư theo phương thức PPP"
        # cùng một văn bản sửa (03/2022/QH15): khớp ĐÚNG tên trước, rồi tên
        # dài nhất nằm trọn trong câu, cuối cùng mới tới chứa-ngược duy nhất.
        dung = [so for so, t in ds_dich if t and t == ten]
        if len(dung) == 1:
            return dung[0]
        trong = sorted(((len(t), so) for so, t in ds_dich if t and t in ten), reverse=True)
        if trong and (len(trong) == 1 or trong[0][0] > trong[1][0]):
            return trong[0][1]
        hop = [so for so, t in ds_dich if t and ten in t]
        if len(hop) == 1:
            return hop[0]
        # So theo từ: "Luật Doanh nghiệp" ↔ "luat doanh nghiep" (bỏ "số …").
        tu = set(ten.split())
        diem = sorted(((len(tu & set(t.split())), so) for so, t in ds_dich if t), reverse=True)
        if diem and diem[0][0] >= 2 and (len(diem) == 1 or diem[0][0] > diem[1][0]):
            return diem[0][1]
    return ds_dich[0][0] if len(ds_dich) == 1 else None


def _don_vi(t: str, dieu_ngu_canh=None) -> list:
    """'khoản 4 và khoản 5 Điều 16' → [{dieu:16,khoan:4},{dieu:16,khoan:5}].

    Tiếng Việt đặt cấp TRÊN ở cuối ("điểm a và điểm b khoản 2 Điều 5"), nên cấp
    thiếu được điền NGƯỢC từ phần sau; số trần ("các khoản 2, 3") theo cấp của
    phần trước. Cấp Điều vẫn thiếu thì lấy Điều ngữ cảnh (mục cha "… của Điều 17
    như sau: a) Sửa đổi điểm b khoản 2 …")."""
    t = re.split(r"\s+(?:của|tại)\s+(?:" + van_ban._LOAI_THUONG_RX + r")\b", t, flags=re.IGNORECASE)[0]
    phan = [p for p in re.split(r",|;|\s+và\s+|\s+hoặc\s+", t) if p.strip()]
    ra, cap_truoc = [], None
    for p in phan:
        u = {}
        md = re.search(r"\bđiều\s+(" + _SO + r")\b", p, re.IGNORECASE)
        mk = re.search(r"\bkhoản\s+(" + _SO + r")\b", p, re.IGNORECASE)
        mp = re.search(r"\bđiểm\s+(" + _CHU + r")\b", p, re.IGNORECASE)
        if md:
            u["dieu"] = md.group(1).lower()
        if mk:
            u["khoan"] = mk.group(1).lower()
        if mp:
            u["diem"] = mp.group(1).lower()
        if not u:
            mso = re.match(r"\s*(?:các\s+)?(" + _SO + r"|[a-zđ])\s*$", p, re.IGNORECASE)
            if mso and cap_truoc:
                u[cap_truoc] = mso.group(1).lower()
            else:
                continue
        cap_truoc = "diem" if "diem" in u else "khoan" if "khoan" in u else "dieu"
        # "các điều 5, 6" — chữ "điều" thường đứng một mình là cấp Điều
        ra.append(u)
    for cap in ("dieu", "khoan"):
        sau = None
        for u in reversed(ra):
            if u.get(cap):
                sau = u[cap]
            elif sau and (cap == "dieu" or u.get("diem")):
                u[cap] = sau
    nc = {"dieu": dieu_ngu_canh} if isinstance(dieu_ngu_canh, str) else (dieu_ngu_canh or {})
    for u in ra:
        if not u.get("dieu") and nc.get("dieu"):
            u["dieu"] = nc["dieu"]
            # "… một số điểm của khoản 5 Điều 112: a) Sửa đổi điểm a" — khoản ngữ cảnh
            if u.get("diem") and not u.get("khoan") and nc.get("khoan"):
                u["khoan"] = nc["khoan"]
    return [u for u in ra if u.get("dieu")]


def _tach_theo_so(noi_dung: str, ds_so: list, kieu: str):
    """Tách nội dung "4. … 5. …" (hoặc "Điều 30. … Điều 31. …") theo số; None nếu
    không thấy đủ từng số đúng thứ tự."""
    if kieu == "dieu":
        mau = lambda s: rf"(?:^|\s)Điều\s+{re.escape(s)}\.\s"
    elif kieu == "diem":
        mau = lambda s: rf"(?:^|(?<=[\s.;:]))({re.escape(s)})\)\s"
    else:
        mau = lambda s: rf"(?:^|(?<=[\s.;:]))({re.escape(s)})\.\s"
    vi_tri = []
    tu = 0
    for s in ds_so:
        m = re.compile(mau(s), re.IGNORECASE).search(noi_dung, tu)
        if not m:
            return None
        vi_tri.append(m.start())
        tu = m.end()
    vi_tri.append(len(noi_dung))
    return [noi_dung[vi_tri[i]:vi_tri[i + 1]].strip() for i in range(len(ds_so))]


def _dong(loai, u, noi_dung=None, **kw):
    d = {"loai": loai, "dieu": u.get("dieu"), "khoan": u.get("khoan"), "diem": u.get("diem"),
         "sau": None, "noi_dung": (noi_dung or None) and noi_dung[:TRAN_NOI_DUNG],
         "cum_tu_cu": None, "cum_tu_moi": None}
    d.update(kw)
    return d


def _cap(u):
    return "diem" if u.get("diem") else "khoan" if u.get("khoan") else "dieu"


def _boc_menh_de(c: str, ds: list, dieu_nc=None) -> list:
    """Một mệnh đề lệnh (khung, ngoặc kép đã che) → các dòng sửa đổi."""
    ra = []
    c = c.strip()
    # --- thay / bỏ cụm từ (có thể nhiều cặp trong một mệnh đề) ---
    co_cum_tu = False
    for m in re.finditer(r"(?:Thay\s+(?:thế\s+)?)(?:cụm\s+)?từ\s+⟦(\d+)⟧\s+bằng\s+(?:cụm\s+)?từ\s+⟦(\d+)⟧"
                         r"(?P<pv>[^⟦]*?)(?=;\s*thay|;\s*bỏ|$|\.\s)", c, re.IGNORECASE):
        co_cum_tu = True
        for u in _pham_vi_cum_tu(m.group("pv"), dieu_nc):
            ra.append(_dong("thay_cum_tu", u, cum_tu_cu=ds[int(m.group(1))],
                            cum_tu_moi=ds[int(m.group(2))]))
    for m in re.finditer(r"\bBỏ\s+(?:cụm\s+)?từ\s+⟦(\d+)⟧(?P<pv>[^⟦]*?)(?=;|$|\.\s)", c, re.IGNORECASE):
        co_cum_tu = True
        for u in _pham_vi_cum_tu(m.group("pv"), dieu_nc):
            ra.append(_dong("bo_cum_tu", u, cum_tu_cu=ds[int(m.group(1))]))
    if co_cum_tu:
        return ra
    # --- bãi bỏ ---
    mb = re.match(r"(?:Bãi\s+bỏ|Bỏ|Hủy\s+bỏ|Huỷ\s+bỏ)\s+(?P<t>[^⟦]+)$", c, re.IGNORECASE)
    if mb:
        t = re.split(r"\s+(?:kể\s+từ|từ\s+ngày)", mb.group("t"))[0]
        for u in _don_vi(t, dieu_nc):
            ra.append(_dong(f"bai_bo_{_cap(u)}", u))
        return ra
    # --- sửa / bổ sung / thay thế có nội dung trong ngoặc kép ---
    mq = re.search(r"⟦(\d+)⟧", c)
    if not mq:
        return ra
    noi_dung = ds[int(mq.group(1))]
    dau = c[:mq.start()]
    m_bd = re.search(r"(?P<t>(?:(?:điểm|khoản)\s+\S+\s+)*Điều\s+" + _SO + r")\s+(?:được|đã\s+được)\s+"
                     r"(?:sửa\s+đổi(?:,?\s*bổ\s+sung)?|thay\s+thế)", dau, re.IGNORECASE)
    m_cd = re.match(r"\s*(?P<v>Sửa\s+đổi,?\s*bổ\s+sung|Sửa\s+đổi|Bổ\s+sung|Thay\s+thế|Thay)\s+"
                    r"(?P<t>.*?)\s*(?:như\s+sau|bằng(?:\s+nội\s+dung)?|thành)?\s*:?\s*$",
                    dau, re.IGNORECASE | re.DOTALL)
    if m_bd:
        dong_tu, t = "sửa đổi", m_bd.group("t")
    elif m_cd:
        dong_tu, t = m_cd.group("v").lower(), m_cd.group("t")
    else:
        return ra
    if re.match(r"\s*(?:tên|tiêu\s+đề|đoạn|phần|Phụ\s+lục|Chương|Mục|cụm)", t, re.IGNORECASE) \
            and not re.match(r"\s*(?:đoạn|phần)\s+(?:mở\s+)?đầu\s+(?:của\s+)?(?:khoản|điểm|Điều)",
                             t, re.IGNORECASE):
        return ra          # tên Điều/Chương/Phụ lục — không đổi nội dung Điều
    mot_phan = bool(re.match(r"\s*(?:đoạn|phần)", t, re.IGNORECASE))
    if dong_tu.startswith("bổ") and re.search(r"\bvào\s+(?:sau|trước|cuối|đầu)?", t, re.IGNORECASE):
        phan = re.split(r"\s+vào(?:\s+(?:sau|trước|cuối|đầu))?\s+", t, maxsplit=1, flags=re.IGNORECASE)
        moi, moc = phan[0], (phan[1] if len(phan) > 1 else "")
        moc_u = _don_vi(moc, dieu_nc)
        moi_u = _don_vi(moi, None)
        if not moi_u:
            # "Bổ sung khoản 5a" không kèm Điều → lấy Điều từ mốc
            mk = re.search(r"\b(điều|khoản|điểm)\s+(" + _SO + r"|" + _CHU + r")", moi, re.IGNORECASE)
            if not mk:
                return ra
            moi_u = [{{"điều": "dieu", "khoản": "khoan", "điểm": "diem"}[mk.group(1).lower()]:
                      mk.group(2).lower()}]
        u = dict(moi_u[0])
        m0 = moc_u[0] if moc_u else {}
        if not u.get("dieu"):
            u["dieu"] = m0.get("dieu") or _d(dieu_nc)
        if u.get("diem") and not u.get("khoan"):
            u["khoan"] = m0.get("khoan")
        cap = _cap(u)
        sau = m0.get(cap) if m0 else None
        if not u.get("dieu"):
            return ra
        ra.append(_dong(f"bo_sung_{cap}", u, noi_dung, sau=sau))
        return ra
    dv = _don_vi(t, dieu_nc)
    if not dv:
        return ra
    if dong_tu.startswith("bổ") and len(dv) == 1 and _cap(dv[0]) == "dieu" \
            and not re.search(r"\b(?:khoản|điểm)\b", t, re.IGNORECASE):
        # "Bổ sung Điều 30a như sau" — Điều mới; "Bổ sung Điều 17" trùng số Điều
        # cũ thì là sửa cả Điều (văn bản hay viết tắt "Sửa đổi, bổ sung").
        if re.search(r"[a-zđ]$", dv[0]["dieu"]):
            ra.append(_dong("bo_sung_dieu", dv[0], noi_dung,
                            sau=re.sub(r"[a-zđ]+$", "", dv[0]["dieu"])))
        else:
            ra.append(_dong("sua_dieu", dv[0], noi_dung))
        return ra
    if dong_tu.startswith("bổ") and len(dv) == 1:
        # "Bổ sung khoản 5a Điều 8 như sau" (không có "vào sau") — đơn vị mới
        ra.append(_dong(f"bo_sung_{_cap(dv[0])}", dv[0], noi_dung))
        return ra
    if len(dv) == 1:
        cap = _cap(dv[0])
        ra.append(_dong(f"sua_{cap}", dv[0], noi_dung, mot_phan=mot_phan))
        return ra
    cap = _cap(dv[0])
    if all(_cap(u) == cap for u in dv):
        tach = _tach_theo_so(noi_dung, [u[cap] for u in dv], cap)
        if tach:
            for u, nd in zip(dv, tach):
                ra.append(_dong(f"sua_{cap}", u, nd))
            return ra
    # Không tách được: ghi một dòng cho đơn vị đầu, nội dung nguyên khối, gắn
    # cho các đơn vị còn lại dạng "xem cùng" (chỉ ghép, không thay tại chỗ).
    for u in dv:
        ra.append(_dong(f"sua_{_cap(u)}", u, noi_dung, mot_phan=True))
    return ra


def _pham_vi_cum_tu(pv: str, dieu_nc=None) -> list:
    """Phạm vi thay cụm từ: "tại khoản 1 Điều 5", "tại các điều 5, 6 và 7",
    "trong toàn bộ Luật" / không nêu → mọi Điều ('*')."""
    pv = (pv or "").strip()
    if not pv or re.search(r"toàn\s+bộ|tất\s+cả|các\s+(?:điều|văn\s+bản)\s+(?:của|trong)",
                           pv, re.IGNORECASE):
        return [{"dieu": _d(dieu_nc) or "*"}]
    pv = re.sub(r"^\s*(?:ở|tại|trong)\s+(?:các\s+)?", "", pv, flags=re.IGNORECASE)
    dv = _don_vi(pv, dieu_nc)
    return dv or [{"dieu": _d(dieu_nc) or "*"}]


def _tach_muc(khung_khoi: str, re_muc):
    """[(số mục, khung mục)] theo mốc 'N.' / 'a)' (đã che ngoặc kép)."""
    ms = list(re_muc.finditer(khung_khoi))
    if not ms:
        return [(None, khung_khoi)]
    ra = []
    if khung_khoi[:ms[0].start()].strip():
        ra.append((None, khung_khoi[:ms[0].start()]))
    for i, m in enumerate(ms):
        het = ms[i + 1].start() if i + 1 < len(ms) else len(khung_khoi)
        ra.append((m.group(1), khung_khoi[m.end():het]))
    return ra


def _d(nc):
    return nc.get("dieu") if isinstance(nc, dict) else nc


def _dieu_ngu_canh(dau: str):
    """'Sửa đổi, bổ sung một số khoản của Điều 17 như sau:' → {dieu: '17'};
    '… một số điểm của khoản 5 Điều 112 như sau:' → {dieu: '112', khoan: '5'}."""
    m = (re.search(r"(?:của|tại)\s+(?:khoản\s+(" + _SO + r")\s+)?Điều\s+(" + _SO + r")\b",
                   dau, re.IGNORECASE)
         or re.search(r"(?:\bkhoản\s+(" + _SO + r")\s+)?\bĐiều\s+(" + _SO + r")\s+"
                      r"(?:như\s+sau|được\s+sửa)", dau, re.IGNORECASE))
    if not m:
        return None
    nc = {"dieu": m.group(2).lower()}
    if m.group(1):
        nc["khoan"] = m.group(1).lower()
    return nc


def _menh_de(khung_muc: str):
    """Tách một mục thành các mệnh đề lệnh: kết thúc sau ⟦q⟧ hoặc ở ';' / '. '.

    Lệnh thay/bỏ CỤM TỪ có ngoặc kép ở GIỮA câu ("Thay thế cụm từ ⟦a⟧ bằng cụm
    từ ⟦b⟧ tại khoản 1 Điều 5") — chỉ kết thúc ở ngoặc kép có dấu . hoặc ; theo
    ngay sau, không thì mất phạm vi "tại …"."""
    ra, tu = [], 0
    for m in re.finditer(r"⟦\d+⟧\s*[.;,]?|;(?=\s)|\.(?=\s+[A-ZĐ])", khung_muc):
        doan = khung_muc[tu:m.end()]
        if (m.group(0).startswith("⟦")
                and re.match(r"\s*(?:Thay|Bỏ)\b", doan, re.IGNORECASE)
                and re.search(r"\btừ\s*⟦", doan, re.IGNORECASE)
                and not re.search(r"[.;]$", m.group(0))):
            continue
        ra.append(doan.strip().rstrip(".;,").strip())
        tu = m.end()
    if khung_muc[tu:].strip():
        ra.append(khung_muc[tu:].strip().rstrip(".;,"))
    return [c for c in ra if c]


def _hieu_luc_rieng(khung: str) -> list:
    """[(Điều của văn bản sửa, {khoản}|None, ngày)] cho câu "khoản 3 Điều 1 của
    Luật này có hiệu lực (thi hành) từ ngày …" — điều khoản hiệu lực riêng."""
    ra = []
    for m in re.finditer(r"((?:(?:điểm\s+\S+\s+)?(?:các\s+)?khoản\s+[\d,\s và]+?\s+)?Điều\s+(\d+))\s+"
                         r"(?:của\s+)?" + _LOAI_NAY + r"\s+có\s+hiệu\s+lực(?:\s+thi\s+hành)?\s+"
                         r"(?:kể\s+)?từ\s+ngày\s+(.{6,40})", khung, re.IGNORECASE):
        ngay = _ngay(m.group(3))
        if not ngay:
            continue
        ks = None
        mk = re.search(r"khoản\s+([\d,\s và]+)", m.group(1), re.IGNORECASE)
        if mk:
            ks = set(re.findall(r"\d+", mk.group(1)))
        ra.append((m.group(2), ks, ngay))
    return ra


_RE_NHU_SAU_TRAN = re.compile(r"như\s+sau\s*:\s*(?=[^\s⟦])", re.IGNORECASE)
_RE_LENH_DAU = re.compile(r"(?:^|\n)\s*(?:[IVX]+\.|\d{1,3}\.|[a-zđ]\))?\s*(?:Sửa\s+đổi|Bổ\s+sung|Bãi\s+bỏ|"
                          r"Thay\s+thế)\b|như\s+sau\s*:", re.IGNORECASE)


def _bo_ngoac_thieu(khung_muc: str, ds: list) -> str:
    """Văn bản cũ không đặt nội dung mới trong ngoặc kép ("Điều 1. Sửa đổi
    khoản 1 Điều 7 Nghị định số 79/CP … như sau:\nNhà Xuất bản do …" —
    06/1999/NĐ-CP): coi phần sau "như sau:" tới hết mục là nội dung, NẾU lệnh
    nêu đúng một đơn vị và phần sau không chứa lệnh nào khác. Thêm vào ``ds``
    (sửa tại chỗ), trả khung đã thay bằng ⟦i⟧."""
    if "⟦" in khung_muc:
        return khung_muc
    m = _RE_NHU_SAU_TRAN.search(khung_muc)
    if not m:
        return khung_muc
    truoc, sau = khung_muc[:m.start()], khung_muc[m.end():].strip()
    if (len(sau) < 15 or _RE_LENH_DAU.search(sau)
            or not re.search(r"(?:Sửa\s+đổi|Bổ\s+sung)", truoc, re.IGNORECASE)
            or len(_don_vi(truoc)) != 1):
        return khung_muc
    ds.append(sau)
    return truoc + f"như sau: ⟦{len(ds) - 1}⟧"


def boc_sua_dieu(text: str, so_hieu_minh=None) -> list:
    """Các dòng sửa đổi theo Điều mà VĂN BẢN NÀY áp lên văn bản khác.

    Trả list dict: so_hieu_goc, dieu_sua (Điều của văn bản sửa), muc_sua (khoản
    của văn bản sửa), loai, dieu, khoan, diem, sau, noi_dung, cum_tu_cu,
    cum_tu_moi, ngay_hieu_luc (riêng, nếu có), mot_phan.
    """
    khung, ds = che_ngoac_kep(lam_sach(text))
    if not ds and not re.search(r"Bãi\s+bỏ|Bỏ\s+(?:cụm\s+)?từ|như\s+sau\s*:", khung, re.IGNORECASE):
        return []
    ds_dieu = list(_RE_DIEU_VB_SUA.finditer(khung))
    dau_vb = khung[:ds_dieu[0].start()] if ds_dieu else khung[:3000]
    ds_dich = _ds_van_ban_dich(dau_vb, so_hieu_minh)
    hl_rieng = _hieu_luc_rieng(khung)
    ra = []
    khoi = []
    for i, m in enumerate(ds_dieu):
        het = ds_dieu[i + 1].start() if i + 1 < len(ds_dieu) else len(khung)
        khoi.append((m.group(1), khung[m.end():het]))
    if not khoi:
        khoi = [(None, khung)]
    for dieu_sua, noi in khoi:
        muc = _tach_muc(noi, _RE_MUC)
        dau_khoi = muc[0][1] if muc and muc[0][0] is None else ""
        # Điều "Hiệu lực thi hành", "Quy định chuyển tiếp", "Trách nhiệm thi hành"
        # không phải lệnh sửa đổi.
        if re.match(r"\s*(?:Hiệu\s+lực|Điều\s+khoản\s+thi\s+hành|Quy\s+định\s+chuyển\s+tiếp|"
                    r"Trách\s+nhiệm|Tổ\s+chức\s+thực\s+hiện|Phạm\s+vi|Đối\s+tượng)",
                    noi, re.IGNORECASE):
            continue
        so_goc = _chon_dich(dau_khoi[:600] or noi[:300], ds_dich, so_hieu_minh)
        if not so_goc:
            continue
        # "Điều 1. Sửa đổi, bổ sung một số điểm tại khoản 1 Điều 6 của Quy định …
        # như sau: 1. Sửa đổi, bổ sung điểm b …" (22/2024/NQ-HĐND): mục không nêu
        # Điều — lấy từ tiêu đề.
        dieu_nc_khoi = _dieu_ngu_canh(dau_khoi.split("⟦")[0]) if dau_khoi else None
        muc = [(sm, _bo_ngoac_thieu(km, ds)) for sm, km in muc]
        for so_muc, khung_muc in muc:
            dieu_nc = (_dieu_ngu_canh(khung_muc.split("⟦")[0]) or dieu_nc_khoi) if so_muc else None
            con = _tach_muc(khung_muc, _RE_MUC_CON)
            dieu_nc_muc = dieu_nc
            for _so_con, khung_con in con:
                for c in _menh_de(khung_con):
                    # mục cha "Sửa đổi … của Điều 17 như sau:" không có nội dung
                    if not re.search(r"⟦\d+⟧|Bãi\s+bỏ|Bỏ\s|Hủy\s+bỏ|Huỷ\s+bỏ", c, re.IGNORECASE):
                        dieu_nc_muc = _dieu_ngu_canh(c) or dieu_nc_muc
                        continue
                    # Mệnh đề tự nêu số hiệu văn bản khác ("Bãi bỏ khoản 3 Điều 5
                    # Nghị định số 01/2021/NĐ-CP") thì văn bản đó là đích.
                    so_mde = so_goc
                    for msh in van_ban.RE_SO_HIEU.finditer(van_ban.bo_ds_da_sua_truoc(c)):
                        x = van_ban.chuan_hoa_so_hieu(msh.group(1))
                        if x and x != van_ban.chuan_hoa_so_hieu(so_hieu_minh or ""):
                            so_mde = x
                            break
                    for d in _boc_menh_de(c, ds, dieu_nc_muc):
                        d.update(so_hieu_goc=so_mde, dieu_sua=dieu_sua, muc_sua=so_muc,
                                 ngay_hieu_luc=None)
                        d.setdefault("mot_phan", False)
                        for dsua, ks, ngay in hl_rieng:
                            if dsua == dieu_sua and (ks is None or (so_muc and so_muc in ks)):
                                d["ngay_hieu_luc"] = ngay
                        ra.append(d)
    # Khử trùng (văn bản đọc từ chunks có thể lặp phần)
    seen, out = set(), []
    for d in ra:
        k = (d["so_hieu_goc"], d["loai"], d["dieu"], d["khoan"], d["diem"],
             (d["noi_dung"] or "")[:80], d["cum_tu_cu"])
        if k not in seen:
            seen.add(k)
            out.append(d)
    return out


# ---------------------------------------------------------------------------
# 3. Ghi / đọc CSDL
# ---------------------------------------------------------------------------
def ghi_sua_dieu(cur, so_hieu_sua: str, ten_sua: str, dong: list) -> int:
    """Ghi lại toàn bộ dòng TỰ ĐỘNG của một văn bản sửa đổi (xoá bản auto cũ)."""
    so_hieu_sua = van_ban.chuan_hoa_so_hieu(so_hieu_sua or "")
    if not so_hieu_sua:
        return 0
    cur.execute("DELETE FROM van_ban_sua_dieu WHERE lower(so_hieu_sua)=lower(%s) AND nguon='auto'",
                (so_hieu_sua,))
    n = 0
    for d in dong or []:
        if d.get("loai") not in LOAI_SUA or not d.get("dieu") or not d.get("so_hieu_goc"):
            continue
        cur.execute(
            """INSERT INTO van_ban_sua_dieu
                 (so_hieu_goc, so_hieu_sua, ten_sua, dieu_sua, muc_sua, loai, dieu, khoan,
                  diem, sau, noi_dung, cum_tu_cu, cum_tu_moi, mot_phan, ngay_hieu_luc, nguon)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'auto')""",
            (d["so_hieu_goc"], so_hieu_sua, ten_sua, d.get("dieu_sua"), d.get("muc_sua"),
             d["loai"], d["dieu"], d.get("khoan"), d.get("diem"), d.get("sau"),
             d.get("noi_dung"), d.get("cum_tu_cu"), d.get("cum_tu_moi"),
             bool(d.get("mot_phan")), d.get("ngay_hieu_luc")))
        n += 1
    return n


def ghi_ngay_het_hieu_luc(cur, doc_id, ngay) -> int:
    """Ghi ngày tự hết hiệu lực cho MỘT tài liệu (theo id: số hiệu VBHN trùng
    nhau giữa các bộ, ghi theo số hiệu là đè nhầm văn bản khác). Ngày đã qua
    thì hạ nhãn luôn — chủ dự án chốt: nội dung tự ghi ngày hết là căn cứ."""
    if not doc_id:
        return 0
    cur.execute("""UPDATE documents SET ngay_het_hieu_luc=%s,
                          trang_thai_hieu_luc = CASE WHEN %s::date IS NOT NULL
                                                      AND %s::date <= current_date
                                                     THEN 'het_hieu_luc'
                                                     ELSE trang_thai_hieu_luc END
                    WHERE id=%s AND doc_type='law'""", (ngay, ngay, ngay, doc_id))
    return cur.rowcount


def ngay_het_sau_sua(ngay_goc, rows, hom_nay=None):
    """Ngày hết hiệu lực sau khi tính các văn bản SỬA chính khoản hiệu lực
    ("Sửa đổi khoản 2 Điều 10 như sau: “2. Nghị định này có hiệu lực đến hết
    ngày 31/12/2026.”" — gia hạn). Lấy bản sửa có hiệu lực muộn nhất đã tới
    ngày; không có thì giữ ngày gốc. Hàm thuần."""
    hom_nay = hom_nay or date.today()
    ung = []
    for r in rows or []:
        if not (r.get("loai") or "").startswith("sua_") or not r.get("noi_dung"):
            continue
        hl = r.get("hieu_luc") if isinstance(r.get("hieu_luc"), date) else None
        if hl and hl > hom_nay:
            continue
        d = boc_ngay_het_hieu_luc(r["noi_dung"])
        if d:
            ung.append((hl or date.min, str(r.get("ngay_ban_hanh_sua") or ""), d))
    return max(ung)[2] if ung else ngay_goc


def cap_nhat_het_han_theo_sua(cur, so_hieu_goc_list) -> int:
    """Văn bản gốc vừa có văn bản sửa đổi vào kho: tính lại ngày tự hết hạn
    (gia hạn / rút ngắn). Văn bản đang mang nhãn "hết hiệu lực" CHỈ vì quá hạn
    mà nay được gia hạn thì trả về "hết hiệu lực một phần" (đã bị sửa) — trừ khi
    có văn bản thay thế / bãi bỏ thật."""
    rows = doc_sua_dieu(cur, so_hieu_goc_list)
    theo = {}
    for r in rows:
        theo.setdefault((r["so_hieu_goc"] or "").lower(), []).append(r)
    n = 0
    for goc, ds in theo.items():
        moi = ngay_het_sau_sua(None, ds)
        if not moi:
            continue
        cur.execute("""UPDATE documents d SET ngay_het_hieu_luc=%s,
                              trang_thai_hieu_luc = CASE
                                WHEN %s::date <= current_date THEN 'het_hieu_luc'
                                WHEN d.trang_thai_hieu_luc='het_hieu_luc' AND NOT EXISTS (
                                     SELECT 1 FROM van_ban_quan_he q
                                       JOIN documents s ON lower(s.so_hieu)=lower(q.so_hieu_nguon)
                                        AND s.doc_type='law' AND coalesce(s.active,true)
                                        AND s.approved AND s.label_verified
                                      WHERE q.loai IN ('thay_the','bai_bo')
                                        AND lower(q.so_hieu_dich)=lower(d.so_hieu))
                                  THEN 'het_hieu_luc_mot_phan'
                                ELSE d.trang_thai_hieu_luc END
                        WHERE d.doc_type='law' AND lower(d.so_hieu)=%s
                          AND d.so_hieu NOT ILIKE %s
                          AND d.ngay_het_hieu_luc IS DISTINCT FROM %s""",
                    (moi, moi, goc, "%VBHN%", moi))
        n += cur.rowcount
    return n


def ap_het_han_tu_ghi(cur) -> int:
    """Lượt định kỳ: văn bản tới ngày tự hết hiệu lực thì hạ nhãn."""
    cur.execute("""UPDATE documents SET trang_thai_hieu_luc='het_hieu_luc'
                    WHERE doc_type='law' AND ngay_het_hieu_luc IS NOT NULL
                      AND ngay_het_hieu_luc <= current_date
                      AND coalesce(trang_thai_hieu_luc,'') <> 'het_hieu_luc'""")
    return cur.rowcount


_COT_DOC = ("so_hieu_goc", "so_hieu_sua", "ten_sua", "dieu_sua", "muc_sua", "loai", "dieu",
            "khoan", "diem", "sau", "noi_dung", "cum_tu_cu", "cum_tu_moi", "mot_phan",
            "hieu_luc", "ngay_ban_hanh_sua", "title_sua")


def doc_sua_dieu(cur, so_hieu_goc_list) -> list:
    """Các dòng sửa đổi đang áp lên những văn bản gốc này, chỉ từ văn bản sửa
    đổi ĐÃ DUYỆT, còn dùng trong kho (cùng chốt với cap_nhat_hieu_luc)."""
    ds = sorted({van_ban.chuan_hoa_so_hieu(s).lower() for s in so_hieu_goc_list or [] if s})
    if not ds:
        return []
    cur.execute(
        """SELECT s.so_hieu_goc, s.so_hieu_sua, coalesce(s.ten_sua, d.title), s.dieu_sua,
                  s.muc_sua, s.loai, s.dieu, s.khoan, s.diem, s.sau, s.noi_dung,
                  s.cum_tu_cu, s.cum_tu_moi, s.mot_phan,
                  coalesce(s.ngay_hieu_luc, d.ngay_hieu_luc), d.ngay_ban_hanh, d.title
             FROM van_ban_sua_dieu s
             JOIN LATERAL (SELECT x.title, x.ngay_ban_hanh, x.ngay_hieu_luc
                             FROM documents x
                            WHERE lower(x.so_hieu)=lower(s.so_hieu_sua) AND x.doc_type='law'
                              AND coalesce(x.active,true) AND x.approved AND x.label_verified
                            ORDER BY x.id LIMIT 1) d ON true
            WHERE lower(s.so_hieu_goc) = ANY(%s)
            ORDER BY s.id""", (ds,))
    return [dict(zip(_COT_DOC, r)) for r in cur.fetchall()]


# ---------------------------------------------------------------------------
# 4. Áp dụng lúc trả lời (hàm thuần)
# ---------------------------------------------------------------------------
def _upper(ch: str) -> bool:
    return bool(ch) and ch.isalpha() and ch.isupper()


def _vi_tri_muc(text: str, so: str, kieu: str, tu: int = 0, den: int = None):
    """Các vị trí bắt đầu khoản 'so.' / điểm 'so)' trong đoạn (chữ có thể đã bị
    dồn một dòng): phải đứng đầu dòng hoặc ngay sau dấu kết câu."""
    den = len(text) if den is None else den
    dau = re.escape(so) + (r"\.\s+" if kieu == "khoan" else r"\)\s+")
    ra = []
    for m in re.finditer(r"(?:^|\n|(?<=[.:;”]))\s*(" + dau + r")", text[tu:den]):
        s = tu + m.start(1)
        sau = text[tu + m.end():tu + m.end() + 1]
        if kieu == "khoan" and not _upper(sau):
            continue
        ra.append(s)
    return ra


def _ket_muc(text: str, bat_dau: int, so: str, kieu: str, den: int = None) -> int:
    """Điểm kết của khoản/điểm bắt đầu ở `bat_dau`: đầu mục kế tiếp cùng cấp,
    hoặc đầu Điều kế tiếp, hoặc hết đoạn."""
    den = len(text) if den is None else den
    if kieu == "khoan":
        m = re.compile(r"(?:\n|(?<=[.:;”]))\s*(\d{1,3}[a-zđ]?)\.\s+(?=[^\W\d_])").search(
            text, bat_dau + len(so) + 1, den)
        while m and not _upper(text[m.end():m.end() + 1]):
            m = re.compile(r"(?:\n|(?<=[.:;”]))\s*(\d{1,3}[a-zđ]?)\.\s+(?=[^\W\d_])").search(
                text, m.end(), den)
    else:
        m = re.compile(r"(?:\n|(?<=[.:;]))\s*([a-zđ]\d?)\)\s+").search(text, bat_dau + len(so) + 1, den)
    md = re.compile(r"(?:\n|(?<=[.:;”]))\s*Điều\s+\d+[a-zđ]?\.\s").search(text, bat_dau + 1, den)
    ket = [x.start(1) if x is m else x.start() for x in (m, md) if x]
    return min(ket) if ket else den


def _thay_tai_cho(content: str, r: dict, nhan: str):
    """Thay khoản/điểm ngay trong đoạn. Trả nội dung mới hoặc None nếu không
    chắc chắn (không thấy đúng MỘT vị trí, hoặc nội dung mới không mở bằng số
    khoản/điểm) — khi đó tầng trên ghép kèm thay vì thay."""
    loai, khoan, diem = r["loai"], r.get("khoan"), r.get("diem")
    if r.get("mot_phan"):
        return None
    vk = _vi_tri_muc(content, khoan, "khoan") if khoan else []
    if len(vk) != 1:
        return None
    k0 = vk[0]
    k1 = _ket_muc(content, k0, khoan, "khoan")
    s0, s1 = k0, k1
    if loai.endswith("_diem"):
        vd = _vi_tri_muc(content, diem, "diem", k0, k1)
        if len(vd) != 1:
            return None
        s0 = vd[0]
        s1 = _ket_muc(content, s0, diem, "diem", k1)
    if loai.startswith("bai_bo"):
        moi = f"({'Điểm ' + diem + ' khoản ' + khoan if diem else 'Khoản ' + khoan} đã bị bãi bỏ — {nhan}) "
    else:
        nd = (r.get("noi_dung") or "").strip()
        dau_so = f"{diem})" if loai.endswith("_diem") else f"{khoan}."
        if not nd.startswith(dau_so):
            return None
        moi = nd + f" [Đã sửa đổi — {nhan}] "
    sep = "\n" if (s0 > 0 and content[s0 - 1] == "\n") or "\n" in content[s1:s1 + 2] else " "
    return content[:s0] + moi.rstrip() + sep + content[s1:].lstrip()


def _nhan(r: dict) -> str:
    ten = r.get("ten_sua") or r.get("so_hieu_sua")
    hl = r.get("hieu_luc")
    return f"{ten}" + (f", hiệu lực từ {hl.strftime('%d/%m/%Y')}" if isinstance(hl, date) else "")


def _vi_tri_dv(r: dict) -> str:
    p = []
    if r.get("diem"):
        p.append(f"điểm {r['diem']}")
    if r.get("khoan"):
        p.append(f"khoản {r['khoan']}")
    p.append(f"Điều {r['dieu']}")
    return " ".join(p)


def _cat(s: str, n: int = TRAN_GHEP) -> str:
    s = (s or "").strip()
    return s if len(s) <= n else s[:n].rstrip() + "…"


def dieu_cua_doan(c: dict):
    m = re.match(r"dieu:(\d{1,3}[a-zđ]?)\b", c.get("source_locator") or "", re.IGNORECASE)
    return m.group(1).lower() if m else None


def _lien_quan(r: dict, dieu: str) -> bool:
    if r["loai"] in ("thay_cum_tu", "bo_cum_tu"):
        return (r.get("dieu") or "*") in ("*", dieu)
    if r["loai"] == "bo_sung_dieu":
        return (r.get("sau") or "").lower() == dieu
    return (r.get("dieu") or "").lower() == dieu


def ap_dung_sua_dieu(items, rows, hom_nay=None, da_gom=None, goc_da_doi_chieu=None,
                     so_hieu_goc=None):
    """Áp nội dung sửa đổi lên các đoạn "Điều N" của văn bản gốc. Hàm thuần.

    - ``rows``: kết quả doc_sua_dieu.
    - ``da_gom``: tập (document_id, số hiệu văn bản sửa — chữ thường) mà CHÍNH
      tài liệu đó đã nhắc tới văn bản sửa (bản hợp nhất đã gộp sẵn nội dung) →
      không áp lại.
    - ``goc_da_doi_chieu``: các số hiệu gốc mà MỌI văn bản sửa đổi trong kho đều
      đã bóc được dòng — Điều không có dòng nào thì chắc chắn không bị sửa.
    - ``so_hieu_goc``: hàm(c) → số hiệu gốc chữ thường (bản hợp nhất → luật gốc).

    Trả (items mới, thống kê). Đoạn được đánh dấu: cap_nhat_sua_doi (list),
    sap_sua_doi (list), dieu_bi_bai_bo, dieu_khong_bi_sua.
    """
    hom_nay = hom_nay or date.today()
    da_gom = da_gom or set()
    goc_da_doi_chieu = {s.lower() for s in (goc_da_doi_chieu or ())}
    so_hieu_goc = so_hieu_goc or (lambda c: van_ban.chuan_hoa_so_hieu(c.get("so_hieu") or "").lower())
    theo_goc = {}
    for r in rows or []:
        theo_goc.setdefault((r.get("so_hieu_goc") or "").lower(), []).append(r)
    tk = {"doan_cap_nhat": 0, "doan_sap_sua": 0, "doan_bo_trung": 0}
    da_thay_ca_dieu = set()
    ra = []
    for c in items or []:
        dieu = dieu_cua_doan(c) if c.get("doc_type") == "law" else None
        if not dieu:
            ra.append(c)
            continue
        goc = so_hieu_goc(c)
        lq = [r for r in theo_goc.get(goc, []) if _lien_quan(r, dieu)]
        nbh = c.get("ngay_ban_hanh")
        lq = [r for r in lq
              if (c.get("document_id"), (r.get("so_hieu_sua") or "").lower()) not in da_gom
              and not (isinstance(nbh, date) and isinstance(r.get("ngay_ban_hanh_sua"), date)
                       and nbh >= r["ngay_ban_hanh_sua"])]
        if not lq:
            if goc in goc_da_doi_chieu:
                c = {**c, "dieu_khong_bi_sua": True}
            ra.append(c)
            continue
        khoa_dieu = (c.get("document_id"), dieu)
        if khoa_dieu in da_thay_ca_dieu:
            tk["doan_bo_trung"] += 1      # phần sau của một Điều đã thay trọn
            continue

        def _hl(r):
            return r.get("hieu_luc") if isinstance(r.get("hieu_luc"), date) else date.min
        hien = sorted([r for r in lq if _hl(r) <= hom_nay], key=lambda r: (_hl(r), str(r.get("ngay_ban_hanh_sua") or "")))
        sap = [r for r in lq if _hl(r) > hom_nay]
        content = c.get("content") or ""
        nhan_dong = content.split("\n", 1)[0] if content.startswith("[") else ""
        ghep, cap_nhat, thay_ca = [], [], False
        for r in hien:
            nhan = _nhan(r)
            loai = r["loai"]
            if loai == "sua_dieu" and r.get("noi_dung"):
                content = (nhan_dong + "\n" if nhan_dong else "") + _cat(r["noi_dung"], TRAN_NOI_DUNG) \
                    + f"\n[Điều {dieu} đã được sửa đổi toàn bộ — {nhan}]"
                thay_ca, ghep = True, []      # nội dung cũ (và ghép cũ) hết giá trị
            elif loai == "bai_bo_dieu":
                content = (nhan_dong + "\n" if nhan_dong else "") + \
                    f"Điều {dieu} ĐÃ BỊ BÃI BỎ — {nhan}. Không còn là căn cứ hiện hành."
                thay_ca, ghep = True, []
                c = {**c, "dieu_bi_bai_bo": True}
            elif loai in ("thay_cum_tu", "bo_cum_tu"):
                cu = r.get("cum_tu_cu") or ""
                if not cu or cu not in content:
                    continue
                moi = (r.get("cum_tu_moi") or "") if loai == "thay_cum_tu" else ""
                content = content.replace(cu, moi)
                ghep.append(f"cụm từ “{cu}” " + (f"được thay bằng “{moi}”" if moi else "được bỏ")
                            + f" — {nhan}")
            elif loai.startswith(("sua_", "bai_bo_")):
                moi = _thay_tai_cho(content, r, nhan)
                if moi is not None:
                    content = moi
                elif loai.startswith("bai_bo"):
                    ghep.append(f"{_vi_tri_dv(r)} đã bị bãi bỏ — {nhan}")
                else:
                    ghep.append(f"{_vi_tri_dv(r)} được sửa đổi, bổ sung — {nhan}: "
                                f"“{_cat(r.get('noi_dung'))}”")
            elif loai.startswith("bo_sung_"):
                vi_tri = (f"Điều {r['dieu']} (mới, sau Điều {r.get('sau')})" if loai == "bo_sung_dieu"
                          else f"{_vi_tri_dv(r)}" + (f" (mới, sau {'điểm' if r.get('diem') else 'khoản'} "
                                                     f"{r['sau']})" if r.get("sau") else " (mới)"))
                ghep.append(f"Bổ sung {vi_tri} — {nhan}: “{_cat(r.get('noi_dung'))}”")
            else:
                continue
            cap_nhat.append(nhan)
        for r in sap:
            ghep.append(f"SẮP THAY ĐỔI (chưa áp dụng): {_vi_tri_dv(r)} — {r['loai'].replace('_', ' ')} "
                        f"theo {_nhan(r)}"
                        + (f": “{_cat(r.get('noi_dung'), 1500)}”" if r.get("noi_dung") else ""))
        if ghep:
            content = content.rstrip() + "\n⟶ CẬP NHẬT SỬA ĐỔI:\n" + "\n".join(f"- {g}" for g in ghep)
        if thay_ca:
            da_thay_ca_dieu.add(khoa_dieu)
        moi_c = {**c, "content": content}
        if cap_nhat:
            moi_c["cap_nhat_sua_doi"] = list(dict.fromkeys(cap_nhat))
            tk["doan_cap_nhat"] += 1
        if sap:
            moi_c["sap_sua_doi"] = list(dict.fromkeys(_nhan(r) for r in sap))
            tk["doan_sap_sua"] += 1
        if not cap_nhat and not sap and goc in goc_da_doi_chieu:
            moi_c["dieu_khong_bi_sua"] = True
        ra.append(moi_c)
    return ra, tk
