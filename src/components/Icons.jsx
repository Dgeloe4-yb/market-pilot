// Minimal stroke icon set — single source, consistent 1.6 stroke.
const base = {
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 1.6,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
}

const S = (props) => (
  <svg viewBox="0 0 24 24" width="1em" height="1em" {...base} {...props} />
)

export const IconArrowRight = (p) => (
  <S {...p}><path d="M5 12h14M13 6l6 6-6 6" /></S>
)
export const IconArrowUpRight = (p) => (
  <S {...p}><path d="M7 17 17 7M8 7h9v9" /></S>
)
export const IconPaperclip = (p) => (
  <S {...p}><path d="M21 11.5 12.5 20a5 5 0 0 1-7-7l8.5-8.5a3.3 3.3 0 0 1 4.7 4.7L9.7 18a1.6 1.6 0 0 1-2.3-2.3l7.8-7.8" /></S>
)
export const IconUsers = (p) => (
  <S {...p}><path d="M16 19v-1.5a3.5 3.5 0 0 0-3.5-3.5h-5A3.5 3.5 0 0 0 4 17.5V19M10 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7ZM20 19v-1.5a3.5 3.5 0 0 0-2.6-3.4M15.5 4.2a3.5 3.5 0 0 1 0 6.6" /></S>
)
export const IconMic = (p) => (
  <S {...p}><path d="M12 15a3 3 0 0 0 3-3V6a3 3 0 1 0-6 0v6a3 3 0 0 0 3 3ZM6 11a6 6 0 0 0 12 0M12 18v3" /></S>
)
export const IconCommand = (p) => (
  <S {...p}><path d="M8 6a2 2 0 1 0 2 2h4a2 2 0 1 0 2-2 2 2 0 0 0-2 2v8a2 2 0 1 0-2-2H10a2 2 0 1 0-2 2 2 2 0 0 0 2-2V8a2 2 0 0 0-2-2Z" /></S>
)
export const IconChevronDown = (p) => (
  <S {...p}><path d="m6 9 6 6 6-6" /></S>
)
export const IconChevronRight = (p) => (
  <S {...p}><path d="m9 6 6 6-6 6" /></S>
)
export const IconMenu = (p) => (
  <S {...p}><path d="M4 7h16M4 12h16M4 17h16" /></S>
)
export const IconHelp = (p) => (
  <S {...p}><circle cx="12" cy="12" r="9" /><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.8.4-1 .9-1 1.7M12 17h.01" /></S>
)
export const IconCoin = (p) => (
  <S {...p}><ellipse cx="12" cy="7" rx="7" ry="3" /><path d="M5 7v5c0 1.7 3.1 3 7 3s7-1.3 7-3V7M5 12v5c0 1.7 3.1 3 7 3s7-1.3 7-3v-5" /></S>
)
export const IconCheck = (p) => (
  <S {...p}><path d="m5 12 5 5 9-11" /></S>
)
export const IconChart = (p) => (
  <S {...p}><path d="M4 20V10M10 20V4M16 20v-7M22 20H2" /></S>
)
export const IconShare = (p) => (
  <S {...p}><path d="M12 3v12M8 7l4-4 4 4M5 13v6h14v-6" /></S>
)
export const IconStop = (p) => (
  <S {...p}><rect x="6" y="6" width="12" height="12" rx="2" /></S>
)
export const IconDoc = (p) => (
  <S {...p}><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5M9 13h6M9 17h6" /></S>
)
export const IconGrid = (p) => (
  <S {...p}><rect x="4" y="4" width="7" height="7" rx="1.5" /><rect x="13" y="4" width="7" height="7" rx="1.5" /><rect x="4" y="13" width="7" height="7" rx="1.5" /><rect x="13" y="13" width="7" height="7" rx="1.5" /></S>
)
export const IconList = (p) => (
  <S {...p}><path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01" /></S>
)
export const IconSparkle = (p) => (
  <S {...p}><path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z" /></S>
)
export const IconClose = (p) => (
  <S {...p}><path d="M6 6l12 12M18 6 6 18" /></S>
)
export const IconCompass = (p) => (
  <S {...p}><circle cx="12" cy="12" r="9" /><path d="m15.5 8.5-2 5-5 2 2-5z" /></S>
)
export const IconBolt = (p) => (
  <S {...p}><path d="M13 3 4 14h6l-1 7 9-11h-6z" /></S>
)
export const IconTarget = (p) => (
  <S {...p}><circle cx="12" cy="12" r="8" /><circle cx="12" cy="12" r="4" /><circle cx="12" cy="12" r="0.6" fill="currentColor" /></S>
)
export const IconPlay = (p) => (
  <S {...p}><path d="M8 5v14l11-7z" /></S>
)
export const IconClock = (p) => (
  <S {...p}><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3.5 2" /></S>
)
export const IconLayers = (p) => (
  <S {...p}><path d="m12 3 9 5-9 5-9-5 9-5ZM3 13l9 5 9-5M3 17l9 5 9-5" /></S>
)
