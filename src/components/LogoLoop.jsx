/* React Bits 风格 · LogoLoop —— 无限横向滚动 logo 墙。
   logo 用 CSS mask 渲染成单色(随 currentColor),统一贴合产品色调;hover 变靛蓝并停滚。
   纯 CSS 动画(无 framer);预览隐藏标签页里不滚属正常,真实浏览器正常。 */

function LogoMark({ slug, name, size }) {
  return (
    <span
      title={name}
      aria-label={name}
      className="logo-mark"
      style={{
        width: size,
        height: size,
        WebkitMaskImage: `url(/logos/${slug}.svg)`,
        maskImage: `url(/logos/${slug}.svg)`,
      }}
    />
  )
}

export default function LogoLoop({ logos = [], size = 28, gap = 56, speed = 42 }) {
  const seq = [...logos, ...logos]
  return (
    <div className="logoloop text-ink-500">
      <div className="logoloop-track" style={{ gap, animationDuration: `${speed}s` }}>
        {seq.map((l, i) => (
          <LogoMark key={`${l.slug}-${i}`} slug={l.slug} name={l.name} size={size} />
        ))}
      </div>
    </div>
  )
}
