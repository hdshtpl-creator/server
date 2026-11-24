import React, { useEffect, useState } from 'react';
import { useApp } from '../../context/AppContext';
import * as api from '../../api';
import { LichChayCard } from './LichChayCard';
import { AiNgoaiCard } from './AiNgoaiCard';
import type { ModelInfo, BenchmarkResult } from '../../types';
import {
  RefreshCw,
  Save,
  RotateCcw,
  Info,
  AlertCircle,
  Loader2,
  Sparkles,
  Cpu,
  Gauge,
  CircleCheck,
  CircleAlert,
  Tags,
} from 'lucide-react';

/**
 * Chọn model sinh câu trả lời trong số các model Ollama đã cài trên máy chủ.
 * Tự quản vòng tải/lưu riêng — độc lập với phần cài đặt còn lại.
 *
 * KHÔNG cho đổi model tạo vector (bge-m3): mọi đoạn tài liệu đã lưu đều theo
 * model đó, đổi sang model khác thì tra cứu ra kết quả sai. Chỉ hiển thị để biết.
 */
const ModelSection: React.FC = () => {
  const { showToast } = useApp();
  const [info, setInfo] = useState<ModelInfo | null>(null);
  const [selected, setSelected] = useState<string>('');
  const [isLoading, setIsLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [bench, setBench] = useState<BenchmarkResult | null>(null);
  const [benching, setBenching] = useState(false);

  const runBenchmark = async () => {
    setBenching(true);
    setBench(null);
    try {
      setBench(await api.benchmarkModel());
    } catch (err: any) {
      setBench({ ok: false, error: err?.message || 'Máy chủ không phản hồi.' });
    } finally {
      setBenching(false);
    }
  };

  const load = async () => {
    setIsLoading(true);
    try {
      const res = await api.getModels();
      setInfo(res);
      setSelected(res.current || '');
    } catch (err: any) {
      showToast(err?.message || 'Không tải được danh sách model.', 'error');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const save = async () => {
    setSaving(true);
    try {
      await api.updateSetting('llm_model', selected);
      showToast('Đã đổi model. Có hiệu lực ngay ở câu hỏi tiếp theo.', 'success');
      await load();
    } catch (err: any) {
      showToast(err?.message || 'Không đổi được model.', 'error');
    } finally {
      setSaving(false);
    }
  };

  // Model dùng để SINH câu trả lời: loại model tạo vector ra khỏi lựa chọn.
  const genModels = (info?.available || []).filter(
    (m) => m.split(':')[0] !== (info?.embed_model || '').split(':')[0]
  );
  // Model gọi qua API ngoài — hiện cả khi nhánh này đang tắt, vì đây chính là
  // trang admin bật nó lên; bên dưới có ô "Gọi model qua API ngoài".
  const cloudModelList = info?.cloud || [];
  const dirty = selected !== (info?.current || '');

  return (
    <section className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 shadow-sm space-y-4">
      <div className="flex items-center justify-between gap-2 pb-2 border-b border-slate-100 dark:border-slate-800">
        <div className="flex items-center gap-2">
          <Cpu className="w-4 h-4 text-hds-navy dark:text-blue-400" />
          <h3 className="font-bold text-sm text-slate-900 dark:text-slate-100">Model AI</h3>
        </div>
        <button
          onClick={load}
          className="flex items-center gap-1 text-xs text-slate-500 dark:text-slate-400 hover:text-hds-navy dark:hover:text-blue-300 transition-colors"
        >
          <RefreshCw className="w-3 h-3" />
          Quét lại
        </button>
      </div>

      {isLoading ? (
        <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-slate-400 py-2">
          <Loader2 className="w-4 h-4 animate-spin" />
          Đang hỏi máy chủ có những model nào…
        </div>
      ) : !info?.ollama ? (
        <div className="flex items-start gap-2 text-xs text-hds-red dark:text-red-400 bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 rounded-lg p-3">
          <CircleAlert className="w-4 h-4 shrink-0 mt-0.5" />
          <div>
            <p className="font-bold">Chưa kết nối được Ollama trên máy chủ.</p>
            <p className="mt-0.5 leading-relaxed">
              Hỏi đáp AI sẽ báo lỗi cho tới khi Ollama chạy. Trên máy chủ:{' '}
              <code className="font-mono">curl -fsSL https://ollama.com/install.sh | sh</code> rồi{' '}
              <code className="font-mono">ollama pull hf.co/unsloth/Qwen3.8-27B-GGUF:UD-Q3_K_XL bge-m3</code>.
            </p>
          </div>
        </div>
      ) : (
        <>
          <div className="space-y-1">
            <label className="block text-xs font-semibold text-slate-700 dark:text-slate-300">
              Model sinh câu trả lời
            </label>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Chọn trong số model đã cài trên máy chủ. Model càng lớn càng thông minh nhưng chậm và
              tốn RAM hơn.
            </p>
            <div className="flex flex-col sm:flex-row gap-2 pt-1">
              <select
                value={selected}
                onChange={(e) => setSelected(e.target.value)}
                className="flex-1 px-3 py-2 border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 dark:text-slate-100 rounded-xl text-xs font-medium focus:ring-2 focus:ring-hds-blue focus:outline-none"
              >
                <option value="">— Theo mặc định máy chủ (.env) —</option>
                {genModels.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
                {cloudModelList.length > 0 && (
                  <optgroup label="Qua API — tính tiền theo lượt">
                    {cloudModelList.map((m) => (
                      <option key={m} value={m}>
                        {m}
                      </option>
                    ))}
                  </optgroup>
                )}
              </select>
              <button
                onClick={save}
                disabled={!dirty || saving}
                className="px-4 py-2 rounded-xl font-bold text-xs text-white shadow-sm flex items-center justify-center gap-1.5 bg-hds-navy hover:bg-hds-navy-light disabled:bg-slate-300 dark:disabled:bg-slate-700 disabled:cursor-not-allowed transition-colors shrink-0"
              >
                {saving ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
                <span>Đổi model</span>
              </button>
            </div>
            {/* Model đang chọn không có trên server → cảnh báo, chat sẽ lỗi */}
            {info.current && !info.current_ready && (
              <p className="text-xs text-hds-red dark:text-red-400 flex items-center gap-1 pt-1">
                <CircleAlert className="w-3.5 h-3.5 shrink-0" />
                Model "{info.current}" đang chọn nhưng chưa cài trên máy chủ. Chạy{' '}
                <code className="font-mono">ollama pull {info.current}</code>.
              </p>
            )}
          </div>

          {/* Model tạo vector — chỉ hiển thị, không cho đổi */}
          <div className="flex items-start gap-2 text-xs text-slate-500 dark:text-slate-400 bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700 rounded-lg p-2.5">
            <Info className="w-3.5 h-3.5 shrink-0 mt-px text-hds-blue" />
            <span>
              Model tạo vector:{' '}
              <code className="font-mono font-semibold">{info.embed_model || '—'}</code>{' '}
              {info.embed_ready ? (
                <CircleCheck className="w-3 h-3 inline text-hds-green" />
              ) : (
                <CircleAlert className="w-3 h-3 inline text-hds-red" />
              )}
              . Cố định — mọi tài liệu đã học đều theo model này, đổi sẽ làm sai kết quả tra cứu.
            </span>
          </div>

          {/* Đo tốc độ phần cứng — cơ sở để biết máy chủ có kham nổi model không */}
          <div className="space-y-2 pt-1 border-t border-slate-100 dark:border-slate-800">
            <div className="flex items-center justify-between gap-2">
              <div className="min-w-0">
                <p className="text-xs font-semibold text-slate-700 dark:text-slate-300">
                  Tốc độ máy chủ
                </p>
                <p className="text-xs text-slate-500 dark:text-slate-400">
                  Đo model đang chọn xử lý được bao nhiêu token mỗi giây. Chạy mất vài chục giây.
                </p>
              </div>
              <button
                onClick={runBenchmark}
                disabled={benching}
                className="px-3 py-2 rounded-xl font-bold text-xs border border-slate-300 dark:border-slate-700 text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-1.5 shrink-0 transition-colors"
              >
                {benching ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Gauge className="w-3.5 h-3.5" />
                )}
                {benching ? 'Đang đo…' : 'Đo tốc độ'}
              </button>
            </div>

            {bench &&
              (bench.ok ? (
                <div className="text-xs bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700 rounded-lg p-3 space-y-1">
                  <div className="flex justify-between gap-3">
                    <span className="text-slate-500 dark:text-slate-400">
                      Đọc ngữ cảnh (quyết định phần lớn thời gian chờ)
                    </span>
                    <span className="font-mono font-bold text-slate-800 dark:text-slate-100">
                      {bench.read_tok_s ?? '—'} token/giây
                    </span>
                  </div>
                  <div className="flex justify-between gap-3">
                    <span className="text-slate-500 dark:text-slate-400">Viết câu trả lời</span>
                    <span className="font-mono font-bold text-slate-800 dark:text-slate-100">
                      {bench.write_tok_s ?? '—'} token/giây
                    </span>
                  </div>
                  {typeof bench.uoc_tinh_giay === 'number' && (
                    <div
                      className={`flex justify-between gap-3 pt-1.5 border-t border-slate-200 dark:border-slate-700 font-semibold ${
                        (bench.uoc_tinh_giay_toi_da ?? bench.uoc_tinh_giay) > 90
                          ? 'text-hds-red dark:text-red-400'
                          : (bench.uoc_tinh_giay_toi_da ?? bench.uoc_tinh_giay) > 45
                            ? 'text-amber-700 dark:text-amber-400'
                            : 'text-hds-green dark:text-green-400'
                      }`}
                    >
                      <span>Ước tính một câu hỏi đầy đủ ngữ cảnh</span>
                      <span className="font-mono">
                        ≈ {bench.uoc_tinh_giay}s
                        {typeof bench.uoc_tinh_giay_toi_da === 'number' &&
                          ` – ${bench.uoc_tinh_giay_toi_da}s`}
                      </span>
                    </div>
                  )}
                  {bench.uoc_tinh_dien_giai && (
                    <p className="text-xs text-slate-500 dark:text-slate-400 text-right -mt-1">
                      {bench.uoc_tinh_dien_giai}
                    </p>
                  )}
                  {typeof bench.uoc_tinh_giay === 'number' &&
                    (bench.uoc_tinh_giay_toi_da ?? bench.uoc_tinh_giay) > 90 && (
                    <p className="text-hds-red dark:text-red-400 leading-relaxed pt-0.5">
                      Người dùng phải chờ hơn một phút rưỡi mỗi câu. Kết nối thì không đứt (luồng
                      trả lời có nhịp tim giữ sống qua Cloudflare), nhưng chờ lâu là bỏ dùng. Chọn
                      model nhẹ hơn, hoặc hạ "Số đoạn tài liệu đưa vào" / đặt trần ở "Trần ký tự
                      tài liệu" trong phần Tham số bên dưới.
                    </p>
                  )}
                  {typeof bench.write_tok_s === 'number' && bench.write_tok_s < 8 && (
                    <p className="text-amber-700 dark:text-amber-400 leading-relaxed pt-0.5">
                      Dưới 8 token/giây là dấu hiệu model đang chạy bằng CPU chứ không phải GPU.
                      Kiểm tra trên máy chủ bằng <code className="font-mono">ollama ps</code> — cột
                      PROCESSOR phải ghi GPU.
                    </p>
                  )}
                </div>
              ) : (
                <p className="text-xs text-hds-red dark:text-red-400">
                  Không đo được: {bench.error}
                </p>
              ))}
          </div>
        </>
      )}
    </section>
  );
};

interface FieldDef {
  key: string;
  label: string;
  hint: string;
  kind: 'textarea' | 'range' | 'number' | 'json' | 'select' | 'text';
  /** Giới hạn riêng cho ô số — mỗi tham số một thang khác nhau.
   *  QUY TẮC: min/max phải BAO ĐƯỢC giá trị mặc định đang chạy trên máy chủ.
   *  Thang loại trừ chính mặc định thì trình duyệt tự kẹp giá trị khi lưu, và
   *  admin đổi một tham số khác lại vô tình đổi luôn tham số này. */
  min?: number;
  max?: number;
  step?: number;
  /** Chỉ cho kind='select'. */
  options?: { value: string; label: string }[];
}

const PROMPT_FIELDS: FieldDef[] = [
  {
    key: 'prompt_internal',
    label: 'Phong cách tư vấn — Nội bộ (luật sư, chuyên viên)',
    hint: 'Áp dụng cho kênh chat của nhân viên HDS. Trả lời chuyên sâu, trích Điều/Khoản.',
    kind: 'textarea',
  },
  {
    key: 'prompt_portal',
    label: 'Phong cách tư vấn — Cổng khách hàng',
    hint: 'Áp dụng cho khách hàng đã ký hợp đồng. Chỉ dùng tài liệu của chính khách đó.',
    kind: 'textarea',
  },
  {
    key: 'prompt_public',
    label: 'Phong cách tư vấn — Website công khai',
    hint: 'Áp dụng cho khách vãng lai. Trả lời khái quát, mời liên hệ luật sư.',
    kind: 'textarea',
  },
  {
    key: 'prompt_legal_review',
    label: 'Phong cách rà soát — tab Kiểm tra pháp lý',
    hint: 'Áp dụng khi nhân viên tải hồ sơ lên tab Kiểm tra pháp lý và hỏi. Quyết định bố cục bài rà soát: tóm tắt hồ sơ → từng điểm ĐÚNG/CẦN LƯU Ý/TRÁI QUY ĐỊNH kèm căn cứ → rủi ro và khuyến nghị.',
    kind: 'textarea',
  },
  {
    key: 'prompt_skill',
    label: 'Khung nền — khi gửi câu hỏi kèm Skill',
    hint: 'Quy tắc chung cho mọi skill (lấy số liệu từ hồ sơ, dẫn căn cứ). Bố cục bài làm do từng skill quy định — đừng thêm bố cục vào đây.',
    kind: 'textarea',
  },
  {
    key: 'prompt_du_bao_tranh_tung',
    label: 'Khung trả lời — nút Dự báo tranh tụng',
    hint: 'Tab Kiểm tra pháp lý → Dự báo tranh tụng. Bố cục: vụ việc → vấn đề cốt lõi → đối chiếu bản án/án lệ tương tự → dự báo 3 mức (không đưa % giả tạo) → rủi ro, việc nên làm.',
    kind: 'textarea',
  },
  {
    key: 'prompt_chuan_bi_phien_toa',
    label: 'Khung trả lời — nút Chuẩn bị phiên toà',
    hint: 'AI đóng vai luật sư đối phương: luận cứ bên mình, câu hỏi phía bên kia + cách trả lời, chứng cứ còn yếu, kịch bản phiên toà.',
    kind: 'textarea',
  },
  {
    key: 'prompt_dich_ban_dia_hoa',
    label: 'Khung trả lời — nút Dịch & bản địa hoá',
    hint: 'Dịch hợp đồng theo từng điều, bảng thuật ngữ, điểm cần sửa cho hợp pháp luật Việt Nam kèm câu chữ đề xuất.',
    kind: 'textarea',
  },
];

const PARAM_FIELDS: FieldDef[] = [
  {
    key: 'llm_temperature',
    label: 'Độ sáng tạo của câu trả lời',
    hint: '0 = bám sát tài liệu, chặt chẽ · 1 = phóng khoáng, dễ suy diễn. Pháp lý nên để thấp.',
    kind: 'range',
  },
  {
    key: 'history_summary_enabled',
    label: 'Bộ nhớ dài của hội thoại (tóm tắt phần cũ)',
    hint: 'Hội thoại vượt số lượt nhớ nguyên văn thì phần cũ được AI cô đọng thành bản tóm tắt — chạy NGẦM sau khi đã trả lời, không làm chậm câu nào. Nhờ vậy mở lại chat cũ dài bao nhiêu bot vẫn nắm được tên khách, số hợp đồng, kết luận từ những lượt đầu.',
    kind: 'select',
    options: [
      { value: 'true', label: 'Bật — bot nhớ cả hội thoại dài (khuyến nghị)' },
      { value: 'false', label: 'Tắt — chỉ nhớ đúng số lượt gần nhất' },
    ],
  },
  {
    key: 'history_summary_max_chars',
    label: 'Trần độ dài bản tóm tắt hội thoại (ký tự)',
    hint: 'To hơn = nhớ chi tiết hơn nhưng mỗi câu hỏi tốn thêm bấy nhiêu ký tự ngữ cảnh. 2500 là đủ cho tên người, số hợp đồng và các kết luận đã chốt.',
    kind: 'number',
    min: 500,
    max: 8000,
    step: 100,
  },
  {
    key: 'answer_review',
    label: 'Bot đọc lại câu trả lời trước khi hiện',
    hint: 'Lượt AI thứ hai soát lại bài vừa viết. Tự động = chỉ khi câu trả lời quá dài, bỏ lửng hoặc lặp. Luôn luôn = mọi câu, CHẬM GẤP ĐÔI trên máy CPU. Tắt = nhanh nhất, chấp nhận câu trả lời thô.',
    kind: 'select',
    options: [
      { value: 'auto', label: 'Tự động — chỉ khi cần (khuyến nghị)' },
      { value: 'always', label: 'Luôn luôn — chậm gấp đôi' },
      { value: 'off', label: 'Tắt — nhanh nhất' },
    ],
  },
  {
    key: 'strict_grounding',
    label: 'Chặn câu trả lời không có căn cứ',
    hint: 'Bật: đoạn nào không đối chiếu được với tài liệu thì bị cắt, không câu nào có căn cứ thì bot từ chối trả lời. TẮT LÀ BOT ĐƯỢC PHÉP SUY ĐOÁN — chỉ tắt tạm khi đang xử lý sự cố, nhớ bật lại.',
    kind: 'select',
    options: [
      { value: 'true', label: 'Bật — chỉ trả lời khi có căn cứ (khuyến nghị)' },
      { value: 'false', label: 'Tắt — cho phép trả lời thiếu trích dẫn' },
    ],
  },
  {
    key: 'retrieval_top_k',
    label: 'Số đoạn tài liệu tham chiếu mỗi câu hỏi',
    hint: 'Mỗi đoạn thêm vào là mỗi lần trả lời chậm thêm. Mặc định 24; máy chậm hạ còn 4–6.',
    kind: 'number',
    min: 1,
    max: 64,
  },
  {
    key: 'retrieval_candidate_k',
    label: 'Số đoạn lấy về trước khi xếp hạng lại',
    hint: 'Lưới quét rộng: lấy nhiều rồi mới chấm điểm chọn ra số đoạn ở trên. Rộng hơn = tìm kỹ hơn nhưng chậm hơn một chút. Mặc định 300.',
    kind: 'number',
    min: 20,
    max: 1000,
    step: 10,
  },
  {
    key: 'retrieval_max_chunks_per_doc',
    label: 'Tối đa bao nhiêu đoạn từ CÙNG một tài liệu',
    hint: 'Chặn một tài liệu dài chiếm hết chỗ tham chiếu, để câu trả lời có nhiều nguồn khác nhau. Mặc định 8.',
    kind: 'number',
    min: 1,
    max: 64,
  },
  {
    key: 'context_char_budget',
    label: 'Trần ký tự tài liệu đưa vào mỗi câu hỏi',
    hint: 'Tham số ảnh hưởng tốc độ mạnh nhất. 0 = KHÔNG cắt (mặc định hiện tại). Đặt số dương để ép trần, ví dụ 6000 ký tự ≈ 2000 từ.',
    kind: 'number',
    min: 0,
    max: 40000,
    step: 500,
  },
  {
    key: 'chunk_char_limit',
    label: 'Cắt mỗi đoạn tài liệu còn tối đa (ký tự)',
    hint: 'Chặn một đoạn quá dài chiếm hết chỗ của các đoạn khác. 0 = giữ trọn đoạn (mặc định hiện tại).',
    kind: 'number',
    min: 0,
    max: 8000,
    step: 100,
  },
  {
    key: 'min_relevance',
    label: 'Ngưỡng liên quan tối thiểu của đoạn tài liệu',
    hint: 'Đoạn có điểm thấp hơn mức này bị loại — không giúp câu trả lời mà vẫn làm chậm. 0 = không lọc.',
    kind: 'number',
    min: 0,
    max: 0.9,
    step: 0.05,
  },
  {
    key: 'chat_history_turns',
    label: 'Số lượt hỏi-đáp cũ bot nhớ lại',
    hint: 'Giúp bot hiểu "vụ đó", "khách kia". Càng nhiều càng chậm. 0 = tắt trí nhớ hội thoại.',
    kind: 'number',
    min: 0,
    max: 20,
  },
  {
    key: 'doc_factory_max_files',
    label: 'Trần số file một lượt "Tạo bộ file" / điền bộ mẫu',
    hint: '0 = không giới hạn (mặc định). Mỗi file là một lượt gọi model — máy yếu hoặc nhiều người dùng chung thì đặt trần.',
    kind: 'number',
    min: 0,
    max: 500,
  },
  {
    key: 'tu_duyet_nguong_rac',
    label: 'Tự duyệt tài liệu mới — ngưỡng tỉ lệ chữ rác',
    hint: 'Chính sách 28/09/2026: tài liệu mới (tải lên web, thả vào kho, CRM gửi sang) TỰ DUYỆT, trợ lý dùng ngay; chỉ tài liệu đọc lỗi quá ngưỡng này (scan mờ, OCR hỏng) mới vào hàng chờ duyệt. Chọn "Tắt" để quay về chính sách cũ: PDF luôn chờ người duyệt.',
    kind: 'select',
    options: [
      { value: '0.1', label: '10% — khắt khe, nhiều tài liệu scan phải duyệt tay' },
      { value: '0.2', label: '20% — mặc định (rác OCR thật ~50%, văn bản sạch <2%)' },
      { value: '0.35', label: '35% — dễ dãi' },
      { value: 'off', label: 'Tắt — chính sách cũ: PDF luôn chờ người duyệt' },
    ],
  },
  {
    key: 'kho_khach_chi_doc',
    label: 'Khoá ghi ngăn Hồ sơ khách hàng từ web (CRM là nơi duy nhất ghi)',
    hint: 'Bật khi CRM đã vận hành: nút Tải lên / Thư mục con trong ngăn Hồ sơ khách hàng trên web bị chặn, API tích hợp vẫn ghi được. Ổ mạng Samba phải đặt chỉ đọc riêng (xem HUONG_DAN_IT.md mục 4.9).',
    kind: 'select',
    options: [
      { value: 'false', label: 'Mở — nhân viên vẫn tải hồ sơ khách lên từ web (mặc định)' },
      { value: 'true', label: 'Khoá — chỉ CRM ghi qua API tích hợp' },
    ],
  },
  {
    key: 'llm_num_predict',
    label: 'Trần độ dài câu trả lời (token)',
    hint: '-1 = KHÔNG chặn độ dài (mặc định hiện tại). Đặt số dương để ép trần thời gian, 700 token ≈ 450 từ.',
    kind: 'number',
    min: -1,
    max: 4096,
    step: 64,
  },
  {
    key: 'llm_num_ctx',
    label: 'Cửa sổ ngữ cảnh của model (token)',
    hint: 'Trần vật lý duy nhất. Prompt dài hơn mức này bị cắt mất PHẦN ĐẦU. Đặt quá to chỉ tốn RAM.',
    kind: 'number',
    min: 2048,
    max: 32768,
    step: 1024,
  },
  {
    key: 'cloud_enabled',
    label: 'API ngoài — bật gọi model qua API (Claude / Qwen cloud)',
    hint: 'TẮT mặc định. Bật là dữ liệu đưa vào câu hỏi RỜI KHỎI máy chủ HDS và mỗi lượt hỏi tốn tiền. Chỉ bật sau khi đã chốt điều khoản bảo mật với nhà cung cấp và đã đặt khoá API trong .env.',
    kind: 'select',
    options: [
      { value: 'false', label: 'Tắt — chỉ dùng model trên máy chủ (khuyến nghị)' },
      { value: 'true', label: 'Bật — cho phép gọi API ngoài' },
    ],
  },
  {
    key: 'cloud_scope',
    label: 'API ngoài — dữ liệu nào được phép gửi ra',
    hint: 'Câu hỏi chạm dữ liệu ngoài phạm vi này KHÔNG bị cắt xén — nó tự chạy bằng model trên máy chủ. Công nợ/tài chính bị chặn cứng ở mọi mức. Dùng chung cho tính năng ChatGPT soát / câu trả lời khác.',
    kind: 'select',
    options: [
      { value: 'law_only', label: 'Chỉ văn bản pháp luật, án lệ, bản án (an toàn nhất)' },
      { value: 'plus_attachments', label: 'Thêm file nhân viên tự đính kèm (cho tab Kiểm tra pháp lý)' },
      { value: 'all_but_finance', label: 'Mọi thứ trừ công nợ/tài chính' },
    ],
  },
  {
    key: 'cloud_model',
    label: 'API ngoài — model dùng khi chọn "Cloud"',
    hint: 'Tên có tiền tố nhà cung cấp: claude:claude-sonnet-5 (cân bằng), claude:claude-haiku-4-5 (rẻ nhất), claude:claude-opus-5 (mạnh nhất, đắt gấp ~2,5 lần Sonnet), hoặc api:<tên> cho endpoint tương thích OpenAI như Qwen/DashScope.',
    kind: 'text',
  },
  {
    key: 'cloud_channels',
    label: 'API ngoài — kênh được phép gọi',
    hint: 'Phân tách bằng dấu phẩy. KHÔNG mở cho "public": đó là cửa cho người lạ gõ câu hỏi không giới hạn, mở cloud ở đó là mở hoá đơn cho người lạ bơm.',
    kind: 'text',
  },
  {
    key: 'cloud_effort',
    label: 'API ngoài — độ sâu suy nghĩ',
    hint: 'Nút chỉnh chi phí chính sau khi đã chốt model. Thấp = rẻ và nhanh, đủ cho tra cứu thường. Cao = đắt hơn, đáng khi rà soát hồ sơ.',
    kind: 'select',
    options: [
      { value: 'low', label: 'Thấp — rẻ nhất, cho tra cứu thường' },
      { value: 'medium', label: 'Vừa — mặc định' },
      { value: 'high', label: 'Cao — cho rà soát hồ sơ' },
      { value: 'xhigh', label: 'Rất cao — việc khó, tốn đáng kể' },
    ],
  },
  {
    key: 'cloud_context_char_budget',
    label: 'API ngoài — trần ký tự tài liệu mỗi câu hỏi',
    hint: 'BẮT BUỘC phải có: qua API không còn cửa sổ ngữ cảnh làm trần vật lý, prompt phình bao nhiêu hoá đơn theo bấy nhiêu. 60000 ký tự ≈ 23 nghìn token. Đặt 0 = nới tới cửa sổ thật của model (RẤT ĐẮT).',
    kind: 'number',
    min: 0,
    max: 400000,
    step: 5000,
  },
  {
    key: 'cloud_max_tokens',
    label: 'API ngoài — trần độ dài câu trả lời (token)',
    hint: 'Khác trần của model local (đang là -1, không chặn) vì API tính tiền theo token sinh ra. 8000 token ≈ 5000 từ, thừa cho một bài rà soát.',
    kind: 'number',
    min: 1024,
    max: 64000,
    step: 1000,
  },
  {
    key: 'cloud_fallback_local',
    label: 'API ngoài — hỏng thì tự quay về model trên máy chủ',
    hint: 'Mất mạng hoặc hết quota mà không có đường lui là mất luôn trợ lý. Chỉ tắt khi đang tìm nguyên nhân lỗi và muốn thấy lỗi thật.',
    kind: 'select',
    options: [
      { value: 'true', label: 'Bật — lỗi API thì chạy tiếp bằng Qwen local (khuyến nghị)' },
      { value: 'false', label: 'Tắt — báo lỗi thẳng cho người hỏi' },
    ],
  },
  {
    key: 'llm_num_thread',
    label: 'Số luồng CPU cho model',
    hint: 'Chỉ có tác dụng với máy chạy CPU. 0 = để Ollama tự quyết. Đổi xong hãy Đo tốc độ lại để biết có nhanh hơn thật không.',
    kind: 'number',
    min: 0,
    max: 128,
  },
];

/**
 * Một ô sửa cài đặt dạng JSON (bản đồ thư mục kho, danh sách nguồn web).
 *
 * Tự giữ lỗi cú pháp của RIÊNG mình: trước đây chỉ có một ô nên biến báo lỗi
 * nằm ở component cha — thêm ô thứ hai mà dùng chung biến đó thì gõ sai ở ô
 * này sẽ khoá luôn nút Lưu của ô kia.
 */
const JsonSection: React.FC<{
  settingKey: string;
  title: string;
  hint: React.ReactNode;
  rows?: number;
  saveLabel: string;
  values: Record<string, string>;
  isDirty: boolean;
  savingKey: string | null;
  patch: (key: string, v: string) => void;
  reset: (key: string) => void;
  save: (keys: string[]) => void;
}> = ({ settingKey, title, hint, rows = 16, saveLabel, values, isDirty, savingKey,
        patch, reset, save }) => {
  const [error, setError] = useState<string | null>(null);

  const validate = (v: string) => {
    try {
      JSON.parse(v);
      setError(null);
      return true;
    } catch (e: any) {
      setError(e?.message || 'JSON không hợp lệ');
      return false;
    }
  };

  return (
    <section className="bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 shadow-sm space-y-3">
      <div className="flex items-center justify-between gap-2 pb-2 border-b border-slate-100 dark:border-slate-800">
        <h3 className="font-bold text-sm text-slate-900 dark:text-slate-100">{title}</h3>
        {isDirty && (
          <span className="text-xs font-semibold text-amber-700 dark:text-amber-300 bg-amber-100 dark:bg-amber-950 border border-amber-300 dark:border-amber-800 px-1.5 py-0.5 rounded">
            chưa lưu
          </span>
        )}
      </div>
      <div className="flex items-start gap-2 text-xs text-slate-600 dark:text-slate-400 bg-hds-soft dark:bg-slate-800/60 border border-blue-100 dark:border-slate-700 rounded-lg p-2.5">
        <Info className="w-3.5 h-3.5 shrink-0 mt-px text-hds-blue" />
        <span>{hint}</span>
      </div>
      <textarea
        rows={rows}
        value={values[settingKey] || ''}
        onChange={(e) => {
          patch(settingKey, e.target.value);
          validate(e.target.value);
        }}
        spellCheck={false}
        className={`w-full p-3 border rounded-xl text-xs font-mono leading-relaxed focus:ring-2 focus:ring-hds-blue focus:outline-none resize-y dark:bg-slate-800 dark:text-slate-100 ${
          error
            ? 'border-red-400 dark:border-red-700'
            : isDirty
            ? 'border-amber-400 dark:border-amber-700'
            : 'border-slate-300 dark:border-slate-700'
        }`}
      />
      {error && (
        <p className="text-xs text-hds-red dark:text-red-400 flex items-center gap-1">
          <AlertCircle className="w-3.5 h-3.5 shrink-0" />
          JSON không hợp lệ: {error}
        </p>
      )}
      <div className="flex justify-between items-center">
        <button
          onClick={() => reset(settingKey)}
          className="inline-flex items-center gap-1 text-xs text-slate-500 dark:text-slate-400 hover:text-hds-navy dark:hover:text-blue-300 transition-colors"
        >
          <RotateCcw className="w-3 h-3" />
          Về mặc định
        </button>
        <button
          onClick={() => {
            if (validate(values[settingKey] || '')) save([settingKey]);
          }}
          disabled={!isDirty || Boolean(error) || savingKey !== null}
          className="px-4 py-2 rounded-xl font-bold text-xs text-white shadow-sm flex items-center gap-1.5 bg-hds-navy hover:bg-hds-navy-light disabled:bg-slate-300 dark:disabled:bg-slate-700 disabled:cursor-not-allowed transition-colors"
        >
          <Save className="w-4 h-4" />
          <span>{saveLabel}</span>
        </button>
      </div>
    </section>
  );
};

export const AiSettingsTab: React.FC = () => {
  const { showToast } = useApp();
  const [values, setValues] = useState<Record<string, string>>({});
  const [original, setOriginal] = useState<Record<string, string>>({});
  const [isLoading, setIsLoading] = useState(true);
  const [savingKey, setSavingKey] = useState<string | null>(null);
  // Khoá máy chủ cho sửa — thẻ nào gắn với khoá mới (vd. bảng giá) chỉ hiện khi
  // backend đã có khoá đó, tránh bấm Lưu rồi nhận 400 "Khoá cài đặt không hợp lệ".
  const [editableKeys, setEditableKeys] = useState<string[]>([]);

  const load = async () => {
    setIsLoading(true);
    try {
      const res = await api.getSettings();
      setValues({ ...res.settings });
      setOriginal({ ...res.settings });
      setEditableKeys(Array.isArray(res.editable_keys) ? res.editable_keys : []);
    } catch (err: any) {
      showToast(err?.message || 'Không tải được cài đặt.', 'error');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const dirty = (key: string) => values[key] !== original[key];

  const patch = (key: string, v: string) => setValues((prev) => ({ ...prev, [key]: v }));

  const save = async (keys: string[]) => {
    const changed = keys.filter(dirty);
    if (changed.length === 0) return;
    setSavingKey(keys.join(','));
    try {
      for (const k of changed) {
        await api.updateSetting(k, values[k]);
        setOriginal((prev) => ({ ...prev, [k]: values[k] }));
      }
      showToast('Đã lưu. Có hiệu lực ngay ở câu hỏi tiếp theo.', 'success');
    } catch (err: any) {
      showToast(err?.message || 'Không lưu được cài đặt.', 'error');
    } finally {
      setSavingKey(null);
    }
  };

  const reset = async (key: string) => {
    try {
      const res = await api.resetSetting(key);
      const v = res.value ?? '';
      patch(key, v);
      setOriginal((prev) => ({ ...prev, [key]: v }));
      showToast('Đã trả về mặc định.', 'success');
    } catch (err: any) {
      showToast(err?.message || 'Không đặt lại được.', 'error');
    }
  };

  if (isLoading) {
    return (
      <div className="flex items-center justify-center p-12 text-slate-500 dark:text-slate-400 gap-2 text-sm">
        <RefreshCw className="w-5 h-5 animate-spin text-hds-navy dark:text-blue-400" />
        <span>Đang tải cài đặt AI…</span>
      </div>
    );
  }

  const promptDirty = PROMPT_FIELDS.some((f) => dirty(f.key));
  const paramDirty = PARAM_FIELDS.some((f) => dirty(f.key));
  const driveDirty = dirty('drive_map');
  const webDirty = dirty('web_sources');
  // Bảng giá có thể chưa có dòng nào trong CSDL (mặc định rỗng) — so như chuỗi
  // để ô trống không bị coi là "chưa lưu".
  const coBangGia = editableKeys.includes('bang_gia_dich_vu');
  const giaDirty = (values.bang_gia_dich_vu ?? '') !== (original.bang_gia_dich_vu ?? '');

  const mucLuc: Array<[string, string]> = [
    ['cd-lich-chay', 'Lịch chạy'],
    ['cd-model', 'Model AI'],
    ...(editableKeys.includes('ai_soat_che_do') ? ([['cd-ai-ngoai', 'ChatGPT / Gemini']] as Array<[string, string]>) : []),
    ['cd-phong-cach', 'Phong cách tư vấn'],
    ['cd-tham-so', 'Tham số'],
    ...(coBangGia ? ([['cd-bang-gia', 'Bảng giá']] as Array<[string, string]>) : []),
    ['cd-ban-do', 'Bản đồ thư mục'],
    ['cd-nguon', 'Nguồn văn bản'],
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 bg-white dark:bg-slate-900 p-5 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm">
        <div>
          <h2 className="text-lg font-bold text-slate-900 dark:text-slate-100">Cài đặt AI</h2>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            Phong cách trả lời của bot, tham số sinh câu trả lời và bản đồ thư mục kho
          </p>
        </div>
        <button
          onClick={load}
          className="flex items-center gap-1.5 px-3.5 py-2 bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 font-semibold text-xs rounded-xl transition-colors shrink-0"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Tải lại</span>
        </button>
      </div>

      <div className="p-4 bg-amber-50 dark:bg-amber-950/40 border border-amber-300 dark:border-amber-800 rounded-2xl text-amber-900 dark:text-amber-200 text-xs flex items-start gap-3 shadow-sm">
        <AlertCircle className="w-5 h-5 shrink-0 mt-0.5" />
        <p className="leading-relaxed">
          Sửa phong cách tư vấn ảnh hưởng tới <strong>toàn bộ</strong> câu trả lời của bot. Sau khi
          lưu, hãy thử lại vài câu hỏi để kiểm tra trước khi để nhân viên dùng.
        </p>
      </div>

      {/* Mục lục: trang này rất dài, dính dưới thanh trên cùng khi cuộn */}
      <nav
        aria-label="Các mục cài đặt"
        className="sticky top-16 z-30 flex gap-1 overflow-x-auto no-scrollbar mep-mo sm:flex-wrap sm:overflow-visible bg-white dark:bg-slate-900 p-2 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm"
      >
        {mucLuc.map(([id, nhan]) => (
          <button
            key={id}
            type="button"
            onClick={() => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })}
            className="px-3 py-1.5 rounded-lg text-xs font-semibold text-slate-600 dark:text-slate-300 whitespace-nowrap shrink-0 hover:bg-slate-100 dark:hover:bg-slate-800 hover:text-slate-900 dark:hover:text-white transition-colors"
          >
            {nhan}
          </button>
        ))}
      </nav>

      {/* Bật/tắt các việc định kỳ của máy chủ (cron) */}
      <div id="cd-lich-chay" className="scroll-mt-36">
        <LichChayCard />
      </div>

      {/* Chọn model AI đang chạy trên máy chủ */}
      <div id="cd-model" className="scroll-mt-36">
        <ModelSection />
      </div>

      {/* ChatGPT làm việc song song — chỉ hiện khi backend đã có các khoá ai_* */}
      {editableKeys.includes('ai_soat_che_do') && (
        <div id="cd-ai-ngoai" className="scroll-mt-36">
          <AiNgoaiCard
            values={values}
            dirty={dirty}
            patch={patch}
            save={save}
            savingKey={savingKey}
          />
        </div>
      )}

      {/* Phong cách tư vấn */}
      <section id="cd-phong-cach" className="scroll-mt-36 bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 shadow-sm space-y-4">
        <div className="flex items-center gap-2 pb-2 border-b border-slate-100 dark:border-slate-800">
          <Sparkles className="w-4 h-4 text-hds-gold" />
          <h3 className="font-bold text-sm text-slate-900 dark:text-slate-100">Phong cách tư vấn &amp; rà soát</h3>
        </div>

        {PROMPT_FIELDS.map((f) => (
          <div key={f.key} className="space-y-1">
            <label className="flex items-center justify-between gap-2 text-xs font-semibold text-slate-700 dark:text-slate-300">
              <span>{f.label}</span>
              {dirty(f.key) && (
                <span className="text-xs font-semibold text-amber-700 dark:text-amber-300 bg-amber-100 dark:bg-amber-950 border border-amber-300 dark:border-amber-800 px-1.5 py-0.5 rounded">
                  chưa lưu
                </span>
              )}
            </label>
            <p className="text-xs text-slate-500 dark:text-slate-400">{f.hint}</p>
            <textarea
              rows={5}
              value={values[f.key] || ''}
              onChange={(e) => patch(f.key, e.target.value)}
              className={`w-full p-3 border rounded-xl text-xs leading-relaxed focus:ring-2 focus:ring-hds-blue focus:outline-none resize-y dark:bg-slate-800 dark:text-slate-100 ${
                dirty(f.key)
                  ? 'border-amber-400 dark:border-amber-700'
                  : 'border-slate-300 dark:border-slate-700'
              }`}
            />
            <div className="flex justify-end">
              <button
                onClick={() => reset(f.key)}
                className="inline-flex items-center gap-1 text-xs text-slate-500 dark:text-slate-400 hover:text-hds-navy dark:hover:text-blue-300 transition-colors"
              >
                <RotateCcw className="w-3 h-3" />
                Về mặc định
              </button>
            </div>
          </div>
        ))}

        <div className="flex justify-end pt-1">
          <button
            onClick={() => save(PROMPT_FIELDS.map((f) => f.key))}
            disabled={!promptDirty || savingKey !== null}
            className="px-4 py-2 rounded-xl font-bold text-xs text-white shadow-sm flex items-center gap-1.5 bg-hds-navy hover:bg-hds-navy-light disabled:bg-slate-300 dark:disabled:bg-slate-700 disabled:cursor-not-allowed transition-colors"
          >
            {savingKey ? <Loader2 className="w-4 h-4 animate-spin" /> : <Save className="w-4 h-4" />}
            <span>Lưu phong cách tư vấn</span>
          </button>
        </div>
      </section>

      {/* Tham số */}
      <section id="cd-tham-so" className="scroll-mt-36 bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 shadow-sm space-y-4">
        <h3 className="font-bold text-sm text-slate-900 dark:text-slate-100 pb-2 border-b border-slate-100 dark:border-slate-800">
          Tham số sinh câu trả lời
        </h3>

        {PARAM_FIELDS.map((f) => (
          <div key={f.key} className="space-y-1">
            {/* Hàng tiêu đề KHÔNG được là <label> bọc cả nút: <button> là phần
                tử gán nhãn được, nên bấm vào chữ tên tham số sẽ kích hoạt luôn
                nút "Về mặc định" — xoá cài đặt trong CSDL mà không hỏi han gì.
                Tách ra: <label> chỉ ôm tên và trỏ vào đúng ô nhập bằng htmlFor. */}
            <div className="flex items-center justify-between gap-2">
              <label
                htmlFor={`param-${f.key}`}
                className="text-xs font-semibold text-slate-700 dark:text-slate-300"
              >
                {f.label}
              </label>
              <span className="flex items-center gap-2">
                {dirty(f.key) && (
                  <span className="text-xs font-semibold text-amber-700 dark:text-amber-300 bg-amber-100 dark:bg-amber-950 border border-amber-300 dark:border-amber-800 px-1.5 py-0.5 rounded">
                    chưa lưu
                  </span>
                )}
                {/* Xoá dòng cài đặt trong CSDL để quay về mặc định của mã nguồn —
                    sổ tay IT chỉ dùng nút này khi một tham số "không chịu đổi"
                    sau nâng cấp, nên nó phải có ở CẢ nhóm tham số. */}
                <button
                  onClick={() => reset(f.key)}
                  disabled={savingKey !== null}
                  className="text-xs font-semibold text-slate-500 dark:text-slate-400 hover:text-hds-navy dark:hover:text-blue-300 underline whitespace-nowrap disabled:opacity-50"
                >
                  Về mặc định
                </button>
              </span>
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400">{f.hint}</p>
            {f.kind === 'select' ? (
              <select
                id={`param-${f.key}`}
                value={values[f.key] ?? ''}
                onChange={(e) => patch(f.key, e.target.value)}
                className="w-full max-w-md px-3 py-2 border border-slate-300 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100 rounded-xl text-xs focus:ring-2 focus:ring-hds-blue focus:outline-none"
              >
                {(f.options ?? []).map((o) => (
                  <option key={o.value} value={o.value}>
                    {o.label}
                  </option>
                ))}
              </select>
            ) : f.kind === 'text' ? (
              <input
                id={`param-${f.key}`}
                type="text"
                value={values[f.key] ?? ''}
                onChange={(e) => patch(f.key, e.target.value)}
                className="w-full max-w-md px-3 py-2 border border-slate-300 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100 rounded-xl text-xs font-mono focus:ring-2 focus:ring-hds-blue focus:outline-none"
              />
            ) : f.kind === 'range' ? (
              <div className="flex items-center gap-3">
                <input
                  id={`param-${f.key}`}
                  type="range"
                  min={0}
                  max={1}
                  step={0.1}
                  value={Number(values[f.key] || 0)}
                  onChange={(e) => patch(f.key, e.target.value)}
                  className="flex-1 accent-hds-navy"
                />
                <span className="w-10 text-center text-xs font-mono font-bold text-hds-navy dark:text-blue-300 bg-hds-soft dark:bg-slate-800 rounded px-1 py-0.5">
                  {Number(values[f.key] || 0).toFixed(1)}
                </span>
              </div>
            ) : (
              <input
                id={`param-${f.key}`}
                type="number"
                min={f.min ?? 0}
                max={f.max}
                step={f.step}
                value={values[f.key] || ''}
                onChange={(e) => patch(f.key, e.target.value)}
                className="w-32 px-3 py-2 border border-slate-300 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100 rounded-xl text-xs focus:ring-2 focus:ring-hds-blue focus:outline-none"
              />
            )}
          </div>
        ))}

        <div className="flex justify-end">
          <button
            onClick={() => save(PARAM_FIELDS.map((f) => f.key))}
            disabled={!paramDirty || savingKey !== null}
            className="px-4 py-2 rounded-xl font-bold text-xs text-white shadow-sm flex items-center gap-1.5 bg-hds-navy hover:bg-hds-navy-light disabled:bg-slate-300 dark:disabled:bg-slate-700 disabled:cursor-not-allowed transition-colors"
          >
            <Save className="w-4 h-4" />
            <span>Lưu tham số</span>
          </button>
        </div>
      </section>

      {/* Bảng giá dịch vụ công khai — khung chat website đọc khi khách hỏi giá */}
      {coBangGia && (
        <section id="cd-bang-gia" className="scroll-mt-36 bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 p-5 shadow-sm space-y-3">
          <div className="flex items-center justify-between gap-2 pb-2 border-b border-slate-100 dark:border-slate-800">
            <div className="flex items-center gap-2">
              <Tags className="w-4 h-4 text-hds-gold" />
              <h3 className="font-bold text-sm text-slate-900 dark:text-slate-100">
                Bảng giá dịch vụ công khai (kênh website)
              </h3>
            </div>
            {giaDirty && (
              <span className="text-xs font-semibold text-amber-700 dark:text-amber-300 bg-amber-100 dark:bg-amber-950 border border-amber-300 dark:border-amber-800 px-1.5 py-0.5 rounded">
                chưa lưu
              </span>
            )}
          </div>
          <div className="flex items-start gap-2 text-xs text-slate-600 dark:text-slate-400 bg-hds-soft dark:bg-slate-800/60 border border-blue-100 dark:border-slate-700 rounded-lg p-2.5">
            <Info className="w-3.5 h-3.5 shrink-0 mt-px text-hds-blue" />
            <span>
              Mỗi dòng một dịch vụ, ví dụ: Thành lập công ty TNHH — từ 3.000.000 đồng (chưa gồm lệ
              phí nhà nước). Để trống: khung chat website trả lời &apos;liên hệ để được báo giá&apos;
              và mời để lại thông tin.
            </span>
          </div>
          <textarea
            id="setting-bang-gia-dich-vu"
            rows={8}
            value={values.bang_gia_dich_vu ?? ''}
            onChange={(e) => patch('bang_gia_dich_vu', e.target.value)}
            aria-label="Bảng giá dịch vụ công khai"
            placeholder="Thành lập công ty TNHH — từ 3.000.000 đồng (chưa gồm lệ phí nhà nước)"
            className={`w-full p-3 border rounded-xl text-xs leading-relaxed focus:ring-2 focus:ring-hds-blue focus:outline-none resize-y dark:bg-slate-800 dark:text-slate-100 placeholder-slate-500 dark:placeholder-slate-400 ${
              giaDirty ? 'border-amber-400 dark:border-amber-700' : 'border-slate-300 dark:border-slate-700'
            }`}
          />
          <div className="flex justify-between items-center">
            <button
              onClick={() => reset('bang_gia_dich_vu')}
              disabled={savingKey !== null}
              className="inline-flex items-center gap-1 text-xs text-slate-500 dark:text-slate-400 hover:text-hds-navy dark:hover:text-blue-300 transition-colors disabled:opacity-50"
            >
              <RotateCcw className="w-3 h-3" />
              Về mặc định
            </button>
            <button
              onClick={() => save(['bang_gia_dich_vu'])}
              disabled={!giaDirty || savingKey !== null}
              className="px-4 py-2 rounded-xl font-bold text-xs text-white shadow-sm flex items-center gap-1.5 bg-hds-navy hover:bg-hds-navy-light disabled:bg-slate-300 dark:disabled:bg-slate-700 disabled:cursor-not-allowed transition-colors"
            >
              {savingKey === 'bang_gia_dich_vu' ? (
                <Loader2 className="w-4 h-4 animate-spin" />
              ) : (
                <Save className="w-4 h-4" />
              )}
              <span>Lưu bảng giá</span>
            </button>
          </div>
        </section>
      )}

      {/* Bản đồ thư mục kho tài liệu */}
      <div id="cd-ban-do" className="scroll-mt-36">
      <JsonSection
        settingKey="drive_map"
        title="Bản đồ thư mục kho → nhãn tài liệu"
        hint={
          <>
            Quy định thư mục trong kho tài liệu tương ứng loại tài liệu và mức truy cập nào. Tên
            thư mục được chuẩn hoá (bỏ số thứ tự, bỏ dấu) trước khi so khớp. Cấu trúc chuẩn xem
            trong tài liệu <code className="font-mono">deploy/CAU_TRUC_KHO.md</code>.
          </>
        }
        saveLabel="Lưu bản đồ thư mục"
        values={values}
        isDirty={driveDirty}
        savingKey={savingKey}
        patch={patch}
        reset={reset}
        save={save}
      />

      </div>

      {/* Nguồn văn bản trên mạng — bộ quét định kỳ tải file mới về kho */}
      <div id="cd-nguon" className="scroll-mt-36">
      <JsonSection
        settingKey="web_sources"
        title="Nguồn văn bản trên mạng (bộ quét định kỳ)"
        hint={
          <>
            Bộ quét <code className="font-mono">hds-ai-nguon-web.timer</code> tải file mới từ
            những trang này về thư mục <code className="font-mono">thu_muc</code> trong kho; bộ
            quét kho học chúng sau đó và đưa vào hàng <strong>CHỜ DUYỆT</strong> — không tài liệu
            nào tự vào tri thức mà không qua mắt người. <strong>mien_cho_phep</strong> là bắt
            buộc: không có miền thì không tải gì, kể cả link nằm ngay trong trang đó. Thử trước
            bằng <code className="font-mono">bash deploy/theo-doi-nguon-web.sh --dry-run</code> để
            xem nó nhặt ra những link nào mà chưa tải gì cả.
          </>
        }
        rows={20}
        saveLabel="Lưu danh sách nguồn"
        values={values}
        isDirty={webDirty}
        savingKey={savingKey}
        patch={patch}
        reset={reset}
        save={save}
      />
      </div>
    </div>
  );
};
