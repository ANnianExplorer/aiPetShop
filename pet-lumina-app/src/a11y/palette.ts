import fs from 'node:fs'
import colors from 'tailwindcss/colors'
import type { Rgba } from './contrast'

export interface Palette {
  /** 颜色 token（如 `primary`、`red-600`）→ 6 位 hex */
  tokens: Map<string, string>
  /** `style.css` 里定义的玻璃背景类名 → 白色叠加强度（0–1） */
  glass: Map<string, number>
}

/**
 * 暗色主题：从 `style.css` 的 `.dark .*` 覆盖里解析出的第二套色板。
 * 与亮色共用同一份 token 名字，未覆盖的 token 继续用亮色值（Tailwind 工具类仍然生效）。
 */
export interface DarkPalette {
  /** `.dark .bg-*` 的 token → 6 位 hex（只对无透明度后缀的类名生效） */
  background: Map<string, string>
  /** `.dark .text-*` 的 token → 6 位 hex */
  text: Map<string, string>
  /** `.dark .bg-<name>/<alpha>` 的完整 rgba（带透明度类名的覆盖） */
  backgroundAlpha: Map<string, Rgba>
  /** `.dark .glass-*` 的完整 rgba（底色 45,49,46 + 各自 alpha） */
  glass: Map<string, Rgba>
  /** `.dark body` 的页面底色 */
  pageBackground: string
  /** `.dark input/textarea/select` 的背景色（特异性高于普通工具类） */
  inputBackground: string
  /** `.dark input/textarea/select` 的文字色 */
  inputText: string
  /** `.dark input::placeholder` / `textarea::placeholder` 的占位符色 */
  inputPlaceholder: string
}

const GLASS_BACKGROUNDS: Array<[string, number]> = [
  ['glass-panel', 0.55],
  ['glass-panel-deep', 0.7],
  ['glass-panel-heavy', 0.6],
  ['glass-card', 0.55],
  ['glass-input', 0.35],
]

const CUSTOM_COLOR_ENTRY = /["']?([a-zA-Z][\w-]*)["']?\s*:\s*"#([0-9a-fA-F]{6})"/g

function normalizeHex(value: string): string | null {
  const match = /^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/.exec(value)
  if (!match) {
    return null
  }
  const digits = match[1]
  const expanded = digits.length === 3 ? digits.split('').map((digit) => digit + digit).join('') : digits
  return `#${expanded.toLowerCase()}`
}

function flattenDefaultColors(): Map<string, string> {
  const flattened = new Map<string, string>()
  const source = colors as unknown as Record<string, string | Record<string, string>>
  for (const [name, value] of Object.entries(source)) {
    if (typeof value === 'string') {
      const hex = normalizeHex(value)
      if (hex) {
        flattened.set(name, hex)
      }
      continue
    }
    for (const [shade, shadeValue] of Object.entries(value)) {
      if (typeof shadeValue === 'string') {
        const hex = normalizeHex(shadeValue)
        if (hex) {
          flattened.set(`${name}-${shade}`, hex)
        }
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

interface CssDeclaration {
  property: string
  value: string
}

function parseDeclarations(block: string): CssDeclaration[] {
  return block
    .split(';')
    .map((declaration) => declaration.trim())
    .filter(Boolean)
    .flatMap((declaration) => {
      const colon = declaration.indexOf(':')
      if (colon === -1) {
        return []
      }
      return [{ property: declaration.slice(0, colon).trim(), value: declaration.slice(colon + 1).trim() }]
    })
}

function findHexColor(declarations: CssDeclaration[], property: string): string | null {
  const declaration = declarations.find((item) => item.property === property)
  if (!declaration) {
    return null
  }
  const match = /#[0-9a-fA-F]{6}/.exec(declaration.value)
  return match ? match[0].toLowerCase() : null
}

function findRgba(declarations: CssDeclaration[]): Rgba | null {
  const declaration = declarations.find(
    (item) => item.property === 'background' || item.property === 'background-color',
  )
  if (!declaration) {
    return null
  }
  const match = /rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([\d.]+)\s*)?\)/.exec(declaration.value)
  if (!match) {
    return null
  }
  return {
    r: Number.parseInt(match[1], 10),
    g: Number.parseInt(match[2], 10),
    b: Number.parseInt(match[3], 10),
    a: match[4] === undefined ? 1 : Number.parseFloat(match[4]),
  }
}

/**
 * 解析 `style.css` 里 `.dark .*` 的选择器，得到暗色主题色板。
 * 只认显式声明的颜色；缺失关键项直接抛错，避免 CSS 漂移后审计静默漏查。
 */
export function loadDarkPalette(stylePath: string): DarkPalette {
  const css = fs.readFileSync(stylePath, 'utf8').replace(/\/\*[\s\S]*?\*\//g, '')
  const background = new Map<string, string>()
  const text = new Map<string, string>()
  const backgroundAlpha = new Map<string, Rgba>()
  const glass = new Map<string, Rgba>()
  let pageBackground: string | null = null
  let inputBackground: string | null = null
  let inputText: string | null = null
  let inputPlaceholder: string | null = null

  const blockPattern = /\.dark\s+([^{}]+)\{([^{}]*)\}/g
  let block: RegExpExecArray | null
  while ((block = blockPattern.exec(css)) !== null) {
    const declarations = parseDeclarations(block[2])
    const selectors = block[1]
      .split(',')
      .map((selector) => selector.trim().replace(/^\.dark\s+/, ''))
      .filter(Boolean)

    for (const selector of selectors) {
      if (selector === 'body') {
        pageBackground = findHexColor(declarations, 'background-color') ?? pageBackground
        continue
      }
      // `.bg-white\/80` → `.bg-white/80`，与模板里的类名对齐。
      const normalized = selector.replace(/\\\//g, '/')
      const tokenMatch = /^\.(bg|text)-([\w-]+)(?:\/(\d{1,3}))?$/.exec(normalized)
      if (tokenMatch) {
        const kind = tokenMatch[1]
        const name = tokenMatch[2]
        const alphaSuffix = tokenMatch[3]
        if (kind === 'bg' && alphaSuffix) {
          const rgba = findRgba(declarations)
          if (rgba) {
            backgroundAlpha.set(`bg-${name}/${alphaSuffix}`, rgba)
          }
        } else {
          const hex = findHexColor(declarations, kind === 'bg' ? 'background-color' : 'color')
          if (hex) {
          const map = kind === 'bg' ? background : text
          map.set(name, hex)
          }
        }
        continue
      }
      const glassMatch = /^\.(glass-[\w-]+)$/.exec(selector)
      if (glassMatch) {
        const rgba = findRgba(declarations)
        if (rgba) {
          glass.set(glassMatch[1], rgba)
        }
        continue
      }
      if (selector === 'input' || selector === 'textarea' || selector === 'select') {
        inputBackground = findHexColor(declarations, 'background-color') ?? inputBackground
        inputText = findHexColor(declarations, 'color') ?? inputText
        continue
      }
      if (selector === 'input::placeholder' || selector === 'textarea::placeholder') {
        inputPlaceholder = findHexColor(declarations, 'color') ?? inputPlaceholder
      }
    }
  }

  if (background.size < 5 || text.size < 4) {
    throw new Error(
      `暗色色板只解析到 bg=${background.size} / text=${text.size} 个 token，疑似 style.css 结构变化`,
    )
  }
  if (glass.size < 4) {
    throw new Error(`暗色玻璃背景只解析到 ${glass.size} 个，疑似 style.css 结构变化`)
  }
  if (!pageBackground || !inputBackground || !inputText || !inputPlaceholder) {
    throw new Error('暗色主题缺少页面底色或输入控件颜色声明')
  }
  return {
    background,
    text,
    backgroundAlpha,
    glass,
    pageBackground,
    inputBackground,
    inputText,
    inputPlaceholder,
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
