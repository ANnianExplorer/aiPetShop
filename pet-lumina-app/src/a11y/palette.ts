import fs from 'node:fs'
import colors from 'tailwindcss/colors'

export interface Palette {
  /** 颜色 token（如 `primary`、`red-600`）→ 6 位 hex */
  tokens: Map<string, string>
  /** `style.css` 里定义的玻璃背景类名 → 白色叠加强度（0–1） */
  glass: Map<string, number>
}

const GLASS_BACKGROUNDS: Array<[string, number]> = [
  ['glass-panel', 0.55],
  ['glass-panel-deep', 0.7],
  ['glass-panel-heavy', 0.6],
  ['glass-card', 0.55],
  ['glass-input', 0.35],
]

const CUSTOM_COLOR_ENTRY = /["']?([a-zA-Z][\w-]*)["']?\s*:\s*"#([0-9a-fA-F]{6})"/g

function flattenDefaultColors(): Map<string, string> {
  const flattened = new Map<string, string>()
  const source = colors as unknown as Record<string, string | Record<string, string>>
  for (const [name, value] of Object.entries(source)) {
    if (typeof value === 'string') {
      if (/^#[0-9a-fA-F]{6}$/.test(value)) {
        flattened.set(name, value)
      }
      continue
    }
    for (const [shade, shadeValue] of Object.entries(value)) {
      if (typeof shadeValue === 'string' && /^#[0-9a-fA-F]{6}$/.test(shadeValue)) {
        flattened.set(`${name}-${shade}`, shadeValue)
      }
    }
  }
  return flattened
}

/**
 * 读取 `tailwind.config.js` 里的自定义色板，并把 tailwind 默认色作为兜底。
 * 配置文件是 ESM + JSDoc 的纯 JS，这里用正则提取 `name: "#rrggbb"`；
 * 调用方需要对 key 数量做下限断言，避免配置写法变化后静默漏读。
 */
export function loadPalette(configPath: string): Palette {
  const tokens = flattenDefaultColors()
  const text = fs.readFileSync(configPath, 'utf8')
  CUSTOM_COLOR_ENTRY.lastIndex = 0
  let match: RegExpExecArray | null
  let customCount = 0
  while ((match = CUSTOM_COLOR_ENTRY.exec(text)) !== null) {
    tokens.set(match[1], `#${match[2].toLowerCase()}`)
    customCount += 1
  }
  if (customCount === 0) {
    throw new Error(`未从 ${configPath} 提取到任何自定义颜色 token`)
  }
  return {
    tokens,
    glass: new Map(GLASS_BACKGROUNDS),
  }
}

export function countCustomTokens(configPath: string): number {
  const text = fs.readFileSync(configPath, 'utf8')
  CUSTOM_COLOR_ENTRY.lastIndex = 0
  const names = new Set<string>()
  let match: RegExpExecArray | null
  while ((match = CUSTOM_COLOR_ENTRY.exec(text)) !== null) {
    names.add(match[1])
  }
  return names.size
}
