import { composite, contrastRatio, parseHexColor, type Rgb, type Rgba } from './contrast'
import type { DarkPalette, Palette } from './palette'

export type AuditMode = 'light' | 'dark'

export type AuditKind = 'text' | 'placeholder'

export interface AuditIssue {
  file: string
  line: number
  kind: AuditKind
  foreground: string
  background: string
  ratio: number
  threshold: number
  classes: string
}

export interface AuditStats {
  filesScanned: number
  elements: number
  pairsChecked: number
  skippedUnknownBackground: number
  dynamicClassAttrs: number
}

export interface AuditResult {
  issues: AuditIssue[]
  stats: AuditStats
}

export interface AuditOptions {
  /** 页面底色，默认取 Material 3 的 surface；暗色模式由 darkPalette 决定。 */
  pageBackground?: string
  /** 审计主题；暗色需要同时传入 `darkPalette`。 */
  mode?: AuditMode
  /** `loadDarkPalette()` 的解析结果，仅暗色模式使用。 */
  darkPalette?: DarkPalette
}

const DEFAULT_PAGE_BACKGROUND = '#f7faf5'

const VOID_TAGS = new Set([
  'area',
  'base',
  'br',
  'col',
  'embed',
  'hr',
  'img',
  'input',
  'link',
  'meta',
  'param',
  'source',
  'track',
  'wbr',
])

const IMAGE_BACKGROUND_TOKENS = new Set([
  'bg-cover',
  'bg-contain',
  'bg-center',
  'bg-top',
  'bg-bottom',
  'bg-left',
  'bg-right',
  'bg-repeat',
  'bg-no-repeat',
  'bg-fixed',
  'bg-local',
  'bg-scroll',
])

const ICON_CLASS = 'material-symbols-outlined'
const LARGE_TEXT_PATTERN = /^text-(?:2xl|3xl|4xl|5xl|6xl|7xl|8xl|9xl)$/

const NORMAL_TEXT_THRESHOLD = 4.5
const LARGE_TEXT_THRESHOLD = 3
const ICON_THRESHOLD = 3

interface Tag {
  name: string
  attrs: string
  start: number
  closing: boolean
  selfClosing: boolean
}

interface StackFrame {
  name: string
  background: Rgb | 'unknown'
  label: string
  ignore: boolean
}

interface ParsedUtility {
  variants: string[]
  utility: string
}

function scanTags(html: string): Tag[] {
  const tags: Tag[] = []
  let cursor = 0
  while (cursor < html.length) {
    const start = html.indexOf('<', cursor)
    if (start === -1) {
      break
    }
    if (html.startsWith('<!--', start)) {
      const commentEnd = html.indexOf('-->', start)
      cursor = commentEnd === -1 ? html.length : commentEnd + 3
      continue
    }
    const closing = html[start + 1] === '/'
    let index = start + (closing ? 2 : 1)
    const nameMatch = /^[a-zA-Z][\w.:-]*/.exec(html.slice(index))
    if (!nameMatch) {
      cursor = start + 1
      continue
    }
    const name = nameMatch[0].toLowerCase()
    index += nameMatch[0].length
    let quote: string | null = null
    let end = index
    for (; end < html.length; end += 1) {
      const character = html[end]
      if (quote) {
        if (character === quote) {
          quote = null
        }
        continue
      }
      if (character === '"' || character === "'") {
        quote = character
        continue
      }
      if (character === '>') {
        break
      }
    }
    const attrs = html.slice(index, end)
    tags.push({
      name,
      attrs,
      start,
      closing,
      selfClosing: /\/\s*$/.test(attrs),
    })
    cursor = end + 1
  }
  return tags
}

function hasAttribute(attrs: string, name: string): boolean {
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  return new RegExp(`(?:^|\\s)${escaped}(?=[\\s=/>]|$)`).test(attrs)
}

function getAttribute(attrs: string, name: string): string | null {
  const pattern = new RegExp(`(?:^|\\s)${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s*=\\s*"([^"]*)"`)
  const match = pattern.exec(attrs)
  if (match) {
    return match[1]
  }
  const singleQuoted = new RegExp(
    `(?:^|\\s)${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s*=\\s*'([^']*)'`,
  ).exec(attrs)
  return singleQuoted ? singleQuoted[1] : null
}

function parseUtility(token: string): ParsedUtility | null {
  if (token.includes('[') || token.includes(']') || token.includes('(') || token.includes(')')) {
    return null
  }
  const segments = token.split(':')
  const utility = segments.pop()
  if (!utility) {
    return null
  }
  return { variants: segments, utility }
}

function resolveColorToken(
  utility: string,
  palette: Palette,
  darkPalette?: DarkPalette,
): Rgba | null {
  const match = /^(text|bg)-(.+)$/.exec(utility)
  if (!match) {
    return null
  }
  let name = match[2]
  let alpha = 1
  const alphaMatch = /^(.+)\/(\d{1,3})$/.exec(name)
  if (alphaMatch) {
    name = alphaMatch[1]
    alpha = Math.min(1, Number.parseInt(alphaMatch[2], 10) / 100)
  }
  const darkHex =
    match[1] === 'bg' ? darkPalette?.background.get(name) : darkPalette?.text.get(name)
  const hex = darkHex ?? palette.tokens.get(name)
  if (!hex) {
    return null
  }
  const color = parseHexColor(hex)
  if (!color) {
    return null
  }
  return { ...color, a: color.a * alpha }
}

function createLineLocator(source: string): (index: number) => number {
  const newlines: number[] = []
  for (let index = 0; index < source.length; index += 1) {
    if (source[index] === '\n') {
      newlines.push(index)
    }
  }
  return (index: number) => {
    let low = 0
    let high = newlines.length
    while (low < high) {
      const middle = (low + high) >> 1
      if (newlines[middle] < index) {
        low = middle + 1
      } else {
        high = middle
      }
    }
    return low + 1
  }
}

interface TemplateSlice {
  body: string
  offset: number
}

function extractTemplate(source: string): TemplateSlice | null {
  const open = source.indexOf('<template>')
  if (open === -1) {
    return null
  }
  const close = source.lastIndexOf('</template>')
  if (close <= open) {
    return null
  }
  const offset = open + '<template>'.length
  return { body: source.slice(offset, close), offset }
}

function emptyStats(filesScanned: number): AuditStats {
  return {
    filesScanned,
    elements: 0,
    pairsChecked: 0,
    skippedUnknownBackground: 0,
    dynamicClassAttrs: 0,
  }
}

/** 审计单个 Vue SFC 源码，返回违规与统计。 */
export function auditSource(
  source: string,
  file: string,
  palette: Palette,
  options: AuditOptions = {},
): AuditResult {
  const mode = options.mode ?? 'light'
  const darkPalette = options.darkPalette
  if (mode === 'dark' && !darkPalette) {
    throw new Error('暗色审计需要传入 darkPalette')
  }
  const rootBackgroundValue =
    mode === 'dark' ? darkPalette!.pageBackground : (options.pageBackground ?? DEFAULT_PAGE_BACKGROUND)
  const pageBackground = parseHexColor(rootBackgroundValue)
  if (!pageBackground) {
    throw new Error(`无法解析页面底色：${rootBackgroundValue}`)
  }
  const stats = emptyStats(1)
  const template = extractTemplate(source)
  if (!template) {
    return { issues: [], stats }
  }

  const issues: AuditIssue[] = []
  const stack: StackFrame[] = [
    { name: '#root', background: pageBackground, label: rootBackgroundValue, ignore: false },
  ]
  const lineAt = createLineLocator(source)

  for (const tag of scanTags(template.body)) {
    if (tag.closing) {
      let matchIndex = stack.length - 1
      while (matchIndex > 0 && stack[matchIndex].name !== tag.name) {
        matchIndex -= 1
      }
      if (matchIndex > 0) {
        stack.length = matchIndex
      }
      continue
    }

    stats.elements += 1
    const parent = stack[stack.length - 1]
    const ignored = parent.ignore || hasAttribute(tag.attrs, 'data-contrast-ignore')
    const classes = getAttribute(tag.attrs, 'class') ?? ''
    const tokens = classes.split(/\s+/).filter(Boolean)
    const dynamicClass = getAttribute(tag.attrs, ':class')
    const hasDynamicBackground = dynamicClass !== null && /\bbg-[^\s'"]+/.test(dynamicClass)
    if (dynamicClass !== null) {
      stats.dynamicClassAttrs += 1
    }

    let background: Rgb | 'unknown' = parent.background
    let backgroundLabel = parent.label
    const inlineStyle = getAttribute(tag.attrs, 'style') ?? ''
    if (hasDynamicBackground || /background-image|background\s*:/.test(inlineStyle)) {
      background = 'unknown'
      backgroundLabel = '(动态/内联背景)'
    }

    const backgroundUtilities: Array<{ utility: string; dark: boolean }> = []
    for (const token of tokens) {
      const parsed = parseUtility(token)
      if (!parsed || !parsed.utility.startsWith('bg-')) {
        continue
      }
      if (parsed.variants.length === 0) {
        backgroundUtilities.push({ utility: parsed.utility, dark: false })
      } else if (mode === 'dark' && parsed.variants.length === 1 && parsed.variants[0] === 'dark') {
        backgroundUtilities.push({ utility: parsed.utility, dark: true })
      }
    }
    // 普通类先算、`dark:` 变体后算；`.dark .bg-*` 的 !important 会锁住前面的结果。
    backgroundUtilities.sort((first, second) => Number(first.dark) - Number(second.dark))

    let backgroundLocked = false
    for (const { utility, dark } of backgroundUtilities) {
      if (
        utility.startsWith('bg-gradient') ||
        utility.startsWith('bg-[url') ||
        IMAGE_BACKGROUND_TOKENS.has(utility)
      ) {
        background = 'unknown'
        backgroundLabel = utility
        break
      }
      if (parent.background === 'unknown') {
        background = 'unknown'
        continue
      }
      if (dark && backgroundLocked) {
        continue
      }
      const darkGlassColor = mode === 'dark' ? darkPalette!.glass.get(utility) : undefined
      if (darkGlassColor) {
        background = composite(darkGlassColor, parent.background)
        backgroundLabel = utility
        continue
      }
      const glassAlpha = palette.glass.get(utility)
      if (glassAlpha !== undefined) {
        // `.dark .glass-*` 没有对应规则时，暗色下仍是白色半透明。
        background = composite({ r: 255, g: 255, b: 255, a: glassAlpha }, parent.background)
        backgroundLabel = utility
        continue
      }
      // 关键差异：`.dark .bg-x`（!important）只匹配不带透明度后缀的类名；
      // `dark:bg-x` 在 Tailwind 构建期就固化成了浅色主题值，两者行为并不相同。
      const hasAlphaSuffix = /\/\d{1,3}$/.test(utility)
      if (mode === 'dark' && !dark && hasAlphaSuffix) {
        const darkAlphaColor = darkPalette!.backgroundAlpha.get(utility)
        if (darkAlphaColor) {
          background = composite(darkAlphaColor, parent.background)
          backgroundLabel = utility
          backgroundLocked = true
          continue
        }
      }
      if (mode === 'dark' && !dark && !hasAlphaSuffix && darkPalette!.background.has(utility.slice(3))) {
        backgroundLocked = true
      }
      const color = resolveColorToken(
        utility,
        palette,
        mode === 'dark' && !dark && !hasAlphaSuffix ? darkPalette : undefined,
      )
      if (color) {
        background = composite(color, parent.background)
        backgroundLabel = dark ? `dark:${utility}` : utility
      }
    }

    if (background === 'unknown' && parent.background !== 'unknown') {
      // 仍然要保留图片背景、渐变背景的跳过原因，供报告引用。
      backgroundLabel = backgroundLabel === parent.label ? '(未知背景)' : backgroundLabel
    }

    const isIcon = tokens.includes(ICON_CLASS)
    const isLargeText = tokens.some((token) => LARGE_TEXT_PATTERN.test(token))
    const threshold = isIcon ? ICON_THRESHOLD : isLargeText ? LARGE_TEXT_THRESHOLD : NORMAL_TEXT_THRESHOLD

    const isFormControl = tag.name === 'input' || tag.name === 'textarea' || tag.name === 'select'

    if (mode === 'dark' && isFormControl && !backgroundUtilities.some((entry) => entry.dark)) {
      // `.dark input` 的 (0,1,1) 特异性压过普通工具类，输入框实际底色不是父级。
      const inputBackground = parseHexColor(darkPalette!.inputBackground)
      if (inputBackground) {
        background = inputBackground
        backgroundLabel = '.dark input 背景'
      }
    }

    let baseText: Rgba | null = null
    let baseTextLabel = ''
    let baseTextLocked = false
    let darkText: Rgba | null = null
    let darkTextLabel = ''
    let basePlaceholder: Rgba | null = null
    let basePlaceholderLabel = ''
    let darkPlaceholder: Rgba | null = null
    let darkPlaceholderLabel = ''
    for (const token of tokens) {
      const parsed = parseUtility(token)
      if (!parsed || !parsed.utility.startsWith('text-')) {
        continue
      }
      const variants = parsed.variants
      if (variants.length === 0) {
        const name = parsed.utility.slice('text-'.length)
        baseTextLocked =
          mode === 'dark' && !/\/\d{1,3}$/.test(name) && darkPalette!.text.has(name)
        const color = resolveColorToken(
          parsed.utility,
          palette,
          mode === 'dark' ? darkPalette : undefined,
        )
        if (color) {
          baseText = color
          baseTextLabel = token
        }
      } else if (mode === 'dark' && variants.length === 1 && variants[0] === 'dark') {
        const color = resolveColorToken(parsed.utility, palette)
        if (color) {
          darkText = color
          darkTextLabel = token
        }
      } else if (variants.length === 1 && variants[0] === 'placeholder') {
        // `.dark` 没有覆盖 `placeholder:text-*` 工具类，构建产物仍是浅色 token。
        const color = resolveColorToken(parsed.utility, palette)
        if (color) {
          basePlaceholder = color
          basePlaceholderLabel = token
        }
      } else if (
        mode === 'dark' &&
        variants.length === 2 &&
        variants[0] === 'dark' &&
        variants[1] === 'placeholder'
      ) {
        const color = resolveColorToken(parsed.utility, palette)
        if (color) {
          darkPlaceholder = color
          darkPlaceholderLabel = token
        }
      }
    }

    const inputText = mode === 'dark' ? parseHexColor(darkPalette!.inputText) : null
    const inputPlaceholder = mode === 'dark' ? parseHexColor(darkPalette!.inputPlaceholder) : null
    const effectiveTextColor =
      mode === 'dark'
        ? darkText && !baseTextLocked
          ? darkText
          : isFormControl
            ? (baseTextLocked ? baseText : (inputText ?? baseText))
            : baseText
        : baseText
    const effectiveTextLabel =
      mode === 'dark'
        ? darkText && !baseTextLocked
          ? darkTextLabel
          : isFormControl
            ? (baseTextLocked ? baseTextLabel : inputText ? '.dark input 文字色' : baseTextLabel)
            : baseTextLabel
        : baseTextLabel

    const hasPlaceholderAttribute =
      getAttribute(tag.attrs, 'placeholder') !== null || getAttribute(tag.attrs, ':placeholder') !== null
    let effectivePlaceholderColor: Rgba | null = null
    let effectivePlaceholderLabel = ''
    if (mode === 'dark') {
      if (isFormControl) {
        if (hasPlaceholderAttribute) {
          effectivePlaceholderColor = darkPlaceholder ?? inputPlaceholder ?? basePlaceholder
          effectivePlaceholderLabel = darkPlaceholder
            ? darkPlaceholderLabel
            : inputPlaceholder
              ? '.dark input::placeholder 文字色'
              : basePlaceholderLabel
        }
      } else {
        effectivePlaceholderColor = darkPlaceholder ?? basePlaceholder
        effectivePlaceholderLabel = darkPlaceholder ? darkPlaceholderLabel : basePlaceholderLabel
      }
    } else {
      effectivePlaceholderColor = basePlaceholder
      effectivePlaceholderLabel = basePlaceholderLabel
    }

    const checks: Array<{ kind: AuditKind; color: Rgba; label: string }> = []
    if (!ignored) {
      if (effectiveTextColor) {
        checks.push({ kind: 'text', color: effectiveTextColor, label: effectiveTextLabel })
      }
      if (effectivePlaceholderColor) {
        checks.push({ kind: 'placeholder', color: effectivePlaceholderColor, label: effectivePlaceholderLabel })
      }
    }

    for (const check of checks) {
      if (background === 'unknown') {
        stats.skippedUnknownBackground += 1
        continue
      }
      const foreground = composite(check.color, background)
      const ratio = contrastRatio(foreground, background)
      stats.pairsChecked += 1
      if (ratio < threshold - 1e-9) {
        issues.push({
          file,
          line: lineAt(template.offset + tag.start),
          kind: check.kind,
          foreground: check.label,
          background: backgroundLabel,
          ratio: Number(ratio.toFixed(2)),
          threshold,
          classes: classes.length > 120 ? `${classes.slice(0, 117)}...` : classes,
        })
      }
    }

    if (!tag.selfClosing && !VOID_TAGS.has(tag.name)) {
      stack.push({ name: tag.name, background, label: backgroundLabel, ignore: ignored })
    }
  }

  issues.sort((first, second) => first.line - second.line || first.foreground.localeCompare(second.foreground))
  return { issues, stats }
}
