"""Prompt vượt cửa sổ model — đo khi thử Qwen3.8 27B ngày 01/11/2026.

Ollama gặp prompt dài hơn num_ctx thì KHÔNG báo lỗi: nó giữ n_ctx/2 token CUỐI
và bỏ phần đầu — đúng chỗ đặt dữ liệu công ty và các nguồn xếp đầu. Bot vẫn
trả lời, chỉ là trả lời như chưa từng đọc Nguồn 1. Tháng 10/2026 có 64 lần như
vậy, có câu thật của nhân viên. Ba nguồn phình:

  1. câu luật lao động ("người lao động … báo trước bao nhiêu ngày") khớp ý
     định nhân sự → nạp trọn hồ sơ nhân sự HDS ~290 nghìn ký tự;
  2. ghi chú hiệu lực kể HẾT văn bản sửa đổi — Luật Đất đai 2024 có 149 cái
     trong bảng quan hệ, mỗi nguồn ~18 nghìn ký tự;
  3. không có chốt tổng: _context_char_cap chỉ chặn phần tài liệu, và không
     chừa chỗ cho câu trả lời (KB1.2 dừng ở 448 token, done_reason=length).

Test thuần, không CSDL, không gọi model.
"""
import unittest
from unittest import mock

from app import company_context as cc
from app import models, rag, settings

CAU_LUAT = ("Người lao động làm hợp đồng không xác định thời hạn muốn nghỉ "
            "việc thì phải báo trước bao nhiêu ngày?")
KHOI_NHAN_SU = ["### HỒ SƠ NHÂN SỰ", "x" * 5000]
KHOI_KHO = ["### BẢN ĐỒ KHO TÀI LIỆU"]


class _Conn:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def cursor(self):
        return self


class KhoiVanHanhTests(unittest.TestCase):
    """company_context.build: câu luật không cõng khối nhân sự / khách / hạn."""

    def _build(self, cau, history=None):
        with mock.patch.object(cc.db, "session", return_value=_Conn()), \
             mock.patch.object(cc, "detect_clients", return_value=[]), \
             mock.patch.object(cc, "detect_clients_by_matter", return_value=[]), \
             mock.patch.object(cc, "_unreadable_block", return_value=[]), \
             mock.patch.object(cc, "_warehouse_block", return_value=KHOI_KHO), \
             mock.patch.object(cc, "_staff_block", return_value=KHOI_NHAN_SU), \
             mock.patch.object(cc, "_roster_block", return_value=["### DANH SÁCH KHÁCH"]), \
             mock.patch.object(cc, "_alerts_block", return_value=["### CẢNH BÁO VỤ VIỆC"]):
            return cc.build(cau, "internal", is_banqt=True, history=history)

    def test_cau_luat_lao_dong_khong_nap_ho_so_nhan_su(self):
        ra = self._build(CAU_LUAT)
        self.assertNotIn("HỒ SƠ NHÂN SỰ", ra)
        self.assertIn("BẢN ĐỒ KHO", ra)

    def test_cac_cau_mau_tung_tran(self):
        for cau in ("Hợp đồng lao động xác định thời hạn được ký tối đa bao lâu "
                    "và được ký tiếp bao nhiêu lần?",
                    "Người lao động tự ý bỏ việc bao nhiêu ngày thì bị sa thải?"):
            self.assertNotIn("HỒ SƠ NHÂN SỰ", self._build(cau), cau)

    def test_hoi_nhan_su_cua_hds_van_nap(self):
        self.assertIn("HỒ SƠ NHÂN SỰ", self._build("HDS có bao nhiêu nhân sự?"))
        self.assertIn("HỒ SƠ NHÂN SỰ",
                      self._build("Danh sách người lao động của công ty mình"))

    def test_cau_hoi_tiep_sau_cau_luat_khong_nap(self):
        lich_su = [("user", CAU_LUAT), ("assistant", "Ít nhất 45 ngày [Nguồn 1].")]
        self.assertNotIn("HỒ SƠ NHÂN SỰ", self._build("còn thử việc thì sao?", lich_su))

    def test_canh_bao_phap_ly_khong_nap_canh_bao_vu_viec(self):
        ra = self._build("Hãy đưa ra các cảnh báo pháp lý về Nghị định 13/2023")
        self.assertNotIn("CẢNH BÁO VỤ VIỆC", ra)

    def test_hoi_han_vu_viec_van_nap(self):
        self.assertIn("CẢNH BÁO VỤ VIỆC", self._build("Có vụ nào sắp đến hạn không?"))


class GhiChuSuaDoiTests(unittest.TestCase):
    BOI = "; ".join(f"Quyết định {i}/2025/QĐ-UBND về việc ban hành quy định "
                    f"(sửa đổi, bổ sung)" for i in range(149))

    def test_ke_ba_cai_dau_con_lai_dem(self):
        ke = rag._ke_van_ban_sua(self.BOI)
        self.assertIn("Quyết định 0/2025", ke)
        self.assertIn("Quyết định 2/2025", ke)
        self.assertNotIn("Quyết định 3/2025", ke)
        self.assertTrue(ke.endswith("và 146 văn bản khác"))
        self.assertLess(len(ke), 600)

    def test_ten_dai_bat_thuong_bi_cat(self):
        self.assertLessEqual(len(rag._ke_van_ban_sua("A" * 5000)), 201)

    def test_it_van_ban_thi_ke_du(self):
        self.assertEqual(rag._ke_van_ban_sua("Luật 03/2022/QH15 (sửa đổi, bổ sung)"),
                         "Luật 03/2022/QH15 (sửa đổi, bổ sung)")
        self.assertEqual(rag._ke_van_ban_sua(""), "")

    def test_prompt_khong_coi_danh_sach_sua_doi(self):
        doan = {"document_id": 1, "doc_type": "law", "title": "Luật Đất đai",
                "so_hieu": "31/2024/QH15", "content": "Điều 27. Quyền chuyển đổi…",
                "trang_thai_hieu_luc": "het_hieu_luc_mot_phan",
                "thay_the_boi": self.BOI}
        p = rag.build_prompt("Góp vốn bằng quyền sử dụng đất?", [doan],
                             chunk_chars=0, budget=50_000)
        self.assertIn("và 146 văn bản khác", p)
        self.assertNotIn("Quyết định 100/2025", p)
        self.assertLess(len(p), len(self.BOI))

    def test_ghi_chu_cuoi_cau_tra_loi_giu_hai_cai(self):
        doan = {"doc_type": "law", "so_hieu": "31/2024/QH15",
                "trang_thai_hieu_luc": "het_hieu_luc_mot_phan",
                "thay_the_boi": "Luật A (sửa đổi); Luật B (sửa đổi); Luật C (sửa đổi)"}
        ra = rag._canh_bao_hieu_luc("Theo [Nguồn 1].", [doan])
        self.assertIn("(bởi Luật A (sửa đổi); Luật B (sửa đổi) và 1 văn bản khác)", ra)


class VuaCuaSoTests(unittest.TestCase):
    CTX = 32000

    @staticmethod
    def _uoc(prompt, company, system_len=3500):
        return ((len(prompt) - len(company) + system_len) / rag.KY_TU_MOI_TOKEN
                + len(company) / rag.KY_TU_MOI_TOKEN_CONG_TY)

    @staticmethod
    def _doan(n, dai):
        return [{"document_id": i, "doc_type": "law", "title": f"Luật {i}",
                 "content": f"ĐOẠN{i:02d} " + "chữ " * (dai // 4)} for i in range(n)]

    def _vua(self, chunks, company=""):
        def dung(budget, company_):
            return rag.build_prompt("Câu hỏi?", chunks, company=company_,
                                    chunk_chars=0, budget=budget)
        tong = sum(len(c["content"]) for c in chunks)
        return rag.vua_cua_so(dung, rag._context_char_cap(self.CTX, 0), company,
                              3500, self.CTX, tong_tai_lieu=tong)

    def test_prompt_nho_khong_doi_gi(self):
        chunks = self._doan(10, 2000)
        p, comp, ghi = self._vua(chunks, "DỮ LIỆU CÔNG TY: ít")
        self.assertIsNone(ghi)
        self.assertEqual(comp, "DỮ LIỆU CÔNG TY: ít")
        self.assertIn("ĐOẠN09", p)

    def test_du_lieu_cong_ty_khong_lo_bi_cat_va_tu_khai(self):
        company = "DỮ LIỆU CÔNG TY:\n" + ("- hồ sơ nhân sự 012345678\n" * 12000)
        p, comp, ghi = self._vua(self._doan(20, 2000), company)
        self.assertLess(len(comp), len(company))
        self.assertIn("ĐÃ CẮT BỚT", comp)
        self.assertIn("ĐÃ CẮT BỚT", p)
        self.assertLessEqual(self._uoc(p, comp), self.CTX - rag.TOKEN_CHUA_CHO_TRA_LOI)
        self.assertIn("ĐOẠN00", p)          # nguồn đầu không bị đẩy ra ngoài
        self.assertIn("cong_ty_ky_tu", ghi)

    def test_tai_lieu_qua_nhieu_bot_tu_duoi_chua_cho_tra_loi(self):
        # Giống KB1.2: tài liệu vừa khít trần ký tự, cộng hướng dẫn + lịch sử
        # là vượt cửa sổ trừ phần câu trả lời.
        chunks = self._doan(40, 2400)
        company = "DỮ LIỆU CÔNG TY:\n" + ("- dòng dữ liệu\n" * 900)
        p, comp, ghi = self._vua(chunks, company)
        self.assertIsNotNone(ghi)
        self.assertEqual(comp, company)     # công ty còn trong phần của nó
        self.assertLessEqual(self._uoc(p, comp), self.CTX - rag.TOKEN_CHUA_CHO_TRA_LOI)
        self.assertIn("ĐOẠN00", p)
        self.assertNotIn("ĐOẠN39", p)

    def test_qwen38_dem_theo_bo_tach_tu_cua_no(self):
        ten = settings.DEFAULTS["llm_model"]
        self.assertEqual(rag.ky_tu_moi_token(ten), 2.8)
        self.assertEqual(rag.ky_tu_moi_token("qwen3:14b"), rag.KY_TU_MOI_TOKEN)
        self.assertEqual(rag.ky_tu_moi_token(None), rag.KY_TU_MOI_TOKEN)

        # Cùng bộ nguồn: tỷ lệ của Qwen3.8 giữ được NHIỀU tài liệu hơn.
        chunks = self._doan(40, 2400)
        company = "DỮ LIỆU CÔNG TY:\n" + ("- dòng dữ liệu\n" * 600)

        def dung(budget, company_):
            return rag.build_prompt("Câu hỏi?", chunks, company=company_,
                                    chunk_chars=0, budget=budget)
        tran = rag._context_char_cap(self.CTX, 0)
        tong = sum(len(c["content"]) for c in chunks)
        p26, _, g26 = rag.vua_cua_so(dung, tran, company, 3500, self.CTX,
                                     tong_tai_lieu=tong)
        p28, _, g28 = rag.vua_cua_so(dung, tran, company, 3500, self.CTX,
                                     tong_tai_lieu=tong, ty_le=2.8)
        self.assertIsNotNone(g26)
        self.assertGreater(len(p28), len(p26))
        self.assertLessEqual((len(p28) - len(company) + 3500) / 2.8
                             + len(company) / rag.KY_TU_MOI_TOKEN_CONG_TY,
                             self.CTX - rag.TOKEN_CHUA_CHO_TRA_LOI)

    def test_cua_so_nho_van_giu_san_tai_lieu(self):
        def dung(budget, company_):
            return "x" * min(budget, 50_000)
        p, comp, ghi = rag.vua_cua_so(dung, 50_000, "", 0, 4096)
        self.assertGreaterEqual(len(p), rag.SAN_TAI_LIEU)


class ModelMacDinhTests(unittest.TestCase):
    """Tên model dạng hf.co/… phải đi đúng các nhánh như tên qwen3:14b cũ."""

    def test_mac_dinh_la_qwen38_27b(self):
        ten = settings.DEFAULTS["llm_model"]
        self.assertTrue(ten.startswith("hf.co/unsloth/Qwen3.8-27B"), ten)

    def test_tat_suy_nghi_va_doc_dung_co_model(self):
        ten = settings.DEFAULTS["llm_model"]
        self.assertTrue(models.is_thinking_model(ten))      # think=false + /no_think
        self.assertEqual(models._param_size(ten), 27.0)     # 'tự động' không coi là 999B
        self.assertFalse(models.is_cloud(ten))
        self.assertEqual(models.generation_models([ten, "bge-m3:latest"]), [ten])


if __name__ == "__main__":
    unittest.main()
