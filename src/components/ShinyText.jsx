/* React Bits · ShinyText —— 一道高光横扫文字。深色主题:暗银底 + 白光扫过。
   样式在 index.css 的 .shiny-text 中定义(随主题走 token)。 */
export default function ShinyText({ text, speed = 6, className = '' }) {
  return (
    <span
      className={`shiny-text ${className}`}
      style={{ animationDuration: `${speed}s` }}
    >
      {text}
    </span>
  )
}
