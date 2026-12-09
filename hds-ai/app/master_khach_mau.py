"""master_khach_mau.py — Mẫu Excel "Master Data khách hàng" (04/12/2026).

Vì sao có: chủ dự án muốn mỗi khách có một bảng tổng hợp có cấu trúc để AI nắm
tổng quan (hiện trạng, thay thế, hiệu lực, rủi ro, dịch vụ HDS, mẫu hợp đồng).
Mô-đun này là NGUỒN DUY NHẤT của cấu trúc bảng: vừa sinh tệp mẫu để tải về
(GET /master-khach/mau), vừa cho bộ nhập (app/master_khach.py) biết cột nào là
ngày / tiền / tỷ lệ. Dòng 2 mỗi tab là khoá cột cho máy, dòng 3 là cờ nạp AI
(Có / Không / Mật) — bộ nhập đọc hai dòng này, không đoán theo tên cột.

Dữ liệu ví dụ là HƯ CẤU (công ty ABC, luật sư A/B/C): kho công khai, không ghi
tên khách thật vào đây.
"""
import re, sys, datetime as dt
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.formatting.rule import CellIsRule
from openpyxl.comments import Comment

D = lambda s: dt.date.fromisoformat(s) if s else None
FONT = "Arial"
NAVY = "1F2A44"
F_HEAD = Font(name=FONT, bold=True, color="FFFFFF", size=10)
F_KEY = Font(name=FONT, italic=True, color="7F7F7F", size=8)
F_BODY = Font(name=FONT, size=10)
F_INPUT = Font(name=FONT, size=10, color="0000FF")
FILL_HEAD = PatternFill("solid", fgColor=NAVY)
FILL_KEY = PatternFill("solid", fgColor="F2F2F2")
FILL_F = PatternFill("solid", fgColor="EDEDED")
FILL_AI = {"Có": PatternFill("solid", fgColor="E2EFDA"),
           "Không": PatternFill("solid", fgColor="F2F2F2"),
           "Mật": PatternFill("solid", fgColor="F8CBAD")}
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical="top")

# ---------------- Danh mục ----------------
DM = {
    "duyet": ["Đã duyệt", "Chờ duyệt"],
    "cokhong": ["Có", "Không"],
    "loai_hinh": ["Công ty cổ phần", "Công ty TNHH một thành viên", "Công ty TNHH hai thành viên trở lên",
                  "Công ty hợp danh", "Doanh nghiệp tư nhân"],
    "co_cau": ["ĐHĐCĐ - HĐQT - BKS - TGĐ", "ĐHĐCĐ - HĐQT (có UB kiểm toán) - TGĐ",
               "HĐTV - Chủ tịch HĐTV - GĐ/TGĐ", "Chủ sở hữu - Chủ tịch công ty - GĐ/TGĐ"],
    "doi_tuong": ["Cá nhân", "Tổ chức"],
    "tt_von": ["Đã góp đủ", "Góp một phần", "Chưa góp", "Không áp dụng"],
    "loai_hdld": ["Không xác định thời hạn", "Xác định thời hạn", "Thử việc", "Hợp đồng dịch vụ / CTV"],
    "nda": ["Không", "Có NDA", "Có NDA + NCA"],
    "loai_shtt": ["Nhãn hiệu", "Sáng chế", "Giải pháp hữu ích", "Kiểu dáng công nghiệp", "Quyền tác giả", "Tên miền", "Bí mật kinh doanh"],
    "tt_shtt": ["Đang thẩm định", "Đã cấp bằng", "Bị từ chối", "Đang gia hạn", "Hết hiệu lực"],
    "loai_vb_hd": ["Hợp đồng gốc", "Phụ lục", "Biên bản thanh lý", "Thoả thuận chấm dứt"],
    "loai_hd": ["Dịch vụ", "Mua bán hàng hoá", "Thuê / cho thuê", "Đầu tư / góp vốn", "Chuyển nhượng vốn/cổ phần",
                "Li-xăng / chuyển giao công nghệ", "Vay / bảo đảm", "Bảo mật (NDA)", "Khác"],
    "th_hd": ["Đang thực hiện", "Tạm dừng", "Đang tranh chấp", "Đã hoàn thành", "Đã thanh lý"],
    "loai_vv": ["Công văn đến", "Công văn đi", "Thư tư vấn HDS", "Thanh tra / kiểm tra", "Khiếu nại", "Tranh chấp - trọng tài", "Tranh chấp - toà án"],
    "uu_tien": ["Cao", "Trung bình", "Thấp"],
    "tt_vv": ["Đang xử lý", "Chờ phản hồi", "Hoàn thành", "Đã đóng"],
    "loai_dv": ["Tư vấn thường xuyên (retainer)", "Doanh nghiệp / ĐKKD", "Sở hữu trí tuệ", "Lao động", "Thuế",
                "Soạn / rà soát hợp đồng", "Giấy phép con", "M&A / Due diligence", "Tranh tụng / trọng tài"],
    "phi": ["Trọn gói", "Theo giờ", "Phí tháng (retainer)", "Theo vụ việc", "Theo kết quả"],
    "tt_dv": ["Đang thực hiện", "Đã hoàn thành", "Tạm dừng", "Chấm dứt"],
    "loai_mau": ["Hợp đồng lao động", "NDA / NCA", "Hợp đồng dịch vụ (bán)", "Hợp đồng mua (đầu vào)", "Điều lệ / Quy chế", "Biên bản / Nghị quyết", "Khác"],
    "ben_soan": ["HDS soạn", "Khách tự soạn", "Mẫu của đối tác", "Mẫu nhà nước ban hành"],
    "tt_mau": ["Đang dùng", "Đang sửa", "Ngừng dùng"],
    "chu_ky": ["Hằng năm", "6 tháng", "Hằng quý", "Hằng tháng", "Một lần"],
    "phan_he": ["ĐKKD", "Cổ đông & quản trị", "Nhân sự", "SHTT", "Giấy phép", "Hợp đồng", "Vụ việc", "Thuế", "Khác"],
    "tt_rr": ["Mở", "Đang xử lý", "Chấp nhận rủi ro", "Đã đóng"],
    "xac_nhan": ["Đã xác nhận", "Chờ luật sư HDS xác nhận"],
    "nguon_rr": ["Luật sư HDS", "AI gợi ý", "Khách báo", "Cơ quan nhà nước"],
    "hanh_dong": ["Thêm mới", "Cập nhật (phiên bản mới)", "Sửa lỗi nhập liệu", "Chấm dứt hiệu lực"],
    "trang_thai": ["Đang hiệu lực", "Sắp hết hạn", "Đã thay thế", "Hết hiệu lực", "Chờ duyệt"],
}

# ---------------- Công thức dùng chung ----------------
# Trạng thái tự tính: không gõ tay vì trạng thái gõ tay cũ đi mà không ai biết
# (bảng gốc: HĐ hết hạn 2025-08-31 vẫn ghi "Đang hiệu lực").
ST_KHONG_HAN = ('=IF({bi_thay_the_boi}<>"","Đã thay thế",IF({tinh_trang_duyet}="Chờ duyệt","Chờ duyệt",'
                'IF({ngay_cham_dut}<>"","Hết hiệu lực","Đang hiệu lực")))')
ST_CO_HAN = ('=IF({bi_thay_the_boi}<>"","Đã thay thế",IF({tinh_trang_duyet}="Chờ duyệt","Chờ duyệt",'
             'IF({ngay_cham_dut}<>"","Hết hiệu lực",IF({han_ke_tiep}="","Đang hiệu lực",'
             'IF({han_ke_tiep}<TODAY(),"Hết hiệu lực",IF({han_ke_tiep}-TODAY()<=90,"Sắp hết hạn","Đang hiệu lực"))))))')
CON_NGAY = '=IF(OR({han_ke_tiep}="",{trang_thai}="Đã thay thế",{trang_thai}="Hết hiệu lực"),"",{han_ke_tiep}-TODAY())'
MA_BAN_GHI = '={ma_thuc_the}&"-v"&{phien_ban}'

def dau(prefix_note):
    return [
        ("Mã bản ghi", "ma_ban_ghi", "Có", 22, "F:" + MA_BAN_GHI, "Tự ghép = Mã thực thể + phiên bản. Không gõ tay."),
        ("Mã KH", "ma_kh", "Có", 16, "t", "KH-<mã số doanh nghiệp 10 số>. Định dạng văn bản để giữ số 0 đầu."),
        ("Mã thực thể", "ma_thuc_the", "Có", 22, "t", prefix_note),
        ("Phiên bản", "phien_ban", "Có", 8, "n", "Số 1, 2, 3… tăng mỗi lần thay đổi trọng yếu."),
        ("Thay thế cho (mã bản ghi)", "thay_the_cho", "Có", 22, "t", "Bản ghi cũ mà dòng này thay thế."),
        ("Bị thay thế bởi (mã bản ghi)", "bi_thay_the_boi", "Có", 22, "t", "Điền khi có phiên bản mới; trạng thái tự chuyển 'Đã thay thế'."),
        ("Bản ghi đúng từ ngày", "ghi_tu", "Có", 12, "d", "Mốc của PHIÊN BẢN dữ liệu (không phải hiệu lực văn bản)."),
        ("Bản ghi đúng đến ngày", "ghi_den", "Có", 12, "d", "Để trống nếu là phiên bản hiện hành."),
        ("Tình trạng duyệt", "tinh_trang_duyet", "Có", 11, "L:duyet", "Dòng AI trích xuất để 'Chờ duyệt' tới khi luật sư duyệt."),
    ]

def duoi():
    return [
        ("Căn cứ pháp lý chi phối (số hiệu)", "can_cu_phap_ly", "Có", 26, "t", "Số hiệu văn bản luật trong kho HDS AI, để AI kiểm tra còn hiệu lực."),
        ("Nguồn tài liệu", "nguon", "Có", 32, "t", "Văn bản làm căn cứ cho dòng này."),
        ("Đường dẫn trong kho", "duong_dan", "Có", 34, "t", None),
        ("Người xác nhận", "nguoi_xac_nhan", "Có", 16, "t", None),
        ("Ngày xác nhận", "ngay_xac_nhan", "Có", 12, "d", None),
        ("Ghi chú", "ghi_chu", "Có", 30, "t", None),
    ]

def hieu_luc(tu_gia_han=False):
    c = [
        ("Ngày có hiệu lực", "ngay_hieu_luc", "Có", 12, "d", "Hiệu lực PHÁP LÝ của văn bản."),
        ("Ngày hết hạn", "ngay_het_han", "Có", 12, "d", "Theo văn bản; để trống nếu không thời hạn."),
    ]
    if tu_gia_han:
        c += [
            ("Tự gia hạn", "tu_gia_han", "Có", 9, "L:cokhong", None),
            ("Kỳ gia hạn (tháng)", "ky_gia_han", "Có", 9, "n", None),
            ("Báo trước từ chối (ngày)", "bao_truoc", "Có", 9, "n", None),
            ("Đã gửi từ chối gia hạn", "da_tu_choi", "Có", 9, "L:cokhong", None),
        ]
    c.append(("Ngày chấm dứt thực tế", "ngay_cham_dut", "Có", 12, "d", "Chấm dứt trước hạn, thanh lý, nghỉ việc…"))
    if tu_gia_han:
        han = ('=IF({ngay_het_han}="","",IF(AND({tu_gia_han}="Có",{da_tu_choi}<>"Có",N({ky_gia_han})>0,{ngay_het_han}<TODAY()),'
               'IF(EDATE({ngay_het_han},{ky_gia_han}*CEILING(DATEDIF({ngay_het_han},TODAY(),"m")/{ky_gia_han},1))>=TODAY(),'
               'EDATE({ngay_het_han},{ky_gia_han}*CEILING(DATEDIF({ngay_het_han},TODAY(),"m")/{ky_gia_han},1)),'
               'EDATE({ngay_het_han},{ky_gia_han}*(CEILING(DATEDIF({ngay_het_han},TODAY(),"m")/{ky_gia_han},1)+1))),{ngay_het_han}))')
        c.append(("Hạn kế tiếp (đã tính gia hạn)", "han_ke_tiep", "Có", 13, "F:" + han, "Tự cộng các kỳ tự gia hạn đã trôi qua."))
        c.append(("Hạn gửi văn bản từ chối gia hạn", "han_tu_choi", "Có", 13,
                  'F:=IF(AND({tu_gia_han}="Có",{da_tu_choi}<>"Có",{han_ke_tiep}<>""),{han_ke_tiep}-N({bao_truoc}),"")',
                  "Mốc cuối để báo không gia hạn; quá mốc này HĐ tự kéo thêm một kỳ."))
    else:
        c.append(("Hạn kế tiếp", "han_ke_tiep", "Có", 13, 'F:=IF({ngay_het_han}="","",{ngay_het_han})', None))
    c.append(("Còn (ngày)", "con_ngay", "Có", 8, "F:" + CON_NGAY, None))
    c.append(("Trạng thái hiệu lực", "trang_thai", "Có", 14, "F:" + ST_CO_HAN, "Tự tính. ≤90 ngày tới hạn = 'Sắp hết hạn'."))
    return c

TABS = []  # (tên, mô tả, cột, dòng mẫu)

# 1 ĐKKD
TABS.append(("1_DKKD", "Hồ sơ đăng ký doanh nghiệp: mỗi lần thay đổi GCN ĐKDN là một phiên bản.",
    dau("Với tab này = Mã KH (thực thể là chính công ty).") + [
        ("Mã khách trong HDS AI", "ma_hds_ai", "Có", 10, "t", "Mã thư mục khách trong kho HDS AI, để nối hai hệ thống."),
        ("Tên công ty tiếng Việt", "ten_vn", "Có", 34, "t", None),
        ("Tên nước ngoài", "ten_nn", "Có", 30, "t", None),
        ("Tên viết tắt", "ten_viet_tat", "Có", 14, "t", None),
        ("Mã số doanh nghiệp / MST", "mst", "Có", 13, "t", "Văn bản, đủ 10 số (giữ số 0 đầu)."),
        ("Ngày cấp lần đầu", "ngay_cap_dau", "Có", 12, "d", None),
        ("Lần thay đổi thứ", "lan_thay_doi", "Có", 8, "n", "0 = cấp lần đầu."),
        ("Nội dung thay đổi", "noi_dung_thay_doi", "Có", 26, "t", None),
        ("Loại hình doanh nghiệp", "loai_hinh", "Có", 18, "L:loai_hinh", None),
        ("Trụ sở chính (theo GCN)", "tru_so", "Có", 34, "t", "Ghi đúng như trên GCN."),
        ("Trụ sở - địa danh hiện hành", "tru_so_hien_hanh", "Có", 30, "t", "Địa danh sau sắp xếp đơn vị hành chính, nếu khác GCN."),
        ("Chi nhánh / VPĐD / ĐĐKD", "chi_nhanh", "Có", 30, "t", None),
        ("Vốn điều lệ (VNĐ)", "von_dieu_le", "Có", 16, "m", None),
        ("Ngành nghề chính", "nganh_chinh", "Có", 28, "t", None),
        ("Mã ngành chính", "ma_nganh", "Có", 8, "t", None),
        ("Người ĐDTPL - Họ tên", "ddtpl_ten", "Có", 18, "t", None),
        ("Người ĐDTPL - Chức danh", "ddtpl_chuc_danh", "Có", 14, "t", None),
        ("Người ĐDTPL - Số giấy tờ", "ddtpl_cccd", "Mật", 14, "t", "Dữ liệu cá nhân: không nạp vào AI."),
        ("Cơ cấu tổ chức quản lý", "co_cau", "Có", 26, "L:co_cau", None),
        ("Cơ quan đăng ký kinh doanh", "co_quan_dkkd", "Có", 22, "t", None),
        ("Ngày chấm dứt thực tế", "ngay_cham_dut", "Có", 12, "d", "Giải thể / chuyển đổi loại hình."),
        ("Trạng thái hiệu lực", "trang_thai", "Có", 14, "F:" + ST_KHONG_HAN, None),
    ] + duoi() + [
        ("Khoá tra cứu (tự tính)", "khoa_tra_cuu", "Không", 26, 'F:={ma_kh}&"|"&{trang_thai}', "Cột phụ cho tab Tóm tắt."),
    ],
    [
        dict(ma_kh="KH-0100000001", ma_thuc_the="KH-0100000001", phien_ban=1, bi_thay_the_boi="KH-0100000001-v2",
             ghi_tu=D("2020-03-15"), ghi_den=D("2023-11-20"), tinh_trang_duyet="Đã duyệt", ma_hds_ai="(điền)",
             ten_vn="CÔNG TY CỔ PHẦN CÔNG NGHỆ ABC",
             ten_nn="ABC TECHNOLOGY JOINT STOCK COMPANY", ten_viet_tat="ABC TECH JSC",
             mst="0100000001", ngay_cap_dau=D("2020-03-15"), lan_thay_doi=0, noi_dung_thay_doi="Cấp lần đầu",
             loai_hinh="Công ty cổ phần",
             tru_so="Số 1 Đường A, Phường B, TP. Hà Nội",
             chi_nhanh="Chưa có", von_dieu_le=10_000_000_000,
             nganh_chinh="Xuất bản phần mềm, lập trình máy vi tính và dịch vụ CNTT", ma_nganh="5820",
             ddtpl_ten="Nguyễn Văn An", ddtpl_chuc_danh="Tổng Giám đốc", ddtpl_cccd="001XXXXXXXXX",
             co_cau="ĐHĐCĐ - HĐQT - BKS - TGĐ", co_quan_dkkd="Sở KH&ĐT Hà Nội",
             nguon="GCN ĐKDN lần đầu số 0100000001 ngày 15/03/2020",
             duong_dan="Clients/KH-0100000001/01_DKKD/DKKD_LanDau_20200315.pdf"),
        dict(ma_kh="KH-0100000001", ma_thuc_the="KH-0100000001", phien_ban=2, thay_the_cho="KH-0100000001-v1",
             ghi_tu=D("2023-11-20"), tinh_trang_duyet="Đã duyệt", ma_hds_ai="(điền)",
             ten_vn="CÔNG TY CỔ PHẦN CÔNG NGHỆ ABC",
             ten_nn="ABC TECHNOLOGY JOINT STOCK COMPANY", ten_viet_tat="ABC TECH JSC",
             mst="0100000001", ngay_cap_dau=D("2020-03-15"), lan_thay_doi=2,
             noi_dung_thay_doi="Tăng vốn điều lệ 10 → 20 tỷ; mở chi nhánh TP.HCM", loai_hinh="Công ty cổ phần",
             tru_so="Số 1 Đường A, Phường B, TP. Hà Nội",
             tru_so_hien_hanh="(Cần xác nhận địa danh sau sắp xếp ĐVHC 2025)",
             chi_nhanh="Chi nhánh TP.HCM: Số 2 Đường C, Phường D, TP. Hồ Chí Minh",
             von_dieu_le=20_000_000_000,
             nganh_chinh="Xuất bản phần mềm, lập trình máy vi tính và dịch vụ CNTT", ma_nganh="5820",
             ddtpl_ten="Nguyễn Văn An", ddtpl_chuc_danh="Tổng Giám đốc", ddtpl_cccd="001XXXXXXXXX",
             co_cau="ĐHĐCĐ - HĐQT - BKS - TGĐ", co_quan_dkkd="Sở KH&ĐT Hà Nội",
             nguon="GCN ĐKDN thay đổi lần 2 ngày 20/11/2023",
             duong_dan="Clients/KH-0100000001/01_DKKD/DKKD_Lan2_20231120.pdf",
             nguoi_xac_nhan="LS. Nguyễn A", ngay_xac_nhan=D("2023-11-20")),
    ]))

# 2 Cổ đông
TABS.append(("2_Co_Dong_Quan_Tri", "Cổ đông, thành viên góp vốn, HĐQT, BKS, ban điều hành. Giữ cả phiên bản cũ để tra lịch sử sở hữu.",
    dau("CD-<mã số DN>-<3 số>, cố định cho một người suốt vòng đời.") + [
        ("Họ tên / Tên tổ chức", "ten", "Có", 22, "t", None),
        ("Vai trò pháp lý", "vai_tro", "Có", 26, "t", "Có thể nhiều vai trò, cách nhau bằng dấu ;"),
        ("Loại đối tượng", "loai_doi_tuong", "Có", 10, "L:doi_tuong", None),
        ("Số giấy tờ định danh", "so_dinh_danh", "Mật", 14, "t", "Dữ liệu cá nhân: không nạp vào AI."),
        ("Quốc tịch", "quoc_tich", "Có", 10, "t", None),
        ("Loại cổ phần / phần vốn góp", "loai_cp", "Có", 16, "t", None),
        ("Số lượng cổ phần", "so_cp", "Có", 12, "n", None),
        ("Giá trị vốn góp (VNĐ)", "gia_tri_von", "Có", 16, "m", None),
        ("Tỷ lệ sở hữu", "ty_le", "Có", 9, "p", "Số thập phân (0,35 hiển thị 35,00%)."),
        ("Thời điểm góp đủ vốn", "ngay_gop_du", "Có", 12, "d", "Để trống nếu không áp dụng; không ghi chữ."),
        ("Tình trạng thanh toán vốn", "tt_von", "Có", 12, "L:tt_von", None),
        ("Hạn chế chuyển nhượng đến ngày", "han_che_den", "Có", 12, "d", None),
        ("Nhiệm kỳ đến ngày", "nhiem_ky_den", "Có", 12, "d", "Cho thành viên HĐQT/BKS."),
        ("Ngày chấm dứt thực tế", "ngay_cham_dut", "Có", 12, "d", "Thoái hết vốn, miễn nhiệm…"),
        ("Trạng thái hiệu lực", "trang_thai", "Có", 14, "F:" + ST_KHONG_HAN, None),
    ] + duoi(),
    [
        dict(ma_kh="KH-0100000001", ma_thuc_the="CD-0100000001-001", phien_ban=1, bi_thay_the_boi="CD-0100000001-001-v2",
             ghi_tu=D("2020-03-15"), ghi_den=D("2023-11-20"), tinh_trang_duyet="Đã duyệt", ten="Nguyễn Văn An",
             vai_tro="Chủ tịch HĐQT; Cổ đông sáng lập", loai_doi_tuong="Cá nhân", so_dinh_danh="001XXXXXXXXX",
             quoc_tich="Việt Nam", loai_cp="Cổ phần phổ thông", so_cp=500_000, gia_tri_von=5_000_000_000, ty_le=0.5,
             ngay_gop_du=D("2020-06-10"), tt_von="Đã góp đủ", nguon="Sổ đăng ký cổ đông 2020",
             ghi_chu="Dòng v1 khôi phục từ nhật ký LOG-20231120-0002 (bảng gốc đã mất dòng này)."),
        dict(ma_kh="KH-0100000001", ma_thuc_the="CD-0100000001-001", phien_ban=2, thay_the_cho="CD-0100000001-001-v1",
             ghi_tu=D("2023-11-20"), tinh_trang_duyet="Đã duyệt", ten="Nguyễn Văn An",
             vai_tro="Chủ tịch HĐQT; Cổ đông sáng lập", loai_doi_tuong="Cá nhân", so_dinh_danh="001XXXXXXXXX",
             quoc_tich="Việt Nam", loai_cp="Cổ phần phổ thông", so_cp=700_000, gia_tri_von=7_000_000_000, ty_le=0.35,
             ngay_gop_du=D("2020-06-10"), tt_von="Đã góp đủ",
             nguon="HĐ chuyển nhượng cổ phần 05/2023/HĐCN; GCN ĐKDN thay đổi lần 2",
             duong_dan="Clients/KH-0100000001/02_Co_Dong/ChuyenNhuong_CD001_2023.pdf",
             nguoi_xac_nhan="LS. Nguyễn A", ngay_xac_nhan=D("2023-11-20")),
        dict(ma_kh="KH-0100000001", ma_thuc_the="CD-0100000001-002", phien_ban=1, ghi_tu=D("2023-11-20"),
             tinh_trang_duyet="Đã duyệt", ten="Trần Văn Bình", vai_tro="Thành viên HĐQT độc lập",
             loai_doi_tuong="Cá nhân", so_dinh_danh="001XXXXXXXXX", quoc_tich="Việt Nam", loai_cp="Không sở hữu",
             so_cp=0, gia_tri_von=0, ty_le=0, tt_von="Không áp dụng", nhiem_ky_den=D("2028-11-20"),
             nguon="Nghị quyết ĐHĐCĐ 02/2023/NQ-ĐHĐCĐ",
             duong_dan="Clients/KH-0100000001/02_Co_Dong/NQ_Bau_HDQT_DocLap_2023.pdf",
             nguoi_xac_nhan="LS. Trần B", ngay_xac_nhan=D("2023-11-20")),
    ]))

# 3 Nhân sự
TABS.append(("3_Nhan_Su", "Cán bộ quản lý, nhân sự chủ chốt, HĐLĐ, NDA/NCA, giấy phép lao động. Cột 'Mật' KHÔNG nạp vào AI.",
    dau("NS-<mã số DN>-<3 số>.") + [
        ("Họ và tên", "ho_ten", "Có", 18, "t", None),
        ("Ngày sinh", "ngay_sinh", "Mật", 12, "d", None),
        ("Số CCCD / Hộ chiếu", "cccd", "Mật", 14, "t", None),
        ("Mã số thuế TNCN", "mst_tncn", "Mật", 12, "t", None),
        ("Số sổ BHXH", "bhxh", "Mật", 12, "t", None),
        ("Chức danh / Vị trí", "chuc_danh", "Có", 22, "t", None),
        ("Phòng ban", "phong_ban", "Có", 18, "t", None),
        ("Người quản lý doanh nghiệp", "la_quan_ly", "Có", 9, "L:cokhong", None),
        ("Loại hợp đồng lao động", "loai_hdld", "Có", 16, "L:loai_hdld", None),
        ("Số HĐLĐ / phụ lục", "so_hdld", "Có", 18, "t", None),
        ("Lập từ mẫu (mã mẫu)", "ma_mau", "Có", 18, "t", "Mã ở tab 9_Mau_Hop_Dong."),
        ("Ngày ký", "ngay_ky", "Có", 12, "d", None),
    ] + hieu_luc() + [
        ("Mức lương (VNĐ)", "luong", "Mật", 14, "m", None),
        ("Phụ cấp (VNĐ)", "phu_cap", "Mật", 12, "m", None),
        ("NDA / NCA", "nda", "Có", 12, "L:nda", None),
        ("NCA hết hạn ngày", "nca_den", "Có", 12, "d", None),
        ("Số GPLĐ (người nước ngoài)", "gpld", "Có", 14, "t", None),
        ("GPLĐ hết hạn", "gpld_het", "Có", 12, "d", None),
        ("GPLĐ còn (ngày)", "gpld_con", "Có", 8, 'F:=IF({gpld_het}="","",{gpld_het}-TODAY())', None),
    ] + duoi(),
    [
        dict(ma_kh="KH-0100000001", ma_thuc_the="NS-0100000001-001", phien_ban=1, bi_thay_the_boi="NS-0100000001-001-v2",
             ghi_tu=D("2021-06-01"), ghi_den=D("2023-12-31"), tinh_trang_duyet="Đã duyệt", ho_ten="Lê Văn Cường",
             ngay_sinh=D("1992-05-18"), cccd="001XXXXXXXXX", mst_tncn="(mật)", bhxh="(mật)",
             chuc_danh="Chuyên viên kỹ thuật phần mềm", phong_ban="Khối R&D", la_quan_ly="Không",
             loai_hdld="Xác định thời hạn", so_hdld="12/2021/HĐLĐ-ABC", ma_mau="MAU-0100000001-HDLD",
             ngay_ky=D("2021-06-01"), ngay_hieu_luc=D("2021-06-01"), ngay_het_han=D("2023-05-31"),
             luong=15_000_000, phu_cap=3_000_000, nda="Có NDA",
             nguon="HĐLĐ 12/2021/HĐLĐ-ABC", duong_dan="Clients/KH-0100000001/03_Nhan_Su/HDLD_2021.pdf",
             ghi_chu="HĐ hết hạn 31/05/2023 nhưng vẫn làm việc tới 12/2023 → xem RR-0100000001-002."),
        dict(ma_kh="KH-0100000001", ma_thuc_the="NS-0100000001-001", phien_ban=2, thay_the_cho="NS-0100000001-001-v1",
             ghi_tu=D("2024-01-01"), tinh_trang_duyet="Đã duyệt", ho_ten="Lê Văn Cường",
             ngay_sinh=D("1992-05-18"), cccd="001XXXXXXXXX", mst_tncn="(mật)", bhxh="(mật)",
             chuc_danh="Trưởng phòng Phát triển Công nghệ", phong_ban="Khối R&D", la_quan_ly="Có",
             loai_hdld="Không xác định thời hạn", so_hdld="01/2024/PLHĐLĐ-ABC", ma_mau="MAU-0100000001-HDLD",
             ngay_ky=D("2023-12-25"), ngay_hieu_luc=D("2024-01-01"),
             luong=25_000_000, phu_cap=7_000_000, nda="Có NDA + NCA", nca_den=D("2026-12-31"),
             nguon="QĐ bổ nhiệm 08/2023/QĐ-ABC; Phụ lục HĐLĐ 01/2024/PLHĐLĐ-ABC",
             duong_dan="Clients/KH-0100000001/03_Nhan_Su/QDBN_2024.pdf",
             nguoi_xac_nhan="LS. Lê C", ngay_xac_nhan=D("2024-01-05"),
             ghi_chu="NCA 24 tháng: ngày kết thúc ở đây là ví dụ, cần đối chiếu văn bản."),
        dict(ma_kh="KH-0100000001", ma_thuc_the="NS-0100000001-002", phien_ban=1, ghi_tu=D("2024-02-01"),
             tinh_trang_duyet="Đã duyệt", ho_ten="Phạm Thị Dung", ngay_sinh=D("1985-11-24"), cccd="001XXXXXXXXX",
             mst_tncn="(mật)", bhxh="(mật)", chuc_danh="Giám đốc Tài chính (CFO)", phong_ban="Ban Tài chính - Kế toán",
             la_quan_ly="Có", loai_hdld="Không xác định thời hạn", so_hdld="02/2024/HĐLĐ-ABC",
             ma_mau="MAU-0100000001-HDLD", ngay_ky=D("2024-01-20"), ngay_hieu_luc=D("2024-02-01"),
             luong=50_000_000, phu_cap=15_000_000, nda="Có NDA", nguon="HĐLĐ 02/2024/HĐLĐ-ABC",
             duong_dan="Clients/KH-0100000001/03_Nhan_Su/HDLD_CFO_2024.pdf",
             nguoi_xac_nhan="LS. Lê C", ngay_xac_nhan=D("2024-02-05")),
    ]))

# 4 SHTT
TABS.append(("4_SHTT", "Nhãn hiệu, sáng chế, kiểu dáng, quyền tác giả, tên miền và hạn gia hạn văn bằng.",
    dau("IP-<mã số DN>-<loại><số>, ví dụ IP-0100000001-NH01.") + [
        ("Loại đối tượng", "loai_shtt", "Có", 14, "L:loai_shtt", None),
        ("Tên / mô tả tài sản", "ten_ts", "Có", 26, "t", None),
        ("Số đơn", "so_don", "Có", 13, "t", None),
        ("Ngày nộp đơn", "ngay_nop", "Có", 12, "d", None),
        ("Số văn bằng", "so_vb", "Có", 10, "t", None),
        ("Ngày cấp bằng", "ngay_cap_bang", "Có", 12, "d", None),
        ("Nhóm sản phẩm / dịch vụ (Nice)", "nice", "Có", 26, "t", None),
        ("Phạm vi lãnh thổ", "lanh_tho", "Có", 10, "t", None),
        ("Tình trạng thủ tục", "tt_shtt", "Có", 13, "L:tt_shtt", None),
    ] + hieu_luc() + [
        ("Mở nộp gia hạn từ ngày", "mo_gia_han", "Có", 12, 'F:=IF({ngay_het_han}="","",EDATE({ngay_het_han},-6))',
         "Tính theo cách bảng gốc (6 tháng trước hạn). Chờ luật sư HDS xác nhận cho từng loại văn bằng."),
        ("Li-xăng / chuyển nhượng", "lixang", "Có", 22, "t", None),
        ("Đơn vị đại diện SHCN", "dai_dien", "Có", 22, "t", None),
    ] + duoi(),
    [
        dict(ma_kh="KH-0100000001", ma_thuc_the="IP-0100000001-NH01", phien_ban=1, ghi_tu=D("2022-10-18"),
             tinh_trang_duyet="Đã duyệt", loai_shtt="Nhãn hiệu", ten_ts="Logo và nhãn hiệu chữ 'ABC CLOUD'",
             so_don="4-2021-12345", ngay_nop=D("2021-04-12"), so_vb="402891", ngay_cap_bang=D("2022-10-18"),
             nice="Nhóm 09 (phần mềm ghi sẵn); Nhóm 42 (điện toán đám mây, SaaS)", lanh_tho="Việt Nam",
             tt_shtt="Đã cấp bằng", ngay_hieu_luc=D("2022-10-18"), ngay_het_han=D("2031-04-12"),
             lixang="Không có", dai_dien="Công ty Luật TNHH HDS (UQ 08/2021/UQ-HDS)",
             nguon="Văn bằng 402891", duong_dan="Clients/KH-0100000001/04_SHTT/GCN_NhanHieu_402891.pdf",
             nguoi_xac_nhan="LS. Trần B", ngay_xac_nhan=D("2023-10-18")),
    ]))

# 5 Giấy phép
TABS.append(("5_Giay_Phep", "Giấy phép con, chứng nhận chuyên ngành. Nghĩa vụ báo cáo định kỳ ghi ở tab 10.",
    dau("GP-<mã số DN>-<mã GP><số>, ví dụ GP-0100000001-ATTT01.") + [
        ("Tên giấy phép / chứng nhận", "ten_gp", "Có", 30, "t", None),
        ("Cơ quan cấp (ghi trên GP)", "co_quan_cap", "Có", 24, "t", None),
        ("Cơ quan quản lý hiện nay", "co_quan_hien_nay", "Có", 24, "t", "Điền khi cơ quan cấp đã sáp nhập / đổi tên."),
        ("Số giấy phép", "so_gp", "Có", 13, "t", None),
        ("Ngày cấp", "ngay_cap", "Có", 12, "d", None),
    ] + hieu_luc() + [
        ("Điều kiện duy trì", "dieu_kien", "Có", 34, "t", None),
        ("Nghĩa vụ định kỳ (mã ở tab 10)", "ma_nv", "Có", 18, "t", None),
        ("Cán bộ HDS theo dõi", "can_bo", "Có", 18, "t", None),
    ] + duoi(),
    [
        dict(ma_kh="KH-0100000001", ma_thuc_the="GP-0100000001-ATTT01", phien_ban=1, ghi_tu=D("2022-08-15"),
             tinh_trang_duyet="Đã duyệt", ten_gp="Giấy phép kinh doanh sản phẩm, dịch vụ an toàn thông tin mạng",
             co_quan_cap="Cục An toàn thông tin - Bộ TT&TT",
             co_quan_hien_nay="(Cần xác nhận sau hợp nhất bộ năm 2025)", so_gp="88/GP-BTTTT",
             ngay_cap=D("2022-08-15"), ngay_hieu_luc=D("2022-08-15"), ngay_het_han=D("2027-08-15"),
             dieu_kien="Duy trì tối thiểu 03 kỹ sư có chứng chỉ an ninh mạng quốc tế",
             ma_nv="NV-0100000001-001", can_bo="LS. Trần B",
             nguon="Giấy phép 88/GP-BTTTT", duong_dan="Clients/KH-0100000001/05_Giay_Phep/GP_ATTT_88.pdf",
             nguoi_xac_nhan="LS. Trần B", ngay_xac_nhan=D("2024-01-10")),
    ]))

# 6 Hợp đồng
TABS.append(("6_Hop_Dong", "Hợp đồng của khách với bên thứ ba. Phụ lục / thanh lý là dòng riêng, trỏ về HĐ gốc.",
    dau("HD-<mã số DN>-<năm>-<3 số>. Phụ lục dùng mã riêng, ghi HĐ gốc ở cột 'HĐ gốc'.") + [
        ("Loại văn bản", "loai_vb", "Có", 13, "L:loai_vb_hd", None),
        ("HĐ gốc (mã thực thể)", "hd_goc", "Có", 20, "t", "Với phụ lục / thanh lý."),
        ("Số hợp đồng", "so_hd", "Có", 18, "t", None),
        ("Tên hợp đồng", "ten_hd", "Có", 32, "t", None),
        ("Phân loại", "loai_hd", "Có", 14, "L:loai_hd", None),
        ("Đối tác", "doi_tac", "Có", 24, "t", None),
        ("Vai trò của khách", "vai_tro_kh", "Có", 16, "t", None),
        ("Lập từ mẫu (mã mẫu)", "ma_mau", "Có", 18, "t", "Mã ở tab 9_Mau_Hop_Dong; để trống nếu dùng mẫu đối tác không theo dõi."),
        ("Giá trị (VNĐ)", "gia_tri", "Có", 16, "m", None),
        ("Đồng tiền", "dong_tien", "Có", 7, "t", None),
        ("Ngày ký", "ngay_ky", "Có", 12, "d", None),
    ] + hieu_luc(tu_gia_han=True) + [
        ("Phạt vi phạm (% giá trị phần vi phạm)", "phat", "Có", 10, "p", None),
        ("Bồi thường", "boi_thuong", "Có", 22, "t", None),
        ("Luật áp dụng", "luat_ap_dung", "Có", 12, "t", None),
        ("Giải quyết tranh chấp", "tranh_chap", "Có", 24, "t", None),
        ("Nghĩa vụ trọng yếu", "nghia_vu", "Có", 34, "t", None),
        ("Tình trạng thực hiện", "th_hd", "Có", 13, "L:th_hd", None),
        ("Luật sư HDS phụ trách", "ls", "Có", 18, "t", None),
        ("Rủi ro liên quan (mã ở tab 11)", "ma_rr", "Có", 18, "t", None),
    ] + duoi(),
    [
        dict(ma_kh="KH-0100000001", ma_thuc_the="HD-0100000001-2023-018", phien_ban=1, ghi_tu=D("2023-09-01"),
             tinh_trang_duyet="Đã duyệt", loai_vb="Hợp đồng gốc", so_hd="18/2023/HĐDV-ABC/XYZ",
             ten_hd="Cung cấp dịch vụ hạ tầng điện toán đám mây và bảo trì an ninh mạng", loai_hd="Dịch vụ",
             doi_tac="Công ty Cổ phần XYZ", vai_tro_kh="Bên B (cung ứng dịch vụ)",
             gia_tri=12_500_000_000, dong_tien="VNĐ", ngay_ky=D("2023-09-01"), ngay_hieu_luc=D("2023-09-01"),
             ngay_het_han=D("2025-08-31"), tu_gia_han="Có", ky_gia_han=12, bao_truoc=60, da_tu_choi="Không",
             phat=0.08, boi_thuong="Toàn bộ thiệt hại thực tế", luat_ap_dung="Pháp luật Việt Nam",
             tranh_chap="VIAC - chi nhánh Hà Nội",
             nghia_vu="Thanh toán hằng quý sau biên bản đối soát SLA (uptime ≥ 99,95%)",
             th_hd="Đang thực hiện", ls="LS. Nguyễn A", ma_rr="RR-0100000001-001",
             nguon="HĐ 18/2023/HĐDV-ABC/XYZ (bản đã ký)",
             duong_dan="Clients/KH-0100000001/06_Hop_Dong/HD18_XYZ_Cloud_Signed.pdf",
             nguoi_xac_nhan="LS. Nguyễn A", ngay_xac_nhan=D("2023-09-05"),
             ghi_chu="Đã quá hạn gốc 31/08/2025; hạn kế tiếp tự tính theo điều khoản tự gia hạn."),
    ]))

# 7 Vụ việc
TABS.append(("7_Vu_Viec", "Công văn đến/đi, thư tư vấn, thanh tra, khiếu nại, tranh chấp.",
    [
        ("Mã vụ việc", "ma_vv", "Có", 20, "t", "VV-<mã số DN>-<năm>-<3 số>."),
        ("Mã KH", "ma_kh", "Có", 16, "t", None),
        ("Phân loại", "loai_vv", "Có", 16, "L:loai_vv", None),
        ("Số hiệu văn bản", "so_hieu", "Có", 16, "t", None),
        ("Ngày ban hành", "ngay_bh", "Có", 12, "d", None),
        ("Cơ quan / đối tác", "co_quan", "Có", 22, "t", None),
        ("Trích yếu", "trich_yeu", "Có", 36, "t", None),
        ("Bản ghi liên quan", "ban_ghi_lq", "Có", 20, "t", "Mã HĐ / GP / NS… mà vụ việc chạm tới."),
        ("Dịch vụ HDS (mã ở tab 8)", "ma_dv", "Có", 18, "t", None),
        ("Hạn xử lý / phản hồi", "han_xu_ly", "Có", 12, "d", None),
        ("Trạng thái", "tt_vv", "Có", 12, "L:tt_vv", None),
        ("Còn (ngày)", "con_ngay", "Có", 8,
         'F:=IF(OR({han_xu_ly}="",{tt_vv}="Hoàn thành",{tt_vv}="Đã đóng"),"",{han_xu_ly}-TODAY())', None),
        ("Cảnh báo hạn", "canh_bao", "Có", 11,
         'F:=IF({con_ngay}="","",IF({con_ngay}<0,"Quá hạn",IF({con_ngay}<=7,"Sắp đến hạn","")))', None),
        ("Mức ưu tiên", "uu_tien", "Có", 10, "L:uu_tien", None),
        ("Kết quả & khuyến nghị của HDS", "ket_qua", "Có", 36, "t", None),
        ("Luật sư phụ trách", "ls", "Có", 18, "t", None),
    ] + duoi(),
    [
        dict(ma_vv="VV-0100000001-2024-003", ma_kh="KH-0100000001", loai_vv="Thư tư vấn HDS",
             so_hieu="HDS-ADV-2024-042", ngay_bh=D("2024-02-28"), co_quan="Cục Thuế TP. Hà Nội",
             trich_yeu="Điều kiện hưởng ưu đãi thuế TNDN cho dự án sản xuất phần mềm",
             ma_dv="DV-0100000001-2024-01", han_xu_ly=D("2024-03-15"), tt_vv="Hoàn thành", uu_tien="Trung bình",
             ket_qua="Đã phát hành thư tư vấn; hoàn thiện hồ sơ giải trình chi phí R&D",
             ls="LS. Lê C", can_cu_phap_ly="38/2020/QĐ-TTg (đối chiếu kho)",
             nguon="Thư tư vấn HDS-ADV-2024-042",
             duong_dan="Clients/KH-0100000001/07_Vu_Viec/LegalOpinion_ThueTNDN_20240228.pdf",
             nguoi_xac_nhan="LS. Lê C", ngay_xac_nhan=D("2024-03-01")),
    ]))

# 8 Dịch vụ HDS
TABS.append(("8_Dich_Vu_HDS", "Dịch vụ pháp lý HDS đã / đang cung cấp cho khách (bảng gốc chưa có).",
    [
        ("Mã dịch vụ", "ma_dv", "Có", 22, "t", "DV-<mã số DN>-<năm>-<số>."),
        ("Mã KH", "ma_kh", "Có", 16, "t", None),
        ("Số HĐ dịch vụ pháp lý HDS", "so_hd_dv", "Có", 18, "t", None),
        ("Loại dịch vụ", "loai_dv", "Có", 20, "L:loai_dv", None),
        ("Phạm vi công việc", "pham_vi", "Có", 36, "t", None),
        ("Từ ngày", "tu_ngay", "Có", 12, "d", None),
        ("Đến ngày", "den_ngay", "Có", 12, "d", None),
        ("Phí (VNĐ)", "phi", "Không", 14, "m", "Thông tin thương mại nội bộ: không nạp vào AI trả lời chung."),
        ("Cách tính phí", "cach_tinh_phi", "Không", 14, "L:phi", None),
        ("Luật sư phụ trách", "ls", "Có", 18, "t", None),
        ("Sản phẩm bàn giao", "san_pham", "Có", 30, "t", None),
        ("Vụ việc / HĐ liên quan", "lien_quan", "Có", 22, "t", None),
        ("Trạng thái", "tt_dv", "Có", 13, "L:tt_dv", None),
        ("Đánh giá / phản hồi của khách", "phan_hoi", "Có", 24, "t", None),
        ("Đường dẫn trong kho", "duong_dan", "Có", 30, "t", None),
        ("Ghi chú", "ghi_chu", "Có", 30, "t", None),
    ],
    [
        dict(ma_dv="DV-0100000001-2021-01", ma_kh="KH-0100000001", so_hd_dv="(điền)", loai_dv="Sở hữu trí tuệ",
             pham_vi="Đăng ký nhãn hiệu 'ABC CLOUD' nhóm 09, 42; đại diện SHCN",
             tu_ngay=D("2021-04-01"), den_ngay=D("2022-10-18"), ls="LS. Trần B",
             san_pham="Văn bằng 402891", lien_quan="IP-0100000001-NH01", tt_dv="Đã hoàn thành",
             ghi_chu="VÍ DỤ suy từ bảng gốc (UQ 08/2021/UQ-HDS) — điền số HĐ, phí thực tế."),
        dict(ma_dv="DV-0100000001-2023-01", ma_kh="KH-0100000001", so_hd_dv="(điền)", loai_dv="Doanh nghiệp / ĐKKD",
             pham_vi="Tăng vốn điều lệ, chuyển nhượng cổ phần, bầu bổ sung HĐQT độc lập",
             tu_ngay=D("2023-09-15"), den_ngay=D("2023-11-20"), ls="LS. Nguyễn A",
             san_pham="GCN ĐKDN thay đổi lần 2; NQ 02/2023/NQ-ĐHĐCĐ",
             lien_quan="KH-0100000001-v2; CD-0100000001-001-v2", tt_dv="Đã hoàn thành",
             ghi_chu="VÍ DỤ suy từ nhật ký bảng gốc — điền số HĐ, phí thực tế."),
        dict(ma_dv="DV-0100000001-2024-01", ma_kh="KH-0100000001", so_hd_dv="(điền)", loai_dv="Thuế",
             pham_vi="Tư vấn điều kiện ưu đãi thuế TNDN dự án phần mềm", tu_ngay=D("2024-02-01"),
             den_ngay=D("2024-03-15"), ls="LS. Lê C", san_pham="Thư tư vấn HDS-ADV-2024-042",
             lien_quan="VV-0100000001-2024-003", tt_dv="Đã hoàn thành",
             ghi_chu="VÍ DỤ suy từ tab vụ việc — điền số HĐ, phí thực tế."),
    ]))

# 9 Mẫu hợp đồng
TABS.append(("9_Mau_Hop_Dong", "Mẫu hợp đồng / văn bản khách đang dùng, hạn rà soát theo luật mới (bảng gốc chưa có).",
    [
        ("Mã mẫu", "ma_mau", "Có", 22, "t", "MAU-<mã số DN>-<loại>; phiên bản ở cột riêng."),
        ("Mã KH", "ma_kh", "Có", 16, "t", None),
        ("Tên mẫu", "ten_mau", "Có", 28, "t", None),
        ("Loại mẫu", "loai_mau", "Có", 18, "L:loai_mau", None),
        ("Phiên bản mẫu", "phien_ban", "Có", 8, "n", None),
        ("Thay thế cho phiên bản", "thay_the_cho", "Có", 10, "n", None),
        ("Bên soạn", "ben_soan", "Có", 14, "L:ben_soan", None),
        ("Ngày ban hành", "ngay_bh", "Có", 12, "d", None),
        ("Căn cứ pháp lý khi soạn (số hiệu)", "can_cu_phap_ly", "Có", 26, "t", "Khi văn bản này bị sửa/thay thế → mẫu cần rà soát."),
        ("Ngày rà soát gần nhất", "ngay_ra_soat", "Có", 12, "d", None),
        ("Chu kỳ rà soát (tháng)", "chu_ky", "Có", 8, "n", None),
        ("Hạn rà soát kế tiếp", "han_ra_soat", "Có", 12,
         'F:=IF(OR({ngay_ra_soat}="",N({chu_ky})=0),"",EDATE({ngay_ra_soat},{chu_ky}))', None),
        ("Còn (ngày)", "con_ngay", "Có", 8,
         'F:=IF(OR({han_ra_soat}="",{tt_mau}="Ngừng dùng"),"",{han_ra_soat}-TODAY())', None),
        ("Điều khoản then chốt", "dk_then_chot", "Có", 30, "t", None),
        ("Điều khoản không được sửa khi đàm phán", "dk_khong_sua", "Có", 30, "t", None),
        ("Trạng thái", "tt_mau", "Có", 11, "L:tt_mau", None),
        ("Số HĐ / HĐLĐ đã lập từ mẫu", "so_hd_lap", "Có", 9,
         "F:=COUNTIF('6_Hop_Dong'!${6_Hop_Dong.ma_mau}$4:${6_Hop_Dong.ma_mau}$1000,{ma_mau})+COUNTIF('3_Nhan_Su'!${3_Nhan_Su.ma_mau}$4:${3_Nhan_Su.ma_mau}$1000,{ma_mau})",
         "Đếm theo cột 'Lập từ mẫu' ở tab 3 và tab 6."),
        ("Đường dẫn trong kho", "duong_dan", "Có", 30, "t", None),
        ("Ghi chú", "ghi_chu", "Có", 30, "t", None),
    ],
    [
        dict(ma_mau="MAU-0100000001-HDLD", ma_kh="KH-0100000001", ten_mau="Hợp đồng lao động (khối văn phòng)",
             loai_mau="Hợp đồng lao động", phien_ban=1, ben_soan="HDS soạn", ngay_bh=D("2021-05-15"),
             can_cu_phap_ly="Bộ luật Lao động 2019 (đối chiếu kho)", ngay_ra_soat=D("2024-01-01"), chu_ky=12,
             dk_then_chot="Thời hạn; lương; bảo mật; sở hữu sản phẩm trí tuệ", dk_khong_sua="Điều khoản bảo mật",
             tt_mau="Đang dùng", ghi_chu="VÍ DỤ minh hoạ — bảng gốc chưa có thông tin mẫu."),
    ]))

# 10 Nghĩa vụ định kỳ
TABS.append(("10_Nghia_Vu_Dinh_Ky", "Báo cáo, nộp hồ sơ lặp lại (giấy phép, thuế, lao động…). Hằng năm thì hạn tự tính.",
    [
        ("Mã nghĩa vụ", "ma_nv", "Có", 20, "t", None),
        ("Mã KH", "ma_kh", "Có", 16, "t", None),
        ("Bản ghi gốc", "ban_ghi_goc", "Có", 22, "t", "Ví dụ mã giấy phép."),
        ("Nội dung nghĩa vụ", "noi_dung", "Có", 34, "t", None),
        ("Nơi nộp", "noi_nop", "Có", 20, "t", None),
        ("Chu kỳ", "chu_ky", "Có", 10, "L:chu_ky", None),
        ("Ngày hạn (trong tháng)", "ngay_han", "Có", 8, "n", "Cho chu kỳ hằng năm."),
        ("Tháng hạn", "thang_han", "Có", 8, "n", "Cho chu kỳ hằng năm."),
        ("Hạn ghi tay (chu kỳ khác)", "han_tay", "Có", 12, "d", None),
        ("Hạn kế tiếp", "han_ke_tiep", "Có", 12,
         'F:=IF({chu_ky}="Hằng năm",IF(DATE(YEAR(TODAY()),{thang_han},{ngay_han})>=TODAY(),'
         'DATE(YEAR(TODAY()),{thang_han},{ngay_han}),DATE(YEAR(TODAY())+1,{thang_han},{ngay_han})),'
         'IF({han_tay}="","",{han_tay}))', None),
        ("Còn (ngày)", "con_ngay", "Có", 8, 'F:=IF({han_ke_tiep}="","",{han_ke_tiep}-TODAY())', None),
        ("Lần nộp gần nhất", "lan_nop", "Có", 12, "d", None),
        ("Kỳ trước đã nộp?", "ky_truoc", "Có", 14,
         'F:=IF({chu_ky}<>"Hằng năm","",IF({lan_nop}="","Chưa ghi nhận",'
         'IF({lan_nop}>=EDATE(EDATE({han_ke_tiep},-12),-3),"Có","Không - kiểm tra")))',
         "Coi là đã nộp nếu ngày nộp nằm trong 3 tháng trước hạn kỳ trước hoặc muộn hơn."),
        ("Người theo dõi", "nguoi_theo_doi", "Có", 18, "t", None),
        ("Căn cứ pháp lý (số hiệu)", "can_cu_phap_ly", "Có", 24, "t", None),
        ("Ghi chú", "ghi_chu", "Có", 30, "t", None),
    ],
    [
        dict(ma_nv="NV-0100000001-001", ma_kh="KH-0100000001", ban_ghi_goc="GP-0100000001-ATTT01",
             noi_dung="Báo cáo định kỳ tình hình hoạt động kinh doanh sản phẩm, dịch vụ ATTT mạng",
             noi_nop="Cơ quan quản lý giấy phép", chu_ky="Hằng năm", ngay_han=20, thang_han=12,
             nguoi_theo_doi="LS. Trần B",
             ghi_chu="Bảng gốc ghi một ngày cố định 2024-12-20 và không ghi lần nộp nào."),
    ]))

# 11 Rủi ro
TABS.append(("11_Rui_Ro", "Danh mục rủi ro pháp lý đang theo dõi (bảng gốc chỉ có ghi chú tự do).",
    [
        ("Mã rủi ro", "ma_rr", "Có", 20, "t", None),
        ("Mã KH", "ma_kh", "Có", 16, "t", None),
        ("Phân hệ", "phan_he", "Có", 13, "L:phan_he", None),
        ("Bản ghi liên quan", "ban_ghi", "Có", 22, "t", None),
        ("Mô tả rủi ro", "mo_ta", "Có", 40, "t", None),
        ("Căn cứ pháp lý (số hiệu)", "can_cu_phap_ly", "Có", 22, "t", None),
        ("Hậu quả có thể", "hau_qua", "Có", 30, "t", None),
        ("Mức độ (1-3)", "muc_do", "Có", 7, "n", "1 thấp – 3 nghiêm trọng."),
        ("Khả năng (1-3)", "kha_nang", "Có", 7, "n", "1 hiếm – 3 dễ xảy ra."),
        ("Điểm", "diem", "Có", 6, "F:=IF(OR({muc_do}=\"\",{kha_nang}=\"\"),\"\",{muc_do}*{kha_nang})", None),
        ("Xếp hạng", "xep_hang", "Có", 10,
         'F:=IF({diem}="","",IF({diem}>=6,"Cao",IF({diem}>=3,"Trung bình","Thấp")))', "≥6 Cao, 3–5 Trung bình, ≤2 Thấp."),
        ("Biện pháp xử lý", "bien_phap", "Có", 34, "t", None),
        ("Người phụ trách", "nguoi_pt", "Có", 18, "t", None),
        ("Hạn xử lý", "han_xu_ly", "Có", 12, "d", None),
        ("Trạng thái", "tt_rr", "Có", 13, "L:tt_rr", None),
        ("Ngày rà soát gần nhất", "ngay_ra_soat", "Có", 12, "d", None),
        ("Cần rà soát lại", "can_ra_soat", "Có", 13,
         'F:=IF(OR({tt_rr}="Đã đóng",{tt_rr}=""),"",IF(OR({ngay_ra_soat}="",TODAY()-{ngay_ra_soat}>90),"Cần rà soát",""))',
         "Rủi ro còn mở mà 90 ngày chưa rà soát."),
        ("Xác nhận của luật sư", "xac_nhan", "Có", 18, "L:xac_nhan", None),
        ("Nguồn phát hiện", "nguon_rr", "Có", 12, "L:nguon_rr", None),
        ("Ghi chú", "ghi_chu", "Có", 30, "t", None),
    ],
    [
        dict(ma_rr="RR-0100000001-001", ma_kh="KH-0100000001", phan_he="Hợp đồng", ban_ghi="HD-0100000001-2023-018-v1",
             mo_ta="HĐ tự gia hạn 12 tháng nếu không báo từ chối trước 60 ngày; bảng gốc không ghi các lần gia hạn nên không biết HĐ đang ở kỳ nào.",
             hau_qua="Bị ràng buộc thêm một kỳ ngoài ý muốn; phạt 8% nếu vi phạm SLA", muc_do=2, kha_nang=2,
             bien_phap="Xác nhận kỳ hiện tại với khách; đặt nhắc trước hạn gửi từ chối", nguoi_pt="LS. Nguyễn A",
             tt_rr="Mở", xac_nhan="Chờ luật sư HDS xác nhận", nguon_rr="AI gợi ý",
             ghi_chu="VÍ DỤ phát hiện khi rà soát bảng gốc 28/11/2026."),
        dict(ma_rr="RR-0100000001-002", ma_kh="KH-0100000001", phan_he="Nhân sự", ban_ghi="NS-0100000001-001-v1",
             mo_ta="HĐLĐ xác định thời hạn hết 31/05/2023 nhưng người lao động vẫn làm tới 12/2023; tới 01/2024 mới chuyển sang không xác định thời hạn bằng phụ lục.",
             can_cu_phap_ly="Bộ luật Lao động 2019 (đối chiếu kho)",
             hau_qua="Tranh chấp về loại HĐ và thời điểm chuyển loại", muc_do=1, kha_nang=1,
             bien_phap="Luật sư đánh giá; nếu cần ký HĐLĐ mới thay phụ lục", nguoi_pt="LS. Lê C",
             tt_rr="Mở", xac_nhan="Chờ luật sư HDS xác nhận", nguon_rr="AI gợi ý", ghi_chu="VÍ DỤ."),
        dict(ma_rr="RR-0100000001-003", ma_kh="KH-0100000001", phan_he="Giấy phép", ban_ghi="GP-0100000001-ATTT01-v1",
             mo_ta="Không ghi nhận lần nộp báo cáo định kỳ nào; cơ quan quản lý giấy phép có thể đã đổi sau hợp nhất bộ năm 2025.",
             hau_qua="Xử phạt hành chính; nộp sai cơ quan", muc_do=2, kha_nang=2,
             bien_phap="Hỏi khách bằng chứng đã nộp các kỳ 2024, 2025; xác nhận cơ quan nhận báo cáo hiện nay",
             nguoi_pt="LS. Trần B", tt_rr="Mở", xac_nhan="Chờ luật sư HDS xác nhận", nguon_rr="AI gợi ý",
             ghi_chu="VÍ DỤ."),
        dict(ma_rr="RR-0100000001-004", ma_kh="KH-0100000001", phan_he="Cổ đông & quản trị", ban_ghi="CD-0100000001-002-v1",
             mo_ta="Nhật ký ghi bộ máy 'theo quy chuẩn công ty đại chúng' trong khi vốn điều lệ 20 tỷ; cần xác định khách có phải công ty đại chúng không.",
             hau_qua="Áp sai chế độ quản trị / công bố thông tin", muc_do=2, kha_nang=1,
             bien_phap="Luật sư kiểm tra điều kiện công ty đại chúng theo văn bản trong kho", nguoi_pt="(điền)",
             tt_rr="Mở", xac_nhan="Chờ luật sư HDS xác nhận", nguon_rr="AI gợi ý", ghi_chu="VÍ DỤ."),
    ]))

# 12 Nhật ký
TABS.append(("12_Nhat_Ky", "Chỉ thêm dòng, không sửa / xoá. Mỗi thay đổi ở tab 1–11 ghi một dòng.",
    [
        ("Mã log", "ma_log", "Có", 20, "t", None),
        ("Thời gian", "thoi_gian", "Có", 17, "dt", None),
        ("Mã KH", "ma_kh", "Có", 16, "t", None),
        ("Tab", "tab", "Có", 18, "t", None),
        ("Mã bản ghi", "ma_ban_ghi", "Có", 24, "t", None),
        ("Trường thay đổi", "truong", "Có", 22, "t", None),
        ("Giá trị cũ", "cu", "Có", 24, "t", None),
        ("Giá trị mới", "moi", "Có", 24, "t", None),
        ("Hành động", "hanh_dong", "Có", 16, "L:hanh_dong", None),
        ("Tài liệu nguồn", "tai_lieu", "Có", 30, "t", None),
        ("Người thực hiện", "nguoi_th", "Có", 16, "t", "Ghi 'AI trích xuất' nếu do máy."),
        ("Người phê duyệt", "nguoi_pd", "Có", 16, "t", None),
        ("Độ tin cậy AI", "do_tin_cay", "Có", 8, "p", None),
        ("Ghi chú", "ghi_chu", "Có", 30, "t", None),
    ],
    [
        dict(ma_log="LOG-20231120-0001", thoi_gian=dt.datetime(2023, 11, 20, 14, 35, 10), ma_kh="KH-0100000001",
             tab="1_DKKD", ma_ban_ghi="KH-0100000001-v2", truong="Vốn điều lệ; lần thay đổi", cu="10.000.000.000 (v1)",
             moi="20.000.000.000 (v2)", hanh_dong="Cập nhật (phiên bản mới)", tai_lieu="GCN ĐKDN thay đổi lần 2",
             nguoi_th="AI trích xuất", nguoi_pd="LS. Nguyễn A", do_tin_cay=0.998),
        dict(ma_log="LOG-20231120-0002", thoi_gian=dt.datetime(2023, 11, 20, 15, 10, 22), ma_kh="KH-0100000001",
             tab="2_Co_Dong_Quan_Tri", ma_ban_ghi="CD-0100000001-001-v2", truong="Tỷ lệ sở hữu; vốn góp",
             cu="50,00% (5 tỷ - v1)", moi="35,00% (7 tỷ - v2)", hanh_dong="Cập nhật (phiên bản mới)",
             tai_lieu="HĐ chuyển nhượng 05/2023/HĐCN", nguoi_th="AI trích xuất", nguoi_pd="LS. Nguyễn A",
             do_tin_cay=0.995),
        dict(ma_log="LOG-20231120-0003", thoi_gian=dt.datetime(2023, 11, 20, 16, 5, 0), ma_kh="KH-0100000001",
             tab="2_Co_Dong_Quan_Tri", ma_ban_ghi="CD-0100000001-002-v1", truong="Thêm thành viên HĐQT độc lập",
             moi="Trần Văn Bình (0%)", hanh_dong="Thêm mới", tai_lieu="NQ 02/2023/NQ-ĐHĐCĐ",
             nguoi_th="Chuyên viên HDS", nguoi_pd="LS. Trần B"),
        dict(ma_log="LOG-20231225-0001", thoi_gian=dt.datetime(2023, 12, 25, 10, 20, 15), ma_kh="KH-0100000001",
             tab="3_Nhan_Su", ma_ban_ghi="NS-0100000001-001-v2", truong="Chức danh; loại HĐLĐ",
             cu="Chuyên viên (v1)", moi="Trưởng phòng R&D (v2)", hanh_dong="Cập nhật (phiên bản mới)",
             tai_lieu="QĐ 08/2023/QĐ-ABC; PL 01/2024/PLHĐLĐ-ABC", nguoi_th="AI trích xuất",
             nguoi_pd="LS. Lê C", do_tin_cay=0.996, ghi_chu="Không ghi lương vào nhật ký (cột mật)."),
        dict(ma_log="LOG-20240120-0002", thoi_gian=dt.datetime(2024, 1, 20, 11, 45, 30), ma_kh="KH-0100000001",
             tab="3_Nhan_Su", ma_ban_ghi="NS-0100000001-002-v1", truong="Thêm nhân sự cấp cao (CFO)",
             moi="Phạm Thị Dung", hanh_dong="Thêm mới", tai_lieu="HĐLĐ 02/2024/HĐLĐ-ABC",
             nguoi_th="Chuyên viên HDS", nguoi_pd="LS. Lê C"),
    ]))

# ---------------- Ghi workbook ----------------
def tao_mau(out, vi_du=True):
    """Ghi tệp mẫu vào `out` (đường dẫn hoặc luồng nhị phân). vi_du=False: mẫu trắng."""
    wb = Workbook()
    wb.remove(wb.active)
    dm_ws = None
    col_maps = {}

    def tao_dm():
        ws = wb.create_sheet("DM")
        ref = {}
        for i, (k, vals) in enumerate(DM.items(), start=1):
            L = get_column_letter(i)
            ws.cell(1, i, k).font = Font(name=FONT, bold=True, size=9)
            for j, v in enumerate(vals, start=2):
                ws.cell(j, i, v).font = Font(name=FONT, size=9)
            ws.column_dimensions[L].width = 24
            ref[k] = f"DM!${L}$2:${L}${len(vals) + 1}"
        return ws, ref

    HEAD_ROWS = 3
    FIRST = HEAD_ROWS + 1
    EXTRA = int(__import__("os").environ.get("EXTRA", "200"))

    def sub(tpl, cm, r):
        tpl = re.sub(r"\{(\w+)\.(\w+)\}", lambda m: col_maps[m.group(1)][m.group(2)], tpl)
        return re.sub(r"\{(\w+)\}", lambda m: f"{cm[m.group(1)]}{r}", tpl)

    def ghi_tab(name, mota, cols, rows, dm_ref):
        ws = wb.create_sheet(name)
        cm = {c[1]: get_column_letter(i) for i, c in enumerate(cols, start=1)}
        col_maps[name] = cm
        for i, (label, key, ai, w, kind, note) in enumerate(cols, start=1):
            L = get_column_letter(i)
            h = ws.cell(1, i, label); h.font = F_HEAD; h.fill = FILL_HEAD; h.alignment = Alignment(wrap_text=True, vertical="center"); h.border = BORDER
            if note:
                h.comment = Comment(note, "HDS")
            k = ws.cell(2, i, key); k.font = F_KEY; k.fill = FILL_KEY; k.border = BORDER
            a = ws.cell(3, i, ai); a.font = Font(name=FONT, size=8, bold=True); a.fill = FILL_AI[ai]; a.border = BORDER
            a.alignment = Alignment(horizontal="center")
            ws.column_dimensions[L].width = w
            last = FIRST + max(len(rows), 1) + EXTRA - 1
            for r in range(FIRST, last + 1):
                c = ws.cell(r, i)
                c.border = BORDER
                c.alignment = WRAP
                data = rows[r - FIRST] if r - FIRST < len(rows) else None
                if kind.startswith("F:"):
                    # Dòng trống thì công thức trả rỗng, để không sinh "Đang hiệu lực" ảo
                    g = "ma_thuc_the" if "ma_thuc_the" in cm else "ma_kh"
                    c.value = sub('=IF({%s}="","",%s)' % (g, kind[3:]), cm, r)
                    c.fill = FILL_F
                    c.font = F_BODY
                else:
                    if data is not None and key in data:
                        c.value = data[key]
                    c.font = F_INPUT
                if kind == "d" or key in ("han_ke_tiep", "han_tu_choi", "mo_gia_han", "han_ra_soat"):
                    c.number_format = "yyyy-mm-dd"
                elif kind == "dt":
                    c.number_format = "yyyy-mm-dd hh:mm:ss"
                elif kind == "m":
                    c.number_format = "#,##0"
                elif kind == "p":
                    c.number_format = "0.00%"
                elif kind in ("n",) or key in ("con_ngay", "gpld_con", "diem", "so_hd_lap"):
                    c.number_format = "0"
                elif kind == "t" or kind.startswith("L:"):
                    c.number_format = "@"
            if kind.startswith("L:"):
                dv = DataValidation(type="list", formula1="=" + dm_ref[kind[2:]], allow_blank=True)
                dv.add(f"{L}{FIRST}:{L}{FIRST + len(rows) + EXTRA - 1}")
                ws.add_data_validation(dv)
        ws.row_dimensions[1].height = 42
        ws.freeze_panes = ws.cell(FIRST, 3)
        last_col = get_column_letter(len(cols))
        ws.auto_filter.ref = f"A3:{last_col}{FIRST + len(rows) + EXTRA - 1}"
        # Tô màu trạng thái
        for key in ("trang_thai",):
            if key in cm:
                rng = f"{cm[key]}{FIRST}:{cm[key]}{FIRST + len(rows) + EXTRA - 1}"
                for val, color in [("Đang hiệu lực", "C6EFCE"), ("Sắp hết hạn", "FFD966"), ("Đã thay thế", "FCE4D6"),
                                   ("Hết hiệu lực", "F4B084"), ("Chờ duyệt", "DDEBF7")]:
                    ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=[f'"{val}"'],
                                                                  fill=PatternFill("solid", fgColor=color)))
        for key, val, color in [("canh_bao", "Quá hạn", "F4B084"), ("canh_bao", "Sắp đến hạn", "FFD966"),
                                ("xep_hang", "Cao", "F4B084"), ("can_ra_soat", "Cần rà soát", "FFD966"),
                                ("ky_truoc", "Không - kiểm tra", "F4B084")]:
            if key in cm:
                rng = f"{cm[key]}{FIRST}:{cm[key]}{FIRST + len(rows) + EXTRA - 1}"
                ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=[f'"{val}"'],
                                                              fill=PatternFill("solid", fgColor=color)))
        return ws

    # Hướng dẫn + Tóm tắt trước, để đứng đầu
    hd = wb.create_sheet("0_Huong_Dan")
    tt = wb.create_sheet("00_Tom_Tat")
    _, dm_ref = tao_dm()
    for (name, mota, cols, rows) in TABS:
        ghi_tab(name, mota, cols, rows if vi_du else [], dm_ref)
    wb.move_sheet("DM", offset=len(wb.sheetnames))

    # Kiểm tra công thức tab 9 đếm đúng cột 'ma_mau'

    # ---------------- 00_Tom_Tat ----------------
    def rng(tab, key):
        L = col_maps[tab][key]
        return f"'{tab}'!${L}${FIRST}:${L}$1000"

    tt.column_dimensions["A"].width = 44
    tt.column_dimensions["B"].width = 60
    tt.column_dimensions["C"].width = 50
    tt["A1"] = "TÓM TẮT KHÁCH HÀNG"; tt["A1"].font = Font(name=FONT, bold=True, size=14, color=NAVY)
    tt["A2"] = "AI đọc tab này ĐẦU TIÊN. Ô chữ xanh: luật sư điền; ô nền xám: tự tính từ các tab."
    tt["A2"].font = Font(name=FONT, italic=True, size=9, color="595959")
    tt["A3"] = "Mã KH"; tt["B3"] = "KH-0100000001"; tt["B3"].font = Font(name=FONT, bold=True, color="0000FF"); tt["B3"].number_format = "@"
    tt["C3"] = "Đổi mã ở đây để xem khách khác (nếu một tệp chứa nhiều khách)."

    D1 = "1_DKKD"
    def tra_dkkd(key):
        L = col_maps[D1][key]; K = col_maps[D1]["khoa_tra_cuu"]
        return (f"=IFERROR(INDEX('{D1}'!${L}${FIRST}:${L}$1000,MATCH($B$3&\"|Đang hiệu lực\",'{D1}'!${K}${FIRST}:${K}$1000,0)),"
                f"\"Không có bản ghi đang hiệu lực\")")

    def dem(tab, *pairs):
        parts = [f"{rng(tab, 'ma_kh')},$B$3"]
        for key, crit in pairs:
            parts.append(f"{rng(tab, key)},{crit}")
        return "=COUNTIFS(" + ",".join(parts) + ")"

    def gan_nhat(tab):
        return (f"=IFERROR(1/(1/_xlfn.MINIFS({rng(tab, 'han_ke_tiep')},{rng(tab, 'ma_kh')},$B$3,"
                f"{rng(tab, 'han_ke_tiep')},\">=\"&TODAY(),{rng(tab, 'trang_thai')},\"<>Đã thay thế\")),\"\")")

    ITEMS = [
        ("THÔNG TIN HIỆN HÀNH", None, None),
        ("Tên công ty", tra_dkkd("ten_vn"), None),
        ("Mã số doanh nghiệp", tra_dkkd("mst"), None),
        ("Mã khách trong HDS AI", tra_dkkd("ma_hds_ai"), None),
        ("Vốn điều lệ hiện hành (VNĐ)", tra_dkkd("von_dieu_le"), "#,##0"),
        ("Người đại diện theo pháp luật", tra_dkkd("ddtpl_ten"), None),
        ("Lần thay đổi ĐKKD gần nhất", tra_dkkd("lan_thay_doi"), "0"),
        ("Trụ sở chính (theo GCN)", tra_dkkd("tru_so"), None),
        ("SỐ LIỆU TỰ TÍNH", None, None),
        ("Cổ đông / thành viên quản trị đang hiệu lực", dem("2_Co_Dong_Quan_Tri", ("trang_thai", '"Đang hiệu lực"')), "0"),
        ("Hợp đồng đang hiệu lực", dem("6_Hop_Dong", ("trang_thai", '"Đang hiệu lực"')), "0"),
        ("Hợp đồng sắp hết hạn (≤ 90 ngày)", dem("6_Hop_Dong", ("trang_thai", '"Sắp hết hạn"')), "0"),
        ("Hạn hợp đồng gần nhất", gan_nhat("6_Hop_Dong"), "yyyy-mm-dd"),
        ("Hạn gửi từ chối gia hạn gần nhất",
         f"=IFERROR(1/(1/_xlfn.MINIFS({rng('6_Hop_Dong', 'han_tu_choi')},{rng('6_Hop_Dong', 'ma_kh')},$B$3,"
         f"{rng('6_Hop_Dong', 'han_tu_choi')},\">=\"&TODAY())),\"\")", "yyyy-mm-dd"),
        ("Giấy phép sắp hết hạn (≤ 90 ngày)", dem("5_Giay_Phep", ("trang_thai", '"Sắp hết hạn"')), "0"),
        ("Hạn giấy phép gần nhất", gan_nhat("5_Giay_Phep"), "yyyy-mm-dd"),
        ("Văn bằng SHTT sắp hết hạn (≤ 90 ngày)", dem("4_SHTT", ("trang_thai", '"Sắp hết hạn"')), "0"),
        ("HĐLĐ sắp hết hạn (≤ 90 ngày)", dem("3_Nhan_Su", ("trang_thai", '"Sắp hết hạn"')), "0"),
        ("Nghĩa vụ định kỳ đến hạn trong 30 ngày",
         f"=COUNTIFS({rng('10_Nghia_Vu_Dinh_Ky', 'ma_kh')},$B$3,{rng('10_Nghia_Vu_Dinh_Ky', 'con_ngay')},\"<=30\")", "0"),
        ("Nghĩa vụ kỳ trước chưa ghi nhận đã nộp",
         f"=COUNTIFS({rng('10_Nghia_Vu_Dinh_Ky', 'ma_kh')},$B$3,{rng('10_Nghia_Vu_Dinh_Ky', 'ky_truoc')},\"<>Có\","
         f"{rng('10_Nghia_Vu_Dinh_Ky', 'chu_ky')},\"Hằng năm\")", "0"),
        ("Vụ việc đang mở", f"=COUNTIFS({rng('7_Vu_Viec', 'ma_kh')},$B$3,{rng('7_Vu_Viec', 'tt_vv')},\"Đang xử lý\")"
                            f"+COUNTIFS({rng('7_Vu_Viec', 'ma_kh')},$B$3,{rng('7_Vu_Viec', 'tt_vv')},\"Chờ phản hồi\")", "0"),
        ("Vụ việc quá hạn", dem("7_Vu_Viec", ("canh_bao", '"Quá hạn"')), "0"),
        ("Rủi ro còn mở", f"=COUNTIFS({rng('11_Rui_Ro', 'ma_kh')},$B$3,{rng('11_Rui_Ro', 'tt_rr')},\"Mở\")"
                          f"+COUNTIFS({rng('11_Rui_Ro', 'ma_kh')},$B$3,{rng('11_Rui_Ro', 'tt_rr')},\"Đang xử lý\")", "0"),
        ("Rủi ro mở xếp hạng Cao", f"=COUNTIFS({rng('11_Rui_Ro', 'ma_kh')},$B$3,{rng('11_Rui_Ro', 'xep_hang')},\"Cao\","
                                   f"{rng('11_Rui_Ro', 'tt_rr')},\"<>Đã đóng\")", "0"),
        ("Rủi ro chờ luật sư xác nhận", dem("11_Rui_Ro", ("xac_nhan", '"Chờ luật sư HDS xác nhận"')), "0"),
        ("Mẫu hợp đồng quá hạn rà soát", f"=COUNTIFS({rng('9_Mau_Hop_Dong', 'ma_kh')},$B$3,{rng('9_Mau_Hop_Dong', 'con_ngay')},\"<0\")", "0"),
        ("Dịch vụ HDS đang thực hiện", dem("8_Dich_Vu_HDS", ("tt_dv", '"Đang thực hiện"')), "0"),
        ("Dịch vụ HDS đã cung cấp (tổng)", dem("8_Dich_Vu_HDS"), "0"),
        ("LUẬT SƯ VIẾT", None, None),
        ("Luật sư phụ trách chính", "I:", None),
        ("Tóm tắt tình hình pháp lý (5–10 dòng)", "I:", None),
        ("Điểm nóng hiện tại", "I:", None),
        ("Việc khách cần làm trong 90 ngày", "I:", None),
        ("Ngày cập nhật tóm tắt", "I:", "yyyy-mm-dd"),
    ]
    r = 5
    for label, val, fmt in ITEMS:
        a = tt.cell(r, 1, label)
        if val is None:
            a.font = Font(name=FONT, bold=True, color="FFFFFF"); a.fill = FILL_HEAD
            tt.cell(r, 2).fill = FILL_HEAD; tt.cell(r, 3).fill = FILL_HEAD
        else:
            a.font = F_BODY; a.border = BORDER
            b = tt.cell(r, 2); b.border = BORDER; b.alignment = WRAP
            if val == "I:":
                b.font = F_INPUT
                if label.startswith("Tóm tắt") or label.startswith("Điểm") or label.startswith("Việc"):
                    tt.row_dimensions[r].height = 60
            else:
                b.value = val; b.fill = FILL_F; b.font = F_BODY
            if fmt:
                b.number_format = fmt
        r += 1
    if vi_du:
        tt.cell(r + 1, 1, "Ví dụ 'Tóm tắt' (bảng mẫu):").font = Font(name=FONT, italic=True, size=9)
        tt.cell(r + 1, 2, "Công ty cổ phần CNTT, vốn 20 tỷ từ 11/2023; HĐ dịch vụ cloud với XYZ đang tự gia hạn; "
                          "giấy phép ATTT hết hạn 08/2027, chưa ghi nhận báo cáo năm. 4 rủi ro chờ luật sư xác nhận.").font = Font(name=FONT, italic=True, size=9, color="595959")
        tt.cell(r + 1, 2).alignment = WRAP
    tt.freeze_panes = "A5"

    # ---------------- 0_Huong_Dan ----------------
    hd.column_dimensions["A"].width = 30
    hd.column_dimensions["B"].width = 100
    lines = [
        ("HƯỚNG DẪN SỬ DỤNG — MASTER DATA KHÁCH HÀNG (bản mẫu 30/11/2026)", None),
        ("", None),
        ("MỤC ĐÍCH", "Một nguồn dữ liệu có cấu trúc để AI nắm tổng quan khách: hiện trạng, thay thế, hiệu lực, rủi ro, dịch vụ HDS đã làm, mẫu hợp đồng khách dùng."),
        ("CẤU TRÚC MỖI TAB", "Dòng 1: tên cột (rê chuột vào tên cột để xem chú thích). Dòng 2: khoá cột cho máy đọc — không sửa. Dòng 3: cờ nạp AI. Dữ liệu từ dòng 4."),
        ("CỜ NẠP AI (dòng 3)", "Có = được đưa vào trả lời của AI.  Không = nội bộ, không nạp.  Mật = dữ liệu cá nhân (CCCD, lương, BHXH…), KHÔNG bao giờ nạp vào AI."),
        ("Ô CHỮ XANH", "Ô người nhập. Ô NỀN XÁM là công thức — không gõ đè."),
        ("HAI LOẠI 'HIỆU LỰC'", "(a) 'Bản ghi đúng từ / đến ngày' = phiên bản DỮ LIỆU (lịch sử thay đổi). (b) 'Ngày có hiệu lực / hết hạn / chấm dứt' = hiệu lực PHÁP LÝ của văn bản. Bảng cũ trộn hai nghĩa này vào một cặp cột."),
        ("TRẠNG THÁI HIỆU LỰC", "Tự tính, không gõ tay: Đã thay thế (có 'Bị thay thế bởi') → Chờ duyệt → Hết hiệu lực (có ngày chấm dứt hoặc quá hạn) → Sắp hết hạn (≤ 90 ngày) → Đang hiệu lực."),
        ("THAY THẾ", "Khi có văn bản mới: THÊM dòng mới (phiên bản +1, 'Thay thế cho' = mã bản ghi cũ), rồi ghi 'Bị thay thế bởi' ở dòng cũ. Không xoá, không ghi đè dòng cũ."),
        ("TỰ GIA HẠN (tab 6)", "Ghi Tự gia hạn / Kỳ gia hạn / Báo trước. 'Hạn kế tiếp' tự cộng các kỳ đã trôi qua; 'Hạn gửi văn bản từ chối gia hạn' là mốc cần nhắc khách."),
        ("MÃ", "Mã KH = KH-<mã số DN 10 số>. Mã thực thể = <loại>-<mã số DN>-<số>, cố định suốt vòng đời. Mã bản ghi tự ghép = mã thực thể + '-v' + phiên bản. Tất cả cột mã để định dạng VĂN BẢN (giữ số 0 đầu)."),
        ("NGÀY / TIỀN / TỶ LỆ", "Ngày: yyyy-mm-dd, cột ngày không chứa chữ ('Không áp dụng' → để trống). Tiền: số nguyên VNĐ. Tỷ lệ: số thập phân (0,35 = 35%)."),
        ("CĂN CỨ PHÁP LÝ", "Ghi SỐ HIỆU văn bản luật có trong kho HDS AI để AI kiểm tra văn bản đó còn hiệu lực hay đã bị sửa / thay thế."),
        ("NGUỒN", "Mỗi dòng phải có 'Nguồn tài liệu' và 'Đường dẫn trong kho'. Dòng do AI trích xuất để 'Chờ duyệt' tới khi luật sư duyệt."),
        ("NHẬT KÝ (tab 12)", "Chỉ thêm dòng. Không chép giá trị cột Mật (lương, CCCD) vào nhật ký."),
        ("CHIA SẺ", "Bảng chứa dữ liệu cá nhân: KHÔNG bật 'Bất kỳ ai có đường liên kết'. Chỉ chia sẻ đích danh."),
        ("DÒNG VÍ DỤ", "Dòng mẫu lấy từ bảng gốc và đã sửa (mã số giữ số 0, khôi phục CD-001 v1, HĐ tự gia hạn, che số giấy tờ). Dòng ghi 'VÍ DỤ' ở tab 8–11 là minh hoạ do rà soát đề xuất, không có trong bảng gốc — thay bằng dữ liệu thật."),
        ("", None),
        ("DANH SÁCH TAB", None),
        ("00_Tom_Tat", "Thẻ tổng quan một khách: thông tin hiện hành, số liệu tự tính (hạn, rủi ro, vụ việc), và phần luật sư viết. AI đọc tab này đầu tiên."),
    ]
    for name, mota, cols, rows in TABS:
        lines.append((name, mota))
    lines.append(("DM", "Danh mục cho các ô chọn. Thêm giá trị mới ở cuối cột tương ứng."))
    lines += [
        ("", None),
        ("THAY ĐỔI SO VỚI BẢNG CŨ", None),
        ("Thêm tab", "00_Tom_Tat, 8_Dich_Vu_HDS, 9_Mau_Hop_Dong, 10_Nghia_Vu_Dinh_Ky, 11_Rui_Ro."),
        ("Thêm cột", "Thay thế cho / Bị thay thế bởi; Tình trạng duyệt; Ngày chấm dứt; Hạn kế tiếp; Còn (ngày); Căn cứ pháp lý; Người / ngày xác nhận; Lập từ mẫu; tự gia hạn (tab 6); Cơ quan quản lý hiện nay (tab 5); địa danh hiện hành (tab 1); Mã khách trong HDS AI."),
        ("Bỏ", "Cột 'Cảnh báo gia hạn tự động' dạng chữ (thay bằng Còn (ngày) + tab Tóm tắt); câu 'giảm 100% ảo giác'; phần Supabase / n8n / NAS ở tab tổng quan (HDS AI dùng kho trên máy chủ)."),
    ]
    for i, (a, b) in enumerate(lines, start=1):
        ca = hd.cell(i, 1, a); cb = hd.cell(i, 2, b)
        ca.alignment = WRAP; cb.alignment = WRAP
        if i == 1:
            ca.font = Font(name=FONT, bold=True, size=14, color=NAVY)
        elif b is None and a:
            ca.font = Font(name=FONT, bold=True, color="FFFFFF"); ca.fill = FILL_HEAD; cb.fill = FILL_HEAD
        else:
            ca.font = Font(name=FONT, bold=True, size=10); cb.font = F_BODY
    # Chú giải màu
    base = len(lines) + 2
    hd.cell(base, 1, "CHÚ GIẢI MÀU").font = Font(name=FONT, bold=True)
    for j, (txt, fill, font) in enumerate([
            ("Ô nhập (chữ xanh)", None, F_INPUT), ("Ô công thức (nền xám)", FILL_F, F_BODY),
            ("Đang hiệu lực", PatternFill("solid", fgColor="C6EFCE"), F_BODY), ("Sắp hết hạn", PatternFill("solid", fgColor="FFD966"), F_BODY),
            ("Đã thay thế", PatternFill("solid", fgColor="FCE4D6"), F_BODY), ("Hết hiệu lực / Quá hạn / Rủi ro Cao", PatternFill("solid", fgColor="F4B084"), F_BODY),
            ("Chờ duyệt", PatternFill("solid", fgColor="DDEBF7"), F_BODY), ("Cờ AI: Mật", FILL_AI["Mật"], F_BODY)], start=1):
        c = hd.cell(base + j, 1, txt); c.font = font
        if fill:
            c.fill = fill

    for ws in wb.worksheets:
        ws.sheet_view.zoomScale = 90
    wb.active = 0
    wb.save(out)
    return out


if __name__ == "__main__":
    print(tao_mau(sys.argv[1]))
