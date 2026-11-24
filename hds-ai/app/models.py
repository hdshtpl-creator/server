"""
models.py — Gọi AI: tạo vector và sinh câu trả lời.

TẠO VECTOR luôn chạy bằng bge-m3 trên máy chủ (Ollama) và KHÔNG BAO GIỜ đi ra
ngoài: mọi đoạn đã lưu trong kho đều theo model đó, đổi là hỏng toàn bộ tra cứu.

SINH CÂU TRẢ LỜI có ba đường, chọn bằng chính tên model (xem provider_of):
Ollama trên máy chủ (mặc định), API Anthropic, hoặc endpoint tương thích
OpenAI (Qwen/DashScope, DeepSeek, OpenRouter…). Không cần PyTorch, không lỗi
CUDA trên card Blackwell.
"""
import json
import os
import re
import time
import unicodedata

import requests
from dotenv import load_dotenv

load_dotenv()

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q3_K_XL")
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3")
EMBED_DIM = int(os.getenv("EMBED_DIM", "1024"))

# Giữ model nằm sẵn trong bộ nhớ bao lâu sau lần dùng cuối. Mặc định của Ollama
# là 5 phút: hỏi cách nhau 6 phút là phải nạp lại model từ ổ cứng, mất hàng chục
# giây trước khi sinh được chữ đầu tiên. Hệ thống chỉ có 2 model (sinh câu trả
# lời + tạo vector) nên giữ thường trú là đáng.
KEEP_ALIVE = os.getenv("OLLAMA_KEEP_ALIVE", "30m")

# Model có chế độ "suy nghĩ": trước khi trả lời chúng sinh một đoạn lập luận
# trong <think>…</think>. Đoạn đó bị cắt bỏ khi hiển thị — nghĩa là máy chủ tốn
# thời gian sinh ra hàng trăm token rồi vứt đi. Kể cả trên GPU 16 GB của máy chủ
# (Qwen 27B qua Ollama) đó là hàng chục giây chờ vô ích, và còn
# dễ đẩy câu dài quá hạn 100 giây của Cloudflare.
THINKING_MODELS = ("qwen3", "deepseek-r1", "magistral", "reasoning", "gpt-oss", "qwq")

# Số token bắt model sinh ra khi đo tốc độ. Đo trên vài token thì chi phí cố
# định (dựng phiên, lấy mẫu token đầu) lấn át và ra tốc độ sai hẳn.
BENCH_TOKENS = 64

# ================= NHÀ CUNG CẤP MODEL =================
# Tên model MANG THEO nhà cung cấp, nhờ vậy mọi chỗ đang truyền một chuỗi tên
# model (cài đặt của admin, bộ chọn ở ô chat, cột model_used trong messages)
# không phải đổi kiểu dữ liệu:
#     'hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q3_K_XL'
#                            → Ollama trên máy chủ (mặc định, không tiền tố)
#     'claude:claude-sonnet-5' → API Anthropic
#     'api:qwen-plus'        → endpoint tương thích OpenAI (DashScope/Qwen,
#                              DeepSeek, OpenRouter, vLLM tự dựng…)
# Tên trần bắt đầu bằng 'claude-' cũng được hiểu là Anthropic, để admin gõ
# thẳng 'claude-sonnet-5' vào ô cài đặt mà không cần nhớ tiền tố.
P_LOCAL, P_CLAUDE, P_COMPAT, P_GEMINI = "local", "claude", "compat", "gemini"
PREFIX_CLAUDE, PREFIX_COMPAT, PREFIX_GEMINI = "claude:", "api:", "gemini:"

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
# Danh sách hiện trong bộ chọn model. Không phải mọi model Anthropic — chỉ mấy
# cái đã cân nhắc giá/chất lượng cho việc của HDS (xem bảng giá bên dưới).
CLAUDE_MODELS = [m.strip() for m in os.getenv(
    "CLAUDE_MODELS", "claude-sonnet-5,claude-opus-5,claude-haiku-4-5").split(",") if m.strip()]

# Endpoint tương thích OpenAI. Một adapter dùng chung cho cả nhóm vì họ nói
# CÙNG một giao thức (POST /chat/completions): Qwen trên DashScope
# (https://dashscope.aliyuncs.com/compatible-mode/v1), DeepSeek, OpenRouter,
# Groq, hay chính máy vLLM tự dựng sau này.
COMPAT_BASE_URL = (os.getenv("COMPAT_BASE_URL", "")
                   or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
COMPAT_API_KEY = os.getenv("COMPAT_API_KEY", "") or os.getenv("OPENAI_API_KEY", "")
COMPAT_MODELS = [m.strip() for m in os.getenv(
    "COMPAT_MODELS", os.getenv("OPENAI_MODEL", "")).split(",") if m.strip()]

# Gemini (Google) — 13/10/2026, cho "Xem câu trả lời khác" có tìm Google. Gọi
# REST gốc (models/{model}:streamGenerateContent) chứ không qua lớp tương thích
# OpenAI của Google: chỉ đường gốc trả được groundingMetadata (nguồn web).
# Gói MIỄN PHÍ của Gemini dùng dữ liệu gửi lên để cải tiến sản phẩm — công ty
# luật phải dùng khoá của gói TRẢ PHÍ (ghi rõ ở thẻ cài đặt).
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "") or os.getenv("GOOGLE_API_KEY", "")
GEMINI_BASE_URL = os.getenv(
    "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta").rstrip("/")

# Giá USD trên 1 TRIỆU token (vào, ra) — chỉ để ƯỚC chi phí mỗi lượt rồi ghi
# vào stats/log. Giá nhà cung cấp đổi thì sửa ở đây; sai số ở đây không ảnh
# hưởng câu trả lời, chỉ ảnh hưởng con số báo cáo.
CLAUDE_PRICES = {
    "claude-opus-5": (5.0, 25.0),
    "claude-opus-4-8": (5.0, 25.0),
    "claude-sonnet-5": (2.0, 10.0),
    "claude-haiku-4-5": (1.0, 5.0),
    "claude-fable-5": (10.0, 50.0),
}
# Giá THAM KHẢO của OpenAI (USD / 1 triệu token vào, ra) — để ước chi phí cho
# tính năng ChatGPT soát / trả lời khác (app/ai_ngoai.py). OpenAI đổi giá và ra
# model mới thường xuyên: con số thật xem ở trang giá của họ rồi sửa tại đây.
# Tên model khớp theo TIỀN TỐ dài nhất: 'gpt-5-mini-2025-08-07' → 'gpt-5-mini'.
OPENAI_PRICES = {
    # Dòng GPT-6 (bảng giá OpenAI 13/10/2026, ngữ cảnh ≤ 272K token).
    "gpt-6-astra": (10.0, 50.0),
    "gpt-6.1-sol": (2.0, 10.0),
    "gpt-6-luna": (0.10, 0.50),
    "gpt-5.5": (1.25, 10.0),
    "gpt-5": (1.25, 10.0),
    "gpt-5-mini": (0.25, 2.0),
    "gpt-5-nano": (0.05, 0.40),
    "gpt-4.1": (2.0, 8.0),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4o": (2.50, 10.0),
    "gpt-4o-mini": (0.15, 0.60),
    "o3": (2.0, 8.0),
    "o4-mini": (1.10, 4.40),
}
# Gemini — giá gói trả phí (13/10/2026). Hai dòng Flash có giá ưu đãi tới hết
# 31/12/2026, từ 01/01/2027 gấp đôi: sửa bảng này khi tới hạn.
GEMINI_PRICES = {
    "gemini-3.8-flash": (0.75, 3.75),
    "gemini-3.6-flash": (0.75, 3.75),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.1-flash-lite": (0.25, 1.50),
}
# Phí MỖI LƯỢT TÌM WEB (USD), ngoài tiền token. OpenAI: model suy luận 10 USD /
# 1.000 lượt (+ token nội dung tìm được tính theo giá model), model thường 25 USD
# / 1.000 lượt. Gemini: 14 USD / 1.000 truy vấn sau 5.000 truy vấn miễn phí mỗi
# tháng — ước theo giá đầy đủ cho chắc tay.
GIA_TIM_WEB = {"openai_suy_luan": 0.010, "openai": 0.025, "gemini": 0.014}

# Cửa sổ ngữ cảnh (token) của model cloud — dùng để quy ra trần ký tự cho
# phần tài liệu, y như num_ctx làm với Ollama. Không có tên trong bảng thì
# lấy mức dè dặt nhất.
CLOUD_CTX_TOKENS = {
    "claude-haiku-4-5": 200_000,
    "claude-sonnet-5": 1_000_000,
    "claude-opus-5": 1_000_000,
    "claude-opus-4-8": 1_000_000,
    "claude-fable-5": 1_000_000,
}
CLOUD_CTX_DEFAULT = 128_000


def provider_of(name: str) -> str:
    """Nhà cung cấp của một tên model. Không rõ thì là local — mặc định an
    toàn: chạy trên máy nhà, không gửi gì ra ngoài, không tốn tiền."""
    n = (name or "").strip().lower()
    if n.startswith(PREFIX_CLAUDE) or n.startswith("claude-"):
        return P_CLAUDE
    if n.startswith(PREFIX_COMPAT):
        return P_COMPAT
    if n.startswith(PREFIX_GEMINI) or n.startswith("gemini-"):
        return P_GEMINI
    return P_LOCAL


def is_cloud(name: str) -> bool:
    return provider_of(name) != P_LOCAL


def bare_model(name: str) -> str:
    """Bỏ tiền tố nhà cung cấp → tên model để gửi lên API."""
    n = (name or "").strip()
    for pre in (PREFIX_CLAUDE, PREFIX_COMPAT, PREFIX_GEMINI):
        if n.lower().startswith(pre):
            return n[len(pre):].strip()
    return n


def cloud_models() -> list:
    """Model cloud DÙNG ĐƯỢC lúc này = đã cấu hình khoá API. Chưa có khoá thì
    không hiện trong bộ chọn — thà không thấy còn hơn chọn xong báo lỗi."""
    out = []
    if ANTHROPIC_API_KEY:
        out += [PREFIX_CLAUDE + m for m in CLAUDE_MODELS]
    if COMPAT_API_KEY and COMPAT_MODELS:
        out += [PREFIX_COMPAT + m for m in COMPAT_MODELS]
    return out


def cloud_context_tokens(name: str) -> int:
    return CLOUD_CTX_TOKENS.get(bare_model(name), CLOUD_CTX_DEFAULT)


def cloud_config() -> dict:
    """Tham số nhánh cloud, admin sửa trên web (app_settings). Import lười
    như effective_llm_model: models.py nạp rất sớm, trước cả khi CSDL sẵn."""
    cfg = {"enabled": False, "model": "claude:claude-sonnet-5",
           "channels": "internal", "effort": "medium", "max_tokens": 8000,
           "fallback_local": True, "scope": "law_only",
           "context_char_budget": 0}
    try:
        from app import settings
        g = settings.get_all()
        truthy = lambda v: str(v).strip().lower() not in {"0", "false", "no", ""}
        cfg["enabled"] = truthy(g.get("cloud_enabled", "false"))
        cfg["model"] = (g.get("cloud_model") or cfg["model"]).strip()
        cfg["channels"] = (g.get("cloud_channels") or cfg["channels"]).strip()
        cfg["effort"] = (g.get("cloud_effort") or cfg["effort"]).strip().lower()
        cfg["scope"] = (g.get("cloud_scope") or cfg["scope"]).strip().lower()
        cfg["fallback_local"] = truthy(g.get("cloud_fallback_local", "true"))
        cfg["max_tokens"] = settings.get_int("cloud_max_tokens", cfg["max_tokens"])
        cfg["context_char_budget"] = settings.get_int(
            "cloud_context_char_budget", cfg["context_char_budget"])
    except Exception:
        pass
    return cfg


def local_default_model() -> str:
    """Model LOCAL để lui về. KHÔNG lấy thẳng cài đặt llm_model: admin có thể
    đã đặt chính nó thành một model cloud, lúc ấy "lui về" lại quay ra ngoài."""
    try:
        from app import settings
        cur = (settings.get("llm_model") or "").strip()
        if cur and not is_cloud(cur):
            return cur
    except Exception:
        pass
    return LLM_MODEL


def model_soan_thao(model_choice: str | None) -> str:
    """Model cho các luồng SOẠN THẢO: điền mẫu, dựng bộ file .docx, phác nội
    dung hợp đồng.

    Những luồng này không đi qua rag.prepare nên không có chốt phạm vi ở đó —
    mà chúng lại luôn cầm dữ liệu định danh: CCCD, ngày sinh, lương, điều
    khoản hợp đồng của một người cụ thể. Vì vậy chỉ cho ra ngoài ở mức phạm vi
    rộng nhất, và mức đó admin phải chọn tay. Mọi trường hợp khác: chạy bằng
    model trên máy chủ, im lặng và an toàn.
    """
    if not is_cloud(model_choice or ""):
        return model_choice
    cfg = cloud_config()
    if cfg["enabled"] and cfg["scope"] == "all_but_finance" and cloud_models():
        return model_choice
    return local_default_model()


def cloud_enabled_for(channel: str) -> bool:
    """Kênh này có được phép gọi API không. Mặc định CHỈ kênh nội bộ: kênh
    public là cửa cho người ngoài gõ câu hỏi không giới hạn số lượt — mở cloud
    ở đó là mở luôn hoá đơn cho người lạ bơm."""
    cfg = cloud_config()
    if not cfg["enabled"] or not cloud_models():
        return False
    allow = {c.strip() for c in (cfg["channels"] or "").split(",") if c.strip()}
    return (channel or "internal") in allow


def is_thinking_model(name: str) -> bool:
    return any(k in (name or "").lower() for k in THINKING_MODELS)


def embed(texts, batch_size: int = 16, stats: dict | None = None):
    single = isinstance(texts, str)
    if single:
        texts = [texts]
    if not texts:
        return []
    out = []
    load_ns = total_ns = prompt_tokens = 0
    for i in range(0, len(texts), batch_size):
        r = requests.post(f"{OLLAMA_URL}/api/embed",
                          json={"model": EMBED_MODEL, "input": texts[i:i + batch_size],
                                "keep_alive": KEEP_ALIVE}, timeout=300)
        r.raise_for_status()
        data = r.json()
        vecs = data.get("embeddings")
        if not vecs:
            raise RuntimeError(f"Ollama không trả vector. Tải model: ollama pull {EMBED_MODEL}")
        out.extend(vecs)
        load_ns += data.get("load_duration") or 0
        total_ns += data.get("total_duration") or 0
        prompt_tokens += data.get("prompt_eval_count") or 0
    if out and len(out[0]) != EMBED_DIM:
        raise RuntimeError(f"Model trả {len(out[0])} chiều, cấu hình EMBED_DIM={EMBED_DIM}. "
                           f"Sửa .env và cột vector({EMBED_DIM}) trong schema.sql cho khớp.")
    if stats is not None:
        stats.update({
            "embed_model": EMBED_MODEL,
            "embed_load_ms": int(load_ns / 1_000_000),
            "embed_total_ms": int(total_ns / 1_000_000),
            "embed_tokens": prompt_tokens,
            "embed_batches": (len(texts) + batch_size - 1) // batch_size,
        })
    return out[0] if single else out


def effective_llm_model() -> str:
    """Model sinh câu trả lời đang dùng: ưu tiên admin chọn trên web (app_settings),
    ngược lại lấy LLM_MODEL trong .env. Đọc tại thời điểm gọi nên đổi là ăn ngay.

    Import settings kiểu lười để tránh vòng import lúc nạp module (models nạp rất
    sớm, trước cả khi CSDL sẵn sàng)."""
    try:
        from app import settings
        m = (settings.get("llm_model") or "").strip()
        if m:
            return m
    except Exception:
        pass
    return LLM_MODEL


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return s.replace("đ", "d").replace("Đ", "d").lower()


def _param_size(name: str) -> float:
    """Số tham số (tỉ) đọc từ tên model: 'qwen3:8b' → 8, 'qwen2.5:14b' → 14.
    Không đọc được thì coi là lớn để 'auto' không lỡ chọn model nặng."""
    m = re.search(r"(\d+(?:\.\d+)?)\s*b\b", name.lower())
    return float(m.group(1)) if m else 999.0


def generation_models(names, embed_model=None) -> list:
    """Danh sách model SINH câu trả lời (loại model tạo vector ra)."""
    embed_base = (embed_model or EMBED_MODEL).split(":")[0]
    return [n for n in names if n.split(":")[0] != embed_base]


# Dấu hiệu câu hỏi phức tạp → 'auto' mới dùng model mạnh (mặc định của admin).
_COMPLEX_WORDS = {
    "phan tich", "soan", "du thao", "so sanh", "danh gia", "lap luan",
    "chi tiet", "toan dien", "rui ro", "tu van", "du bao", "chien luoc",
    "giai thich", "lap dan y", "du thao hop dong",
}


def loaded_models() -> list:
    """Model ĐANG nằm sẵn trong bộ nhớ (Ollama /api/ps).

    Khác check_ollama() vốn liệt kê model đã CÀI trên đĩa. Phân biệt hai thứ này
    là mấu chốt của tốc độ: dùng model đã nạp sẵn thì bắt đầu trả lời ngay, còn
    đổi sang model khác phải đọc vài GB từ ổ cứng trước đã.
    """
    try:
        r = requests.get(f"{OLLAMA_URL}/api/ps", timeout=5)
        r.raise_for_status()
        return [m["name"] for m in r.json().get("models", [])]
    except Exception:
        return []


def auto_pick_model(question: str, configured_model: str | None = None,
                    quality_required: bool = False) -> str:
    """'Tự động' — chọn model theo hai nguyên tắc, xếp theo thứ tự ưu tiên:

    1. ƯU TIÊN MODEL ĐANG NÓNG. Đổi model tốn một lần nạp lại từ ổ cứng (vài
       giây tới cả phút). Khoản đó gần như luôn lớn hơn phần tiết kiệm được nhờ
       model nhẹ hơn, nên hỏi xen kẽ câu dễ/câu khó mà cứ đổi qua đổi lại thì
       chậm hơn là không đổi gì cả.
    2. KHÔNG BAO GIỜ NẶNG HƠN MẶC ĐỊNH. Model nóng sẵn nhưng nặng hơn mức admin
       đặt (vì ai đó vừa chọn tay model lớn) thì bỏ qua — nếu không, một lựa
       chọn tay sẽ kéo dài ảnh hưởng sang mọi câu hỏi sau đó.

    Câu hỏi phức tạp luôn dùng đúng model admin đã đặt, chấp nhận nạp lại nếu cần.
    """
    configured = configured_model or effective_llm_model()
    # Model cloud KHÔNG đi qua bộ chọn theo cỡ. _param_size đọc số trong tên
    # ('claude-sonnet-5' → không khớp mẫu '<số>b' → 999) nên trần cỡ thành vô
    # hạn, và mọi model local đang nóng đều lọt — auto sẽ lặng lẽ hạ một lựa
    # chọn cloud xuống Qwen mà không ai biết. Cloud thì dùng đúng cloud.
    if is_cloud(configured):
        return configured
    # Các câu đếm/chào hỏi đã được fast-path trả trực tiếp trước khi tới đây.
    # Phần còn lại là tra cứu/phân tích tài liệu, nơi tự hạ 8B xuống 4B làm tăng
    # nguy cơ bỏ citation và hiểu sai điều khoản. Auto lúc này ưu tiên chất lượng
    # đã được admin kiểm thử; người dùng vẫn có thể chọn tay model nhẹ nếu muốn.
    if quality_required:
        return configured
    up, names = check_ollama()
    if not up or not names:
        return configured
    gens = generation_models(names)
    if not gens:
        return configured

    q = _fold(question)
    is_complex = len(q.split()) > 25 or any(w in q for w in _COMPLEX_WORDS)
    if is_complex:
        return configured

    ceiling = _param_size(configured)
    warm = [m for m in generation_models(loaded_models()) if _param_size(m) <= ceiling]
    if warm:
        return min(warm, key=_param_size)     # đã nóng → trả lời được ngay

    smallest = min(gens, key=_param_size)
    return smallest if _param_size(smallest) <= ceiling else configured


def gen_options() -> dict:
    """Tham số sinh câu trả lời — admin chỉnh trên web được.

    num_ctx  : cửa sổ ngữ cảnh. Prompt DÀI HƠN mức này bị Ollama cắt đầu (mất
               luôn phần DỮ LIỆU CÔNG TY nằm ở đầu prompt) mà vẫn phải trả tiền
               thời gian để đọc hết phần còn lại. Nên giữ prompt nhỏ hơn nó, chứ
               không phải cứ đặt num_ctx thật to.
    num_predict: trần số token sinh ra. Chính sách 20/08/2026: KHÔNG chặt cụt
               câu trả lời — mặc định -1 (Ollama hiểu là không giới hạn); chất
               lượng/độ gọn do lượt "bot đọc lại" đảm nhiệm thay vì cắt cứng.
    """
    ctx, predict, threads = 32768, -1, 0
    try:
        from app import settings
        ctx = settings.get_int("llm_num_ctx", ctx)
        predict = settings.get_int("llm_num_predict", predict)
        threads = settings.get_int("llm_num_thread", threads)
    except Exception:
        pass
    opts = {"num_ctx": ctx}
    if predict and predict > 0:
        opts["num_predict"] = predict   # admin vẫn đặt được trần tay khi cần
    # 0 = để Ollama tự quyết. Đặt tay chỉ có ý nghĩa với máy chạy CPU: mặc định
    # thư viện bên dưới thường chỉ dùng số nhân VẬT LÝ, nên máy có nhiều nhân
    # logic có thể nhanh hơn khi khai đúng số nhân.
    if threads > 0:
        opts["num_thread"] = threads
    return opts


def llm_local(prompt: str, system: str = "", temperature: float = 0.2,
              model: str | None = None, stats: dict | None = None,
              num_predict: int | None = None) -> tuple[str, int]:
    """Sinh câu trả lời. `stats` (nếu truyền vào) được điền số liệu chi tiết do
    Ollama báo về: số token prompt, số token sinh ra, thời gian nạp model, thời
    gian đọc prompt, thời gian sinh. Đây là cơ sở để biết chậm ở đâu."""
    name = model or effective_llm_model()
    opts = gen_options()
    if num_predict:
        opts["num_predict"] = num_predict          # phép đo cần số token cố định
    body = {
        "model": name, "prompt": prompt, "system": system, "stream": False,
        "keep_alive": KEEP_ALIVE,
        "options": {"temperature": temperature, **opts},
    }
    if is_thinking_model(name):
        # Cách chính thức (Ollama từ 0.9). Bản cũ bỏ qua cờ này nên thêm cả công
        # tắc mềm "/no_think" của Qwen3 ở cuối prompt cho chắc.
        body["think"] = False
        if "qwen3" in name.lower():
            body["prompt"] = prompt + "\n/no_think"

    t0 = time.time()
    r = requests.post(f"{OLLAMA_URL}/api/generate", json=body, timeout=300)
    if r.status_code == 400 and "think" in body:
        body.pop("think")                      # model không có chế độ suy nghĩ
        r = requests.post(f"{OLLAMA_URL}/api/generate", json=body, timeout=300)
    r.raise_for_status()
    data = r.json()
    ans = (data.get("response") or "").strip()
    if "<think>" in ans:                       # phòng khi model vẫn cố suy nghĩ
        ans = re.sub(r"<think>.*?</think>", "", ans, flags=re.S).strip()

    elapsed = int((time.time() - t0) * 1000)
    if stats is not None:
        ms = lambda ns: int((data.get(ns) or 0) / 1_000_000)
        stats.update({
            "model": name,
            "num_ctx": opts["num_ctx"],
            "prompt_chars": len(body["prompt"]) + len(system or ""),
            "prompt_tokens": data.get("prompt_eval_count"),
            "gen_tokens": data.get("eval_count"),
            "load_ms": ms("load_duration"),        # nạp model từ ổ cứng
            "prefill_ms": ms("prompt_eval_duration"),  # đọc prompt
            "gen_ms": ms("eval_duration"),         # viết câu trả lời
            "total_ms": elapsed,
        })
    return ans, elapsed


class StripThink:
    """Bỏ đoạn <think>…</think> khi chữ về theo từng mẩu nhỏ.

    Ở chế độ không streaming chỉ cần một lệnh thay thế trên cả chuỗi, nhưng khi
    chữ chảy dần thì thẻ có thể bị cắt đôi giữa hai mẩu ("<thi" | "nk>"). Lớp
    này giữ lại phần đuôi nghi là thẻ dở dang cho tới khi đủ dữ kiện để quyết.

    Bình thường không dùng tới — llm_* đã tắt chế độ suy nghĩ. Đây là lưới an
    toàn cho bản Ollama cũ chưa hiểu cờ `think`.
    """

    OPEN, CLOSE = "<think>", "</think>"

    def __init__(self):
        self.buf = ""
        self.inside = False

    def feed(self, piece: str) -> str:
        self.buf += piece
        out = []
        while self.buf:
            if self.inside:
                i = self.buf.find(self.CLOSE)
                if i < 0:
                    # Chưa thấy thẻ đóng: bỏ hết, chỉ giữ đuôi có thể là thẻ dở.
                    self.buf = self.buf[-(len(self.CLOSE) - 1):]
                    break
                self.buf = self.buf[i + len(self.CLOSE):]
                self.inside = False
                continue
            i = self.buf.find(self.OPEN)
            if i < 0:
                keep = len(self.OPEN) - 1
                if len(self.buf) > keep:
                    out.append(self.buf[:-keep])
                    self.buf = self.buf[-keep:]
                break
            out.append(self.buf[:i])
            self.buf = self.buf[i + len(self.OPEN):]
            self.inside = True
        return "".join(out)

    def flush(self) -> str:
        """Phần còn kẹt trong bộ đệm khi dòng kết thúc."""
        rest = "" if self.inside else self.buf
        self.buf = ""
        return rest


def ollama_stream(prompt: str, system: str = "", temperature: float = 0.2,
                  model: str | None = None, stats: dict | None = None):
    """Sinh câu trả lời THEO DÒNG bằng model chạy trên máy chủ (Ollama) — trả về generator từng mẩu chữ.

    Đây là cách duy nhất giữ được trải nghiệm chấp nhận được trên máy chạy CPU:
    người dùng thấy chữ ngay sau khi model đọc xong ngữ cảnh, thay vì ngồi nhìn
    màn hình trống tới lúc viết xong. Nó cũng chấm dứt lỗi 524 vì Cloudflare
    tính giờ từ byte ĐẦU TIÊN của phản hồi.

    `stats` được điền ở gói cuối cùng, y như llm_local.
    """
    name = model or effective_llm_model()
    opts = gen_options()
    body = {
        "model": name, "prompt": prompt, "system": system, "stream": True,
        "keep_alive": KEEP_ALIVE,
        "options": {"temperature": temperature, **opts},
    }
    if is_thinking_model(name):
        body["think"] = False
        if "qwen3" in name.lower():
            body["prompt"] = prompt + "\n/no_think"

    t0 = time.time()
    strip = StripThink()
    r = requests.post(f"{OLLAMA_URL}/api/generate", json=body, timeout=600, stream=True)
    if r.status_code == 400 and "think" in body:
        r.close()
        body.pop("think")
        r = requests.post(f"{OLLAMA_URL}/api/generate", json=body, timeout=600, stream=True)
    try:
        r.raise_for_status()
        for line in r.iter_lines(decode_unicode=True):
            if not line:
                continue
            try:
                data = json.loads(line)
            except ValueError:
                continue
            piece = strip.feed(data.get("response") or "")
            if piece:
                yield piece
            if data.get("done"):
                tail = strip.flush()
                if tail:
                    yield tail
                if stats is not None:
                    ms = lambda ns: int((data.get(ns) or 0) / 1_000_000)
                    stats.update({
                        "model": name,
                        "num_ctx": opts["num_ctx"],
                        "prompt_tokens": data.get("prompt_eval_count"),
                        "gen_tokens": data.get("eval_count"),
                        "load_ms": ms("load_duration"),
                        "prefill_ms": ms("prompt_eval_duration"),
                        "gen_ms": ms("eval_duration"),
                        "total_ms": int((time.time() - t0) * 1000),
                    })
                return
    finally:
        r.close()


# ===================== GỌI API NGOÀI =====================
# Ba điều khiến nhánh này KHÔNG phải bản sao của nhánh Ollama:
#
# 1. KHÔNG gửi `temperature`. Claude Sonnet 5 / Opus 5 đã bỏ hẳn tham số lấy
#    mẫu — gửi lên là lỗi 400, mất câu trả lời. Chữ ký hàm vẫn nhận temperature
#    để mọi lời gọi sẵn có không phải sửa; nhánh Claude lặng lẽ bỏ qua nó.
# 2. KHÔNG có num_ctx. Trần vật lý biến mất nghĩa là KHÔNG CÒN GÌ chặn độ dài
#    prompt — tức không còn gì chặn hoá đơn. Trần cho nhánh cloud nằm ở
#    cloud_context_char_budget (rag.py đọc), không phải ở đây.
# 3. Hỏng thì phải quay về máy nhà. Mất mạng/hết quota mà không có đường lui
#    là mất luôn trợ lý — nên mọi lỗi TRƯỚC token đầu tiên đều rơi xuống
#    Ollama; sau token đầu tiên thì không lui nữa (người dùng đã đọc chữ rồi).


class CloudError(RuntimeError):
    """Lỗi ở nhánh API ngoài. Tách riêng để chỗ gọi phân biệt được 'API hỏng,
    lui về local' với lỗi lập trình của chính mình."""


def bang_gia(model: str):
    """(giá vào, giá ra) USD / 1 triệu token, hoặc None nếu không có trong bảng.
    Claude khớp đúng tên; OpenAI khớp theo tiền tố DÀI NHẤT (tên kèm ngày
    phát hành như 'gpt-5-mini-2025-08-07' vẫn ra giá của 'gpt-5-mini')."""
    ten = bare_model(model or "").lower()
    if ten in CLAUDE_PRICES:
        return CLAUDE_PRICES[ten]
    bang = GEMINI_PRICES if provider_of(model or "") == P_GEMINI else OPENAI_PRICES
    khop = [k for k in bang if ten == k or ten.startswith(k + "-")
            or ten.startswith(k + ".")]
    return bang[max(khop, key=len)] if khop else None


def _usd(model: str, tok_in: int, tok_out: int, cached_in: int = 0):
    """Ước chi phí một lượt (USD). Token đọc lại từ bộ đệm prompt chỉ tính 10%
    giá vào — đó là lý do đáng đặt cache_control lên system prompt."""
    price = bang_gia(model)
    if not price:
        return None
    pin, pout = price
    cached_in = cached_in or 0
    fresh = max(0, (tok_in or 0) - cached_in)
    return round((fresh * pin + cached_in * pin * 0.1
                  + (tok_out or 0) * pout) / 1_000_000, 6)


def _anthropic_client():
    try:
        import anthropic
    except ImportError:
        raise CloudError("Chưa cài SDK Anthropic: pip install anthropic") from None
    if not ANTHROPIC_API_KEY:
        raise CloudError("Chưa cấu hình ANTHROPIC_API_KEY trong .env")
    return anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)


def claude_stream(prompt: str, system: str = "", temperature: float = 0.2,
                  model: str | None = None, stats: dict | None = None,
                  max_tokens: int | None = None, effort: str | None = None,
                  lich_su=None):
    """Sinh câu trả lời THEO DÒNG qua API Anthropic.

    `temperature` bị BỎ QUA (xem ghi chú đầu mục). Độ sâu suy nghĩ chỉnh bằng
    `cloud_effort` — đây là nút chỉnh chi phí chính: 'low' cho câu tra cứu
    thường, 'high' cho rà soát hồ sơ. Mặc định 'medium'.

    Khối `system` được đánh dấu cache_control: nó là phong cách tư vấn dài
    hàng nghìn token và LẶP LẠI y hệt ở mọi câu hỏi, nên đọc lại từ bộ đệm chỉ
    còn 10% giá. Phần tài liệu đổi theo từng câu nên không đệm được.
    """
    cfg = cloud_config()
    name = bare_model(model or cfg["model"])
    client = _anthropic_client()
    kw = {
        "model": name,
        "max_tokens": max(1024, int(max_tokens or cfg["max_tokens"] or 8000)),
        "messages": ([{"role": vai, "content": nd} for vai, nd in _lich_su_chuan(lich_su)]
                     + [{"role": "user", "content": prompt}]),
    }
    if system:
        kw["system"] = [{"type": "text", "text": system,
                         "cache_control": {"type": "ephemeral"}}]
    # 'minimal' là mức riêng của OpenAI — Claude thấp nhất là 'low'.
    muc = (effort or cfg["effort"] or "medium").strip().lower()
    muc = "low" if muc == "minimal" else muc
    tuned = dict(kw, thinking={"type": "adaptive"},
                 output_config={"effort": muc})

    t0 = time.time()
    try:
        ctx = client.messages.stream(**tuned)
    except TypeError:
        # Bản SDK cũ hơn chưa biết thinking/output_config. Chạy được vẫn hơn
        # là chết vì một tham số tinh chỉnh.
        ctx = client.messages.stream(**kw)
    with ctx as stream:
        for piece in stream.text_stream:
            if piece:
                yield piece
        final = stream.get_final_message()
    if stats is not None:
        u = getattr(final, "usage", None)
        tok_in = getattr(u, "input_tokens", 0) or 0
        tok_out = getattr(u, "output_tokens", 0) or 0
        cached = getattr(u, "cache_read_input_tokens", 0) or 0
        stats.update({
            "model": PREFIX_CLAUDE + name, "provider": P_CLAUDE,
            "prompt_tokens": tok_in + cached, "gen_tokens": tok_out,
            "cache_read_tokens": cached,
            "cost_usd": _usd(name, tok_in + cached, tok_out, cached),
            "stop_reason": getattr(final, "stop_reason", None),
            "total_ms": int((time.time() - t0) * 1000),
        })


# Model SUY LUẬN của OpenAI (gpt-5*, o1/o3/o4…) KHÔNG nhận `max_tokens` (phải
# là `max_completion_tokens`, và trần đó tính cả token suy nghĩ) và chỉ nhận
# temperature mặc định — gửi khuôn cũ là HTTP 400 ngay lượt đầu.
_RE_OPENAI_SUY_LUAN = re.compile(r"^(gpt-[5-9]|o\d)", re.IGNORECASE)

# Tham số TUỲ CHỌN mà nhà cung cấp có thể không hiểu. Bị từ chối (HTTP 400 nêu
# đúng tên tham số) thì bỏ đi rồi gửi lại — nhờ vậy một adapter chạy được cho
# cả OpenAI lẫn DashScope/DeepSeek/vLLM mà không phải khai báo từng nhà.
_THAM_SO_BO_DUOC = ("temperature", "stream_options", "reasoning_effort",
                    "response_format")


def _la_openai_suy_luan(name: str) -> bool:
    return bool(_RE_OPENAI_SUY_LUAN.match((name or "").strip()))


def _tom_loi_http(text: str) -> str:
    """Câu lỗi ngắn từ thân phản hồi lỗi của API (không bao giờ chứa khoá)."""
    try:
        err = json.loads(text or "{}").get("error") or {}
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])[:400]
    except (ValueError, AttributeError):
        pass
    return (text or "").strip()[:400]


def _sua_body_theo_loi(body: dict, text: str):
    """Thân yêu cầu đã chỉnh theo lỗi 400, hoặc None nếu không biết chỉnh gì.

    Ưu tiên trường `param` trong lỗi chuẩn OpenAI; nhà cung cấp khác không có
    trường đó thì dò tên tham số trong câu lỗi."""
    b = dict(body)
    param = ""
    try:
        err = json.loads(text or "{}").get("error") or {}
        param = str(err.get("param") or "") if isinstance(err, dict) else ""
    except (ValueError, AttributeError):
        pass
    loi = (text or "").lower()
    if param == "stream" or ("stream" in loi and "verif" in loi):
        # Một số model OpenAI chỉ cho tổ chức ĐÃ XÁC MINH gọi theo dòng —
        # lùi về một cục (vẫn có kết quả, chỉ không chảy dần).
        b["stream"] = False
        b.pop("stream_options", None)
    elif param == "max_tokens" or (not param and "max_tokens" in b
                                   and "max_tokens" in loi):
        b["max_completion_tokens"] = b.pop("max_tokens")
    elif param == "max_completion_tokens" or (
            not param and "max_completion_tokens" in b
            and "max_completion_tokens" in loi):
        b["max_tokens"] = b.pop("max_completion_tokens")
    elif param in _THAM_SO_BO_DUOC and param in b:
        b.pop(param)
    elif not param:
        for k in _THAM_SO_BO_DUOC:
            if k in b and k in loi:
                b.pop(k)
    return b if b != body else None


def _lich_su_chuan(lich_su) -> list:
    """[(vai, nội dung)] → [(user|assistant, nội dung)] — bỏ lượt rỗng."""
    out = []
    for vai, nd in lich_su or []:
        if (nd or "").strip():
            out.append(("assistant" if vai in ("assistant", "model") else "user", nd))
    return out


def compat_stream(prompt: str, system: str = "", temperature: float = 0.2,
                  model: str | None = None, stats: dict | None = None,
                  max_tokens: int | None = None, effort: str | None = None,
                  json_mode: bool = False, lich_su=None):
    """Sinh câu trả lời THEO DÒNG qua endpoint TƯƠNG THÍCH OpenAI.

    Một hàm cho cả nhóm: OpenAI (ChatGPT), Qwen trên DashScope, DeepSeek,
    OpenRouter, Groq, hay máy vLLM tự dựng sau này — họ nói chung giao thức
    POST /chat/completions với SSE. Đổi nhà cung cấp chỉ là đổi
    COMPAT_BASE_URL + COMPAT_API_KEY.

    max_tokens/effort/json_mode: tham số riêng của lời gọi (tính năng ChatGPT
    soát / trả lời khác); để trống thì theo cài đặt nhánh cloud như cũ.
    """
    if not COMPAT_API_KEY:
        raise CloudError("Chưa cấu hình COMPAT_API_KEY (hoặc OPENAI_API_KEY)")
    name = bare_model(model or "")
    if not name:
        raise CloudError("Chưa chọn model cho endpoint tương thích OpenAI")
    cfg = cloud_config()
    tran = max(1024, int(max_tokens or cfg["max_tokens"] or 8000))
    msgs = ([{"role": "system", "content": system}] if system else [])
    msgs += [{"role": vai, "content": nd} for vai, nd in _lich_su_chuan(lich_su)]
    msgs.append({"role": "user", "content": prompt})
    body = {"model": name, "messages": msgs, "stream": True,
            # Không có cờ này thì luồng SSE của OpenAI KHÔNG gửi số token —
            # mất luôn con số chi phí.
            "stream_options": {"include_usage": True}}
    if _la_openai_suy_luan(name):
        body["max_completion_tokens"] = tran
        if effort:
            body["reasoning_effort"] = effort
    else:
        body["max_tokens"] = tran
        body["temperature"] = temperature
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    t0 = time.time()
    strip = StripThink()      # qwen/deepseek qua API vẫn có thể trả <think>
    tok_in = tok_out = cached = reasoning = 0
    url = f"{COMPAT_BASE_URL}/chat/completions"
    headers = {"Authorization": f"Bearer {COMPAT_API_KEY}"}
    r = None
    for _ in range(4):
        r = requests.post(url, headers=headers, json=body, timeout=600,
                          stream=bool(body.get("stream")))
        if r.status_code != 400:
            break
        loi = r.text
        r.close()
        sua = _sua_body_theo_loi(body, loi)
        if sua is None:
            raise CloudError(f"API từ chối yêu cầu (HTTP 400): {_tom_loi_http(loi)}")
        body = sua
    try:
        if r.status_code >= 400:
            raise CloudError(f"API lỗi HTTP {r.status_code}: {_tom_loi_http(r.text)}")

        def _doc_usage(usage):
            nonlocal tok_in, tok_out, cached, reasoning
            usage = usage or {}
            tok_in = usage.get("prompt_tokens") or tok_in
            tok_out = usage.get("completion_tokens") or tok_out
            cached = ((usage.get("prompt_tokens_details") or {})
                      .get("cached_tokens") or cached)
            reasoning = ((usage.get("completion_tokens_details") or {})
                         .get("reasoning_tokens") or reasoning)

        if not body.get("stream"):
            data = r.json()
            for ch in data.get("choices") or []:
                piece = strip.feed((ch.get("message") or {}).get("content") or "")
                if piece:
                    yield piece
            _doc_usage(data.get("usage"))
        else:
            # Luồng SSE thường không ghi charset → requests đọc theo Latin-1 và
            # tiếng Việt thành "Hiá»n nay" (ca thật với Gemini 13/10/2026).
            r.encoding = "utf-8"
            for line in r.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    data = json.loads(payload)
                except ValueError:
                    continue
                for ch in data.get("choices") or []:
                    piece = strip.feed((ch.get("delta") or {}).get("content") or "")
                    if piece:
                        yield piece
                _doc_usage(data.get("usage"))
        tail = strip.flush()
        if tail:
            yield tail
    finally:
        r.close()
    if stats is not None:
        stats.update({
            "model": PREFIX_COMPAT + name, "provider": P_COMPAT,
            "prompt_tokens": tok_in, "gen_tokens": tok_out,
            "cache_read_tokens": cached, "reasoning_tokens": reasoning,
            "cost_usd": _usd(name, tok_in, tok_out, cached),
            "total_ms": int((time.time() - t0) * 1000),
        })


# ================= TÌM WEB THỜI GIAN THỰC (13/10/2026) =================
# "Xem câu trả lời khác" được phép tra Internet: ChatGPT qua Responses API với
# công cụ `web_search`, Gemini qua Google Search grounding. Hai bên trả nguồn
# web theo hai kiểu khác nhau; cả hai được gom về CÙNG một khuôn trong stats:
#   stats["web"] = {"nguon": [{"url", "title"}],          — mọi trang được dẫn
#                   "trich": [{"url", "title"}],          — (OpenAI) chú thích url_citation
#                   "ho_tro": [{"text", "chunks": [i]}],  — (Gemini) đoạn chữ ↔ nguồn
#                   "truy_van": [...], "so_lan_tim": n,
#                   "goi_y_html": "…"}                    — (Gemini) ô "Gợi ý tìm kiếm"
# rồi app/ai_ngoai.gan_nguon_web đổi chúng thành [Nguồn n] như nguồn trong kho.

def ho_tro_tim_web(model: str) -> bool:
    """Model này có tìm web được không: Gemini, hoặc model OpenAI gọi đúng máy
    chủ OpenAI (DashScope/DeepSeek… nói giao thức chat completions, không có
    công cụ web_search của Responses API)."""
    prov = provider_of(model or "")
    if prov == P_GEMINI:
        return True
    return prov == P_COMPAT and "api.openai.com" in COMPAT_BASE_URL


# Tham số tuỳ chọn của Responses API — bị từ chối (HTTP 400 nêu tên) thì bỏ rồi
# gửi lại, cùng cách _sua_body_theo_loi làm với chat completions.
_THAM_SO_RESPONSES_BO_DUOC = ("reasoning", "temperature", "include", "store")


def _sua_body_responses(body: dict, text: str):
    b = dict(body)
    param = ""
    try:
        err = json.loads(text or "{}").get("error") or {}
        param = str(err.get("param") or "") if isinstance(err, dict) else ""
    except (ValueError, AttributeError):
        pass
    loi = (text or "").lower()
    goc = param.split(".")[0].split("[")[0]
    if goc in _THAM_SO_RESPONSES_BO_DUOC and goc in b:
        b.pop(goc)
    elif goc == "tools" or "web_search" in loi or "user_location" in loi:
        # Model / tài khoản chưa có bản `web_search` mới → bản preview cũ (không
        # nhận user_location kiểu mới thì bỏ luôn).
        tools = b.get("tools") or []
        if tools and tools[0].get("type") == "web_search":
            b["tools"] = [{"type": "web_search_preview"}]
            b.pop("include", None)
        else:
            return None
    elif "stream" in loi and "verif" in loi:
        b["stream"] = False
    else:
        for k in _THAM_SO_RESPONSES_BO_DUOC:
            if k in b and k in loi:
                b.pop(k)
    return b if b != body else None


def _doc_ket_qua_responses(resp: dict, web: dict) -> str:
    """Từ đối tượng response cuối (response.completed / phản hồi một cục): gom
    nguồn web + truy vấn vào `web`, trả toàn văn câu trả lời."""
    van = []
    for item in resp.get("output") or []:
        loai = item.get("type")
        if loai == "web_search_call":
            web["so_lan_tim"] = web.get("so_lan_tim", 0) + 1
            act = item.get("action") or {}
            for q in ([act.get("query")] if act.get("query") else []) + list(act.get("queries") or []):
                if q and q not in web["truy_van"]:
                    web["truy_van"].append(q)
            for s in act.get("sources") or []:
                if s.get("url"):
                    web["nguon"].append({"url": s["url"], "title": s.get("title") or ""})
        elif loai == "message":
            for part in item.get("content") or []:
                if part.get("type") != "output_text":
                    continue
                van.append(part.get("text") or "")
                for a in part.get("annotations") or []:
                    if a.get("type") == "url_citation" and a.get("url"):
                        web["trich"].append({"url": a["url"], "title": a.get("title") or ""})
    return "".join(van)


def openai_responses_stream(prompt: str, system: str = "", model: str | None = None,
                            stats: dict | None = None, max_tokens: int | None = None,
                            effort: str | None = None, tim_web: bool = True,
                            lich_su=None, temperature: float = 0.2):
    """ChatGPT qua Responses API (POST /responses) — công cụ `web_search` để
    tìm thông tin mới trên Internet. Theo dòng; nguồn web ghi vào stats["web"].

    `store: False`: không để OpenAI lưu hội thoại phía họ — lịch sử đã được
    gửi kèm từng lượt (lich_su), không cần previous_response_id."""
    if not COMPAT_API_KEY:
        raise CloudError("Chưa cấu hình OPENAI_API_KEY")
    name = bare_model(model or "")
    if not name:
        raise CloudError("Chưa chọn model ChatGPT")
    tran = max(1024, int(max_tokens or cloud_config()["max_tokens"] or 8000))
    vao = [{"role": vai, "content": nd} for vai, nd in _lich_su_chuan(lich_su)]
    vao.append({"role": "user", "content": prompt})
    body = {"model": name, "input": vao, "stream": True,
            "max_output_tokens": tran, "store": False}
    if system:
        body["instructions"] = system
    if _la_openai_suy_luan(name):
        if effort:
            body["reasoning"] = {"effort": "low" if effort == "minimal" and tim_web else effort}
    else:
        body["temperature"] = temperature
    if tim_web:
        body["tools"] = [{"type": "web_search", "search_context_size": "medium",
                          "user_location": {"type": "approximate", "country": "VN",
                                            "timezone": "Asia/Ho_Chi_Minh"}}]
        body["include"] = ["web_search_call.action.sources"]
    web = {"nguon": [], "trich": [], "ho_tro": [], "truy_van": [], "so_lan_tim": 0}
    url = f"{COMPAT_BASE_URL}/responses"
    headers = {"Authorization": f"Bearer {COMPAT_API_KEY}"}
    t0 = time.time()
    r = None
    for _ in range(5):
        r = requests.post(url, headers=headers, json=body, timeout=600,
                          stream=bool(body.get("stream")))
        if r.status_code != 400:
            break
        loi = r.text
        r.close()
        sua = _sua_body_responses(body, loi)
        if sua is None:
            raise CloudError(f"API từ chối yêu cầu (HTTP 400): {_tom_loi_http(loi)}")
        body = sua
    usage = {}
    try:
        if r.status_code >= 400:
            raise CloudError(f"API lỗi HTTP {r.status_code}: {_tom_loi_http(r.text)}")
        if not body.get("stream"):
            data = r.json()
            text = _doc_ket_qua_responses(data, web)
            if text:
                yield text
            usage = data.get("usage") or {}
        else:
            da_ra = False
            r.encoding = "utf-8"            # xem compat_stream
            for line in r.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data:"):
                    continue
                try:
                    data = json.loads(line[5:].strip())
                except ValueError:
                    continue
                loai = data.get("type") or ""
                if loai == "response.output_text.delta":
                    piece = data.get("delta") or ""
                    if piece:
                        da_ra = True
                        yield piece
                elif loai in ("response.completed", "response.incomplete"):
                    resp = data.get("response") or {}
                    toan_van = _doc_ket_qua_responses(resp, web)
                    if not da_ra and toan_van:
                        yield toan_van          # máy chủ không gửi delta — vẫn có chữ
                    usage = resp.get("usage") or {}
                    if loai == "response.incomplete":
                        web["chua_xong"] = (resp.get("incomplete_details") or {}).get("reason")
                elif loai in ("response.failed", "error"):
                    err = (data.get("response") or {}).get("error") or data.get("error") or data
                    msg = err.get("message") if isinstance(err, dict) else str(err)
                    raise CloudError(f"ChatGPT báo lỗi: {str(msg)[:300]}")
    finally:
        r.close()
    if stats is not None:
        tok_in = usage.get("input_tokens") or 0
        tok_out = usage.get("output_tokens") or 0
        cached = (usage.get("input_tokens_details") or {}).get("cached_tokens") or 0
        gia_tim = GIA_TIM_WEB["openai_suy_luan" if _la_openai_suy_luan(name) else "openai"]
        tien = _usd(name, tok_in, tok_out, cached)
        if tien is not None:
            tien = round(tien + web["so_lan_tim"] * gia_tim, 6)
        stats.update({
            "model": PREFIX_COMPAT + name, "provider": P_COMPAT,
            "prompt_tokens": tok_in, "gen_tokens": tok_out, "cache_read_tokens": cached,
            "reasoning_tokens": (usage.get("output_tokens_details") or {}).get("reasoning_tokens") or 0,
            "cost_usd": tien, "web": web,
            "total_ms": int((time.time() - t0) * 1000),
        })


def _loi_gemini(text: str) -> str:
    try:
        err = json.loads(text or "{}")
        if isinstance(err, list) and err:
            err = err[0]
        msg = (err.get("error") or {}).get("message")
        if msg:
            return str(msg)[:400]
    except (ValueError, AttributeError):
        pass
    return (text or "").strip()[:400]


def _sua_body_gemini(body: dict, text: str):
    """Bỏ phần cấu hình tuỳ chọn bị từ chối (model cũ không biết thinkingLevel,
    model không nhận temperature…) rồi gửi lại."""
    b = json.loads(json.dumps(body))
    gc = b.get("generationConfig") or {}
    loi = (text or "").lower()
    if "thinking" in loi and "thinkingConfig" in gc:
        gc.pop("thinkingConfig")
    elif "temperature" in loi and "temperature" in gc:
        gc.pop("temperature")
    elif "system" in loi and "systemInstruction" in b:
        # Model không nhận chỉ dẫn hệ thống riêng → ghép vào đầu lượt hỏi cuối.
        sys_txt = b.pop("systemInstruction")["parts"][0]["text"]
        b["contents"][-1]["parts"][0]["text"] = sys_txt + "\n\n" + b["contents"][-1]["parts"][0]["text"]
    else:
        return None
    return b


def gemini_stream(prompt: str, system: str = "", model: str | None = None,
                  stats: dict | None = None, max_tokens: int | None = None,
                  effort: str | None = None, tim_web: bool = False,
                  lich_su=None, temperature: float = 0.2, json_mode: bool = False):
    """Gemini qua REST gốc, theo dòng (streamGenerateContent?alt=sse).

    tim_web: bật công cụ google_search — nguồn web nằm trong groundingMetadata
    của các gói cuối, gom vào stats["web"]. Lịch sử: Gemini đòi các lượt
    user/model XEN KẼ — ai_ngoai.ghep_lich_su đã bảo đảm điều đó.
    Không gửi temperature cho Gemini 3 trở lên: Google khuyến cáo để mặc định
    1.0, hạ xuống làm model dễ lặp."""
    if not GEMINI_API_KEY:
        raise CloudError("Chưa cấu hình GEMINI_API_KEY")
    name = bare_model(model or "")
    if not name:
        raise CloudError("Chưa chọn model Gemini")
    tran = max(1024, int(max_tokens or cloud_config()["max_tokens"] or 8000))
    contents = [{"role": "model" if vai == "assistant" else "user", "parts": [{"text": nd}]}
                for vai, nd in _lich_su_chuan(lich_su)]
    contents.append({"role": "user", "parts": [{"text": prompt}]})
    gc = {"maxOutputTokens": tran}
    if name.startswith(("gemini-1", "gemini-2")):
        gc["temperature"] = temperature
    if effort:
        gc["thinkingConfig"] = {"thinkingLevel": "low" if effort == "minimal" else effort}
    if json_mode and not tim_web:
        gc["responseMimeType"] = "application/json"
    body = {"contents": contents, "generationConfig": gc}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    if tim_web:
        body["tools"] = [{"google_search": {}}]
    url = f"{GEMINI_BASE_URL}/models/{name}:streamGenerateContent?alt=sse"
    headers = {"x-goog-api-key": GEMINI_API_KEY, "Content-Type": "application/json"}
    web = {"nguon": [], "trich": [], "ho_tro": [], "truy_van": [], "so_lan_tim": 0}
    t0 = time.time()
    r = None
    for _ in range(4):
        r = requests.post(url, headers=headers, json=body, timeout=600, stream=True)
        if r.status_code != 400:
            break
        loi = r.text
        r.close()
        sua = _sua_body_gemini(body, loi)
        if sua is None:
            raise CloudError(f"Gemini từ chối yêu cầu (HTTP 400): {_loi_gemini(loi)}")
        body = sua
    usage, grounding, ly_do_dung = {}, None, None
    try:
        if r.status_code >= 400:
            raise CloudError(f"Gemini lỗi HTTP {r.status_code}: {_loi_gemini(r.text)}")
        # Google trả `text/event-stream` KHÔNG kèm charset → requests mặc định
        # Latin-1: "Hiện nay" thành "Hiá»n nay", "[Nguồn 1]" thành rác và bộ kiểm
        # chứng chặn cả câu trả lời (lượt thử thật đầu tiên 13/10/2026).
        r.encoding = "utf-8"
        for line in r.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data:"):
                continue
            try:
                data = json.loads(line[5:].strip())
            except ValueError:
                continue
            if data.get("error"):
                raise CloudError(f"Gemini báo lỗi: {_loi_gemini(json.dumps(data))}")
            for cand in data.get("candidates") or []:
                for part in (cand.get("content") or {}).get("parts") or []:
                    if part.get("thought"):
                        continue        # phần suy nghĩ — không hiện
                    piece = part.get("text") or ""
                    if piece:
                        yield piece
                if cand.get("groundingMetadata"):
                    grounding = cand["groundingMetadata"]
                ly_do_dung = cand.get("finishReason") or ly_do_dung
            if data.get("usageMetadata"):
                usage = data["usageMetadata"]
    finally:
        r.close()
    if grounding:
        for ch in grounding.get("groundingChunks") or []:
            w = ch.get("web") or {}
            web["nguon"].append({"url": w.get("uri") or "", "title": w.get("title") or ""})
        for sp in grounding.get("groundingSupports") or []:
            seg = sp.get("segment") or {}
            if seg.get("text"):
                web["ho_tro"].append({"text": seg["text"],
                                      "chunks": list(sp.get("groundingChunkIndices") or [])})
        web["truy_van"] = list(grounding.get("webSearchQueries") or [])
        web["so_lan_tim"] = len(web["truy_van"])
        web["goi_y_html"] = ((grounding.get("searchEntryPoint") or {})
                             .get("renderedContent") or "")[:20000]
    if stats is not None:
        tok_in = usage.get("promptTokenCount") or 0
        tok_out = (usage.get("candidatesTokenCount") or 0) + (usage.get("thoughtsTokenCount") or 0)
        cached = usage.get("cachedContentTokenCount") or 0
        tien = _usd(PREFIX_GEMINI + name, tok_in, tok_out, cached)
        if tien is not None:
            tien = round(tien + web["so_lan_tim"] * GIA_TIM_WEB["gemini"], 6)
        stats.update({
            "model": PREFIX_GEMINI + name, "provider": P_GEMINI,
            "prompt_tokens": tok_in, "gen_tokens": tok_out, "cache_read_tokens": cached,
            "reasoning_tokens": usage.get("thoughtsTokenCount") or 0,
            "cost_usd": tien, "web": web, "stop_reason": ly_do_dung,
            "total_ms": int((time.time() - t0) * 1000),
        })


def co_khoa_api(model: str) -> bool:
    """Model này gọi được không: model API thì phải có khoá tương ứng trong
    .env; model trên máy chủ thì luôn được."""
    prov = provider_of(model or "")
    if prov == P_CLAUDE:
        return bool(ANTHROPIC_API_KEY)
    if prov == P_COMPAT:
        return bool(COMPAT_API_KEY)
    if prov == P_GEMINI:
        return bool(GEMINI_API_KEY)
    return True


def goi_dung_model(prompt: str, system: str = "", model: str | None = None, *,
                   max_tokens: int | None = None, effort: str | None = None,
                   json_mode: bool = False, temperature: float = 0.2,
                   stats: dict | None = None, lich_su=None, tim_web: bool = False):
    """Gọi ĐÚNG model được chỉ định, theo dòng, KHÔNG lui về model khác.

    Khác llm_stream: đó là đường trả lời chính, API hỏng thì lặng lẽ quay về
    Qwen để người hỏi vẫn có câu trả lời. Ở đây (ChatGPT soát / câu trả lời
    khác) mục đích chính là ý kiến của MỘT model khác — lui về Qwen là đưa
    cho người dùng đúng thứ họ đã có mà dán nhãn ChatGPT. Hỏng thì báo hỏng.

    lich_su: [(user|assistant, nội dung)] các lượt trước — model ngoài "nhớ"
    hội thoại. tim_web: cho model tra Internet (Gemini, hoặc ChatGPT gọi đúng
    máy chủ OpenAI — xem ho_tro_tim_web); model khác thì bỏ qua cờ này.
    """
    prov = provider_of(model or "")
    if prov == P_GEMINI:
        yield from gemini_stream(prompt, system, model, stats, max_tokens=max_tokens,
                                 effort=effort, tim_web=tim_web, lich_su=lich_su,
                                 temperature=temperature, json_mode=json_mode)
    elif prov == P_COMPAT and tim_web and ho_tro_tim_web(model):
        yield from openai_responses_stream(prompt, system, model, stats,
                                           max_tokens=max_tokens, effort=effort,
                                           tim_web=True, lich_su=lich_su,
                                           temperature=temperature)
    elif prov == P_CLAUDE:
        yield from claude_stream(prompt, system, temperature, model, stats,
                                 max_tokens=max_tokens, effort=effort, lich_su=lich_su)
    elif prov == P_COMPAT:
        yield from compat_stream(prompt, system, temperature, model, stats,
                                 max_tokens=max_tokens, effort=effort,
                                 json_mode=json_mode, lich_su=lich_su)
    else:
        yield from ollama_stream(prompt, system, temperature, model, stats)


def llm_stream(prompt: str, system: str = "", temperature: float = 0.2,
               model: str | None = None, stats: dict | None = None):
    """Bộ ĐIỀU PHỐI dòng chữ: chọn nhà cung cấp theo tên model rồi chuyển tiếp.

    Vẫn là generator (dùng `yield from`) nên `close()` ở rag.py xuyên tới tận
    generator con — nút "Dừng" ngắt được cả Ollama lẫn kết nối API.
    """
    prov = provider_of(model or "")
    if prov == P_LOCAL:
        yield from ollama_stream(prompt, system, temperature, model, stats)
        return

    if prov == P_GEMINI:
        def fn(p, s, t, m, st):
            return gemini_stream(p, s, m, st, temperature=t)
    else:
        fn = claude_stream if prov == P_CLAUDE else compat_stream
    da_ra_chu = False
    try:
        for piece in fn(prompt, system, temperature, model, stats):
            da_ra_chu = True
            yield piece
        return
    except GeneratorExit:
        raise                      # người dùng bấm Dừng — không phải lỗi
    except Exception as e:
        # Đã ra chữ thì không lui được nữa: chèn tiếp bản của model khác vào
        # giữa câu còn tệ hơn dừng hẳn.
        if da_ra_chu or not cloud_config()["fallback_local"]:
            raise
        loi = f"{type(e).__name__}: {e}"
    if stats is not None:
        stats["cloud_error"] = loi
        stats["fallback"] = "local"
    yield from ollama_stream(prompt, system, temperature, None, stats)


def llm_cloud(prompt: str, system: str = "", temperature: float = 0.2,
              model: str | None = None, stats: dict | None = None):
    """Bản KHÔNG streaming của nhánh cloud — gom dòng chữ lại.

    Gom từ luồng chứ không gọi endpoint non-stream: câu trả lời dài (rà soát
    hồ sơ) vượt quá hạn HTTP của bản non-stream, mà đằng nào người gọi cũng
    phải chờ trọn câu nên chẳng mất gì.
    """
    t0 = time.time()
    text = "".join(llm_stream(prompt, system, temperature, model, stats))
    return text.strip(), int((time.time() - t0) * 1000)


def llm_openai(prompt: str, system: str = "", temperature: float = 0.2):
    """Giữ tên cũ cho mã đã có: gọi endpoint tương thích OpenAI theo OPENAI_MODEL.

    Không đặt OPENAI_MODEL thì theo model ChatGPT mặc định của cài đặt
    (ai_soat_model) — mặc định cứng 'gpt-4o-mini' cũ đã lệch settings từ khi
    đổi sang dòng GPT-6 (13/10/2026)."""
    from app import settings
    mac_dinh = settings.DEFAULTS["ai_soat_model"]
    if mac_dinh.startswith(PREFIX_COMPAT):
        mac_dinh = mac_dinh[len(PREFIX_COMPAT):]
    name = os.getenv("OPENAI_MODEL") or mac_dinh
    return llm_cloud(prompt, system, temperature, model=PREFIX_COMPAT + name)


def llm(prompt: str, system: str = "", prefer: str = "local", model: str | None = None,
        stats: dict | None = None, **kw):
    """Sinh câu trả lời, KHÔNG streaming. Nhà cung cấp do TÊN MODEL quyết định.

    `prefer="cloud"` là đường cũ (chỉ OPENAI_MODEL) — giữ nguyên cho mã cũ,
    nhưng cách đúng bây giờ là truyền thẳng tên model có tiền tố.
    """
    if is_cloud(model or ""):
        return llm_cloud(prompt, system, model=model, stats=stats, **kw)
    if prefer == "cloud" and COMPAT_API_KEY:
        return llm_openai(prompt, system, **kw)
    return llm_local(prompt, system, model=model, stats=stats, **kw)


def benchmark(model: str | None = None, prompt_chars: int = 4000) -> dict:
    """Đo tốc độ thật của máy chủ: đọc prompt bao nhiêu token/giây, sinh câu trả
    lời bao nhiêu token/giây. Dùng cho lệnh chẩn đoán và endpoint quản trị.

    Hai con số này quyết định toàn bộ thời gian trả lời:
        thời gian ≈ (số token prompt / tốc độ đọc) + (số token sinh / tốc độ viết)
    """
    if is_cloud(model or ""):
        # Phép đo này nói về PHẦN CỨNG máy chủ (token/giây khi đọc prompt và
        # khi viết). Với model chạy ở nhà người ta thì con số ấy không có ý
        # nghĩa gì để admin ra quyết định — nói thẳng thay vì trả số vô nghĩa.
        return {"ok": False, "error": "Model cloud không đo bằng phép đo phần cứng "
                                      "này. Chọn một model Ollama để đo máy chủ."}
    filler = ("Đây là đoạn văn bản mẫu dùng để đo tốc độ đọc ngữ cảnh của máy chủ. "
              * ((prompt_chars // 80) + 1))[:prompt_chars]
    st: dict = {}
    try:
        # Phải buộc model sinh ĐỦ NHIỀU token thì tốc độ viết mới có ý nghĩa:
        # đo trên vài token thì phần chi phí cố định lấn át, ra số sai lệch.
        _ans, _ms = llm_local(
            f"{filler}\n\nĐếm từ 1 đến 60, mỗi số cách nhau một dấu phẩy.",
            temperature=0.0, model=model, stats=st, num_predict=BENCH_TOKENS)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    # Sinh quá ít token so với yêu cầu → phép đo không đáng tin, báo rõ ra.
    thin = (st.get("gen_tokens") or 0) < BENCH_TOKENS // 3
    speed = lambda tok, ms: round(tok / (ms / 1000), 1) if tok and ms else None
    return {
        "ok": True, "model": st.get("model"), "do_tin_cay_thap": thin,
        "prompt_tokens": st.get("prompt_tokens"), "gen_tokens": st.get("gen_tokens"),
        "load_ms": st.get("load_ms"), "prefill_ms": st.get("prefill_ms"),
        "gen_ms": st.get("gen_ms"), "total_ms": st.get("total_ms"),
        "read_tok_s": speed(st.get("prompt_tokens"), st.get("prefill_ms")),
        "write_tok_s": speed(st.get("gen_tokens"), st.get("gen_ms")),
    }


def summarize(text: str, title: str = "") -> str:
    """Tạo tóm tắt 1-2 câu cho một tài liệu, để hiển thị trong danh sách.
    Chỉ đọc phần đầu (đủ để nắm ý chính) cho nhanh."""
    head = text[:3000]
    prompt = (f"Tóm tắt tài liệu pháp lý sau trong 1-2 câu ngắn gọn tiếng Việt, "
              f"nêu đúng loại văn bản và nội dung chính. Không mở đầu dài dòng.\n\n"
              f"Tên: {title}\n\nNội dung:\n{head}")
    try:
        ans, _ = llm_local(prompt, temperature=0.1)
        return ans.strip()[:500]
    except Exception:
        return ""


def check_ollama():
    try:
        r = requests.get(f"{OLLAMA_URL}/api/tags", timeout=5)
        r.raise_for_status()
        return True, [m["name"] for m in r.json().get("models", [])]
    except Exception:
        return False, []


def check_models():
    up, names = check_ollama()
    cur = effective_llm_model()
    cloud = cloud_models()
    cfg = cloud_config()
    phan_cloud = {"cloud": cloud, "cloud_enabled": bool(cfg["enabled"] and cloud),
                  "cloud_model": cfg["model"], "cloud_channels": cfg["channels"]}
    if not up:
        # Ollama chết mà cloud còn sống thì hệ thống vẫn trả lời được — báo
        # đúng như vậy thay vì "llm: false" khiến người trực tưởng hỏng hết.
        return {"ollama": False, "llm": bool(phan_cloud["cloud_enabled"]),
                "embed": False, "models": [], "loaded": [],
                "llm_model": cur, "embed_model": EMBED_MODEL, **phan_cloud}
    has = lambda m: is_cloud(m) or any(n.split(":")[0] == m.split(":")[0] for n in names)
    return {"ollama": True, "llm": has(cur), "embed": has(EMBED_MODEL),
            "models": names, "loaded": loaded_models(),
            "llm_model": cur, "embed_model": EMBED_MODEL, **phan_cloud}


if __name__ == "__main__":
    st = check_models()
    print("Ollama:", st["ollama"], "| LLM:", st["llm"], "| Embed:", st["embed"])
    if st["embed"]:
        print("Vector:", len(embed("kiểm tra")), "chiều")
    if st["llm"]:
        a, ms = llm_local("2+2=?")
        print(f"AI ({ms}ms):", a[:60])
        b = benchmark()
        if b.get("ok"):
            print(f"Tốc độ đọc prompt : {b['read_tok_s']} token/giây")
            print(f"Tốc độ viết       : {b['write_tok_s']} token/giây")
