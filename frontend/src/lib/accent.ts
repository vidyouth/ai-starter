const DARK_INK = '#16191b'
const LIGHT_INK = '#ffffff'

function channel(v: number): number {
  const s = v / 255
  return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
}

function luminance(hex: string): number {
  const n = parseInt(hex.slice(1), 16)
  return 0.2126 * channel((n >> 16) & 255) + 0.7152 * channel((n >> 8) & 255) + 0.0722 * channel(n & 255)
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

function normalizeHex(value: string): string | null {
  const m = /^#?([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(value.trim())
  if (!m) return null
  const h = m[1].length === 3 ? m[1].split('').map((c) => c + c).join('') : m[1]
  return `#${h.toLowerCase()}`
}

/** Text colour for an accent fill, chosen by contrast (DESIGN 2.1 "on-accent"). */
export function onAccent(accent: string): string {
  return contrast(accent, DARK_INK) >= contrast(accent, LIGHT_INK) ? DARK_INK : LIGHT_INK
}

/** Set the runtime accent (DESIGN 2.1 "Swappable accent"). Ignores invalid colours. */
export function applyAccent(accent: string, root: HTMLElement = document.documentElement): boolean {
  const hex = normalizeHex(accent)
  if (!hex) return false
  const ink = onAccent(hex)
  root.style.setProperty('--primary', hex)
  root.style.setProperty('--primary-foreground', ink)
  root.style.setProperty('--ring', hex)
  root.style.setProperty('--sidebar-primary', hex)
  root.style.setProperty('--sidebar-primary-foreground', ink)
  root.style.setProperty('--sidebar-ring', hex)
  return true
}
