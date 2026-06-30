/* React Bits 风格 · LogoLoop —— 多行无限滚动 logo 墙(每项 logo + 名称)。
   logo 用 CSS mask 渲染成单色(随 currentColor),整项 hover 变靛蓝并停滚。
   逐行交替方向,视觉更丰富。纯 CSS 动画(无 framer)。 */

function LogoItem({ slug, name, size }) {
  return (
    <span className="logo-item" title={name}>
      <span
        className="logo-mark"
        style={{
          width: size,
          height: size,
          WebkitMaskImage: `url(/logos/${slug}.svg)`,
          maskImage: `url(/logos/${slug}.svg)`,
        }}
      />
      <span className="logo-name">{name}</span>
    </span>
  )
}

export default function LogoLoop({ logos = [], rows = 3, size = 22, gap = 40, speed = 48 }) {
  // 平均分到各行
  const groups = Array.from({ length: rows }, () => [])
  logos.forEach((l, i) => groups[i % rows].push(l))

  return (
    <div className="space-y-3">
      {groups.map((g, r) => {
        const seq = [...g, ...g, ...g, ...g, ...g, ...g] // 6× 保证任意宽度无缝
        return (
          <div className="logoloop" key={r}>
            <div
              className={`logoloop-track${r % 2 === 1 ? ' logoloop-rev' : ''}`}
              style={{ gap, animationDuration: `${speed + r * 5}s` }}
            >
              {seq.map((l, i) => (
                <LogoItem key={`${l.slug}-${i}`} slug={l.slug} name={l.name} size={size} />
              ))}
            </div>
          </div>
        )
      })}
    </div>
  )
}
