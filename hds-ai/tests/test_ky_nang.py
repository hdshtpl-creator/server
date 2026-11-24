"""
Test app/ky_nang.py và đường skill đi qua rag.prepare (không cần PostgreSQL/Ollama).

Chạy: python -m unittest tests.test_ky_nang -v

Ba điều phải giữ:
  1. Skill người dùng CHỌN thì phải chạy — không bị luồng tự động nào cướp, và skill
     đã gỡ thì báo lỗi chứ không lặng lẽ trả lời thường.
  2. Skill là chỉ dẫn: chỉ người có quyền duyệt thêm/sửa, vai khách không dùng được.
  3. Làm theo skill không có nghĩa là hết kiểm chứng: số nguồn bịa vẫn bị xoá, đoạn
     không nguồn phải có cảnh báo.
"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi import HTTPException

from app import ai_ngoai, api, company_context, doc_factory, ky_nang, rag, settings

SKILL = {"id": 7, "case_type": "Rà soát hợp đồng thuê nhà", "chon_tay": True,
         "steps": "Bước 1: Kiểm tư cách các bên\nBước 2: Lập bảng điểm bất lợi"}


class ChuanHoaTests(unittest.TestCase):
    def test_gon_ten_giu_xuong_dong_noi_dung(self):
        self.assertEqual(ky_nang.chuan_hoa("  Rà   soát ", "a\r\nb\n"), ("Rà soát", "a\nb"))

    def test_chan_rong_va_qua_dai(self):
        for ten, nd in (("", "x"), ("a", "x"), ("Ten", "  "),
                        ("T" * (ky_nang.MAX_TEN + 1), "x"),
                        ("Ten", "x" * (ky_nang.MAX_NOI_DUNG + 1))):
            with self.assertRaises(ky_nang.LoiKyNang):
                ky_nang.chuan_hoa(ten, nd)


class TachTepTests(unittest.TestCase):
    def test_skill_md_co_khoi_dau(self):
        ten, nd = ky_nang.tach_tep(
            "---\r\nname: \"Rà soát HĐ thuê\"\r\ndescription: Khi khách gửi hợp đồng thuê nhà\r\n"
            "---\r\n# Các bước\r\n1. Đọc\r\n", "x.md")
        self.assertEqual(ten, "Rà soát HĐ thuê")
        self.assertTrue(nd.startswith("Khi nào dùng: Khi khách gửi hợp đồng thuê nhà"))
        self.assertIn("1. Đọc", nd)
        self.assertNotIn("name:", nd)

    def test_khong_khoi_dau_lay_tieu_de_roi_ten_tep(self):
        self.assertEqual(ky_nang.tach_tep("# Soạn thư\nBước 1", "a.md")[0], "Soạn thư")
        self.assertEqual(ky_nang.tach_tep("Bước 1", "Quy trình ly hôn.docx")[0], "Quy trình ly hôn")

    def test_gach_ngang_giua_bai_khong_phai_khoi_dau(self):
        ten, nd = ky_nang.tach_tep("Bước 1\n---\nname: x\n---\nBước 2", "q.txt")
        self.assertEqual(ten, "q")
        self.assertIn("name: x", nd)

    def test_doc_tep_that_va_chan_duoi_la(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.md"
            p.write_text("# Skill A\nBước 1: làm\n", encoding="utf-8")
            ra = ky_nang.doc_tep(p, "s.md")
            self.assertEqual(ra["ten"], "Skill A")
            self.assertFalse(ra["qua_dai"])
            with self.assertRaises(ky_nang.LoiKyNang):
                ky_nang.doc_tep(p, "s.exe")

    def test_doc_tep_qua_dai_van_tra_de_nguoi_dung_rut_gon(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.txt"
            p.write_text("chữ " * ky_nang.MAX_NOI_DUNG, encoding="utf-8")
            self.assertTrue(ky_nang.doc_tep(p, "s.txt")["qua_dai"])


class _Cur:
    """Con trỏ giả ghi lại câu lệnh, trả lần lượt các dòng định sẵn."""

    def __init__(self, dong):
        self.dong, self.lenh = list(dong), []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=()):
        self.lenh.append((" ".join(sql.split()), params))

    def fetchone(self):
        return self.dong.pop(0) if self.dong else None

    def fetchall(self):
        return []


def _phien(cur):
    conn = mock.MagicMock()
    conn.cursor.return_value = cur
    phien = mock.MagicMock()
    phien.return_value.__enter__.return_value = conn
    return phien


class LuuTruTests(unittest.TestCase):
    def test_lay_chi_skill_dang_bat(self):
        cur = _Cur([(7, "Ten", "Bước 1")])
        with mock.patch.object(ky_nang.db, "session", _phien(cur)):
            s = ky_nang.lay(7)
        self.assertTrue(s["chon_tay"])
        self.assertIn("AND approved", cur.lenh[0][0])
        with mock.patch.object(ky_nang.db, "session", _phien(_Cur([]))):
            self.assertIsNone(ky_nang.lay(7))
        self.assertIsNone(ky_nang.lay(None))

    def test_loi_csdl_nem_ra_khong_coi_nhu_khong_co_skill(self):
        with mock.patch.object(ky_nang.db, "session", side_effect=RuntimeError("hỏng")):
            with self.assertRaises(RuntimeError):
                ky_nang.lay(7)

    def test_sua_noi_dung_tinh_lai_vector_va_ghi_ban_cu(self):
        cur = _Cur([("Ten", "cũ")])
        with mock.patch.object(ky_nang.db, "session", _phien(cur)), \
                mock.patch.object(ky_nang.db, "audit") as audit, \
                mock.patch.object(ky_nang, "_vector", return_value="[1]") as vec:
            self.assertTrue(ky_nang.sua(7, 1, noi_dung="mới"))
        vec.assert_called_once_with("Ten", "mới")
        self.assertIn("embedding=%s", cur.lenh[-1][0])
        self.assertEqual(audit.call_args[0][5]["noi_dung_cu"], "cũ")

    def test_go_khong_goi_model_khong_xoa_dong(self):
        cur = _Cur([("Ten", "cũ")])
        with mock.patch.object(ky_nang.db, "session", _phien(cur)), \
                mock.patch.object(ky_nang.db, "audit"), \
                mock.patch.object(ky_nang, "_vector", side_effect=AssertionError("gọi model")):
            self.assertTrue(ky_nang.sua(7, 1, bat=False))
        sql, params = cur.lenh[-1]
        self.assertTrue(sql.startswith("UPDATE analysis_methods SET approved=%s"))
        self.assertEqual(params, (False, 7))

    def test_sua_skill_khong_ton_tai(self):
        with mock.patch.object(ky_nang.db, "session", _phien(_Cur([]))):
            self.assertFalse(ky_nang.sua(99, 1, bat=False))


class CuaApiTests(unittest.TestCase):
    def test_khach_va_khong_chon_thi_khong_doc_csdl(self):
        with mock.patch.object(ky_nang, "lay", side_effect=AssertionError("đọc CSDL")):
            self.assertIsNone(api._chat_skill(api.ChatIn(question="a", skill_id=7), internal=False))
            self.assertIsNone(api._chat_skill(api.ChatIn(question="a"), internal=True))

    def test_so_khong_hop_le(self):
        with self.assertRaises(HTTPException) as c:
            api._chat_skill(api.ChatIn(question="a", skill_id=0), internal=True)
        self.assertEqual(c.exception.status_code, 422)

    def test_skill_da_go_bao_loi(self):
        with mock.patch.object(ky_nang, "lay", return_value=None):
            with self.assertRaises(HTTPException) as c:
                api._chat_skill(api.ChatIn(question="a", skill_id=7), internal=True)
        self.assertEqual(c.exception.status_code, 404)

    def test_chi_nguoi_duyet_duoc_them_sua(self):
        nv = {"id": 5, "role": "chuyen_vien", "can_review": False}
        viec = (lambda: api.methods_add(api.MethodIn(case_type="Ten", steps="b"), user=nv),
                lambda: api.methods_update(1, api.MethodUpdate(approved=False), user=nv))
        with mock.patch.object(ky_nang, "tao", side_effect=AssertionError), \
                mock.patch.object(ky_nang, "sua", side_effect=AssertionError):
            for f in viec:
                with self.assertRaises(HTTPException) as c:
                    f()
                self.assertEqual(c.exception.status_code, 403)

    def test_loi_nghiep_vu_ra_400(self):
        ad = {"id": 1, "role": "admin", "can_review": True}
        with self.assertRaises(HTTPException) as c:
            api.methods_add(api.MethodIn(case_type="Ten", steps="  "), user=ad)
        self.assertEqual(c.exception.status_code, 400)

    def test_sua_khong_thay_ra_404(self):
        ad = {"id": 1, "role": "admin", "can_review": True}
        with mock.patch.object(ky_nang, "sua", return_value=False):
            with self.assertRaises(HTTPException) as c:
                api.methods_update(9, api.MethodUpdate(approved=True), user=ad)
        self.assertEqual(c.exception.status_code, 404)


class ThamSoTests(unittest.TestCase):
    def test_luu_ma_va_ten_skill(self):
        t = rag.tham_so_luot("internal", "legal_review", True, False, None, SKILL)
        self.assertEqual((t["skill_id"], t["skill_ten"]), (7, SKILL["case_type"]))

    def test_khong_skill_giu_nguyen_khuon_cu(self):
        self.assertNotIn("skill_id", rag.tham_so_luot("internal"))


class BuildPromptTests(unittest.TestCase):
    CHUNK = {"title": "[File: hd.docx]", "content": "Điều 1. Giá thuê 10 triệu", "kind": "attachment",
             "attachment_name": "hd.docx", "score": 1.0}

    def test_skill_khong_lap_o_dau_prompt_va_duoc_nhac_o_cuoi(self):
        p = rag.build_prompt("làm theo skill", [self.CHUNK], method=SKILL)
        self.assertNotIn("QUY TRÌNH PHÂN TÍCH", p)
        self.assertNotIn("Bước 2: Lập bảng điểm bất lợi", p)   # nằm ở system prompt
        self.assertGreater(p.index("LÀM THEO SKILL"), p.index("CÂU HỎI HIỆN TẠI"))

    def test_mau_tu_doan_giu_hanh_vi_cu(self):
        p = rag.build_prompt("hỏi", [self.CHUNK], method={"case_type": "A", "steps": "B1"})
        self.assertIn("QUY TRÌNH PHÂN TÍCH (loại: A)", p)
        self.assertNotIn("LÀM THEO SKILL", p)

    def test_khung_trinh_bay_khac_dung_ngoai(self):
        cau = "So sánh thủ tục, hồ sơ đăng ký nhãn hiệu ABC có tương tự không, lập bảng giúp"
        co = rag.build_prompt(cau, [self.CHUNK])
        self.assertIn("TRÌNH BÀY:", co)
        self.assertNotIn("TRÌNH BÀY:", rag.build_prompt(cau, [self.CHUNK], method=SKILL))

    def test_khong_ep_chi_tra_loi_noi_dung_file(self):
        cau = "Làm theo skill với file này"
        self.assertIn("CÂU HỎI VỀ NỘI DUNG FILE ĐÍNH KÈM", rag.build_prompt(cau, [self.CHUNK]))
        self.assertNotIn("CÂU HỎI VỀ NỘI DUNG FILE ĐÍNH KÈM",
                         rag.build_prompt(cau, [self.CHUNK], method=SKILL))


class KhungNenTests(unittest.TestCase):
    def test_khung_skill_khong_co_bo_cuc_rieng(self):
        s = settings.DEFAULTS["prompt_skill"]
        self.assertNotIn("Cách trình bày", s)
        self.assertIn("[Nguồn n]", s)
        self.assertIn("prompt_skill", settings.EDITABLE_KEYS)

    def test_khoi_he_thong_co_du_noi_dung(self):
        k = ky_nang.khoi_he_thong(SKILL)
        self.assertIn(SKILL["steps"], k)
        self.assertIn(SKILL["case_type"], k)


class PrepareTests(unittest.TestCase):
    """rag.prepare thật với kho giả."""

    def _chay(self, cau="làm theo skill", skill=SKILL, mode="legal_review", channel="internal",
              cfg=None, ai_ngoai_cfg=None, ke_luat=(), **kw):
        goi = []

        def tim(question, channel, client_id=None, **k):
            goi.append((question, k))
            ids = k.get("document_ids")
            did = ids[0] if ids else 1
            return [{"chunk_id": did * 10, "document_id": did, "title": f"T{did}",
                     "content": f"NOI DUNG {did}", "doc_type": "law", "client_id": None,
                     "access_level": "public", "score": 0.9, "client_name": None}]
        phien = mock.MagicMock()
        c = phien.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
        c.fetchall.return_value, c.fetchone.return_value = [], None
        self.cau_truc = mock.MagicMock(return_value=None)
        with mock.patch.object(rag, "retrieve", tim), \
                mock.patch.object(rag, "embed", lambda q, stats=None: [0.0]), \
                mock.patch.object(rag.db, "session", phien), \
                mock.patch.object(rag.settings, "get_all", lambda: dict(cfg or {})), \
                mock.patch.object(rag, "get_summary", lambda *a, **k: ("", 0)), \
                mock.patch.object(rag, "get_history", lambda *a, **k: []), \
                mock.patch.object(rag, "get_conversation_state", lambda *a, **k: {}), \
                mock.patch.object(rag, "_cum_tra_cuu_luat", lambda q: []), \
                mock.patch.object(rag, "_tai_lieu_luat_trong_kho", lambda *a, **k: list(ke_luat)), \
                mock.patch.object(rag.luat_nen, "doc_ids", lambda *a, **k: {}), \
                mock.patch.object(rag, "llm", side_effect=OSError("không gọi model trong test")), \
                mock.patch.object(company_context, "staff_person_index", lambda *a, **k: {}), \
                mock.patch.object(company_context, "structured_answer", self.cau_truc), \
                mock.patch.object(company_context, "build", lambda *a, **k: ""):
            p = rag.prepare(cau, channel, skill=skill, mode=mode, ai_ngoai=ai_ngoai_cfg, **kw)
        return p, goi

    def test_gui_thang_kem_skill_dung_khung_nen(self):
        p, _ = self._chay()
        self.assertTrue(p["system"].startswith(settings.DEFAULTS["prompt_skill"][:60]))
        self.assertIn(SKILL["steps"], p["system"])
        self.assertNotIn("PHÂN TÍCH TỪNG ĐIỂM", p["system"])
        self.assertEqual(p["method"], SKILL)
        self.assertFalse(p["strict_grounding"])

    def test_cong_cu_giu_khung_cua_no_va_noi_them_skill(self):
        p, _ = self._chay(mode="du_bao_tranh_tung")
        self.assertIn("DỰ BÁO", p["system"])
        self.assertIn(SKILL["steps"], p["system"])

    def test_khong_skill_thi_nhu_cu(self):
        p, _ = self._chay(skill=None)
        self.assertIn("PHÂN TÍCH TỪNG ĐIỂM", p["system"])
        self.assertNotIn("SKILL ĐANG ÁP DỤNG", p["system"])
        self.assertTrue(p["strict_grounding"])
        self.cau_truc.assert_called()

    def test_bang_dem_tat_dinh_khong_cuop_luot_co_skill(self):
        self._chay(cau="có bao nhiêu khách hàng")
        self.cau_truc.assert_not_called()

    def test_luong_soan_nhap_tu_dong_khong_cuop_luot_co_skill(self):
        with mock.patch.object(rag.chat_draft, "detect_request", side_effect=AssertionError("bị cướp")):
            p, _ = self._chay(cau="soạn công văn trả lời công ty A", user_id=3)
        self.assertIsNone(p["direct_answer"])

    def test_ten_skill_co_chu_bo_ho_so_khong_thanh_lenh_tao_file(self):
        skill = dict(SKILL, case_type="Rà soát bộ hồ sơ vay")
        with mock.patch.object(doc_factory, "handle", side_effect=AssertionError("tạo file")):
            for cau in ("Làm theo skill «Rà soát bộ hồ sơ vay» với hồ sơ đính kèm",
                        "Áp dụng skill «Rà soát bộ hồ sơ vay» cho hồ sơ đính kèm.",
                        "làm theo skill rà soát bộ hồ sơ vay giúp tôi"):
                p, _ = self._chay(cau=cau, skill=skill, user_id=3)
                self.assertIsNone(p["direct_answer"], cau)

    def test_lenh_tao_bo_file_that_van_chay_va_mang_theo_skill(self):
        with mock.patch.object(doc_factory, "handle", return_value={
                "answer": "ok", "answer_mode": "structured",
                "grounding_status": "not_applicable"}) as h:
            p, _ = self._chay(cau="Làm theo skill rồi. Tạo bộ hồ sơ cho khách Minh", user_id=3)
        self.assertEqual(h.call_args.kwargs["skill"], SKILL)
        self.assertEqual(p["method"], SKILL)

    def test_cau_chao_khong_ghi_la_da_lam_theo_skill(self):
        p, _ = self._chay(cau="cảm ơn")
        self.assertIsNone(p["method"])
        self.assertNotIn("skill_id", rag.tham_so_luot(
            "internal", skill=ky_nang.dang_chon(p["method"])))

    def test_skill_khong_chen_muc_lam_ro_cua_khung_chung(self):
        cau = ("Công ty A ký hợp đồng thuê nhà với ông B ngày 1/1/2026, nay ông B đòi "
               "chấm dứt trước hạn, công ty A phải làm gì?")
        chunk = BuildPromptTests.CHUNK
        self.assertNotIn("LÀM RÕ DỮ KIỆN", rag.build_prompt(cau, [chunk], method=SKILL))

    def test_kenh_khach_khong_bao_gio_co_skill(self):
        p, _ = self._chay(channel="public", mode=None)
        self.assertNotIn("SKILL ĐANG ÁP DỤNG", p["system"])

    def test_ten_skill_la_chu_de_tim_kho(self):
        _, goi = self._chay(cau="làm theo skill với hồ sơ đính kèm")
        self.assertTrue(any(SKILL["case_type"] in q for q, _k in goi))

    def test_van_ban_skill_neu_ten_duoc_keo_len_dau(self):
        skill = dict(SKILL, steps="Bước 1: đối chiếu Nghị định 68/2026/NĐ-CP về mức miễn thuế")
        ke = [{"id": 55, "so_hieu": "68/2026/NĐ-CP", "loai_van_ban": "Nghị định",
               "trich_yeu": "thuế hộ kinh doanh", "title": "ND68", "ngay_ban_hanh": None}]
        p, goi = self._chay(skill=skill, ke_luat=ke)
        rieng = [(q, k) for q, k in goi if k.get("document_ids") == [55]]
        self.assertTrue(rieng, "không tìm trong văn bản skill nêu")
        self.assertIn("mức miễn thuế", rieng[0][0])   # tìm bằng dòng của skill
        self.assertEqual(p["chunks"][0]["document_id"], 55)

    def test_tu_khoanh_nguon_thi_khong_keo_ngoai_vung(self):
        skill = dict(SKILL, steps="Bước 1: đối chiếu Nghị định 68/2026/NĐ-CP")
        ke = [{"id": 55, "so_hieu": "68/2026/NĐ-CP", "loai_van_ban": "Nghị định",
               "trich_yeu": "", "title": "ND68", "ngay_ban_hanh": None}]
        _, goi = self._chay(skill=skill, ke_luat=ke, source_document_ids=[1])
        self.assertFalse([1 for _q, k in goi if k.get("document_ids") == [55]])

    def test_kho_khong_co_van_ban_skill_neu_thi_canh_bao(self):
        skill = dict(SKILL, steps="Đối chiếu Nghị định 99/2031/NĐ-CP và luật hiện hành về thuê nhà")
        p, _ = self._chay(skill=skill)
        ten = [v["hien_thi"] for v in p["van_ban_thieu"]]
        self.assertTrue(any("99/2031" in t for t in ten), ten)
        self.assertEqual(len(ten), 1, ten)     # văn xuôi "luật hiện hành" không thành văn bản

    def test_cau_tra_loi_khac_bo_skill_khi_pham_vi_khong_cho(self):
        p, _ = self._chay(ai_ngoai_cfg={"model": "claude:x", "scope": "law_only"})
        self.assertNotIn(SKILL["steps"], p["system"])
        self.assertTrue(p["strict_grounding"])


class HauKiemTests(unittest.TestCase):
    CHUNKS = [{"title": "Luật Nhà ở", "content": "Giá thuê do các bên thoả thuận trong hợp đồng.",
               "doc_type": "law", "score": 0.9}]
    THU = ("Kính gửi Quý Công ty, chúng tôi xin gửi bản rà soát theo yêu cầu tuần trước.\n\n"
           "Giá thuê do các bên thoả thuận trong hợp đồng [Nguồn 1].\n\n"
           "Trân trọng cảm ơn và mong nhận phản hồi trước cuối tuần này của quý vị.")

    def _hau_kiem(self, text, skill, strict):
        return rag.hoan_thien_cau_tra_loi(
            text, {"chunks": self.CHUNKS, "answer_mode": "grounded",
                   "strict_grounding": strict, "skill": skill}, "internal")

    def test_luot_thuong_van_luoc(self):
        text, _ = self._hau_kiem(self.THU, None, True)
        self.assertNotIn("Trân trọng", text)

    def test_skill_giu_du_va_canh_bao(self):
        text, tt = self._hau_kiem(self.THU, SKILL, False)
        self.assertIn("Trân trọng", text)
        self.assertIn("⚠ Trình bày theo skill", text)
        self.assertEqual(tt, "partial")

    def test_so_nguon_bia_van_bi_xoa(self):
        text, _ = self._hau_kiem(self.THU + "\n\nMức phạt 20% theo quy định chung [Nguồn 9].",
                                 SKILL, False)
        self.assertNotIn("[Nguồn 9]", text)

    def test_chan_trang_bi_bo_khi_vao_lich_su(self):
        text, _ = self._hau_kiem(self.THU, SKILL, False)
        ls = rag.lich_su_cho_prompt([("assistant", text)])
        self.assertNotIn("Trình bày theo skill", ls[0][1])


class TaoBoFileTests(unittest.TestCase):
    def test_ke_hoach_va_soan_moi_co_skill(self):
        khoi = ky_nang.khoi_yeu_cau(SKILL)
        p, _ = doc_factory.build_plan_prompt("tạo bộ file", [], None, skill=khoi)
        self.assertIn(SKILL["steps"], p)
        self.assertIn("danh mục theo ĐÚNG skill", p)
        d, _ = doc_factory.build_draft_prompt("BB", "", "tạo", [], "", skill=khoi)
        self.assertIn(SKILL["steps"], d)

    def test_khong_skill_prompt_nhu_cu(self):
        self.assertEqual(ky_nang.khoi_yeu_cau(None), "")
        p, _ = doc_factory.build_plan_prompt("tạo bộ file", [], None)
        self.assertNotIn("SKILL", p)


class PhamViAiNgoaiTests(unittest.TestCase):
    def test_skill_la_tai_lieu_noi_bo(self):
        self.assertTrue(rag.phan_loai_du_lieu([], method=SKILL)["mau_noi_bo"])
        ra = ai_ngoai.loc_du_lieu([], None, "", [], "", "", SKILL, "law_only")
        self.assertIsNone(ra[6])


class DongNhacTests(unittest.TestCase):
    def test_lay_dung_dong(self):
        s = "Bước 1: đọc\nBước 2: đối chiếu  Điều 472 BLDS 2015 về thuê"
        self.assertIn("Điều 472", ky_nang.dong_nhac(s, "BLDS 2015"))
        self.assertEqual(ky_nang.dong_nhac(s, "Luật Đất đai"), "")


if __name__ == "__main__":
    unittest.main()
