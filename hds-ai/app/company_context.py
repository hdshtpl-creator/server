"""
company_context.py — Cho bot đọc DỮ LIỆU VẬN HÀNH của công ty, không chỉ tài liệu.

Trước đây bộ hỏi đáp chỉ tìm vector trong các đoạn văn bản tài liệu, nên câu
hỏi kiểu "khách SUNGROUP đang có mấy vụ, hạn gần nhất ngày nào" không trả lời
được: dữ liệu đó nằm ở bảng clients/matters/client_profiles, không nằm trong
bất kỳ tài liệu nào để mà tìm.

Module này nhận ra câu hỏi đang nói về khách/vụ việc nào, rút dữ liệu có cấu
trúc bằng SQL, rồi trả về một khối văn bản để ghép vào prompt.

PHÂN QUYỀN — đọc kỹ trước khi sửa:
  Bảng clients/matters/client_profiles KHÔNG có Row-Level Security (chỉ chunks
  và documents có). Vì vậy MỌI truy vấn ở đây phải TỰ lọc theo phòng ban của
  người hỏi, giống cách /clients làm. Không được dựa vào RLS ở đây.

  Kênh portal (khách tự hỏi) chỉ thấy đúng khách đang đăng nhập, và KHÔNG BAO
  GIỜ thấy ghi chú nội bộ trong hồ sơ 360° (lịch sử, vấn đề, cảnh báo thời
  hiệu, gợi ý chiến lược) — đó là nhận định nội bộ của HDS, không phải thông
  tin để đưa cho khách.
"""
import logging
import re
import threading
import time
from datetime import date

from app import db, van_ban

log = logging.getLogger("hds.company_context")

# Chính sách 20/08/2026 (chủ dự án): BOT KHÔNG BỊ GIỚI HẠN — 0 nghĩa là KHÔNG
# CẮT / KHÔNG CHẶN SỐ LƯỢNG. Mọi chỗ dùng vẫn hiểu 0 = vô hạn.
#
# 11/11/2026 đặt lại số dương (rà soát E5): kho đã lớn hơn hẳn lúc ra chính
# sách — 333 khách × 6–8 truy vấn cho câu "liệt kê khách kèm dịch vụ", khối
# nhân sự ~290 nghìn ký tự rồi bị bộ co cửa sổ cắt còn 40%; qua nhánh API
# ngoài không có num_ctx làm trần nên đó là tiền thật. Giữ đúng tinh thần
# "nạp TRỌN 20/08" ở chỗ nó có ích: DANH MỤC (tên khách, tên giấy tờ, tổng số
# vụ) vẫn liệt kê đủ, chỉ phần NỘI DUNG chi tiết bị cắt — và cắt thì tự khai.
MAX_CLIENTS = 8           # khách nêu đích danh; hơn nữa thì ghi chú tên khách chưa nạp
MAX_MATTERS = 30          # vụ gần/gấp nhất; dòng đầu vẫn ghi TỔNG số vụ thật
MAX_NOTE_CHARS = 2000     # mỗi ghi chú 360°
MAX_SUMMARY_CHARS = 12000  # file tổng hợp khách, chia đều cho số khách trong câu
MAX_FINANCE_CHARS = 6000  # công nợ (vẫn cần quyền tài chính)
MAX_WORK_CHARS = 12000    # hợp đồng/công việc của khách, chia đều như trên
MAX_HR_CHARS = 30000      # nội dung hồ sơ nhân sự; danh mục giấy tờ vẫn in đủ

# Mã vụ việc theo quy ước [M-2026-001]
RE_MATTER_CODE = re.compile(r"\b([A-Z]{1,3}-\d{4}-\d{1,4})\b", re.I)

# Từ chung trong tên doanh nghiệp — bỏ đi thì còn lại phần nhận dạng được.
# Nếu không bỏ, câu hỏi nào có chữ "công ty" cũng khớp mọi khách.
ENTITY_STOPWORDS = {
    "cong", "ty", "cp", "co", "phan", "tnhh", "mtv", "tap", "doan", "chi",
    "nhanh", "doanh", "nghiep", "trach", "nhiem", "huu", "han", "hop", "danh",
    "viet", "nam", "quoc", "te", "dau", "tu", "thuong", "mai", "dich", "vu",
    "san", "xuat", "xay", "dung", "phat", "trien", "group", "holdings",
}


def _fold(s: str) -> str:
    """Bỏ dấu tiếng Việt, hạ chữ thường, gộp khoảng trắng.

    Phần bỏ dấu dùng chung van_ban._fold; riêng ở đây còn GỘP khoảng trắng và
    dấu '_' thành một dấu cách — mọi phép so cụm từ bên dưới ("bao nhieu
    khach"…) dựa vào điều đó, nên không thay thẳng bằng van_ban._fold."""
    return re.sub(r"[\s_]+", " ", van_ban._fold(s)).strip()


def _name_tokens(name: str) -> set[str]:
    """Phần riêng của tên khách: bỏ các từ chung về loại hình doanh nghiệp.

    'Công ty CP Vinapharma' → {'vinapharma'}; 'Công ty Thành Đạt' → {'thanh','dat'}.
    KHÔNG lọc theo độ dài ở đây — 'dat' ngắn nhưng là một nửa danh tính của
    khách, bỏ nó đi thì điều kiện khớp bên dưới bị lỏng ra.
    """
    return {t for t in _fold(name).split()
            if len(t) >= 2 and t not in ENTITY_STOPWORDS}


def _name_mentioned(name: str, q_folded: str, q_tokens: set[str]) -> bool:
    """Tên khách có thật sự được nhắc trong câu hỏi hay không.

    Nhận nhầm khách còn tệ hơn không nhận ra: bot sẽ trả lời chắc nịch bằng số
    liệu của người khác. Nên luật ở đây cố tình chặt:

      · nhiều từ riêng  → phải có ĐỦ tất cả. 'Thành Đạt' cần cả 'thanh' và
        'dat', nhờ vậy câu 'thủ tục thành lập doanh nghiệp' không khớp.
      · một từ riêng    → từ đó phải dài từ 4 ký tự. Tên một chữ ngắn kiểu
        'Công ty Hoa' quá dễ trùng từ thông thường, bỏ qua cho an toàn.
      · không từ nào riêng ('Công ty Đầu tư Việt Nam') → phải viết đủ tên.

    Trường hợp bị bỏ sót thì gọi khách bằng mã là chắc chắn nhất.
    """
    return _khop_ten(_name_tokens(name), _fold(name), q_folded, q_tokens)


def _khop_ten(toks, folded, q_folded, q_tokens) -> bool:
    """Lõi của _name_mentioned trên tên ĐÃ bỏ dấu sẵn (đệm danh mục khách)."""
    if len(toks) == 1:
        only = next(iter(toks))
        return len(only) >= 4 and only in q_tokens
    if toks:
        return toks <= q_tokens
    return len(folded) >= 8 and folded in q_folded


def _cut(text, limit=MAX_NOTE_CHARS):
    text = (text or "").strip()
    if not limit or limit <= 0 or len(text) <= limit:   # 0 = không cắt (20/08/2026)
        return text
    return text[:limit].rstrip() + "…"


def _deadline_note(d):
    """Diễn giải hạn thành ngôn ngữ có mức độ gấp — mầm của engine cảnh báo."""
    if not d:
        return "chưa đặt hạn"
    left = (d - date.today()).days
    if left < 0:
        return f"hạn {d}, ĐÃ QUÁ HẠN {abs(left)} ngày"
    if left == 0:
        return f"hạn {d}, HẾT HẠN HÔM NAY"
    if left <= 7:
        return f"hạn {d}, còn {left} ngày — GẤP"
    if left <= 30:
        return f"hạn {d}, còn {left} ngày"
    return f"hạn {d}"


STATUS_VN = {
    "tiep_nhan": "mới tiếp nhận", "dang_xu_ly": "đang xử lý",
    "tam_dung": "tạm dừng", "hoan_thanh": "hoàn thành",
}

# Nhãn cảnh báo, khai một chỗ để api.py và prompt dùng chung, không lệch chữ.
ALERT_KIND_VN = {
    "qua_han": "ĐÃ QUÁ HẠN",
    "den_han_gap": "sắp hết hạn trong 7 ngày",
    "den_han_gan": "đến hạn trong 30 ngày",
    "thieu_han": "đang xử lý nhưng chưa đặt hạn",
    "treo_lau": "treo quá 60 ngày không có tài liệu mới",
}

# Câu hỏi chứa các từ này là đang hỏi về tiến độ/hạn chót nói chung, kể cả khi
# không nhắc tên khách nào — lúc đó phải đưa cảnh báo toàn phạm vi người hỏi.
#
# KHÔNG đưa "thoi hieu" trần vào đây: "thời hiệu" trước hết là một khái niệm
# LUẬT. Câu "thời hiệu khởi kiện tranh chấp đất là bao lâu" (câu tra luật kinh
# điển, chính là câu demo trong deploy/README.md) từng bị nuốt vào nhánh cảnh
# báo và trả về bảng deadline nội bộ thay vì tra Bộ luật Dân sự. Chỉ giữ các
# cụm "thời hiệu" đã gắn rõ với việc RÀ VỤ VIỆC.
ALERT_WORDS = {
    "qua han", "quan han", "sap den han", "den han", "han chot", "deadline",
    "canh bao", "tre han", "cham tien do", "sap het han",
    "vu nao gap", "viec gap", "treo lau", "ton dong", "sap toi han",
    "sap het thoi hieu", "canh bao thoi hieu", "thoi hieu vu viec",
    "thoi hieu cac vu", "ra soat thoi hieu", "kiem tra thoi hieu",
}

# Câu hỏi đếm/liệt kê khách nói chung ("có bao nhiêu công ty", "danh sách khách")
# — không nhắc tên khách cụ thể nên phần nhận diện khách không bắt được, nhưng
# đây là câu một thư ký phải trả lời được.
ROSTER_WORDS = {
    "bao nhieu khach", "bao nhieu cong ty", "bao nhieu cty", "bao nhieu doanh nghiep",
    "may khach", "may cong ty", "may cty", "tong so khach", "so luong khach",
    "danh sach khach", "danh sach cong ty", "co nhung khach nao", "nhung khach nao",
    "liet ke khach", "cac khach hang", "khach hang nao",
    # "HỒ SƠ KHÁCH" cũng là cách gọi danh mục khách trong hãng luật. Ngày
    # 19/08/2026 câu "đang có bao nhiêu hồ sơ khách" trượt hết mọi nhánh vì
    # ROSTER chỉ có cụm "bao nhieu khach" đứng SÁT nhau — chữ "hồ sơ" chen vào
    # giữa là trượt; bot rơi xuống RAG, vớ vài đoạn 45% rồi bịa "0 hồ sơ khách"
    # trong khi CSDL có khách thật. Substring match nên các cụm dưới tự cover
    # cả biến thể "... hồ sơ khách hàng".
    # Mọi cụm đều PHẢI chứa "khach": bản đầu có "bao nhieu bo ho so" trần và
    # nuốt luôn câu "mấy bộ hồ sơ NHÂN SỰ" khỏi luồng nhân sự (test
    # test_hr_dossier_count_stays_staff bắt được ngay). "Bộ hồ sơ" không nói
    # rõ của ai thì thà để RAG tra tài liệu còn hơn đoán nhầm loại.
    "bao nhieu ho so khach", "may ho so khach", "so luong ho so khach",
    "tong so ho so khach", "danh sach ho so khach", "liet ke ho so khach",
    "co nhung ho so khach nao", "bao nhieu bo ho so khach", "may bo ho so khach",
}

# Câu hỏi ĐẾM / LIỆT KÊ chính KHO TÀI LIỆU ("HDS có mấy tài liệu bản án",
# "kho có bao nhiêu văn bản luật"). Đây là câu metadata về kho — phải đếm bằng
# SQL trên bảng documents, không để model đoán từ vài đoạn tìm được rồi trả
# lời "không thấy" trong khi câu hỏi là về SỐ LƯỢNG.
INVENTORY_TYPE_WORDS = {
    "ban an": "ban_an", "an le": "an_le",
    "van ban luat": "law", "van ban phap luat": "law",
    "hop dong mau": "mau_hd", "mau hop dong": "mau_hd",
    "thu mau": "thu_mau", "quy trinh": "quy_trinh",
    "nhan hieu": "nhan_hieu", "thu tu van": "advisory",
    # Đếm TÀI LIỆU hồ sơ khách ("kho có mấy tài liệu hồ sơ khách hàng") nêu
    # được đích danh con số loại này. Câu "bao nhiêu hồ sơ khách" KHÔNG rơi
    # vào đây: ROSTER_WORDS bắt trước trong infer_intent — đếm khách, không
    # đếm file.
    "ho so khach": "ho_so_kh",
}

# ---------------------------------------------------------------
# ĐỊNH TUYẾN THƯ MỤC: câu hỏi đang nhắm vào NGĂN NÀO của cây kho tài liệu?
#
# Cây thư mục (CAU_TRUC_KHO.md) chính là bản đồ tri thức của HDS: mỗi nhóm
# thư mục là một loại tài liệu (doc_type). Câu "án lệ về vay tài sản" phải đi
# tìm trong ngăn 2 (BẢN ÁN – ÁN LỆ), không phải để vector so toàn kho rồi vớ
# điều lệ của một khách nào đó chỉ vì cùng nhắc chữ "tài sản".
#
# Nguyên tắc chọn cụm — rút từ các lỗi đã gặp (xem STAFF_WORDS, ALERT_WORDS):
#   · chỉ nhận cụm ĐẶC TRƯNG cho đúng một ngăn; từ đa nghĩa ("hợp đồng",
#     "quyết định") KHÔNG đứng một mình — mơ hồ thì trả [] và tìm toàn kho
#     như cũ, đoán sai ngăn tệ hơn không đoán;
#   · một câu có thể chạm nhiều ngăn ("quy trình đăng ký nhãn hiệu" → quy
#     trình + nhãn hiệu) — trả đủ, retrieval lọc theo cả hai;
#   · lớp này chỉ THU HẸP PHẠM VI TÌM, không trả lời — rag.prepare sẽ tự mở
#     lại toàn kho nếu trong ngăn không có gì đủ liên quan, nên nhận nhầm
#     một cụm không làm mất câu trả lời, chỉ tốn một lượt tìm.
# ---------------------------------------------------------------
DOC_SCOPE_WORDS = {
    # Ngăn 1 — VĂN BẢN PHÁP LUẬT. "thoi hieu" nằm đây vì thời hiệu trước hết
    # là khái niệm luật; câu rà HẠN VỤ VIỆC đã có cụm riêng bên ALERT_WORDS
    # ("sap het thoi hieu"…) và được structured_answer bắt trước từ lâu.
    "van ban phap luat": ("law",), "van ban luat": ("law",),
    "bo luat": ("law",), "nghi dinh": ("law",), "thong tu": ("law",),
    "nghi quyet": ("law",), "van ban hop nhat": ("law",),
    "theo luat": ("law",), "luat quy dinh": ("law",),
    "phap luat quy dinh": ("law",), "quy dinh cua phap luat": ("law",),
    "theo quy dinh cua luat": ("law",), "dieu luat": ("law",),
    "can cu phap ly": ("law",), "che tai": ("law",),
    "muc phat": ("law",), "xu phat": ("law",), "thoi hieu": ("law",),
    # Ngăn 2 — BẢN ÁN – ÁN LỆ: hai loại ở chung một ngăn, hỏi loại này thường
    # muốn thấy cả loại kia nên trả cả cặp.
    "ban an": ("ban_an", "an_le"), "an le": ("an_le", "ban_an"),
    "phan quyet": ("ban_an", "an_le"), "tien le": ("an_le", "ban_an"),
    "duong loi xet xu": ("an_le", "ban_an"),
    # Ngăn 3 — HỢP ĐỒNG MẪU ("hợp đồng" trần thì KHÔNG: còn là HĐLĐ, hợp đồng
    # của khách, câu luật về hợp đồng…)
    "mau hop dong": ("mau_hd",), "hop dong mau": ("mau_hd",),
    "dieu khoan mau": ("mau_hd",), "soan hop dong": ("mau_hd",),
    # Lô 2.304 hợp đồng Hoa Kỳ – SEC (tiếng Anh, 28/09/2026) cũng nằm ở ngăn
    # này. Thiếu các cụm dưới thì câu "cho tôi MẪU ĐIỀU KHOẢN bất khả kháng
    # trong HỢP ĐỒNG MỸ" và mọi câu hỏi bằng tiếng Anh tìm toàn kho, vớ bản án
    # và quyết định UBND (đo bộ câu mẫu 05/10/2026: 0/6 câu ra mẫu SEC ở đầu).
    "mau dieu khoan": ("mau_hd",), "dieu khoan tieng anh": ("mau_hd",),
    "hop dong tieng anh": ("mau_hd",), "hop dong my": ("mau_hd",),
    "hop dong hoa ky": ("mau_hd",), "hop dong cua my": ("mau_hd",),
    "clause": ("mau_hd",), "agreement": ("mau_hd",),
    "contract template": ("mau_hd",),
    # Thuật ngữ hợp đồng Anh – Mỹ: hỏi nghĩa của chúng là muốn thấy chúng
    # trong hợp đồng thật — chỉ kho SEC có (EN-D1 05/10: ví dụ ở [Nguồn 35+]).
    # "force majeure" KHÔNG vào đây: luật sư dùng nó cho cả câu hỏi BLDS.
    "hold harmless": ("mau_hd",), "consequential damages": ("mau_hd",),
    "jury trial": ("mau_hd",), "forum non conveniens": ("mau_hd",),
    "indemnif": ("mau_hd",), "liquidated damages": ("mau_hd",),
    # Ngăn 4 — QUAN ĐIỂM PHÁP LÝ
    "quan diem phap ly": ("advisory",), "y kien phap ly": ("advisory",),
    "huong dan nghiep vu": ("advisory",),
    # Ngăn 5 — THƯ MẪU – BIỂU MẪU
    "thu mau": ("thu_mau",), "bieu mau": ("thu_mau",), "mau don": ("thu_mau",),
    "don mau": ("thu_mau",), "to khai": ("thu_mau",), "mau thu": ("thu_mau",),
    "mau cong van": ("thu_mau",),
    # Ngăn 6 — QUY TRÌNH NỘI BỘ
    "quy trinh": ("quy_trinh",),
    # Ngăn 7 — NHÃN HIỆU – SHTT
    "nhan hieu": ("nhan_hieu",), "so huu tri tue": ("nhan_hieu",),
    "shtt": ("nhan_hieu",), "thuong hieu": ("nhan_hieu",),
}

MAX_DOC_SCOPES = 4  # chạm quá nhiều ngăn nghĩa là câu hỏi rộng — thu hẹp hết ý nghĩa


def detect_doc_scopes(question: str) -> list[str]:
    """Các ngăn thư mục mà câu hỏi nhắm tới, theo thứ tự xuất hiện trong câu.

    [] nghĩa là "không đoán được" — giữ hành vi tìm toàn kho như cũ. Hồ sơ
    NHÂN SỰ và hồ sơ KHÁCH không đi qua đây: nhân sự đã có is_staff_query
    (bổ sung nguồn ho_so_ns), khách đã có detect_clients (ghim theo khách).
    """
    q = _fold(question)
    found: list[str] = []
    hits = [(q.index(w), w) for w in DOC_SCOPE_WORDS if w in q]
    for _, w in sorted(hits):
        for dt in DOC_SCOPE_WORDS[w]:
            if dt not in found:
                found.append(dt)
    return found[:MAX_DOC_SCOPES]


# Câu hỏi về chính công ty mình: quân số, ai làm phòng nào. Dữ liệu nằm ở bảng
# users/departments — không nằm trong tài liệu nào để mà tìm bằng vector, nên
# phải rút bằng SQL giống cách làm với khách hàng.
STAFF_WORDS = {
    "bao nhieu nhan vien", "bao nhieu nhan su", "bao nhieu nguoi",
    "may nhan vien", "may nguoi", "tong so nhan vien", "so luong nhan vien",
    "danh sach nhan vien", "danh sach nhan su", "nhan su cong ty",
    "co bao nhieu luat su", "bao nhieu luat su", "bao nhieu chuyen vien",
    "bao nhieu phong", "danh sach phong ban", "co nhung phong nao",
    "nhan vien nao", "quan so", "co bao nhieu nhan",
    # Câu hỏi CHI TIẾT về người — hay xuất hiện ở lượt hỏi tiếp
    "chi tiet tung ca nhan", "tung ca nhan", "tung nguoi", "moi nguoi",
    "ho ten", "ten nhan vien", "ai lam gi", "gom nhung ai", "bao gom ai",
    "danh sach nguoi", "liet ke nhan vien", "thong tin nhan su",
    "nhan su hds", "nguoi lao dong", "hop dong lao dong",
    # Viết tắt/ngôn ngữ nói thường gặp. Các cụm ngắn như "nv" được kiểm tra
    # theo ranh giới từ ở _staff_intent, không dùng phép `in` lỏng.
    "bao nhieu nv", "may nv", "danh sach nv", "cty toi co may nguoi",
    "cong ty toi co may nguoi", "hds co may nguoi", "hds co bao nhieu nguoi",
}

# Hai cụm "yếu" của STAFF_WORDS — xem _staff_intent.
_STAFF_WORDS_YEU = {"nguoi lao dong", "hop dong lao dong"}
_NGU_CANH_NHAN_SU = (
    "hds", "cong ty", "cty", "noi bo", "ben minh", "cua minh", "trong hds",
    "bao nhieu", "may nguoi", "danh sach", "liet ke", "gom nhung ai", "nhung ai",
    "ai dang", "ai la", "con han", "het han", "sap het", "dang lam",
)

# Phân biệt tài khoản phần mềm với người lao động. Đây là hai khái niệm dữ liệu
# khác nhau; trộn chúng là nguyên nhân trực tiếp khiến bot báo "5 người" khi
# CSDL thực ra chỉ có 5 tài khoản đăng nhập.
ACCOUNT_WORDS = {
    "tai khoan", "account", "user", "nguoi dung", "dang nhap",
    "tai khoan noi bo", "tai khoan phan mem",
}

EMPLOYMENT_CONTRACT_WORDS = {
    "hop dong lao dong", "hdld", "hd lao dong", "con hop dong",
    "con han hop dong", "hop dong con han", "het hop dong", "het han hop dong",
    "dang co hop dong", "thoi han hop dong", "gia han hop dong",
}

# Tên cấp bậc hiển thị cho người đọc — khớp với CHECK role trong schema.
ROLE_VN = {
    "admin": "Quản trị hệ thống", "ban_qt": "Ban quản trị",
    "truong_bph": "Trưởng bộ phận", "chuyen_vien": "Chuyên viên",
    "tro_ly": "Trợ lý",
}

DOC_TYPE_VN = {
    "law": "văn bản luật", "ban_an": "bản án", "an_le": "án lệ",
    "mau_hd": "mẫu hợp đồng", "nhan_hieu": "data nhãn hiệu",
    "thu_mau": "thư mẫu", "quy_trinh": "quy trình", "ho_so_ns": "hồ sơ nhân sự",
    "ho_so_kh": "hồ sơ khách hàng", "advisory": "thư tư vấn",
    "filing": "hồ sơ nộp", "contract": "hợp đồng",
    "cong_no": "công nợ - tài chính", "other": "khác",
}


# ---------------------------------------------------------------
# Nhận diện khách / vụ việc được nhắc trong câu hỏi
# ---------------------------------------------------------------
def _visible_clients(cur, dept_ids, is_banqt, limit=None):
    """Khách mà người hỏi được phép thấy. Lọc theo phòng vì clients không có RLS.
    Khách chưa gán phòng (department_id NULL) coi như dùng chung — mọi nội bộ thấy,
    khớp với cách RLS xử lý (app_in_dept trả true khi dept NULL)."""
    suffix = " ORDER BY name LIMIT %s" if limit else ""
    if is_banqt:
        cur.execute("SELECT id, name, code FROM clients" + suffix,
                    (limit,) if limit else ())
    else:
        sql = """SELECT id, name, code FROM clients
                  WHERE department_id = ANY(%s) OR department_id IS NULL""" + suffix
        params = [dept_ids or [-1]]
        if limit:
            params.append(limit)
        cur.execute(sql, params)
    return cur.fetchall()


_DM_KHACH = {"at": 0.0, "rows": None}
_DM_KHACH_LOCK = threading.Lock()
DM_KHACH_TTL = 300   # giây; khách mới tạo chờ tối đa chừng này mới được nhận theo tên


def _danh_muc_khach(cur):
    """[(id, tên, mã, phòng, từ riêng đã bỏ dấu, tên bỏ dấu, mã bỏ dấu)…] — đệm.

    Vì sao nạp cả bảng thay vì lọc LIKE trong SQL (rà soát H1, 11/11/2026):
    từ khoá lấy từ câu ĐÃ bỏ dấu ('thanh dat') mà LIKE so trên lower(name)
    CÒN dấu ('thành đạt') — khách tên có dấu, tức gần như mọi khách, không bao
    giờ được nhận theo tên; chỉ khách gọi bằng mã mới lọt. Bảng clients chỉ vài
    trăm dòng nên so trên Python với tên đã bỏ dấu sẵn rẻ hơn thêm cột/đổi
    schema. Lỗi CSDL thì ném ra (build() đã bắt) và KHÔNG đệm.
    """
    now = time.time()
    with _DM_KHACH_LOCK:
        if _DM_KHACH["rows"] is not None and now - _DM_KHACH["at"] < DM_KHACH_TTL:
            return _DM_KHACH["rows"]
    cur.execute("SELECT id, name, code, department_id FROM clients ORDER BY name, id")
    rows = [(cid, name, code, dep, _name_tokens(name), _fold(name),
             _fold(code) if code else "")
            for cid, name, code, dep in cur.fetchall()]
    with _DM_KHACH_LOCK:
        _DM_KHACH.update({"at": now, "rows": rows})
    return rows


def detect_clients(cur, question, dept_ids, is_banqt):
    """Khách được nhắc trong câu hỏi — khớp theo mã, hoặc theo từ đặc trưng của tên.

    Lọc phòng ở đây vì clients không có RLS: khách chưa gán phòng (NULL) coi
    như dùng chung, giống _visible_clients."""
    q = _fold(question)
    q_tokens = set(re.findall(r"[a-z0-9]+", q))
    if not q_tokens:
        return []
    cho_phep = set(dept_ids or [])
    hits = []
    for cid, name, code, dep, toks, ten_bo_dau, ma_bo_dau in _danh_muc_khach(cur):
        if not is_banqt and dep is not None and dep not in cho_phep:
            continue
        if (ma_bo_dau and len(ma_bo_dau) >= 3
                and re.search(rf"\b{re.escape(ma_bo_dau)}\b", q)):
            hits.append((cid, name, code))
            continue
        if _khop_ten(toks, ten_bo_dau, q, q_tokens):
            hits.append((cid, name, code))
    # KHÔNG cắt ở đây — trả đủ để build() vừa cắt vừa GHI CHÚ vào prompt rằng
    # còn khách bị bỏ lại. Cắt im lặng là model trả lời câu so sánh 4 khách
    # bằng dữ liệu của 3 khách mà không ai hay biết.
    return hits


def detect_clients_by_matter(cur, question, dept_ids, is_banqt):
    """Nhắc mã vụ việc [M-2026-001] cũng phải suy ra được khách của vụ đó."""
    codes = {c.upper() for c in RE_MATTER_CODE.findall(question or "")}
    if not codes:
        return []
    if is_banqt:
        cur.execute("""SELECT DISTINCT c.id, c.name, c.code FROM matters m
                       JOIN clients c ON c.id = m.client_id
                       WHERE upper(m.code) = ANY(%s)""", (list(codes),))
    else:
        cur.execute("""SELECT DISTINCT c.id, c.name, c.code FROM matters m
                       JOIN clients c ON c.id = m.client_id
                       WHERE upper(m.code) = ANY(%s)
                         AND (c.department_id = ANY(%s) OR c.department_id IS NULL)""",
                    (list(codes), dept_ids or [-1]))
    return cur.fetchall()


def _alert_intent(q_folded: str) -> bool:
    """Câu hỏi có đang hỏi về hạn chót / tiến độ nói chung hay không."""
    return any(w in q_folded for w in ALERT_WORDS)


def _roster_intent(q_folded: str) -> bool:
    """Câu hỏi kiểu đếm/liệt kê khách nói chung."""
    return any(w in q_folded for w in ROSTER_WORDS)


def _staff_intent(q_folded: str) -> bool:
    """Câu hỏi về nhân sự của chính HDS (quân số, cơ cấu, từng người).

    KHÔNG loại trừ câu về hợp đồng nữa: câu 'bao nhiêu người còn hợp đồng' cần
    CẢ HAI nguồn — số tài khoản trong hệ thống VÀ nội dung hợp đồng lao động đã
    học. Trước đây chặn ở đây khiến bot mất sạch dữ liệu nhân sự cho đúng loại
    câu hỏi ấy. Việc phân biệt 'tài khoản' với 'người lao động theo hợp đồng'
    do khối dữ liệu tự nói rõ, không phải bằng cách giấu dữ liệu đi."""
    if re.search(r"(?:^|\s)nv(?:$|\s)", q_folded):
        return True
    # "nhân sự" / "nhân viên" ĐỨNG MỘT MÌNH cũng là câu hỏi nhân sự. Trước đây
    # danh sách chỉ có các cụm ghép ("danh sách nhân sự", "nhân sự công ty"),
    # nên câu rất tự nhiên như "tất cả nhân sự trước giờ gồm những ai" trượt
    # hết — không ghim hồ sơ, không bổ sung nguồn, bot phải mò bằng vector và
    # vớ phải Điều lệ công ty rồi kết luận công ty có 01 người.
    if re.search(r"(?:^|\s)nhan (?:su|vien)(?:$|\s)", q_folded):
        return True
    trung = {w for w in STAFF_WORDS if w in q_folded}
    if not trung:
        return False
    # "người lao động" / "hợp đồng lao động" ĐỨNG MỘT MÌNH là thuật ngữ luật,
    # không phải câu hỏi về người của HDS: "Thỏa thuận bảo vệ bí mật kinh doanh
    # với người lao động cần có những nội dung gì?" từng được trả "3 bộ hồ sơ =
    # 3 nhân sự" (đo bộ câu mẫu 05/10/2026, M11.6). Hai cụm này chỉ tính khi
    # câu có thêm dấu hiệu đang hỏi về chính công ty mình hoặc đang đếm/liệt kê.
    if trung <= _STAFF_WORDS_YEU:
        return any(m in q_folded for m in _NGU_CANH_NHAN_SU)
    return True


def _account_intent(q_folded: str) -> bool:
    """Người hỏi đang hỏi rõ về tài khoản phần mềm, không phải nhân sự HR."""
    return any(w in q_folded for w in ACCOUNT_WORDS)


def _doc_inventory_intent(q_folded: str) -> bool:
    """Câu hỏi ĐẾM/LIỆT KÊ kho tài liệu — 'HDS có mấy tài liệu bản án'.

    Cố tình chặt để không nuốt câu tra cứu NỘI DUNG: 'bao nhiêu bản án VỀ
    tranh chấp đất' là hỏi về một chủ đề — phải đi tìm tài liệu thật, không
    phải đếm kho, nên có ' ve ' là bỏ qua.
    """
    if " ve " in f" {q_folded} ":
        return False
    # "Kho có những mẫu hợp đồng THUÊ BẤT ĐỘNG SẢN bằng TIẾNG ANH nào?" hỏi một
    # LOẠI CỤ THỂ — liệt kê 4.700 tên mẫu hợp đồng không trả lời được câu đó.
    if re.search(r"\b(?:mau hop dong|hop dong mau)\s+(?!nao\b|gi\b|trong\b|tren\b|da\b|"
                 r"dang\b|hien\b|cua\b|co\b|duoc\b)\w+", q_folded) \
            or re.search(r"\b(tieng anh|hoa ky)\b", q_folded):
        return False
    counting = bool(re.search(
        r"\b(bao nhieu|co may|dang co may|may|danh sach|liet ke|thong ke)\b",
        q_folded))
    if not counting and not re.search(r"\btai lieu (nao|gi)\b", q_folded):
        return False
    if re.search(r"\b(tai lieu|van ban|kho du lieu|kho tai lieu)\b", q_folded):
        return True
    return any(w in q_folded for w in INVENTORY_TYPE_WORDS)


def _requested_doc_types(q_folded: str) -> list[str]:
    """Loại tài liệu được nhắc đích danh trong câu đếm kho (có thể rỗng)."""
    return sorted({dt for w, dt in INVENTORY_TYPE_WORDS.items() if w in q_folded})


def _employment_contract_intent(q_folded: str) -> bool:
    """Câu hỏi về hiệu lực HĐLĐ của nhân sự HDS."""
    return any(w in q_folded for w in EMPLOYMENT_CONTRACT_WORDS)


# Từ khoá cho thấy câu hỏi muốn CHI TIẾT từng khách (dịch vụ, hợp đồng, tình
# hình…), không phải chỉ đếm/liệt kê tên. "mấy khách VÀ dịch vụ cung cấp" cần
# đọc hồ sơ từng khách, không được bỏ qua tài liệu.
DETAIL_WORDS = {
    "dich vu", "cung cap", "dang lam", "dang cung cap", "phi", "muc phi",
    "hop dong", "cong viec", "chi tiet", "thong tin", "ho so", "tinh hinh",
    "hop tac", "da dung", "su dung", "cong no", "da lam", "lam gi",
    # Đòi NỘI DUNG bên trong tài liệu — sau câu đếm mà hỏi thế này thì phải
    # MỞ tài liệu ra đọc, không lặp lại bảng đếm.
    "tom tat", "phan tich", "giai thich", "noi dung", "noi gi",
}

# Số khách tối đa được BUNG chi tiết cho câu "liệt kê khách kèm dịch vụ". Nhiều
# hơn thì prompt quá dài — lúc đó chỉ liệt kê tên và mời hỏi từng khách.
# 0 (20/08/2026) từng bung trọn 333 khách × 6–8 truy vấn mỗi khách; 15 là số
# một luật sư còn đọc so sánh được trong một câu trả lời (11/11/2026, E5).
ROSTER_DETAIL_MAX = 15


def _detail_intent(q_folded: str) -> bool:
    """Câu hỏi có đòi CHI TIẾT (dịch vụ, hợp đồng, tình hình) từng khách không.

    Xét trên câu ĐÃ BỎ các cụm đếm danh bạ: "bao nhiêu HỒ SƠ khách" là câu đếm
    thuần — chữ "hồ sơ" ở đó là ĐỐI TƯỢNG đếm, không phải yêu cầu mở hồ sơ ra
    đọc. Không bỏ đi thì "ho so" (một DETAIL_WORD) chặn đúng nhánh client_roster
    mà cụm ấy vừa kích hoạt, và câu đếm lại rơi xuống RAG như chưa sửa gì.
    Phần còn lại của câu vẫn xét như cũ: "danh sách khách VÀ DỊCH VỤ đang dùng"
    sau khi bỏ "danh sach khach" vẫn còn "dich vu" nên vẫn bung chi tiết.
    """
    for w in ROSTER_WORDS:
        if w in q_folded:
            q_folded = q_folded.replace(w, " ")
    return any(w in q_folded for w in DETAIL_WORDS)


# Giấy tờ ĐẶC TRƯNG của hồ sơ nhân sự — sơ yếu lý lịch, CV, CCCD, bằng cấp,
# đơn nghỉ phép, KPI… Câu nhắc tới chúng ("sơ yếu lý lịch của Ngân") là câu
# nhân sự dù không chứa chữ "nhân sự" nào. 19/08/2026: câu đúng như vậy đi tìm
# TOÀN KHO, vớ sơ yếu của NGƯỜI KHÁC (37%) và phiếu lý lịch tư pháp của KHÁCH,
# rồi từ chối trả lời — trong khi file của Ngân nằm ngay trong kho.
#
# CHỈ dùng cho is_staff_query (bổ sung nguồn ho_so_ns khi tìm kiếm). KHÔNG đưa
# vào STAFF_WORDS: đây không phải câu đếm quân số — đưa nhầm là câu "sơ yếu lý
# lịch của Ngân" bị structured_answer trả về bảng đếm nhân sự thay vì nội dung.
# Viết cả hai chính tả "lý/lí" vì người gõ dùng lẫn.
HR_DOC_WORDS = {
    "so yeu ly lich", "so yeu li lich", "ly lich tu thuat", "li lich tu thuat",
    "can cuoc", "cccd", "cmnd", "chung minh nhan dan",
    "bang dai hoc", "bang tot nghiep", "bang cap", "chung chi hanh nghe",
    "don xin nghi phep", "don nghi phep",
    "quyet dinh bo nhiem", "quyet dinh tuyen dung", "hop dong thu viec",
}


def _hr_doc_intent(q_folded: str) -> bool:
    """Câu có nhắc tới một loại giấy tờ nhân sự cụ thể hay không.

    "cv" và "kpi" quá ngắn cho phép `in` lỏng ("cv" nằm trong "TCVN") nên kiểm
    theo ranh giới từ, giống cách _staff_intent xử lý "nv".
    """
    if re.search(r"(?:^|\s)(?:cv|kpi)(?:$|\s)", q_folded):
        return True
    return any(w in q_folded for w in HR_DOC_WORDS)


def is_staff_query(question: str) -> bool:
    """Câu hỏi này đang hỏi về NGƯỜI LAO ĐỘNG của HDS hay không.

    rag.prepare dùng để BỔ SUNG một lượt tìm trong 'hồ sơ nhân sự'. Cần thiết
    vì Điều lệ công ty đầy chữ 'thành viên', 'người quản lý', 'danh sách những
    người có liên quan' — xét theo ngữ nghĩa thì nó khớp câu hỏi nhân sự rất
    cao, đủ để đẩy hợp đồng lao động ra khỏi top-k.

    Gồm cả câu nhắc giấy tờ nhân sự cụ thể (HR_DOC_WORDS): nguồn bổ sung chỉ
    CHÈN THÊM nên nhận rộng ở đây rẻ hơn nhiều so với bỏ sót — bỏ sót là bot
    tìm sơ yếu lý lịch trong hồ sơ khách hàng.
    """
    q = _fold(question)
    return _staff_intent(q) or _employment_contract_intent(q) or _hr_doc_intent(q)


def _quyen_mo_ho_so_ns(role=None, dept_ids=None, is_banqt=False, can_finance=False,
                      dept_codes=None):
    """Hàm doc → bool: người hỏi có được MỞ giấy tờ hồ sơ nhân sự này không.

    Vì sao phải có (rà soát A2, 11/11/2026): khối DỮ LIỆU CÔNG TY đọc hồ sơ
    nhân sự bằng phiên internal, mà RLS documents cho internal là USING(true)
    — nên vai trợ lý, vốn bị ma trận access_rules cấm mở ho_so_ns, vẫn nhận
    nguyên văn CCCD, lương, HĐLĐ trong prompt. Cùng chốt với loc_theo_quyen_mo
    của panel nguồn và can_open_doc của cửa tải tệp.

    Hỏng theo hướng ĐÓNG:
      · role=None (lời gọi cũ chưa truyền vai) → chỉ Ban QT giữ hành vi cũ;
      · không đọc được ma trận (load_access_rules trả None) → khoá;
      · can_open_doc ném lỗi → khoá giấy tờ đó.
    """
    if role is None:
        return (lambda doc: True) if is_banqt else (lambda doc: False)
    from app import rag  # nạp trễ — rag nạp module này lúc khởi động
    try:
        rules = rag.load_access_rules()
    except Exception as e:  # noqa: BLE001
        log.warning("Không đọc được ma trận quyền khi dựng hồ sơ nhân sự: %s", e)
        rules = None
    if rules is None and not is_banqt:
        return lambda doc: False

    def mo(doc):
        try:
            return bool(rag.can_open_doc(role, dept_ids, is_banqt, doc,
                                         can_finance=can_finance, rules=rules,
                                         dept_codes=dept_codes))
        except Exception as e:  # noqa: BLE001
            log.warning("can_open_doc lỗi với tài liệu %s: %s", doc.get("id"), e)
            return False
    return mo


def _doc_quyen(doc_id, access_level, department_id, client_id, title=None):
    """Dict đúng khuôn can_open_doc đọc (id cho ngoại lệ ngăn công khai)."""
    return {"id": doc_id, "access_level": access_level, "department_id": department_id,
            "doc_type": "ho_so_ns", "client_id": client_id, "title": title}


# Dòng thay cho giấy tờ bị khoá. Tên bộ hồ sơ LÀ tên người, nên với người không
# được mở thì ngay cái tên cũng che — cùng luật rag._ten_khoa.
_NHAN_BO_CHE = "tên đã che — tài khoản này chưa có quyền xem hồ sơ nhân sự"


def _staff_block(cur, is_banqt, role=None, dept_ids=None, can_finance=False,
                 dept_codes=None):
    """Quân số và cơ cấu phòng ban của HDS.

    Chỉ đếm tài khoản NỘI BỘ đang hoạt động — tài khoản khách hàng (client_*)
    không phải nhân viên. Không đưa email hay thông tin liên hệ vào prompt: câu
    hỏi ở đây là về quân số, không phải danh bạ.

    Người không thuộc Ban QT vẫn thấy tổng quân số và cơ cấu phòng — đây là
    thông tin tổ chức bình thường trong nội bộ — nhưng không thấy danh sách tên.
    Nội dung hồ sơ nhân sự ghim bên dưới đi qua ma trận quyền mở (A2).
    """
    cur.execute("""SELECT role, count(*) FROM users
                    WHERE active AND role NOT IN ('client_free','client_plus','client_pro')
                    GROUP BY role""")
    by_role = cur.fetchall()
    if not by_role:
        return ["### Nhân sự HDS: hệ thống chưa có tài khoản nhân viên nào."]

    total = sum(n for _, n in by_role)
    out = [f"### Tài khoản nội bộ trên phần mềm: {total} tài khoản đang hoạt động.",
           "  LƯU Ý QUAN TRỌNG: đây CHỈ là số tài khoản đăng nhập, KHÔNG phải "
           "quân số nhân sự của công ty. Khi người dùng hỏi công ty có bao nhiêu "
           "người / nhân sự gồm những ai, hãy trả lời dựa vào HỒ SƠ NHÂN SỰ và "
           "HỢP ĐỒNG LAO ĐỘNG trong phần tài liệu tham khảo; chỉ nêu con số tài "
           "khoản này khi được hỏi riêng về tài khoản phần mềm.",
           "- Theo cấp bậc (tài khoản): " + ", ".join(
               f"{ROLE_VN.get(r, r)} {n}" for r, n in
               sorted(by_role, key=lambda x: -x[1]))]

    # count(u.id) chứ không phải count(ud.user_id): điều kiện lọc nằm ở mệnh đề
    # ON nên dòng của tài khoản đã nghỉ vẫn còn, chỉ phần users là NULL.
    cur.execute("""SELECT d.name, count(u.id)
                     FROM departments d
                     LEFT JOIN user_departments ud ON ud.department_id = d.id
                     LEFT JOIN users u ON u.id = ud.user_id
                          AND u.active AND u.role NOT IN ('client_free','client_plus','client_pro')
                    GROUP BY d.name ORDER BY d.name""")
    by_dept = cur.fetchall()
    if by_dept:
        out.append("- Theo phòng ban: " + ", ".join(f"{name} {n}" for name, n in by_dept))

    # KHÔNG đưa danh sách TÊN tài khoản vào câu hỏi nhân sự — kể cả cho Ban QT.
    # Ca thật 21/08/2026: người hỏi vai BQT, prompt mang 6 tên tài khoản kèm lời
    # dặn "đừng dùng làm quân số" — model vẫn gộp thành "06 nhân sự", trong đó
    # 3 cái tên chỉ là TÀI KHOẢN ĐĂNG NHẬP ai đó tạo trên web, không phải người
    # lao động có hồ sơ. Mớm dữ liệu rồi dặn đừng dùng là vô ích (cùng bài với
    # "đừng mớm câu từ chối") — nguồn tên NGƯỜI duy nhất ở đây là HỒ SƠ NHÂN SỰ
    # ghim bên dưới; còn danh sách tài khoản có đường riêng: hỏi "danh sách tài
    # khoản nội bộ" đi qua account_directory, trả structured chính xác.

    # GHIM nội dung HỒ SƠ NHÂN SỰ đã học (HĐLĐ, quyết định, sơ yếu lý lịch…).
    # Đây mới là nguồn sự thật về nhân sự công ty. Không ghim thì bot phải trông
    # vào may mắn của tìm kiếm vector, và dễ trả lời bằng số tài khoản.
    out += _hr_block(cur, mo=_quyen_mo_ho_so_ns(role, dept_ids, is_banqt,
                                                can_finance, dept_codes))
    return out


def _hr_block(cur, budget=MAX_HR_CHARS, mo=None):
    """Hồ sơ nhân sự: DANH MỤC ĐẦY ĐỦ trước, nội dung chi tiết sau.

    Bản cũ đổ nguyên văn từng đoạn cho tới khi hết ngân sách. Một hồ sơ dài 55
    đoạn ngốn sạch 5000 ký tự trước khi tới lượt hồ sơ người thứ hai, nên bot
    đọc mười file của cùng một người rồi kết luận "công ty có 01 nhân sự" —
    trung thực với thứ nó nhìn thấy, nhưng sai với thực tế.

    Câu hỏi "công ty có mấy người" cần BIẾT ĐỦ TÊN chứ không cần đọc sâu từng
    hồ sơ. Vì vậy: liệt kê mọi hồ sơ trước (mỗi hồ sơ một dòng — rẻ và không
    bao giờ bỏ sót ai), rồi mới chia đều phần ngân sách còn lại cho nội dung.

    `mo` (doc → bool, từ _quyen_mo_ho_so_ns): giấy tờ không mở được chỉ góp vào
    CON SỐ — không tên người, không tiêu đề, không tóm tắt, không nội dung.
    Bỏ trống = không ai mở được (fail-closed).
    """
    mo = mo or (lambda doc: False)
    cur.execute("""SELECT d.id, d.title, d.summary, d.person_folder,
                          d.access_level, d.department_id, d.client_id
                     FROM documents d
                    WHERE d.client_id IS NULL AND d.doc_type = 'ho_so_ns'
                      AND d.approved AND d.label_verified
                      AND coalesce(d.active, true)
                    ORDER BY d.person_folder NULLS LAST, d.title""")
    rows = cur.fetchall()
    if not rows:
        return []
    mo_duoc = [r for r in rows if mo(_doc_quyen(r[0], r[4], r[5], r[6], r[1]))]
    so_khoa = len(rows) - len(mo_duoc)

    # CÂY là nguồn sự thật về QUÂN SỐ (21/08/2026): mỗi thư mục con một BỘ =
    # một NGƯỜI. Nêu con số bộ ngay đầu để model không phải tự gộp theo tên
    # (từng gộp sai khi tên tài khoản lọt vào ngữ cảnh). Đếm trên MỌI giấy tờ
    # (con số không lộ gì), nhưng chỉ nêu TÊN bộ mà người hỏi mở được.
    per_person = {}
    for r in rows:
        if r[3]:
            per_person[r[3]] = per_person.get(r[3], 0) + 1
    hien = sorted({r[3] for r in mo_duoc if r[3]})
    an = len(per_person) - len(hien)
    out = []
    if per_person:
        ke = [f"{p} ({per_person[p]} giấy tờ)" for p in hien]
        if an:
            ke.append(f"{an} bộ khác ({_NHAN_BO_CHE})")
        out.append(f"- QUÂN SỐ THEO CÂY THƯ MỤC: **{len(per_person)} bộ hồ sơ = "
                   f"{len(per_person)} nhân sự** — " + ", ".join(ke)
                   + ". Đây là con số quân số đúng; đếm theo số tài liệu là SAI.")
    out.append(f"- HỒ SƠ NHÂN SỰ ĐÃ HỌC — {len(rows)} giấy tờ, xếp theo bộ (người):")
    if mo_duoc:
        out.append("  DANH MỤC ĐẦY ĐỦ:" if not so_khoa else
                   "  DANH MỤC (phần người hỏi được xem):")
        for _, title, summary, person, *_ in mo_duoc:
            line = f"  · [{person or 'chưa xếp bộ'}] {title}"
            if summary:
                line += f" — {_cut(summary, 180)}"
            out.append(line)
    if so_khoa:
        out.append(f"  · {so_khoa} giấy tờ khác: {_NHAN_BO_CHE}; chỉ biết là có, "
                   "không có tên hay nội dung để trả lời.")
    if not mo_duoc:
        return out

    # budget > 0: chia ĐỀU cho từng hồ sơ, không để hồ sơ nào chiếm hết.
    # budget = 0 (chính sách 20/08/2026): nạp TRỌN mọi đoạn của mọi hồ sơ.
    # MỘT truy vấn cho mọi hồ sơ (ANY + row_number) thay vì một lượt mỗi hồ sơ
    # — kho có hàng trăm giấy tờ nhân sự là hàng trăm lượt mỗi câu hỏi (E5).
    capped = bool(budget and budget > 0)
    share = max(300, budget // len(mo_duoc)) if capped else 0
    cur.execute("""SELECT document_id, content FROM (
                     SELECT document_id, content, chunk_index,
                            row_number() OVER (PARTITION BY document_id
                                               ORDER BY chunk_index) AS rn
                       FROM chunks WHERE document_id = ANY(%s)) x
                    WHERE %s <= 0 OR rn <= %s
                    ORDER BY document_id, chunk_index""",
                ([r[0] for r in mo_duoc], 3 if capped else 0, 3))
    doan = {}
    for doc_id, content in cur.fetchall():
        doan.setdefault(doc_id, []).append((content or "").strip())
    out.append("  NỘI DUNG TRÍCH TỪ TỪNG HỒ SƠ:")
    for doc_id, title, *_ in mo_duoc:
        if not doan.get(doc_id):
            continue
        text = _cut(" ".join(doan[doc_id]), share)
        out.append(f"  ── {title} ──")
        out.append("  " + text.replace("\n", "\n  "))
    return out


def _roster_block(cur, dept_ids, is_banqt, limit=0):  # 0 = in het (20/08/2026)
    """Danh sách khách người hỏi được thấy — cho câu 'có bao nhiêu công ty'.

    Lọc theo phòng ban vì bảng clients không có RLS (Ban QT thấy tất cả)."""
    tail = " LIMIT %s" if limit and limit > 0 else ""
    if is_banqt:
        cur.execute("""SELECT c.name, c.code, d.name FROM clients c
                       LEFT JOIN departments d ON d.id=c.department_id
                       ORDER BY c.name""" + tail,
                    (limit,) if tail else ())
    else:
        params = [dept_ids or [-1]] + ([limit] if tail else [])
        cur.execute("""SELECT c.name, c.code, d.name FROM clients c
                       LEFT JOIN departments d ON d.id=c.department_id
                       WHERE c.department_id = ANY(%s) OR c.department_id IS NULL
                       ORDER BY c.name""" + tail, params)
    rows = cur.fetchall()
    # Ban QT thấy toàn công ty; người khác chỉ thấy khách phòng mình. Ghi rõ
    # phạm vi để bot không trả lời con số của một phòng như thể là của cả HDS.
    scope = "toàn công ty" if is_banqt else "trong phạm vi phòng bạn phụ trách"
    if not rows:
        return [f"### Danh sách khách hàng: chưa có khách nào {scope}."]
    out = [f"### Khách hàng ({scope}) — {len(rows)} khách:"]
    for name, code, dept in rows:
        bits = f"  · {name}" + (f" [mã {code}]" if code else "")
        if dept:
            bits += f" — phòng {dept}"
        out.append(bits)
    return out


def _alerts_block(cur, dept_ids, is_banqt, limit=15):
    """Cảnh báo trong toàn bộ phạm vi người hỏi được thấy.

    Dùng khi câu hỏi kiểu "có vụ nào quá hạn không" — không nhắc tên khách nào
    nên phần nhận diện khách không bắt được gì, nhưng đây đúng là loại câu hỏi
    một thư ký phải trả lời được.
    """
    sql = """SELECT client_name, client_code, matter_code, matter_title,
                    status, deadline, kind
               FROM v_matter_alerts"""
    params = []
    if not is_banqt:
        sql += " WHERE department_id = ANY(%s)"
        params.append(dept_ids or [-1])
    sql += """ ORDER BY CASE severity WHEN 'gap' THEN 0 ELSE 1 END,
                        days_left NULLS LAST LIMIT %s"""
    params.append(limit)
    cur.execute(sql, params)
    rows = cur.fetchall()
    if not rows:
        return ["### Cảnh báo vụ việc: không có vụ nào quá hạn hoặc sắp đến hạn "
                "trong phạm vi người hỏi phụ trách."]
    out = [f"### Cảnh báo vụ việc ({len(rows)} vụ cần chú ý, gấp xếp trước):"]
    for cname, ccode, mcode, title, status, deadline, kind in rows:
        who = cname + (f" [{ccode}]" if ccode else "")
        out.append(f"  · {who} — {mcode or '[chưa có mã]'} {title}: "
                   f"{ALERT_KIND_VN.get(kind, kind)}; {_deadline_note(deadline)}; "
                   f"trạng thái {STATUS_VN.get(status, status)}")
    return out


def _master_alerts_block(cur, dept_ids, is_banqt) -> list:
    """Hạn từ Master Data khách (hợp đồng, giấy phép, nghĩa vụ định kỳ…) trong
    phạm vi khách người hỏi được thấy — cùng luật phòng với _visible_clients.
    Lỗi (vd bảng chưa có trên CSDL cũ) thì bỏ khối trong SAVEPOINT, không chặn
    câu trả lời."""
    from app import master_khach

    def _khoi(c):
        ids = [r[0] for r in _visible_clients(c, dept_ids, is_banqt)]
        return master_khach.khoi_han_ai(c, ids)

    try:
        return master_khach.chay_an_toan(cur, _khoi, mac_dinh=[])
    except Exception as exc:            # noqa: BLE001 — không mở được cả SAVEPOINT
        log.warning("Bỏ khối hạn Master Data: %s", exc)
        return []


# ---------------------------------------------------------------
# Dựng khối dữ liệu cho một khách
# ---------------------------------------------------------------
def _pinned_text(cur, cid, doc_types, budget):
    """Nội dung tài liệu 'ghim' của khách — luôn đưa vào ngữ cảnh, không phụ
    thuộc vào việc tìm kiếm vector có bắt được hay không.

    File tổng hợp thông tin khách là nguồn sự thật về dịch vụ đã dùng, mức phí,
    tình hình hợp tác. Nếu để bộ tìm kiếm vector tự bắt thì câu hỏi diễn đạt
    lệch một chút là trượt, nên với khách đã nhận diện được thì ghim cứng.

    Bảng chunks có RLS: phiên không được cấp quyền tài chính sẽ không đọc nổi
    đoạn nào của tài liệu công nợ, dù hàm này có hỏi tới.

    Chỉ dùng cho tài liệu CỦA MỘT KHÁCH. Nhánh cid=None (hồ sơ nhân sự HDS) đã
    gỡ 11/11/2026: không còn ai gọi, và nó đọc hồ sơ nhân sự không qua ma trận
    quyền — hồ sơ nhân sự chỉ đi qua _hr_block.
    """
    cur.execute("""SELECT d.title, c.content
                     FROM documents d JOIN chunks c ON c.document_id = d.id
                    WHERE d.client_id = %s AND d.doc_type = ANY(%s)
                      AND d.approved AND d.label_verified
                      AND coalesce(d.active, true)
                    ORDER BY d.updated_at DESC, d.id, c.chunk_index""",
                (cid, list(doc_types)))
    out, used, last_title = [], 0, None
    capped = bool(budget and budget > 0)   # 0 = nạp TRỌN, không cắt (20/08/2026)
    for title, content in cur.fetchall():
        if capped and used >= budget:
            break
        if title != last_title:
            out.append(f"  ── {title} ──")
            last_title = title
        piece = (content or "").strip()
        if capped:
            room = budget - used
            if len(piece) > room:
                piece = piece[:room].rstrip() + "…"
        out.append("  " + piece.replace("\n", "\n  "))
        used += len(piece)
    return out


def _client_lines(cur, cid, name, code, internal, can_finance=False, share=1,
                  detail=False):
    """Một khối text gọn về khách. internal=False thì bỏ hết ghi chú nội bộ.

    `share` là số khách cùng được nhắc trong một câu hỏi: ngân sách file tổng
    hợp chia đều cho từng khách, để câu hỏi so sánh ba khách không dựng ra một
    prompt dài gấp ba rồi bị cắt mất phần đầu.

    `detail=True` (câu hỏi đòi dịch vụ/hợp đồng cụ thể): ghim thêm NỘI DUNG hợp
    đồng/thư tư vấn của khách, để bot đọc thẳng chi tiết bên trong thay vì chỉ
    đếm số tài liệu.
    """
    lines = [f"### Khách hàng: {name}" + (f" [mã {code}]" if code else "")]

    if internal:
        # Cơ cấu phòng ban là thông tin nội bộ, không đưa sang kênh khách.
        cur.execute("""SELECT d.name FROM clients c
                       LEFT JOIN departments d ON d.id = c.department_id
                       WHERE c.id = %s""", (cid,))
        row = cur.fetchone()
        if row and row[0]:
            lines.append(f"- Phòng phụ trách: {row[0]}")

        cur.execute("""SELECT history_note, issues_note, warnings, suggestions, updated_at
                       FROM client_profiles WHERE client_id = %s""", (cid,))
        p = cur.fetchone()
        if p and any(p[:4]):
            lines.append(f"- Hồ sơ 360° (nội bộ, cập nhật {str(p[4])[:10] if p[4] else '?'}):")
            for label, val in (("Lịch sử hợp tác", p[0]), ("Vấn đề đang tồn", p[1]),
                               ("Cảnh báo thời hiệu", p[2]), ("Gợi ý chiến lược", p[3])):
                if val and val.strip():
                    lines.append(f"  · {label}: {_cut(val)}")

        # Master Data khách (04/12/2026): thẻ tổng quan đã lọc — chỉ cột cờ
        # 'Có', không cột Mật, trạng thái/hạn tính theo hôm nay. Chỉ kênh nội
        # bộ: thẻ có rủi ro, dịch vụ, nhận định của HDS. Lỗi thì bỏ thẻ, không
        # làm hỏng câu trả lời.
        from app import master_khach
        master_khach.lam_moi_an_toan(cid, code)
        try:
            lines += master_khach.chay_an_toan(
                cur, master_khach.the_ai, cid,
                budget=master_khach.MAX_THE_AI // max(1, share), mac_dinh=[])
        except Exception as exc:        # noqa: BLE001 — không mở được cả SAVEPOINT
            log.warning("Bỏ thẻ Master Data khách %s: %s", cid, exc)

    # Đếm TỔNG trước khi cắt danh sách: block chỉ liệt kê MAX_MATTERS vụ gần
    # hạn nhất, nhưng câu "khách X có bao nhiêu vụ" phải đọc được TỔNG THẬT —
    # không ghi tổng thì model đếm 12 dòng và trả lời 12 cho khách có 30 vụ.
    cur.execute("SELECT count(*) FROM matters WHERE client_id = %s", (cid,))
    total_matters = cur.fetchone()[0]
    # MAX_MATTERS = 0 → liệt kê TOÀN BỘ vụ việc (chính sách 20/08/2026).
    # Đặt số dương thì dòng đầu vẫn mang TỔNG thật (total_matters ở trên).
    matters_sql = """SELECT code, title, matter_type, status, deadline FROM matters
                   WHERE client_id = %s
                   ORDER BY (deadline IS NULL), deadline, opened_at DESC"""
    if MAX_MATTERS and MAX_MATTERS > 0:
        cur.execute(matters_sql + " LIMIT %s", (cid, MAX_MATTERS))
    else:
        cur.execute(matters_sql, (cid,))
    matters = cur.fetchall()
    if matters:
        head = f"- Vụ việc: TỔNG {total_matters} vụ"
        if total_matters > len(matters):
            head += f"; liệt kê {len(matters)} vụ gần/gấp nhất bên dưới"
        lines.append(head + ":")
        for m_code, title, m_type, status, deadline in matters:
            bits = [f"[{m_code}]" if m_code else "[chưa có mã]", title]
            if m_type:
                bits.append(f"({m_type})")
            bits.append(f"— {STATUS_VN.get(status, status)}, {_deadline_note(deadline)}")
            lines.append("  · " + " ".join(bits))
    else:
        lines.append("- Vụ việc: chưa có vụ nào được mở trong hệ thống")

    cur.execute("""SELECT doc_type, count(*) FROM documents
                   WHERE client_id = %s AND approved AND label_verified
                     AND coalesce(active, true)
                   GROUP BY doc_type ORDER BY count(*) DESC""", (cid,))
    docs = cur.fetchall()
    if docs:
        detail = ", ".join(f"{DOC_TYPE_VN.get(t, t)} {n}" for t, n in docs)
        lines.append(f"- Tài liệu của khách đã vào kho: {sum(n for _, n in docs)} ({detail})")

    if internal:
        # File tổng hợp là nơi HDS ghi dịch vụ đã dùng, mức phí, diễn biến hợp
        # tác. Chỉ ghim cho kênh nội bộ: đây là tài liệu làm việc của công ty,
        # không phải bản gửi khách.
        share = max(1, share)
        pinned = _pinned_text(cur, cid, ["ho_so_kh"], MAX_SUMMARY_CHARS // share)
        if pinned:
            lines.append("- FILE TỔNG HỢP THÔNG TIN KHÁCH (dịch vụ đã dùng, phí, hợp tác):")
            lines += pinned

        if detail:
            # Đọc thẳng nội dung hợp đồng / thư tư vấn / hồ sơ của khách — đây là
            # nơi ghi rõ dịch vụ đang cung cấp. Gồm cả 'other' vì hợp đồng trong
            # thư mục khách có thể chưa được gắn đúng loại. KHÔNG gồm cong_no
            # (RLS đã chặn nếu không có quyền tài chính), ho_so_kh đã ghim ở trên.
            work = _pinned_text(cur, cid,
                                ["contract", "advisory", "mau_hd", "filing", "other"],
                                MAX_WORK_CHARS // share)
            if work:
                lines.append("- NỘI DUNG HỢP ĐỒNG / CÔNG VIỆC ĐANG LÀM CHO KHÁCH:")
                lines += work

        if can_finance:
            fin = _pinned_text(cur, cid, ["cong_no"], MAX_FINANCE_CHARS // share)
            if fin:
                lines.append("- CÔNG NỢ / TÀI CHÍNH (hạn chế — chỉ người được cấp quyền):")
                lines += fin

    return lines


# ---------------------------------------------------------------
# Điểm vào duy nhất
# ---------------------------------------------------------------
# Câu hỏi tiếp nối, tự nó không mang chủ đề: "chi tiết từng cá nhân", "còn ai
# nữa", "cụ thể hơn". Gặp loại này phải xét CHỦ ĐỀ CỦA LƯỢT TRƯỚC, nếu không thì
# bot mất sạch dữ liệu ở lượt hỏi thứ hai — đúng lỗi "Không có thông tin cụ thể
# trong tài liệu" dù lượt trước vừa liệt kê xong.
# Chỉ những cụm ĐẶC TRƯNG, nhiều ký tự. Tránh từ ngắn như "ai"/"va"/"do": vì so
# khớp theo chuỗi con, "ai" sẽ trúng cả "tai lieu", "hai", "phai"… làm mọi câu
# ngắn đều bị coi là hỏi tiếp.
FOLLOWUP_WORDS = {
    "chi tiet", "cu the", "chi tiet hon", "ro hon", "them thong tin",
    "con ai", "con gi", "con nua", "the nao", "ra sao", "nhu the nao",
    "bao gom", "liet ke", "day du", "tung nguoi", "tung ca nhan",
    "ho ten", "danh sach", "moi nguoi", "gom nhung",
    # Đuôi "… nào nữa / gì nữa" — "còn KHÁCH nào nữa" bị danh từ chen giữa nên
    # cụm "con nua" không bắt được. KHÔNG thêm "ai nua": so khớp chuỗi con sẽ
    # trúng cả "hai nữa".
    "nao nua", "gi nua",
    # Câu sửa lại ý ở lượt trước. Đây chính là dạng "tôi hỏi người còn hợp
    # đồng mà"; nếu không coi là follow-up thì router mất chủ đề HĐLĐ đã lưu.
    "toi hoi", "y toi", "toi dang hoi", "toi muon hoi", "van de toi hoi",
}

# Động từ YÊU CẦU NỘI DUNG — "tóm tắt 90" hỏi ngay sau khi bot liệt kê 3 án lệ
# (21/08/2026): không nhận là câu nối thì câu tra cứu chỉ còn "tóm tắt 90" trần
# trụi, số 90 khớp lung tung khắp kho và bot từ chối dù "Án lệ số 90" nằm ngay
# trong danh sách vừa trả. KHÔNG nằm chung FOLLOWUP_WORDS: "Phân tích Điều 12
# Luật Doanh nghiệp" cũng mở đầu bằng đúng động từ này nhưng là câu ĐỘC LẬP —
# nối lịch sử vào là nhiễm chủ đề cũ (test new_question_not_polluted canh đúng
# lỗi đó). Câu nối thật thì CỤT: rất ngắn và không tự mang đối tượng.
CONTENT_VERBS = {"tom tat", "phan tich", "giai thich", "noi dung", "noi gi"}

# Câu chứa mốc pháp lý/tài liệu là TỰ MANG ĐỐI TƯỢNG — không vay lượt trước.
RE_SELF_SUFFICIENT = re.compile(
    r"\b(dieu|khoan|luat|nghi dinh|thong tu|nghi quyet|an le|ban an|"
    r"hop dong|quy trinh|nhan hieu|so yeu|cv)\b")


def _is_followup(q_folded: str) -> bool:
    """Câu ngắn mang tính hỏi thêm — cần vay chủ đề của lượt trước.

    Ngưỡng 12 từ, không phải 8: câu nối tự nhiên của tiếng Việt hay dài hơn
    tưởng — ca thật 19/08/2026 "cụ thể các công ty đang dùng dịch vụ gì" (10
    từ, hỏi ngay sau câu đếm khách) bị ngưỡng 8 loại → mất chủ đề, rơi xuống
    vector mù và bot đọc điều lệ của khách rồi đoán dịch vụ. Câu ĐỘC LẬP dài
    không bị vạ lây: nó phải chứa một cụm FOLLOWUP_WORDS thì mới vào đây.
    """
    words = q_folded.split()
    if len(words) > 12:
        return False
    if any(w in q_folded for w in FOLLOWUP_WORDS):
        return True
    # Động từ nội dung chỉ tính là câu nối khi CỤT: rất ngắn và không tự mang
    # đối tượng ("tóm tắt 90" nối; "phân tích Điều 12 Luật DN" tự đủ).
    return (len(words) <= 5
            and not RE_SELF_SUFFICIENT.search(q_folded)
            and any(v in q_folded for v in CONTENT_VERBS))


def _topic_question(question, history, turns=3):
    """Câu dùng để NHẬN DIỆN CHỦ ĐỀ (roster / nhân sự / cảnh báo / chi tiết).

    Bình thường là chính câu hỏi. Nhưng nếu đây là câu hỏi tiếp ngắn gọn, ghép
    thêm mấy câu người dùng đã hỏi trước đó để chủ đề không bị mất — nhờ vậy
    "chi tiết từng cá nhân" vẫn được hiểu là đang nói về nhân sự.

    `turns` nhỏ hơn khi dùng để nhận diện KHÁCH HÀNG: vay quá xa dễ lôi tên
    khách của chuyện cũ vào câu hỏi mới, và trả lời sai khách còn tệ hơn thiếu.
    """
    q = _fold(question)
    if not history or not _is_followup(q):
        return question
    prev = [c for role, c in history if role == "user"][-turns:]
    return question + " " + " ".join(prev)


# Dấu hiệu câu hỏi đang nói về PHÁP LUẬT hoặc một TÌNH HUỐNG giả định, chứ
# không phải hỏi dữ liệu vận hành của HDS.
_LEGAL_MARKERS = (
    "bo luat", "luat doanh nghiep", "luat dau tu", "luat thuong mai",
    "luat lao dong", "luat so huu tri tue", "luat dat dai", "luat kham benh",
    "nghi dinh", "thong tu", "nghi quyet", "hien phap", "an le", "ban an",
    "blds", "bltds", "blld", "nd-cp", "tt-btc", "qh14", "qh15", "qh13",
    "can cu phap ly", "quy dinh phap luat", "theo quy dinh cua phap luat",
    "trich dan", "hieu luc cua van ban", "toa an nhan dan", "trong tai thuong mai",
    "khoi kien", "to tung", "thoi hieu khoi kien",
)
# Câu mở đầu một tình huống giả định — bộ đề test và câu hỏi tư vấn đều dạng này.
_SCENARIO_MARKERS = (
    "tinh huong", "yeu cau ai", "tieu chi", "gia su", "doanh nghiep a",
    "cong ty x", "khach hang chuan bi", "hay dua ra", "hay danh gia",
    "ra soat quy trinh", "phan tich rui ro", "tham dinh",
)
# Câu hỏi thật sự về dữ liệu HDS luôn gọi tên công ty mình.
_NOI_BO_MARKERS = ("hds", "cong ty toi", "cty toi", "cong ty minh", "cty minh",
                   "cua minh", "ben minh", "noi bo", "dang phu trach",
                   # "Kho DỮ LIỆU đang có bao nhiêu tài liệu bản án?" (bài B10)
                   # thiếu cụm này nên chữ "bản án" kéo câu sang luồng luật.
                   "trong kho", "kho tai lieu", "kho du lieu")
# Câu hỏi về MỘT QUY PHẠM (mức, thời hạn, điều kiện luật định) — kiểm thử vai
# thực tập sinh 18/09/2026: "thời gian THỬ VIỆC tối đa đối với NGƯỜI LAO ĐỘNG
# có trình độ cao đẳng là bao nhiêu ngày?" bị trả lời bằng danh sách 3 nhân sự
# HDS, vì "nguoi lao dong" ∈ STAFF_WORDS mà câu không có tên văn bản nào.
_RE_QUY_PHAM = re.compile(
    r"\b(thu viec|lam them|nghi phep|nghi le|bao hiem|luong toi thieu|"
    r"ky luat|sa thai|boi thuong|phat vi pham|lai suat|thoi hieu|"
    r"bao truoc|tro cap|thai san|tuoi nghi huu|"
    r"toi da|toi thieu|duoc phep|bat buoc|quy dinh|theo luat|theo bo luat)\b|"
    r"\bbao nhieu\s+(ngay|thang|nam|tuan|gio|phan tram|%)")
# …nhưng "khách X còn BAO NHIÊU NGÀY đến hạn" vẫn là dữ liệu vận hành.
# "vụ nào / các vụ / sắp hết thời hiệu": hỏi về VỤ VIỆC của HDS. Thiếu ba cụm
# này thì "vụ nào sắp hết thời hiệu" bị chữ "thời hiệu" kéo sang câu hỏi luật
# (bộ kiểm chất lượng ca intent_alert_thoi_hieu_vu, phát hiện 11/11/2026).
_RE_VAN_HANH = re.compile(r"\b(vu viec|han chot|den han|qua han|khach hang|khach|"
                          r"tai khoan|dang nhap|vu nao|cac vu|sap het thoi hieu)\b")
# Câu vận hành thật đều ngắn ("HDS có mấy khách?"). Dài hơn mức này gần như
# chắc chắn là một tình huống pháp lý được mô tả.
_SCENARIO_MIN_CHARS = 180


def _legal_or_scenario_question(q_folded: str) -> bool:
    """Câu hỏi này thuộc về PHÁP LUẬT / tình huống, không phải dữ liệu HDS.

    Vì sao cần: bộ nhận diện ý định bên dưới so khớp theo cụm từ, mà nhiều cụm
    của nó nằm ngay trong câu hỏi pháp lý bình thường —
      · "nguoi lao dong" ∈ STAFF_WORDS  → "quy định thời giờ làm thêm của
        NGƯỜI LAO ĐỘNG" bị trả lời bằng danh sách 3 nhân sự HDS;
      · "canh bao" ∈ ALERT_WORDS → "hãy đưa ra các CẢNH BÁO pháp lý về Nghị
        định 13/2023" bị trả lời "không có vụ nào quá hạn";
      · "nhan su" → "doanh nghiệp cắt giảm 10 NHÂN SỰ" ra danh bạ nhân sự.
    Cả ba đều do nhân viên báo lại trong đợt rà soát 28-29/08/2026 và đều bị
    chấm KHÔNG ĐẠT.

    Câu trả lời xác định (đếm khách, danh bạ, hạn chót) chỉ dành cho câu hỏi
    NGẮN về dữ liệu của chính HDS. Nên: nhắc tới văn bản luật, trích dẫn điều
    khoản, mở đầu một tình huống, hoặc dài như một đề bài → nhường cho luồng
    tra cứu tài liệu.
    """
    co_dieu_khoan = bool(re.search(r"\b(dieu|khoan)\s+\d+", q_folded))
    # Câu NGẮN có gọi tên công ty mình là đang hỏi dữ liệu HDS, không phải hỏi
    # luật: "hds đang có mấy tài liệu BẢN ÁN" phải ra bộ đếm kho, đừng vì hai
    # chữ "bản án" mà đẩy sang luồng tra cứu. Trừ khi nó trích đích danh điều
    # khoản — lúc đó đúng là câu pháp lý dù có nhắc tên công ty.
    if (not co_dieu_khoan and len(q_folded) < _SCENARIO_MIN_CHARS
            and any(m in q_folded for m in _NOI_BO_MARKERS)):
        return False
    if any(m in q_folded for m in _LEGAL_MARKERS):
        return True
    if co_dieu_khoan:
        return True
    if any(m in q_folded for m in _SCENARIO_MARKERS):
        return True
    # Hỏi về một quy phạm (mức, thời hạn, điều kiện) mà không dính dữ liệu vận
    # hành (vụ việc, hạn chót, khách) → là câu hỏi luật.
    if _RE_QUY_PHAM.search(q_folded) and not _RE_VAN_HANH.search(q_folded):
        return True
    # Dài như một đề bài mà không nhắc tên công ty mình → là tình huống.
    if (len(q_folded) >= _SCENARIO_MIN_CHARS
            and not any(m in q_folded for m in _NOI_BO_MARKERS)):
        return True
    return False


def infer_intent(question, history=None, state=None):
    """Nhận diện nhóm dữ liệu có thể trả lời xác định, không cần LLM.

    `state` là chủ đề có cấu trúc đã lưu ở conversation. Nó chỉ được dùng cho
    câu hỏi tiếp ngắn; câu hỏi đầy đủ luôn tự quyết định lại để tránh kéo nhầm
    chủ đề cũ sang việc mới.
    """
    folded_current = _fold(question)
    # Chốt ĐẦU TIÊN, trước cả state: câu hỏi pháp luật/tình huống không bao giờ
    # được trả lời bằng dữ liệu vận hành — kể cả khi lượt trước đang nói về
    # nhân sự. Đổi chủ đề sang pháp luật là phải rời hẳn luồng đếm.
    if _legal_or_scenario_question(folded_current):
        return None
    if _is_followup(folded_current) and state and state.get("intent"):
        prev = state.get("intent")
        # Hỏi tiếp SAU CÂU ĐẾM mà đòi CHI TIẾT/NỘI DUNG thì đừng lặp lại bảng
        # đếm — trả None cho câu hỏi rơi xuống luồng tra cứu: rewrite vay chủ
        # đề lượt trước ("tóm tắt 90" thành "…án lệ… tóm tắt 90"), scope trỏ
        # đúng ngăn, model mở tài liệu ra đọc. Áp cho hai intent ĐẾM:
        #   · client_roster — "cụ thể các công ty đang dùng dịch vụ gì"
        #   · doc_inventory — "tóm tắt 90" sau khi liệt kê 3 án lệ (21/08)
        # staff_directory giữ state: structured của nó đã chi tiết sẵn.
        if prev in ("client_roster", "doc_inventory") and _detail_intent(folded_current):
            return None
        return prev

    topic = _fold(_topic_question(question, history))
    if _roster_intent(topic) and not _detail_intent(topic):
        return "client_roster"
    if _account_intent(topic) and (_staff_intent(topic) or any(
            w in topic for w in ("noi bo", "hds", "cong ty", "cty"))):
        return "account_directory"
    if (_employment_contract_intent(topic)
            and (_staff_intent(topic) or any(w in topic for w in (
                "nhan vien", "nhan su", "nguoi lao dong", "nguoi trong hds",
                "cty toi", "cong ty toi")))):
        return "employment_contract"
    if _staff_intent(topic):
        return "staff_directory"
    if _alert_intent(topic):
        return "matter_alerts"
    if _doc_inventory_intent(topic):
        return "doc_inventory"
    return None


# Số tên tối đa liệt kê cho MỖI loại khi đếm kho. Nhiều hơn thì nêu con số và
# mời thu hẹp — đổ trăm dòng tên không ai đọc.
# 100 (05/10/2026): kho đã 61 nghìn văn bản luật, 26 nghìn bản án — "kho có bao
# nhiêu văn bản luật?" từng in đủ 61.479 tên vào một tin nhắn. Đủ trọn án lệ (93).
INVENTORY_LIST_MAX = 100


def _inventory_lines(wanted, counts_rows, titles_by_type, unlearned=0):
    """Dựng câu trả lời đếm kho. Hỏi ĐÍCH DANH một loại → đếm + LIỆT KÊ TÊN
    từng bộ của loại đó, không đổ bảng toàn kho (20/08/2026: "án lệ có mấy bộ"
    nhận nguyên bảng 11 loại — đúng số nhưng không ai cần). Hỏi chung về kho
    mới đưa bảng theo loại như cũ."""
    counts = dict(counts_rows)
    total = sum(counts.values())
    lines = []
    if wanted:
        for dt in wanted:
            n = counts.get(dt, 0)
            label = DOC_TYPE_VN.get(dt, dt)
            if not n:
                # Drive bỏ từ 27/08/2026 — kho nằm trên máy chủ; chỉ đúng chỗ
                # tải lên mà giao diện thật sự có.
                lines.append(f"Kho **chưa có tài liệu {label} nào** được duyệt "
                             f"(tính đến {date.today()}). Muốn bot trả lời được "
                             f"về {label}, tải file vào đúng ngăn của kho tài liệu "
                             "trên máy chủ (Quản trị → Tổng quan → Kho tài liệu "
                             "trên máy chủ → Tải lên vào đây, hoặc chép vào thư "
                             "mục chia sẻ của kho) rồi chờ bộ quét học và duyệt.")
                continue
            lines.append(f"Kho hiện có **{n} tài liệu {label}** đã duyệt "
                         f"(tính đến {date.today()}):")
            names = titles_by_type.get(dt) or []
            cap = INVENTORY_LIST_MAX if INVENTORY_LIST_MAX > 0 else len(names)
            for title in names[:cap]:
                lines.append(f"- {title}")
            if n > cap:
                lines.append(f"- … và {n - cap} tài liệu khác — "
                             "hỏi kèm chủ đề để mình lọc giúp.")
        if total:
            lines.append(f"(Toàn kho đang có {total} tài liệu đã duyệt trong "
                         "phạm vi bạn được xem.)")
        if unlearned:
            # Cây là nguồn sự thật: file nằm trên cây mà chưa học được cũng
            # phải được khai, không thì con số "trong cây" bị đếm thiếu im lặng.
            lines.append(f"⚠ Ngoài ra có {unlearned} file trong kho CHƯA "
                         "học được (lỗi trích xuất) — số trên chỉ tính file đã "
                         "học; xem Quản trị → Tổng quan → Kho tài liệu trên máy "
                         "chủ (lọc 'Lỗi học') để sửa.")
        return lines
    if total:
        lines.append(f"Toàn kho có {total} tài liệu đã duyệt trong phạm vi "
                     "bạn được xem:")
        lines += [f"- {DOC_TYPE_VN.get(dt, dt)}: {n}" for dt, n in counts_rows]
    else:
        lines.append("Kho chưa có tài liệu nào được duyệt trong phạm vi bạn được xem.")
    return lines


# Từ quá chung trong TÊN FILE — giao với câu hỏi ở mấy từ này không nói lên gì.
_UNREADABLE_STOP = {
    "file", "tep", "ban", "van", "cong", "cua", "cho", "toi", "hds",
    "pdf", "docx", "xlsx", "doc", "csv", "scan", "so", "danh", "sach",
}


def _unreadable_tokens(question) -> set:
    """Token ≥3 ký tự (bỏ dấu) của câu hỏi dùng để khớp tên file lỗi."""
    return {t for t in re.findall(r"[a-z0-9]+", _fold(question))
            if len(t) >= 3 and t not in _UNREADABLE_STOP}


def _match_unreadable(question, failures, limit=3):
    """Những file ĐANG LỖI trích xuất mà câu hỏi có vẻ nhắc tới.

    `failures`: [(file_name, location, error_message, hint), …]. So bằng token
    ≥3 ký tự (bỏ dấu) giữa câu hỏi và tên file + đường dẫn thư mục — đường dẫn
    quan trọng vì tên người nằm ở THƯ MỤC ("8. HỒ SƠ NHÂN SỰ/Ngân") chứ không
    nằm trong tên file ("CV.pdf")."""
    qtokens = _unreadable_tokens(question)
    if not qtokens:
        return []
    out = []
    for file_name, location, error_message, hint in failures:
        hay = _fold(f"{file_name or ''} {location or ''}")
        ftokens = {t for t in re.findall(r"[a-z0-9]+", hay)
                   if len(t) >= 3 and t not in _UNREADABLE_STOP}
        if qtokens & ftokens:
            out.append((file_name, location, error_message, hint))
        if len(out) >= limit:
            break
    return out


# Bảng bỏ dấu cho translate() của Postgres — kho không cài unaccent, mà tên
# file/thư mục lưu CÒN dấu trong khi token câu hỏi đã bỏ dấu. Ký tự ở cuối
# _BO_DAU_TU không có cặp bên _BO_DAU_THANH nên translate() XOÁ chúng: đó là
# các dấu tổ hợp của tên file dạng NFD (chép từ macOS).
_CHU_CO_DAU = ("àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡ"
               "ùúụủũưừứựửữỳýỵỷỹđ")
_CHU_CO_DAU += _CHU_CO_DAU.upper()
_BO_DAU_THANH = "".join(van_ban._fold(ch) for ch in _CHU_CO_DAU)
_BO_DAU_TU = _CHU_CO_DAU + "̛̣̀́̂̃̆̉"


def _like_chua(token: str) -> str:
    """Mẫu LIKE '…token…' đã thoát \\ % _ — mẫu đi qua tham số, không ghép SQL."""
    t = token.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{t}%"


def _unreadable_block(cur, question):
    """Khối 'file có trong kho nhưng CHƯA ĐỌC ĐƯỢC' khớp với câu hỏi.

    Yêu cầu trực tiếp 20/08/2026: đọc được TÊN file mà ruột hỏng thì bot phải
    nói 'có file nhưng bên trong không đọc được' — không im lặng như thể file
    không tồn tại, càng không suy đoán nội dung.

    Lọc theo token câu hỏi NGAY TRONG SQL rồi mới LIMIT (rà soát H3,
    11/11/2026): bản cũ lấy 20 lỗi mới nhất rồi mới khớp, trong khi kho có
    ~1.617 tệp hỏng — hỏi về một tệp hỏng cụ thể gần như luôn trượt. LIKE chỉ
    là lọc thô (chuỗi con); _match_unreadable vẫn khớp đúng theo token."""
    tokens = sorted(_unreadable_tokens(question))
    if not tokens:
        return []
    try:
        cur.execute("""SELECT file_name, location, error_message, hint
                         FROM ingest_failures
                        WHERE resolved_at IS NULL
                          AND translate(lower(coalesce(file_name, '') || ' '
                                              || coalesce(location, '')), %s, %s)
                              LIKE ANY(%s)
                        ORDER BY last_seen_at DESC LIMIT 200""",
                    (_BO_DAU_TU, _BO_DAU_THANH, [_like_chua(t) for t in tokens]))
        matched = _match_unreadable(question, cur.fetchall())
    except Exception as e:  # noqa: BLE001 — thiếu khối này bot vẫn trả lời được
        log.warning("Không đọc được danh sách file lỗi trích xuất: %s", e)
        return []
    if not matched:
        return []
    out = ["### File CÓ TRONG KHO nhưng bot CHƯA ĐỌC ĐƯỢC NỘI DUNG — khi câu "
           "hỏi cần tới file nào dưới đây, trả lời rõ: file tồn tại nhưng nội "
           "dung chưa đọc được (kèm lý do + cách sửa), tuyệt đối không suy đoán:"]
    for file_name, location, error_message, hint in matched:
        line = f"  · {file_name}" + (f" (tại {location})" if location else "")
        if error_message:
            line += f": {error_message}"
        if hint:
            line += f" → {hint}"
        out.append(line)
    return out


# Cây ngăn chuẩn của kho tài liệu (CAU_TRUC_KHO.md). Ngăn 9 nhận diện theo
# client_id (mọi giấy tờ thuộc một khách), các ngăn 1–8 theo doc_type của tài
# liệu KHÔNG thuộc khách — đúng cách auto_learn gán nhãn từ thư mục.
WAREHOUSE_SHELVES = [
    ("1. VĂN BẢN PHÁP LUẬT", ("law",)),
    ("2. BẢN ÁN – ÁN LỆ", ("ban_an", "an_le")),
    ("3. HỢP ĐỒNG MẪU", ("mau_hd",)),
    ("4. QUAN ĐIỂM PHÁP LÝ", ("advisory",)),
    ("5. THƯ MẪU – BIỂU MẪU", ("thu_mau",)),
    ("6. QUY TRÌNH NỘI BỘ", ("quy_trinh",)),
    ("7. NHÃN HIỆU – SHTT", ("nhan_hieu",)),
    ("8. HỒ SƠ NHÂN SỰ", ("ho_so_ns",)),
]


def _warehouse_lines(rows, staff_folders=None, client_count=None, staff_hidden=0):
    """Khối BẢN ĐỒ KHO cho prompt — rows = [(doc_type, thuộc_khách, count), …].

    Chính sách 20/08/2026: nạp cấu trúc thư mục vào MỌI câu hỏi nội bộ.
    Nguyên tắc 21/08/2026: CÂY là nguồn sự thật về SỐ LƯỢNG — ngăn 8 nêu rõ
    "N bộ = N nhân sự", ngăn 9 nêu "N khách"; chi tiết nằm trong từng bộ.

    `staff_hidden`: số bộ hồ sơ nhân sự người hỏi KHÔNG được mở — vẫn góp vào
    con số, nhưng tên (chính là tên người) không in ra (A2, 11/11/2026)."""
    per_type = {}
    client_total = 0
    for doc_type, is_client, count in rows:
        if is_client:
            client_total += count
        else:
            per_type[doc_type or "other"] = per_type.get(doc_type or "other", 0) + count
    total = client_total + sum(per_type.values())
    out = [f"### BẢN ĐỒ KHO TÀI LIỆU (cây thư mục chuẩn của kho trên máy chủ — "
           f"{total} tài liệu đã duyệt trong phạm vi người hỏi):"]
    shelved = set()
    for shelf, types in WAREHOUSE_SHELVES:
        n = sum(per_type.get(t, 0) for t in types)
        shelved.update(types)
        note = ""
        if shelf.startswith("8."):
            so_bo = len(staff_folders or []) + (staff_hidden or 0)
            if so_bo:
                ten = [p for p, _ in staff_folders or []]
                if staff_hidden:
                    ten.append(f"{staff_hidden} bộ khác: {_NHAN_BO_CHE}")
                note = (f" — {so_bo} BỘ hồ sơ = {so_bo} "
                        f"nhân sự ({', '.join(ten)}); mỗi thư mục con một người")
            else:
                note = " (thư mục con theo TÊN nhân sự; tiêu đề dạng 'Tên — Giấy tờ')"
        out.append(f"  · {shelf}: {n} tài liệu{note}")
    client_note = (f" — {client_count} KHÁCH HÀNG, mỗi thư mục [MÃ KHÁCH] một khách"
                   if client_count is not None else " (thư mục con theo [MÃ KHÁCH])")
    out.append(f"  · 9. HỒ SƠ KHÁCH HÀNG: {client_total} tài liệu{client_note}; "
               "bên trong chia Thông tin khách hàng / Dự án – Vụ việc / Hợp đồng "
               "/ Thư tư vấn / Hồ sơ nộp cơ quan / Công nợ")
    leftover = sum(n for t, n in per_type.items() if t not in shelved)
    if leftover:
        out.append(f"  · Khác/chưa xếp ngăn: {leftover} tài liệu")
    return out


# Đệm số đếm của BẢN ĐỒ KHO (rà soát G1, 11/11/2026): khối này nạp vào MỌI câu
# nội bộ, mỗi lần 3 truy vấn có GROUP BY quét cả bảng documents (hơn 100 nghìn
# dòng) — để đổi lấy vài con số chỉ nhích khi bộ quét học xong một lượt. Khoá
# đệm là đúng các tham số RLS của phiên (phòng, Ban QT, quyền tài chính) nên
# người này không bao giờ nhận số đếm theo phạm vi của người khác. Che tên bộ
# hồ sơ nhân sự theo vai áp SAU khi lấy từ đệm, mỗi lượt một lần.
KHO_DEM_TTL = 300
_KHO_DEM: dict = {}
_KHO_DEM_LOCK = threading.Lock()


def _xoa_dem():
    """Xoá mọi đệm của module — cho test, và cho ai cần số mới ngay."""
    with _KHO_DEM_LOCK:
        _KHO_DEM.clear()
    with _DM_KHACH_LOCK:
        _DM_KHACH.update({"at": 0.0, "rows": None})


def _kho_dem(cur, dept_ids, is_banqt, can_finance):
    """(rows theo ngăn, [(bộ, id, access_level, department_id, client_id)…],
    số khách) — đệm KHO_DEM_TTL giây. Lỗi CSDL ném ra, không đệm."""
    key = (bool(is_banqt), tuple(sorted(dept_ids or [])), bool(can_finance))
    now = time.time()
    with _KHO_DEM_LOCK:
        hit = _KHO_DEM.get(key)
        if hit and now - hit[0] < KHO_DEM_TTL:
            return hit[1]
    cur.execute("""SELECT coalesce(doc_type,'other'), client_id IS NOT NULL,
                          count(*)
                     FROM documents
                    WHERE approved AND label_verified AND coalesce(active,true)
                    GROUP BY 1, 2""")
    rows = cur.fetchall()
    cur.execute("""SELECT person_folder, id, access_level, department_id, client_id
                     FROM documents
                    WHERE doc_type='ho_so_ns' AND person_folder IS NOT NULL
                      AND approved AND label_verified AND coalesce(active,true)
                    ORDER BY person_folder, id""")
    staff_docs = cur.fetchall()
    cur.execute("SELECT count(*) FROM clients")
    client_count = cur.fetchone()[0]
    val = (rows, staff_docs, client_count)
    with _KHO_DEM_LOCK:
        _KHO_DEM[key] = (now, val)
    return val


def _warehouse_block(cur, dept_ids=None, is_banqt=False, can_finance=False,
                     role=None, dept_codes=None):
    """Đếm kho theo ngăn — RLS của phiên tự giới hạn đúng phần được xem; tên
    bộ hồ sơ nhân sự chỉ hiện cho người mở được bộ đó (A2)."""
    try:
        rows, staff_docs, client_count = _kho_dem(cur, dept_ids, is_banqt, can_finance)
        per_person: dict = {}
        hien = set()
        mo = _quyen_mo_ho_so_ns(role, dept_ids, is_banqt, can_finance,
                                dept_codes) if staff_docs else None
        for person, doc_id, acc, dep, cid in staff_docs:
            per_person[person] = per_person.get(person, 0) + 1
            if person not in hien and mo(_doc_quyen(doc_id, acc, dep, cid)):
                hien.add(person)
        staff_folders = [(p, n) for p, n in sorted(per_person.items()) if p in hien]
        return _warehouse_lines(rows, staff_folders, client_count,
                                staff_hidden=len(per_person) - len(staff_folders))
    except Exception as e:  # noqa: BLE001 — thiếu bản đồ kho bot vẫn trả lời được
        log.warning("Không dựng được bản đồ kho: %s", e)
        return []


def _system_evidence(title, locator, quote):
    """Nguồn dữ liệu vận hành cho UI; không giả làm một tài liệu trích dẫn."""
    return {
        "kind": "system",
        "title": title,
        "source_locator": locator,
        "quote": quote,
        "as_of": date.today().isoformat(),
    }


def staff_person_index(dept_ids=None, is_banqt=False, can_finance=False,
                       role=None, dept_codes=None):
    """{tên bộ hồ sơ: [(mã tài liệu, tiêu đề)…]} — ngăn '8. HỒ SƠ NHÂN SỰ'.

    Một chỗ duy nhất trả lời hai câu hỏi khác nhau: "có bao nhiêu bộ" (đếm) và
    "bộ của Mai gồm những giấy tờ nào" (ghim nguồn khi tra cứu). Tách hai truy
    vấn là sớm muộn hai nơi lệch nhau về điều kiện duyệt/quyền.

    RLS documents cho vai internal là USING(true), nên tự nó không lọc gì: mỗi
    giấy tờ phải qua ma trận quyền mở (A2, 11/11/2026). Giấy tờ không mở được
    không vào chỉ mục — kể cả TÊN bộ, vì tên bộ là tên người. role=None (lời
    gọi chưa truyền vai) thì chỉ Ban QT nhận được chỉ mục.
    """
    try:
        mo = _quyen_mo_ho_so_ns(role, dept_ids, is_banqt, can_finance, dept_codes)
        with db.session(role="internal", dept_ids=dept_ids, is_banqt=is_banqt,
                        can_finance=can_finance) as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT person_folder, id, title, access_level,
                                      department_id, client_id
                                 FROM documents
                                WHERE doc_type='ho_so_ns' AND person_folder IS NOT NULL
                                  AND approved AND label_verified
                                  AND coalesce(active,true)
                                ORDER BY person_folder, title, id""")
                index: dict[str, list[tuple]] = {}
                for person, doc_id, title, acc, dep, cid in cur.fetchall():
                    if mo(_doc_quyen(doc_id, acc, dep, cid, title)):
                        index.setdefault(person, []).append((doc_id, title))
                return index
    except Exception as e:  # noqa: BLE001 — thiếu chỉ mục thì chỉ mất phần ghim bộ hồ sơ
        log.warning("Không đọc được chỉ mục hồ sơ nhân sự: %s", e)
        return {}


def person_files_block(index, persons) -> str:
    """Khối DỮ LIỆU CÔNG TY liệt kê ĐỦ giấy tờ trong bộ hồ sơ của người được hỏi.

    Retrieval chỉ đưa vào prompt những đoạn khớp nhất, nên model không biết bộ
    hồ sơ còn giấy tờ nào khác — hỏi "chi tiết Mai" mà bot chỉ kể được 2 trong
    12 giấy tờ thì người dùng tưởng kho chỉ có bấy nhiêu. Danh mục ở đây lấy
    thẳng bằng SQL nên luôn đủ và luôn đúng, đúng nguyên tắc "cây là nguồn sự
    thật về số lượng, chi tiết thì phải vào đọc trong bộ".
    """
    lines = []
    for name in persons or []:
        files = (index or {}).get(name) or []
        if not files:
            continue
        lines.append(f"### BỘ HỒ SƠ NHÂN SỰ CỦA {name} — {len(files)} giấy tờ "
                     f"đã duyệt trong kho (tính đến {date.today()}):")
        lines += [f" · {title}" for _, title in files]
    if not lines:
        return ""
    lines.append("Danh mục trên là ĐỦ các giấy tờ hiện có của người này trên cây "
                 "thư mục. Nội dung chi tiết nằm ở phần TÀI LIỆU THAM KHẢO bên "
                 "dưới; giấy tờ nào không có đoạn trích kèm theo thì nêu rõ là "
                 "chưa đọc được nội dung của giấy tờ đó, không suy đoán.")
    return "\n".join(lines)


# Tín hiệu cho thấy câu hỏi đang nói tới HỒ SƠ MỘT CON NGƯỜI. Tên riêng tiếng
# Việt một tiếng (Mai, Ngân, Nhi, Thu…) trùng với từ thông thường, nên chỉ khớp
# tên khi câu có ít nhất một tín hiệu như dưới đây. Cố ý KHÔNG đưa "hop dong"
# trần vào: "hợp đồng ngân hàng" sẽ biến thành hồ sơ của chị Ngân.
PERSON_CONTEXT_WORDS = {
    "chi tiet", "thong tin", "ho so", "giay to", "so yeu", "ly lich", "li lich",
    "can cuoc", "cccd", "cmnd", "bang cap", "bang tot nghiep", "chung chi",
    "chuc danh", "chuc vu", "luong", "hdld", "hop dong lao dong", "kpi",
    "ca nhan", "nhan su", "nhan vien", "lam gi", "la ai", "ai vay", "cua",
    # Các trường thường hỏi khi mở một bộ hồ sơ ra xem.
    "ngay sinh", "sinh nhat", "sinh nam", "bao nhieu tuoi", "que quan",
    "dia chi", "so dien thoai", "email", "trinh do", "hoc van", "kinh nghiem",
    "vao lam", "phong ban", "bo phan", "gioi tinh",
}

# Tập HẸP hơn: các trường CHỈ có nghĩa khi đang nói về một con người. Dùng để
# quyết định câu hỏi cụt có được VAY tên người của lượt trước hay không.
# Cố ý bỏ "cua", "ho so", "thong tin", "chi tiet" — chúng xuất hiện trong đủ
# loại câu hỏi, vay theo là ghim hồ sơ nhân sự vào một câu tra cứu pháp luật.
PERSON_FIELD_WORDS = {
    "sinh nhat", "ngay sinh", "sinh nam", "bao nhieu tuoi", "que quan",
    "dia chi", "so dien thoai", "sdt", "email", "trinh do", "hoc van",
    "bang cap", "kinh nghiem", "chuc danh", "chuc vu", "luong", "cccd",
    "cmnd", "can cuoc", "so yeu", "ly lich", "li lich", "hdld",
    "hop dong lao dong", "vao lam", "phong ban", "bo phan", "gioi tinh",
    "gia dinh", "hon nhan", "tot nghiep", "truong nao", "hoc truong",
}


def person_field_question(question: str) -> bool:
    """Câu hỏi này đang hỏi một TRƯỜNG trong hồ sơ của ai đó hay không.

    Ca thật 21/08/2026: hỏi "chi tiết Mai" rồi hỏi tiếp đúng hai chữ "Sinh
    nhật" — bot đi tìm chữ "sinh nhật" khắp kho, vớ Nghị định 168 và báo cáo
    công việc, rồi trả lời không có dữ liệu; trong khi CV của Mai ghi rõ ngày
    sinh. Câu cụt kiểu này phải hiểu là hỏi tiếp về đúng người vừa nói tới.
    """
    q = _fold(question)
    if re.search(r"(?:^|\s)cv(?:$|\s)", q):
        return True
    return any(w in q for w in PERSON_FIELD_WORDS)

# Từ đứng NGAY SAU tên một tiếng biến nó thành từ ghép, không còn là tên người:
# ngân hàng / ngân sách / ngân quỹ, nhi đồng, thu nhập, an toàn… Rẻ hơn nhiều
# so với gắn bộ nhận dạng tên riêng, và mỗi lần gặp ca mới chỉ cần thêm một từ.
_COMPOUND_NEXT = {"hang", "sach", "quy", "khoan", "dong", "khoa", "nhap", "hoi", "toan",
    "ninh", "hoat", "vien", "te", "sau", "truoc", "nay", "kia", "mot", "kho", "phieu", "luong", "moi"}
# 'ngân HÀNG', 'ngân SÁCH', 'nhi ĐỒNG', 'mai MỐI': tiếng sau ghép thành từ thường —
# 2.4/1.7/1.9 trong 40 kịch bản (11/09/2026) nhắc 'tài khoản ngân hàng' và bị
# kéo nguyên bộ hồ sơ nhân sự Ngân vào nguồn, đẩy đoạn luật ra ngoài.
# Từ đứng NGAY TRƯỚC tên một tiếng biến nó thành từ ghép: thương MẠI, ngày MAI,
# sáng MAI, hôm SAU/MAI, tương LAI… (bỏ dấu thì "mại" = "mai").
_COMPOUND_PREV = {"thuong", "ngay", "sang", "chieu", "toi", "hom", "tuong", "sau"}

# Cụm thời gian nuốt trọn tên người: "ngày mai", "sáng mai"… Bỏ đi trước khi dò.
_TIME_PHRASES = ("ngay mai", "sang mai", "chieu mai", "toi mai", "mai mot",
                 "hom nay", "hom qua", "tuan sau", "thang sau")


def detect_staff_person(question, names) -> list[str]:
    """Tên các bộ hồ sơ nhân sự được nhắc ĐÍCH DANH trong câu hỏi.

    Hàm thuần (nhận sẵn danh sách tên) để test không cần CSDL.

    Vì sao cần: câu "chi tiết Mai" hỏi về MỘT CON NGƯỜI, không phải hỏi quân
    số. Không nhận ra điều đó thì router coi nó là câu nhân sự nói chung và trả
    lại đúng bảng đếm vừa hiện ở lượt trước (ca thật 21/08/2026) — người dùng
    hỏi mà nhận lại y nguyên câu trả lời cũ, tưởng bot hỏng.
    """
    q = _fold(question)
    for phrase in _TIME_PHRASES:
        q = q.replace(phrase, " ")
    # Bỏ dấu câu dính vào tiếng: "tài khoản ngân hàng." → tiếng sau "hang."
    # không khớp "hang" trong _COMPOUND_NEXT và Ngân thành nhân viên (2.4
    # trong 40 kịch bản, 11/09/2026).
    tokens = re.findall(r"[^\W_]+", q)
    if not tokens:
        return []
    has_context = any(w in q for w in PERSON_CONTEXT_WORDS)
    found: list[str] = []
    for name in names or []:
        name_tokens = _fold(name).split()
        if not name_tokens:
            continue
        for start in range(len(tokens) - len(name_tokens) + 1):
            if tokens[start:start + len(name_tokens)] != name_tokens:
                continue
            if len(name_tokens) == 1:
                # Tên một tiếng: cần tín hiệu hồ sơ cá nhân và không được là
                # nửa đầu HAY nửa sau của một từ ghép thông dụng. "Luật Thương
                # MẠI" bỏ dấu thành "mai" — 06/09/2026 câu hỏi về Luật Thương
                # mại kéo nguyên bộ hồ sơ (CCCD, bằng đại học, HĐLĐ) của nhân
                # viên Mai vào nguồn.
                after = tokens[start + 1] if start + 1 < len(tokens) else ""
                before = tokens[start - 1] if start > 0 else ""
                if (not has_context or after in _COMPOUND_NEXT
                        or before in _COMPOUND_PREV):
                    continue
            if name not in found:
                found.append(name)
            break
    return found


def _tree_staff_lines(rows):
    """Câu trả lời đếm nhân sự THEO CÂY: mỗi bộ một người, chi tiết nằm trong bộ.

    Cố ý nói rõ nguồn là cây thư mục (không phải sổ nhân sự chính thức) và mời
    hỏi tiếp vào từng bộ — đúng cách chủ dự án vận hành kho: "tôi tự up bộ hồ
    sơ lên cây, bot biết bao nhiêu bộ là bấy nhiêu nhân sự"."""
    lines = [f"Theo cây thư mục **8. HỒ SƠ NHÂN SỰ**, HDS đang có "
             f"**{len(rows)} bộ hồ sơ = {len(rows)} nhân sự** "
             f"(tính đến {date.today()}):"]
    for person, n in rows:
        lines.append(f"- **{person}** — {n} giấy tờ trong bộ")
    lines.append("Chi tiết từng người nằm trong bộ hồ sơ — hỏi tiếp kiểu "
                 "“sơ yếu lý lịch của Ngân” hay “HĐLĐ của Nhi” để mình đọc "
                 "đúng bộ.")
    return lines


def _active_accounts():
    """Tài khoản phần mềm đang hoạt động, tách hẳn khỏi dữ liệu nhân sự HR."""
    with db.session(role="internal") as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT u.full_name, u.role,
                                  coalesce(string_agg(d.name, ', ' ORDER BY d.name), '')
                             FROM users u
                             LEFT JOIN user_departments ud ON ud.user_id=u.id
                             LEFT JOIN departments d ON d.id=ud.department_id
                            WHERE u.active
                              AND u.role NOT IN ('client_free','client_plus','client_pro')
                            GROUP BY u.id,u.full_name,u.role ORDER BY u.full_name""")
            return cur.fetchall()


def _employees_with_latest_contract():
    """Đọc sổ nhân sự chuẩn. Trả [] khi máy chủ chưa chạy migration mới.

    Không suy người lao động từ `users`: một người có thể chưa có tài khoản,
    hoặc một tài khoản kỹ thuật không phải một lao động.
    """
    try:
        with db.session(role="internal") as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT e.id,e.employee_code,e.full_name,e.title,d.name,
                                      e.employment_status,e.active,
                                      ec.contract_no,ec.start_date,ec.end_date,ec.status
                                 FROM employees e
                                 LEFT JOIN departments d ON d.id=e.department_id
                                 LEFT JOIN LATERAL (
                                   SELECT c.contract_no,c.start_date,c.end_date,c.status
                                     FROM employment_contracts c
                                    WHERE c.employee_id=e.id
                                    ORDER BY c.start_date DESC NULLS LAST,c.id DESC LIMIT 1
                                 ) ec ON true
                                WHERE e.active
                                  AND coalesce(e.employment_status,'working')
                                      NOT IN ('terminated','inactive')
                                ORDER BY e.full_name""")
                return cur.fetchall()
    except Exception as e:  # noqa: BLE001 — chưa migration thì rơi về cây thư mục
        log.warning("Không đọc được sổ nhân sự (employees): %s", e)
        return []


def _contract_is_current(row):
    """Hiệu lực HĐLĐ được tính từ trạng thái + ngày, không tin riêng một cột."""
    start_date, end_date, status = row[8], row[9], (row[10] or "").lower()
    today = date.today()
    if not row[7] or status in {"expired", "terminated", "cancelled", "inactive"}:
        return False
    if start_date and start_date > today:
        return False
    if end_date and end_date < today:
        return False
    return status in {"active", "valid", "effective", ""}


def structured_answer(question, channel, client_id=None, dept_ids=None,
                      is_banqt=False, can_finance=False, history=None, state=None,
                      person_index=None, role=None, dept_codes=None):
    """Trả lời xác định cho dữ liệu vận hành; `None` nghĩa là chuyển sang RAG.

    Hàm này là cổng chống bịa: câu đếm/danh sách không đi qua model sinh văn
    bản. Kết quả luôn ghi rõ phạm vi, ngày chốt và loại dữ liệu đang đếm.

    `person_index` (tên bộ hồ sơ → mã tài liệu) do rag.prepare truyền xuống để
    khỏi truy vấn hai lần cùng một thứ; None thì tự lấy khi cần — khi đó
    `role`/`dept_codes` đi tiếp vào staff_person_index để lọc theo ma trận quyền.
    """
    if channel != "internal":
        return None
    intent = infer_intent(question, history=history, state=state)
    if not intent:
        return None

    next_state = {"intent": intent, "updated_on": date.today().isoformat()}

    if intent == "client_roster":
        with db.session(role="internal", dept_ids=dept_ids, is_banqt=is_banqt,
                        can_finance=can_finance) as conn:
            with conn.cursor() as cur:
                if is_banqt:
                    cur.execute("SELECT count(*) FROM clients")
                    total = cur.fetchone()[0]
                    cur.execute("""SELECT c.name,c.code,d.name FROM clients c
                                   LEFT JOIN departments d ON d.id=c.department_id
                                   ORDER BY c.name""")
                else:
                    cur.execute("""SELECT count(*) FROM clients
                                   WHERE department_id=ANY(%s) OR department_id IS NULL""",
                                (dept_ids or [-1],))
                    total = cur.fetchone()[0]
                    cur.execute("""SELECT c.name,c.code,d.name FROM clients c
                                   LEFT JOIN departments d ON d.id=c.department_id
                                   WHERE c.department_id=ANY(%s) OR c.department_id IS NULL
                                   ORDER BY c.name""", (dept_ids or [-1],))
                rows = cur.fetchall()
        scope = "toàn công ty" if is_banqt else "trong phạm vi phòng bạn phụ trách"
        lines = [f"HDS có **{total} khách hàng {scope}** (tính đến {date.today()})."]
        lines += [f"- {name}" + (f" — mã {code}" if code else "")
                  + (f", phòng {dept}" if dept else "") for name, code, dept in rows]
        # 20/08/2026: in đủ danh sách, không cắt 60 dòng nữa.
        return {
            "answer": "\n".join(lines), "answer_mode": "structured",
            "grounding_status": "verified",
            "evidence": [_system_evidence("Danh mục khách hàng HDS", "clients",
                                          f"COUNT={total}; phạm vi={scope}")],
            "state": next_state,
        }

    if intent == "matter_alerts":
        with db.session(role="internal", dept_ids=dept_ids, is_banqt=is_banqt,
                        can_finance=can_finance) as conn:
            with conn.cursor() as cur:
                lines = _alerts_block(cur, dept_ids, is_banqt)
                lines += _master_alerts_block(cur, dept_ids, is_banqt)
        return {
            "answer": "\n".join(lines), "answer_mode": "structured",
            "grounding_status": "verified",
            "evidence": [_system_evidence("Cảnh báo vụ việc HDS", "v_matter_alerts",
                                          lines[0])],
            "state": next_state,
        }

    if intent == "doc_inventory":
        # RLS trên documents áp theo phiên: mỗi người chỉ đếm được đúng phần
        # kho mình được xem (công nợ, hồ sơ phòng khác tự bị loại).
        wanted = _requested_doc_types(_fold(_topic_question(question, history)))
        if not wanted and state:
            # Câu hỏi tiếp "liệt kê" không nêu loại — dùng lại loại của lượt
            # trước. Trước đây rơi về bảng toàn kho nên "án lệ có mấy bộ" rồi
            # "liệt kê" nhận lại Y NGUYÊN bảng đếm cũ (20/08/2026).
            wanted = [dt for dt in (state.get("doc_types") or [])
                      if isinstance(dt, str)]
        with db.session(role="internal", dept_ids=dept_ids, is_banqt=is_banqt,
                        can_finance=can_finance) as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT coalesce(doc_type,'other') AS dt, count(*)
                                 FROM documents
                                WHERE approved AND label_verified
                                  AND coalesce(active,true)
                                GROUP BY 1 ORDER BY count(*) DESC, 1""")
                rows = cur.fetchall()
                titles = {}
                if wanted:
                    # Hỏi đích danh một loại thì phải THẤY TÊN từng bộ — con số
                    # trần bắt người ta hỏi thêm một lượt vô ích.
                    # Chỉ kéo tối đa INVENTORY_LIST_MAX tên mỗi loại (mới nhất
                    # trước) — đếm vẫn lấy từ `rows`, đủ con số thật.
                    cur.execute("""SELECT dt, title FROM (
                                     SELECT coalesce(doc_type,'other') AS dt, title,
                                            row_number() OVER (
                                              PARTITION BY coalesce(doc_type,'other')
                                              ORDER BY created_at DESC, title) AS rn
                                       FROM documents
                                      WHERE approved AND label_verified
                                        AND coalesce(active,true)
                                        AND coalesce(doc_type,'other')=ANY(%s)) x
                                    WHERE %s <= 0 OR rn <= %s
                                    ORDER BY dt, title""",
                                (wanted, INVENTORY_LIST_MAX, INVENTORY_LIST_MAX))
                    for dt, title in cur.fetchall():
                        titles.setdefault(dt, []).append(title)
                unlearned = 0
                if wanted:
                    try:
                        cur.execute("""SELECT count(*) FROM ingest_failures
                                        WHERE resolved_at IS NULL""")
                        unlearned = cur.fetchone()[0]
                    except Exception as e:  # noqa: BLE001
                        log.warning("Không đếm được file lỗi trích xuất: %s", e)
                        unlearned = 0
        lines = _inventory_lines(wanted, rows, titles, unlearned)
        next_state["doc_types"] = wanted
        total = sum(n for _, n in rows)
        return {
            "answer": "\n".join(lines), "answer_mode": "structured",
            "grounding_status": "verified",
            "evidence": [_system_evidence(
                "Kho tài liệu HDS", "documents",
                f"tổng={total}" + (f"; loại được hỏi={', '.join(wanted)}" if wanted else ""))],
            "state": next_state,
        }

    if intent == "account_directory":
        # Chỉ đọc bảng users khi thật sự hỏi về TÀI KHOẢN. Gọi vô điều kiện như
        # trước là mỗi câu hỏi nhân sự phải cõng thêm một truy vấn không dùng.
        accounts = _active_accounts()
        lines = [f"Hệ thống có **{len(accounts)} tài khoản nội bộ đang hoạt động** "
                 f"(tính đến {date.today()}). Đây là tài khoản phần mềm, không phải quân số HR."]
        if is_banqt:
            lines += [f"- {name or '(chưa đặt tên)'} — {ROLE_VN.get(role, role)}"
                      + (f", phòng {depts}" if depts else "")
                      for name, role, depts in accounts]
        return {
            "answer": "\n".join(lines), "answer_mode": "structured",
            "grounding_status": "verified",
            "evidence": [_system_evidence("Tài khoản nội bộ HDS", "users.active",
                                          f"COUNT={len(accounts)}")],
            "state": next_state,
        }

    tree_index = None
    if intent in ("staff_directory", "employment_contract"):
        tree_index = (person_index if person_index is not None
                      else staff_person_index(dept_ids, is_banqt, can_finance,
                                              role=role, dept_codes=dept_codes))
        # Câu nêu ĐÍCH DANH một người ("chi tiết Mai", "HĐLĐ của Ngân") hỏi về
        # MỘT CON NGƯỜI, không phải quân số — trả bảng đếm là trả lạc đề, và
        # nếu vừa trả bảng đó ở lượt trước thì người dùng nhận lại y nguyên câu
        # cũ (ca thật 21/08/2026). Trả None để rơi xuống tra cứu: rag.prepare
        # ghim đúng bộ hồ sơ của người đó rồi model đọc nội dung mà trả lời.
        if detect_staff_person(question, list(tree_index or {})):
            return None

    employees = _employees_with_latest_contract()
    if not employees and intent == "staff_directory":
        # Chưa nhập sổ nhân sự thì CÂY THƯ MỤC là nguồn sự thật (nguyên tắc
        # 21/08/2026): mỗi thư mục con trong "8. HỒ SƠ NHÂN SỰ" là MỘT BỘ hồ
        # sơ = MỘT nhân sự — giống mỗi thư mục [MÃ] ngăn 9 là một khách. Đếm
        # bộ bằng SQL, chính xác và không cho model cơ hội gộp tài khoản đăng
        # nhập thành người (lỗi "06 nhân sự" 21/08).
        #
        # NHƯNG bảng này chỉ ĐẾM. Hỏi tiếp đòi CHI TIẾT ("chi tiết từng người",
        # "họ làm gì") mà trả lại đúng bảng vừa hiện là câu trả lời chết: người
        # dùng thấy bot lặp lại chính nó. Lúc đó nhường cho tra cứu đọc nội
        # dung trong các bộ hồ sơ — khác nhánh sổ employees, vốn tự liệt kê
        # được chức danh/phòng ban nên bảng của nó đã là chi tiết.
        if (state or {}).get("intent") == "staff_directory" and _detail_intent(
                _fold(question)):
            return None
        rows = [(person, len(ids)) for person, ids in (tree_index or {}).items()]
        if rows:
            lines = _tree_staff_lines(rows)
            return {
                "answer": "\n".join(lines), "answer_mode": "structured",
                "grounding_status": "verified",
                "evidence": [_system_evidence(
                    "Cây thư mục HỒ SƠ NHÂN SỰ", "documents.person_folder",
                    f"SỐ BỘ={len(rows)}; " + ", ".join(
                        f"{p}={n}" for p, n in rows))],
                "state": next_state,
            }
    if not employees:
        # Không có sổ, cây cũng chưa có bộ nào (hoặc câu về HĐLĐ cần sổ thật).
        # Trả None để rơi xuống luồng tra tài liệu, thay vì chặn người dùng
        # bằng một câu từ chối trong khi tài liệu đang nằm sẵn trong kho.
        return None

    if intent == "employment_contract":
        current = [row for row in employees if _contract_is_current(row)]
        lines = [f"Có **{len(current)}/{len(employees)} người có HĐLĐ còn hiệu lực** "
                 f"tính đến {date.today()}."]
        if is_banqt:
            for row in employees:
                state_text = "còn hiệu lực" if _contract_is_current(row) else "không còn hiệu lực/chưa có dữ liệu"
                period = ""
                if row[8] or row[9]:
                    period = f" ({row[8] or '?'} → {row[9] or 'không xác định thời hạn'})"
                lines.append(f"- {row[2]} — {row[7] or 'chưa có số HĐ'}: {state_text}{period}")
        return {
            "answer": "\n".join(lines), "answer_mode": "structured",
            "grounding_status": "verified",
            "evidence": [_system_evidence("Sổ hợp đồng lao động HDS",
                                          "employees + employment_contracts",
                                          f"Còn hiệu lực={len(current)}; tổng nhân sự={len(employees)}")],
            "state": next_state,
        }

    # staff_directory
    lines = [f"HDS có **{len(employees)} nhân sự đang hoạt động** trong sổ nhân sự "
             f"(tính đến {date.today()})."]
    if is_banqt:
        lines += [f"- {row[2]}" + (f" — {row[3]}" if row[3] else "")
                  + (f", phòng {row[4]}" if row[4] else "") for row in employees]
    else:
        lines.append("Danh sách họ tên chỉ hiển thị cho Ban quản trị; bạn đang xem số tổng hợp.")
    return {
        "answer": "\n".join(lines), "answer_mode": "structured",
        "grounding_status": "verified",
        "evidence": [_system_evidence("Sổ nhân sự HDS", "employees",
                                      f"COUNT={len(employees)}")],
        "state": next_state,
    }


def build(question, channel, client_id=None, dept_ids=None, is_banqt=False,
          can_finance=False, history=None, role=None, dept_codes=None):
    """Khối 'DỮ LIỆU CÔNG TY' để ghép vào prompt. Trả '' nếu không có gì liên quan.

    `role` (cấp bậc: tro_ly, chuyen_vien…) và `dept_codes` (mã phòng) đưa hồ
    sơ nhân sự qua ma trận quyền mở access_rules — không mở được thì chỉ còn
    con số, không tên người, không nội dung (A2, 11/11/2026). role=None (lời
    gọi cũ chưa truyền) → chỉ Ban QT còn thấy hồ sơ nhân sự (fail-closed).

    channel='public'  → luôn trả '' (khách lạ trên website, không đưa dữ liệu nào)
    channel='portal'  → chỉ đúng khách đang đăng nhập, không có ghi chú nội bộ,
                        không có file tổng hợp, không có công nợ
    channel='internal'→ nhận diện khách/vụ trong câu hỏi, kèm hồ sơ 360°, file
                        tổng hợp, và công nợ nếu người hỏi được cấp quyền;
                        thêm danh sách khách / quân số nhân sự / cảnh báo hạn
                        khi câu hỏi hướng về các nội dung đó
    """
    try:
        # Kênh HDS Work: khối này đọc bằng mức internal (mọi khách, nhân sự, thời
        # hạn vụ) nên KHÔNG được chạy — nguồn chỉ đến từ đoạn đã qua phạm vi vụ.
        if channel in ("public", "work", "work_khach"):
            return ""

        if channel == "portal":
            if not client_id:
                return ""
            with db.session(role="client", client_id=client_id) as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT id, name, code FROM clients WHERE id = %s", (client_id,))
                    row = cur.fetchone()
                    if not row:
                        return ""
                    lines = _client_lines(cur, row[0], row[1], row[2], internal=False)
            head = ("DỮ LIỆU HỒ SƠ CỦA BẠN (truy vấn trực tiếp hệ thống HDS, "
                    f"thời điểm {date.today()}):")
            return head + "\n" + "\n".join(lines)

        with db.session(role="internal", dept_ids=dept_ids, is_banqt=is_banqt,
                        can_finance=can_finance) as conn:
            with conn.cursor() as cur:
                # Câu hỏi tiếp ngắn gọn thì vay chủ đề của lượt trước, để nhận
                # diện chủ đề không bị rơi ở lượt thứ hai.
                topic = _topic_question(question, history)
                # Nhận diện KHÁCH chỉ vay 1 lượt gần nhất — trả lời bằng số liệu
                # của khách khác còn tệ hơn là không nhận ra khách nào.
                found = detect_clients(cur, _topic_question(question, history, turns=1),
                                       dept_ids, is_banqt)
                seen = {c[0] for c in found}
                for c in detect_clients_by_matter(cur, question, dept_ids, is_banqt):
                    if c[0] not in seen:
                        found.append(c)
                        seen.add(c[0])
                # Dùng CHỦ ĐỀ (đã vay lượt trước nếu là câu hỏi tiếp) cho mọi
                # nhận diện bên dưới — không dùng câu gốc, vì câu tiếp kiểu
                # "chi tiết từng cá nhân" tự nó không chứa từ khoá nào.
                q_folded = _fold(topic)

                # Câu PHÁP LUẬT / tình huống (cùng chốt infer_intent dùng) không
                # nạp các khối vận hành chung (danh sách khách, nhân sự, cảnh
                # báo hạn). "Người lao động … phải báo trước BAO NHIÊU ngày?"
                # khớp _staff_intent nên kéo trọn hồ sơ nhân sự HDS (~290 nghìn
                # ký tự) vào prompt — vượt cửa sổ, Ollama cắt PHẦN ĐẦU, mất luôn
                # Điều 35 BLLĐ ở Nguồn 1 (đo 01/11/2026: 7/48 câu mẫu, có câu
                # thật của nhân viên 27/10). Xét trên CHỦ ĐỀ để câu hỏi tiếp ngắn
                # sau một câu luật cũng không kéo vào. Khách nêu đích danh và hồ
                # sơ người được nhắc tên vẫn nạp như cũ.
                cau_luat = _legal_or_scenario_question(q_folded)

                # "Liệt kê khách kèm dịch vụ/chi tiết" mà không nêu tên khách cụ
                # thể: bung hồ sơ ĐẦY ĐỦ từng khách trong phạm vi (dịch vụ đã
                # dùng, vụ việc, tài liệu) — miễn là ít khách. Nhờ vậy bot mở
                # được thông tin bên trong thay vì chỉ đọc danh sách tên.
                expand_all = False
                qua_nhieu_khach = False
                if (not found and not cau_luat and _roster_intent(q_folded)
                        and _detail_intent(q_folded)):
                    # Quá ROSTER_DETAIL_MAX khách thì KHÔNG bung: danh sách tên
                    # đủ (_roster_block bên dưới) + lời mời hỏi từng khách.
                    probe = (ROSTER_DETAIL_MAX + 1) if ROSTER_DETAIL_MAX > 0 else None
                    visible = _visible_clients(cur, dept_ids, is_banqt, limit=probe)
                    if visible and (ROSTER_DETAIL_MAX <= 0
                                    or len(visible) <= ROSTER_DETAIL_MAX):
                        found = visible
                        expand_all = True
                    elif visible:
                        qua_nhieu_khach = True

                cap = ROSTER_DETAIL_MAX if expand_all else MAX_CLIENTS
                picked = found[:cap] if cap and cap > 0 else found
                want_detail = _detail_intent(q_folded)
                blocks = [_client_lines(cur, cid, name, code, internal=True,
                                       can_finance=can_finance, share=len(picked),
                                       detail=want_detail)
                          for cid, name, code in picked]
                if len(found) > len(picked):
                    # Cắt thì phải TỰ KHAI: model cần biết còn khách nào bị bỏ
                    # lại để nói rõ với người hỏi, thay vì so sánh 4 khách bằng
                    # dữ liệu của 3 khách như thể đã đủ.
                    left_out = ", ".join(name for _, name, _ in found[len(picked):])
                    blocks.append([
                        f"### LƯU Ý: câu hỏi nhắc tới {len(found)} khách nhưng chỉ "
                        f"nạp được hồ sơ {len(picked)} khách đầu (giới hạn ngữ cảnh). "
                        f"CHƯA nạp: {left_out}. Nói rõ điều này và mời hỏi riêng "
                        "từng khách còn lại."])
                # Danh sách tên thu gọn: chỉ thêm khi câu roster mà KHÔNG bung
                # chi tiết (câu đếm thuần, hoặc quá nhiều khách để bung).
                if _roster_intent(q_folded) and not expand_all and not cau_luat:
                    blocks.append(_roster_block(cur, dept_ids, is_banqt))
                    if qua_nhieu_khach:
                        blocks.append([
                            f"### LƯU Ý: phạm vi có hơn {ROSTER_DETAIL_MAX} khách nên "
                            "chỉ nạp DANH SÁCH TÊN, chưa nạp dịch vụ/hợp đồng của "
                            "từng khách. Nói rõ điều này và mời hỏi theo tên hoặc "
                            "mã từng khách để xem chi tiết."])
                if _staff_intent(q_folded) and not cau_luat:
                    blocks.append(_staff_block(cur, is_banqt, role=role, dept_ids=dept_ids,
                                               can_finance=can_finance,
                                               dept_codes=dept_codes))
                if _alert_intent(q_folded) and not cau_luat:
                    blocks.append(_alerts_block(cur, dept_ids, is_banqt))
                    mdk = _master_alerts_block(cur, dept_ids, is_banqt)
                    if mdk:
                        blocks.append(mdk)
                # Câu hỏi nhắc tới file đang LỖI trích xuất trong kho: nói rõ
                # "có file nhưng chưa đọc được" — dùng CÂU GỐC vì tên riêng
                # trong câu chính là chìa khớp với thư mục/tên file.
                unreadable = _unreadable_block(cur, question)
                if unreadable:
                    blocks.append(unreadable)
                # BẢN ĐỒ KHO nạp MỌI câu nội bộ (20/08/2026): bot luôn biết cây
                # thư mục và kho có gì — kể cả khi câu hỏi không đụng dữ liệu
                # khách/nhân sự nào.
                warehouse = _warehouse_block(cur, dept_ids=dept_ids, is_banqt=is_banqt,
                                             can_finance=can_finance, role=role,
                                             dept_codes=dept_codes)
                if warehouse:
                    blocks.append(warehouse)
                if not blocks:
                    return ""

        head = ("DỮ LIỆU CÔNG TY (truy vấn trực tiếp hệ thống HDS, "
                f"thời điểm {date.today()}):")
        return head + "\n" + "\n".join("\n".join(b) for b in blocks)
    except Exception as e:  # noqa: BLE001
        # Thiếu dữ liệu công ty thì bot vẫn phải trả lời được bằng tài liệu.
        # Không để lỗi ở đây làm sập cả lượt hỏi — nhưng phải để lại dấu: lỗi
        # SQL ở đây trông y như "câu hỏi không dính dữ liệu công ty".
        log.warning("Không dựng được khối DỮ LIỆU CÔNG TY: %s", e)
        return ""
