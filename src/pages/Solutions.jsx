import { useNavigate } from 'react-router-dom'
import { SCENARIOS } from '../data.js'
import { IconArrowUpRight, IconTarget, IconUsers, IconBolt, IconCompass, IconLayers, IconChart } from '../components/Icons.jsx'

const CASES = [
  { I: IconTarget, t: '广告创意测试', d: '上线前用真实人群验证多版创意,挑出留存与转化最高的那一版。', tag: '品牌 / 代理商' },
  { I: IconUsers, t: '消费者洞察', d: '在几分钟内还原目标人群的真实诉求、痛点与购买决策路径。', tag: '市场 / 用研' },
  { I: IconBolt, t: '概念测试', d: '新品上市前快速验证概念接受度,降低试错成本。', tag: '产品 / 创新' },
  { I: IconChart, t: '定价与归因', d: '测试不同价格档位的敏感度,找到愿付价格的甜点区。', tag: '增长 / 运营' },
  { I: IconCompass, t: '社交探察', d: '扫描社媒真实情绪与争议点,捕捉舆论与趋势信号。', tag: '公关 / 内容' },
  { I: IconLayers, t: '品牌研究', d: '理解品牌在年轻人心智中的真实联想与差异化机会。', tag: '品牌战略' },
]

export default function Solutions() {
  const navigate = useNavigate()
  return (
    <div className="mx-auto max-w-6xl px-5 py-16 sm:px-8">
      <div className="max-w-2xl">
        <div className="text-[13px] font-700 uppercase tracking-[0.2em] text-blue-500">Solutions</div>
        <h1 className="mt-3 font-display text-[36px] font-800 leading-tight tracking-tight text-ink-900 sm:text-[46px]">
          每一个营销决策,<br />都值得先问问真实的人
        </h1>
        <p className="mt-4 text-[15px] leading-relaxed text-ink-500">
          从创意到定价,Market Pilot 把消费者研究嵌入你的每一步决策,让判断有据可依。
        </p>
      </div>

      <div className="mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
        {CASES.map((c) => (
          <button
            key={c.t}
            onClick={() => navigate('/research')}
            className="group rounded-3xl border border-ink-200 bg-surface p-7 text-left transition-all hover:-translate-y-1 hover:border-blue-200 hover:shadow-[0_30px_60px_-30px_rgba(13,38,76,0.3)]"
          >
            <div className="flex items-center justify-between">
              <span className="grid h-12 w-12 place-items-center rounded-2xl bg-blue-50 text-[22px] text-blue-500">
                <c.I />
              </span>
              <IconArrowUpRight className="text-ink-300 transition-colors group-hover:text-blue-500" />
            </div>
            <div className="mt-5 font-display text-[19px] font-700 text-ink-900">{c.t}</div>
            <p className="mt-2 text-[14px] leading-relaxed text-ink-500">{c.d}</p>
            <span className="mt-4 inline-block rounded-full bg-ink-50 px-2.5 py-1 text-[11.5px] font-600 text-ink-500">{c.tag}</span>
          </button>
        ))}
      </div>

      <div className="mt-14 flex flex-wrap justify-center gap-2">
        {SCENARIOS.slice(0, 8).map((s) => (
          <span key={s.key} className="inline-flex items-center gap-2 rounded-full border border-ink-200 bg-surface px-3.5 py-2 text-[13px] text-ink-600">
            <span className="h-2 w-2 rounded-full" style={{ background: s.dot }} /> {s.label}
          </span>
        ))}
      </div>

      {/* close the loop back to Tech */}
      <div className="mt-12 flex flex-wrap items-center justify-center gap-3">
        <button
          onClick={() => navigate('/tech')}
          className="inline-flex items-center gap-1.5 rounded-full border border-ink-300 bg-surface px-5 py-2.5 text-[14px] font-600 text-ink-700 transition-colors hover:border-blue-300 hover:text-blue-600"
        >
          这些洞察怎么来的？看技术原理 <IconArrowUpRight />
        </button>
        <button
          onClick={() => navigate('/research')}
          className="inline-flex items-center gap-2 rounded-full bg-blue-500 px-5 py-2.5 text-[14px] font-600 text-white transition-transform hover:-translate-y-0.5"
        >
          开始研究 <IconArrowUpRight />
        </button>
      </div>
    </div>
  )
}
