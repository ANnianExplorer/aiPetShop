import { composite, contrastRatio, parseHexColor, type Rgb, type Rgba } from './contrast'
import type { Palette } from './palette'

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
  /** 页面底色，默认取 Material 3 的 surface。 */
  pageBackground?: string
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

function resolveColorToken(utility: string, palette: Palette): Rgba | null {
  const match = /^(?:text|bg)-(.+)$/.exec(utility)
  if (!match) {
    return null
  }
  let name = match[1]
  let alpha = 1
  const alphaMatch = /^(.+)\/(\d{1,3})$/.exec(name)
  if (alphaMatch) {
    name = alphaMatch[1]
    alpha = Math.min(1, Number.parseInt(alphaMatch[2], 10) / 100)
  }
  const hex = palette.tokens.get(name)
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
  const pageBackground = parseHexColor(options.pageBackground ?? DEFAULT_PAGE_BACKGROUND)
  if (!pageBackground) {
    throw new Error(`无法解析页面底色：${options.pageBackground}`)
  }
  const stats = emptyStats(1)
  const template = extractTemplate(source)
  if (!template) {
    return { issues: [], stats }
  }

  const issues: AuditIssue[] = []
  const stack: StackFrame[] = [
    { name: '#root', background: pageBackground, label: options.pageBackground ?? DEFAULT_PAGE_BACKGROUND },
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

    for (const token of tokens) {
      const parsed = parseUtility(token)
      if (!parsed || parsed.variants.length > 0 || !parsed.utility.startsWith('bg-')) {
        continue
      }
      const utility = parsed.utility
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
      const glassAlpha = palette.glass.get(utility)
      if (glassAlpha !== undefined) {
        background = composite({ r: 255, g: 255, b: 255, a: glassAlpha }, parent.background)
        backgroundLabel = utility
        continue
      }
      const color = resolveColorToken(utility, palette)
      if (color) {
        background = composite(color, parent.background)
        backgroundLabel = utility
      }
    }

    if (background === 'unknown' && parent.background !== 'unknown') {
      // 仍然要保留图片背景、渐变背景的跳过原因，供报告引用。
      backgroundLabel = backgroundLabel === parent.label ? '(未知背景)' : backgroundLabel
    }

    const isIcon = tokens.includes(ICON_CLASS)
    const isLargeText = tokens.some((token) => LARGE_TEXT_PATTERN.test(token))
    const threshold = isIcon ? ICON_THRESHOLD : isLargeText ? LARGE_TEXT_THRESHOLD : NORMAL_TEXT_THRESHOLD

    for (const token of tokens) {
      const parsed = parseUtility(token)
      if (!parsed) {
        continue
      }
      let kind: AuditKind | null = null
      if (parsed.variants.length === 0 && parsed.utility.startsWith('placeholder:text-')) {
        kind = 'placeholder'
      } else if (
        parsed.variants.length === 1 &&
        parsed.variants[0] === 'placeholder' &&
        parsed.utility.startsWith('text-')
      ) {
        kind = 'placeholder'
      } else if (parsed.variants.length === 0 && parsed.utility.startsWith('text-')) {
        kind = 'text'
      }
      if (!kind) {
        continue
      }
      const color = resolveColorToken(parsed.utility, palette)
      if (!color) {
        continue
      }
      if (background === 'unknown') {
        stats.skippedUnknownBackground += 1
        continue
      }
      const foreground = composite(color, background)
      const ratio = contrastRatio(foreground, background)
      stats.pairsChecked += 1
      if (ratio < threshold - 1e-9) {
        issues.push({
          file,
          line: lineAt(template.offset + tag.start),
          kind,
          foreground: token,
          background: backgroundLabel,
          ratio: Number(ratio.toFixed(2)),
          threshold,
          classes: classes.length > 120 ? `${classes.slice(0, 117)}...` : classes,
        })
      }
    }

    if (!tag.selfClosing && !VOID_TAGS.has(tag.name)) {
      stack.push({ name: tag.name, background, label: backgroundLabel })
    }
  }

  issues.sort((first, second) => first.line - second.line || first.foreground.localeCompare(second.foreground))
  return { issues, stats }
}
