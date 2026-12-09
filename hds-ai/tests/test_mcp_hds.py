"""Cổng MCP (app/mcp_hds.py, 08/12/2026): giao thức, phạm vi, đường HTTP.

Không chạm CSDL, không gọi model: rag/db được thay bằng giả lập.
"""
import os
import unittest
from unittest import mock

os.environ.setdefault("HDS_TEST_KHONG_CSDL", "1")

from app import db, mcp_hds, tich_hop, tich_hop_su_kien  # noqa: E402
from app.tich_hop import LoiTichHop  # noqa: E402


def _rpc(method, params=None, ma_id=1):
    tin = {"jsonrpc": "2.0", "method": method}
    if ma_id is not None:
        tin["id"] = ma_id
    if params is not None:
        tin["params"] = params
    return tin


class GiaoThuc(unittest.TestCase):
    def goi(self, ten, args):
        self.da_goi.append((ten, args))
        return "kết quả"

    def setUp(self):
        self.da_goi = []

    def test_initialize_tra_dung_phien_ban_client_xin(self):
        r = mcp_hds.xu_ly(_rpc("initialize", {"protocolVersion": "2025-03-26"}), self.goi)
        self.assertEqual(r["result"]["protocolVersion"], "2025-03-26")
        self.assertIn("tools", r["result"]["capabilities"])
        self.assertEqual(r["result"]["serverInfo"]["name"], "hds-ai")

    def test_initialize_phien_ban_la_tra_ban_moi_nhat(self):
        r = mcp_hds.xu_ly(_rpc("initialize", {"protocolVersion": "1999-01-01"}), self.goi)
        self.assertEqual(r["result"]["protocolVersion"], mcp_hds.PHIEN_BAN_HO_TRO[0])

    def test_thong_bao_khong_tra_gi(self):
        self.assertIsNone(mcp_hds.xu_ly(_rpc("notifications/initialized", ma_id=None), self.goi))
        self.assertIsNone(mcp_hds.xu_ly([_rpc("notifications/initialized", ma_id=None)], self.goi))

    def test_tools_list_du_ba_cong_cu_chi_doc(self):
        r = mcp_hds.xu_ly(_rpc("tools/list"), self.goi)
        ten = [t["name"] for t in r["result"]["tools"]]
        self.assertEqual(ten, ["hoi_dap_luat", "tim_tai_lieu", "doc_tai_lieu"])
        for t in r["result"]["tools"]:
            self.assertEqual(t["inputSchema"]["type"], "object")

    def test_tools_call_chuyen_dung_ten_va_tham_so(self):
        r = mcp_hds.xu_ly(_rpc("tools/call", {"name": "tim_tai_lieu", "arguments": {"query": "x"}}),
                          self.goi)
        self.assertEqual(self.da_goi, [("tim_tai_lieu", {"query": "x"})])
        self.assertFalse(r["result"]["isError"])
        self.assertEqual(r["result"]["content"][0]["text"], "kết quả")

    def test_cong_cu_la_la_loi_tham_so(self):
        r = mcp_hds.xu_ly(_rpc("tools/call", {"name": "xoa_kho", "arguments": {}}), self.goi)
        self.assertEqual(r["error"]["code"], -32602)
        self.assertEqual(self.da_goi, [])

    def test_loi_nguoi_dung_thanh_isError_de_model_doc(self):
        def hong(ten, args):
            raise LoiTichHop("Thiếu 'query'")
        r = mcp_hds.xu_ly(_rpc("tools/call", {"name": "tim_tai_lieu", "arguments": {}}), hong)
        self.assertTrue(r["result"]["isError"])
        self.assertIn("Thiếu", r["result"]["content"][0]["text"])

    def test_loi_noi_bo_khong_lo_chi_tiet(self):
        def hong(ten, args):
            raise RuntimeError("password=bi-mat")
        with mock.patch("sys.stderr"):
            r = mcp_hds.xu_ly(_rpc("tools/call", {"name": "doc_tai_lieu", "arguments": {}}), hong)
        self.assertTrue(r["result"]["isError"])
        self.assertNotIn("bi-mat", r["result"]["content"][0]["text"])

    def test_phuong_thuc_la_va_tin_hong(self):
        self.assertEqual(mcp_hds.xu_ly(_rpc("resources/list"), self.goi)["error"]["code"], -32601)
        self.assertEqual(mcp_hds.xu_ly({"id": 1, "method": "ping"}, self.goi)["error"]["code"], -32600)
        self.assertEqual(mcp_hds.xu_ly([], self.goi)["error"]["code"], -32600)

    def test_lo_nhieu_tin(self):
        r = mcp_hds.xu_ly([_rpc("ping", ma_id=1), _rpc("notifications/initialized", ma_id=None),
                           _rpc("tools/list", ma_id=2)], self.goi)
        self.assertEqual([x["id"] for x in r], [1, 2])


class PhamVi(unittest.TestCase):
    DOC = {"client_id": None, "access_level": "internal", "doc_type": "quy_trinh",
           "approved": True, "active": True}

    def test_noi_bo_dung_chung_thi_duoc(self):
        for loai in ("law", "ban_an", "an_le", "mau_hd", "thu_mau", "quy_trinh"):
            self.assertTrue(mcp_hds.tai_lieu_trong_pham_vi(self.DOC | {"doc_type": loai}), loai)

    def test_ho_so_khach_nhan_su_cong_no_bi_chan(self):
        for loai in ("ho_so_kh", "ho_so_ns", "cong_no", "contract", "filing", "advisory",
                     "nhan_hieu", "other", None):
            self.assertFalse(mcp_hds.tai_lieu_trong_pham_vi(self.DOC | {"doc_type": loai}), loai)

    def test_gan_khach_hoac_muc_client_hoac_thieu_truong_bi_chan(self):
        self.assertFalse(mcp_hds.tai_lieu_trong_pham_vi(self.DOC | {"client_id": 7}))
        self.assertFalse(mcp_hds.tai_lieu_trong_pham_vi(self.DOC | {"access_level": "client"}))
        self.assertFalse(mcp_hds.tai_lieu_trong_pham_vi({"doc_type": "law", "client_id": None}))
        self.assertFalse(mcp_hds.tai_lieu_trong_pham_vi(self.DOC | {"approved": False}))
        self.assertFalse(mcp_hds.tai_lieu_trong_pham_vi(self.DOC | {"active": False}))

    def test_ke_mcp_khong_chua_loai_nhay_cam(self):
        self.assertFalse({"cong_no", "ho_so_ns", "ho_so_kh", "contract", "other"} & mcp_hds.KE_MCP)

    def test_cat_doan(self):
        chu = "a" * 1200
        self.assertEqual(mcp_hds.cat_doan(chu, 0, 500), ("a" * 500, 500))
        self.assertEqual(mcp_hds.cat_doan(chu, 1000, 500), ("a" * 200, None))
        # Trần: xin quá nhiều thì bị kẹp, xin quá ít thì nâng lên 500.
        self.assertEqual(len(mcp_hds.cat_doan("b" * 100000, 0, 10 ** 9)[0]), mcp_hds.TRAN_KY_TU_DOC)
        self.assertEqual(len(mcp_hds.cat_doan(chu, 0, 1)[0]), 500)


class CongCuTim(unittest.TestCase):
    """tim_tai_lieu: lọc lớp 2 + ma trận quyền dù RLS đã cho qua."""

    def doan(self, doc_id, **them):
        return {"chunk_id": doc_id * 10, "document_id": doc_id, "title": f"TL {doc_id}",
                "doc_type": "law", "client_id": None, "access_level": "public",
                "department_id": None, "content": "Điều 1. nội dung", "page_number": 1,
                "section_title": "Điều 1", "so_hieu": "91/2015/QH13"} | them

    def chay(self, doan, rules, args=None):
        from app import rag
        nhan = {}

        def tim(q, channel, **kw):
            nhan.update(kw, channel=channel, pv=db.pham_vi_hien_tai())
            return doan
        with mock.patch.object(rag, "retrieve", tim), \
                mock.patch.object(rag, "load_access_rules", lambda: rules), \
                mock.patch.object(rag, "tai_lieu_cong_khai_ids", lambda: frozenset()), \
                mock.patch.object(mcp_hds, "id_ke_them", lambda: frozenset({55})), \
                mock.patch.object(mcp_hds, "_nhat_ky") as ghi:
            chu = mcp_hds.tim_tai_lieu({"id": 9, "nguon": "javis"}, args or {"query": "hợp đồng"})
        return chu, nhan, ghi

    def test_chay_o_muc_work_voi_danh_sach_quy_trinh(self):
        _, nhan, ghi = self.chay([self.doan(1)], {("chuyen_vien", "*", "law"): True})
        self.assertEqual(nhan["channel"], "work")
        self.assertEqual(nhan["pv"]["doc_ids"], frozenset({55}))
        self.assertFalse(nhan["pv"]["moi_vu"])
        self.assertEqual(set(nhan["doc_types"]), set(mcp_hds.KE_MCP))
        ghi.assert_called_once()

    def test_bo_doan_ngoai_pham_vi_va_bi_ma_tran_chan(self):
        rules = {("chuyen_vien", "*", "law"): True}
        doan = [self.doan(1), self.doan(2, client_id=5), self.doan(3, doc_type="ho_so_ns"),
                self.doan(4, doc_type="mau_hd")]          # mẫu HĐ: ma trận không có dòng → chặn
        chu, _, _ = self.chay(doan, rules)
        self.assertIn("document_id 1", chu)
        for x in ("document_id 2", "document_id 3", "document_id 4"):
            self.assertNotIn(x, chu)

    def test_khong_doc_duoc_ma_tran_thi_chan_het(self):
        from app import rag
        chu, _, _ = self.chay([self.doan(1)], rag.BANG_QUYEN_LOI)
        self.assertIn("Không tìm thấy", chu)

    def test_doc_type_la_bi_tu_choi(self):
        with self.assertRaises(LoiTichHop):
            mcp_hds.tim_tai_lieu({"id": 1, "nguon": "x"}, {"query": "abc", "doc_type": "ho_so_kh"})


class ToanQuyen(unittest.TestCase):
    """mcp:full (09/12/2026): như Ban QT trên kênh nội bộ, vẫn chặn công nợ."""
    KHOA = {"id": 5, "nguon": "javis", "quyen": ["mcp:full"]}

    def doan(self, doc_id, **them):
        return {"chunk_id": doc_id * 10, "document_id": doc_id, "title": f"TL {doc_id}",
                "doc_type": "ho_so_kh", "client_id": 7, "client_name": "Khách A",
                "access_level": "client", "department_id": 3, "content": "nội dung",
                "page_number": 1, "section_title": None, "so_hieu": None} | them

    def test_doc_moi_loai_tru_cong_no(self):
        for loai in ("ho_so_kh", "ho_so_ns", "contract", "other", "law"):
            self.assertTrue(mcp_hds.tai_lieu_toan_quyen({"doc_type": loai, "client_id": 9}), loai)
        self.assertFalse(mcp_hds.tai_lieu_toan_quyen({"doc_type": "cong_no"}))
        self.assertNotIn("cong_no", mcp_hds.LOAI_TOAN_QUYEN)
        self.assertFalse(mcp_hds.tai_lieu_toan_quyen({"doc_type": "law", "approved": False}))

    def test_tim_chay_kenh_noi_bo_ban_qt_khong_cong_no(self):
        from app import rag
        nhan = {}

        def tim(q, channel, **kw):
            nhan.update(kw, channel=channel)
            return [self.doan(1), self.doan(2, doc_type="cong_no"), self.doan(3, doc_type="ho_so_ns")]
        with mock.patch.object(rag, "retrieve", tim),                 mock.patch.object(rag, "load_access_rules", side_effect=AssertionError("không cần ma trận")),                 mock.patch.object(mcp_hds, "id_ke_them", side_effect=AssertionError("không cần")),                 mock.patch.object(mcp_hds, "_nhat_ky") as ghi:
            chu = mcp_hds.tim_tai_lieu(self.KHOA, {"query": "hợp đồng khách A"})
        self.assertEqual(nhan["channel"], "internal")
        self.assertTrue(nhan["is_banqt"])
        self.assertFalse(nhan["can_finance"])
        self.assertNotIn("cong_no", nhan["doc_types"])
        self.assertIn("document_id 1", chu)
        self.assertIn("khách: Khách A", chu)
        self.assertIn("document_id 3", chu)
        self.assertNotIn("document_id 2", chu)
        self.assertTrue(ghi.call_args[0][2]["toan_quyen"])

    def test_tim_tu_choi_loai_cong_no(self):
        with self.assertRaises(LoiTichHop):
            mcp_hds.tim_tai_lieu(self.KHOA, {"query": "abc", "doc_type": "cong_no"})

    def test_hoi_dap_toan_quyen_van_chi_dung_tai_lieu_dung_chung(self):
        """09/12/2026: câu trả lời soạn sẵn lộ hợp đồng lao động của nhân viên."""
        from app import rag, tich_hop_hoi
        nhan = {}

        def tra_loi(q, channel, **kw):
            nhan.update(kw, channel=channel, pv=db.pham_vi_hien_tai())
            return {"answer": "đáp", "sources": []}
        with mock.patch.object(rag, "answer", tra_loi),                 mock.patch.object(tich_hop_hoi, "_mo_hoi_thoai", lambda *a, **k: 77),                 mock.patch.object(tich_hop_hoi, "_doi_nguon", lambda *a, **k: []),                 mock.patch.object(mcp_hds, "id_ke_them", lambda: frozenset({55})),                 mock.patch.object(mcp_hds, "_nhat_ky") as ghi:
            chu = mcp_hds.hoi_dap_luat(self.KHOA, {"question": "phạt 3 tháng lương có đúng không?"})
        self.assertEqual(chu, "đáp")
        self.assertEqual(nhan["channel"], "work")
        self.assertFalse(nhan["is_banqt"])
        self.assertFalse(nhan["pv"]["moi_vu"])
        self.assertFalse(nhan["pv"]["hr_access"])
        self.assertTrue(ghi.call_args[0][2]["toan_quyen"])

    def test_mo_ta_cong_cu_theo_che_do(self):
        tim = {c["name"]: c for c in mcp_hds.danh_sach_cong_cu(True)}["tim_tai_lieu"]
        self.assertIn("ho_so_kh", tim["inputSchema"]["properties"]["doc_type"]["enum"])
        tim = {c["name"]: c for c in mcp_hds.danh_sach_cong_cu(False)}["tim_tai_lieu"]
        self.assertNotIn("ho_so_kh", tim["inputSchema"]["properties"]["doc_type"]["enum"])


class DuongHttp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from fastapi import FastAPI
            from fastapi.testclient import TestClient
        except (ImportError, RuntimeError):  # pragma: no cover
            raise unittest.SkipTest("Thiếu fastapi/httpx")
        from app import tich_hop_api
        cls.api = tich_hop_api
        app = FastAPI()
        app.include_router(tich_hop_api.build_router(
            lambda: {"id": 1, "role": "admin"}, lambda u, r: None, lambda uid: {"id": uid},
            lambda body, user: {}))
        cls.client = TestClient(app)

    def setUp(self):
        self.khoa = {"id": 4, "ten": "Javis", "nguon": "javis", "user_id": None,
                     "ip_cho_phep": [], "quyen": ["mcp"]}
        self.patches = [
            mock.patch.object(tich_hop, "xac_thuc_khoa", lambda raw: self.khoa if raw == "hdsi_ok" else None),
            mock.patch.object(tich_hop, "khoi_phuc_hang_doi_mot_lan", lambda: 0),
            mock.patch.object(tich_hop_su_kien, "bao_dam_chay", side_effect=AssertionError("luồng nền")),
            mock.patch.object(self.api, "_GIOI_HAN_API", tich_hop.GioiHanTanSuat()),
            mock.patch.object(self.api, "_GIOI_HAN_CAU_HOI", tich_hop.GioiHanTanSuat()),
        ]
        for p in self.patches:
            p.start()
        self.url = "/integration/v1/mcp"

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def test_thieu_khoa_401_thieu_quyen_403(self):
        self.assertEqual(self.client.post(self.url, json=_rpc("ping")).status_code, 401)
        self.khoa["quyen"] = ["chat"]
        r = self.client.post(self.url, json=_rpc("ping"), headers={"X-API-Key": "hdsi_ok"})
        self.assertEqual(r.status_code, 403)
        self.assertIn("mcp", r.json()["detail"])

    def test_bearer_cung_duoc(self):
        r = self.client.post(self.url, json=_rpc("tools/list"),
                             headers={"Authorization": "Bearer hdsi_ok"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(len(r.json()["result"]["tools"]), 3)
        self.assertIn("no-store", r.headers["cache-control"])

    def test_thong_bao_202_get_405(self):
        h = {"X-API-Key": "hdsi_ok"}
        r = self.client.post(self.url, json=_rpc("notifications/initialized", ma_id=None), headers=h)
        self.assertEqual(r.status_code, 202)
        self.assertEqual(self.client.get(self.url, headers=h).status_code, 405)

    def test_goi_cong_cu_qua_http(self):
        with mock.patch.object(mcp_hds, "tim_tai_lieu", lambda khoa, args: f"tìm bằng {khoa['nguon']}"):
            r = self.client.post(self.url, headers={"X-API-Key": "hdsi_ok"},
                                 json=_rpc("tools/call", {"name": "tim_tai_lieu",
                                                          "arguments": {"query": "x"}}))
        self.assertEqual(r.json()["result"]["content"][0]["text"], "tìm bằng javis")

    def test_hoi_qua_tran_tan_suat_thanh_isError(self):
        with mock.patch.object(self.api, "CAU_HOI_MOI_PHUT", 1), \
                mock.patch.object(mcp_hds, "hoi_dap_luat", lambda khoa, args: "đáp"):
            than = _rpc("tools/call", {"name": "hoi_dap_luat", "arguments": {"question": "q"}})
            r1 = self.client.post(self.url, headers={"X-API-Key": "hdsi_ok"}, json=than)
            r2 = self.client.post(self.url, headers={"X-API-Key": "hdsi_ok"}, json=than)
        self.assertFalse(r1.json()["result"]["isError"])
        self.assertTrue(r2.json()["result"]["isError"])
        self.assertIn("thử lại sau", r2.json()["result"]["content"][0]["text"])

    def test_mcp_full_bat_buoc_gioi_han_ip(self):
        self.khoa["quyen"] = ["mcp:full"]
        r = self.client.post(self.url, json=_rpc("tools/list"), headers={"X-API-Key": "hdsi_ok"})
        self.assertEqual(r.status_code, 403)
        self.assertIn("IP", r.json()["detail"])
        self.khoa["ip_cho_phep"] = ["testclient"]
        with mock.patch.object(tich_hop, "ip_duoc_phep", lambda ip, ds: True):
            r = self.client.post(self.url, json=_rpc("tools/list"), headers={"X-API-Key": "hdsi_ok"})
        self.assertEqual(r.status_code, 200, r.text)
        tim = [t for t in r.json()["result"]["tools"] if t["name"] == "tim_tai_lieu"][0]
        self.assertIn("ho_so_kh", tim["inputSchema"]["properties"]["doc_type"]["enum"])

    def test_quyen_mcp_co_trong_bang(self):
        self.assertIn("mcp:full", tich_hop.QUYEN)
        self.assertEqual(tich_hop.chuan_hoa_quyen(["mcp:full", "mcp"]), ["mcp", "mcp:full"])
        self.assertIn("mcp", tich_hop.QUYEN)
        self.assertEqual(tich_hop.chuan_hoa_quyen(["mcp"]), ["mcp"])
        self.assertEqual(tich_hop.BO_QUYEN_MAU["mcp"]["quyen"], ["mcp"])


if __name__ == "__main__":
    unittest.main()
