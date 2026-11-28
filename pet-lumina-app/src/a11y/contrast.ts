export interface Rgb {
  r: number
  g: number
  b: number
}

export interface Rgba extends Rgb {
  a: number
}

const HEX_PATTERN = /^#([0-9a-fA-F]{6})$/

/** 解析 6 位 hex 颜色；不支持的颜色返回 null（调用方按跳过计数）。 */
export function parseHexColor(value: string): Rgba | null {
  const match = HEX_PATTERN.exec(value.trim())
  if (!match) {
    return null
  }
  const hex = match[1]
  return {
    r: Number.parseInt(hex.slice(0, 2), 16),
    g: Number.parseInt(hex.slice(2, 4), 16),
    b: Number.parseInt(hex.slice(4, 6), 16),
    a: 1,
  }
}

/** 半透明前景叠加到不透明背景上，返回合成后的实色。 */
export function composite(foreground: Rgba, background: Rgb): Rgb {
  const alpha = Math.min(1, Math.max(0, foreground.a))
  return {
    r: Math.round(foreground.r * alpha + background.r * (1 - alpha)),
    g: Math.round(foreground.g * alpha + background.g * (1 - alpha)),
    b: Math.round(foreground.b * alpha + background.b * (1 - alpha)),
  }
}

function channelToLinear(channel: number): number {
  const value = channel / 255
  return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4
}

/** WCAG 2.x 相对亮度。 */
export function relativeLuminance(color: Rgb): number {
  return (
    0.2126 * channelToLinear(color.r) +
    0.7152 * channelToLinear(color.g) +
    0.0722 * channelToLinear(color.b)
  )
}

/** WCAG 2.x 对比度，范围 1–21。 */
export function contrastRatio(first: Rgb, second: Rgb): number {
  const firstLuminance = relativeLuminance(first)
  const secondLuminance = relativeLuminance(second)
  const lighter = Math.max(firstLuminance, secondLuminance)
  const darker = Math.min(firstLuminance, secondLuminance)
  return (lighter + 0.05) / (darker + 0.05)
}

export function formatRatio(ratio: number): string {
  return ratio.toFixed(2)
}
