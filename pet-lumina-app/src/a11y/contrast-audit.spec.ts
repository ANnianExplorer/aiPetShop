import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { auditSource, type AuditIssue, type AuditStats } from './contrast-audit'
import { composite, contrastRatio, parseHexColor, relativeLuminance } from './contrast'
import { countCustomTokens, loadDarkPalette, loadPalette } from './palette'

const appRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..')
const configPath = path.join(appRoot, 'tailwind.config.js')
const stylePath = path.join(appRoot, 'src/style.css')
const palette = loadPalette(configPath)
const darkPalette = loadDarkPalette(stylePath)

function walkVueFiles(directory: string): string[] {
  const entries = fs.readdirSync(directory, { withFileTypes: true })
  return entries.flatMap((entry) => {
    const absolute = path.join(directory, entry.name)
    if (entry.isDirectory()) {
      return walkVueFiles(absolute)
    }
    return entry.name.endsWith('.vue') ? [absolute] : []
  })
}

function relativeToApp(file: string): string {
  return path.relative(appRoot, file).replaceAll('\\', '/')
}

function formatIssue(issue: AuditIssue): string {
  return `${relativeToApp(issue.file)}:${issue.line} ${issue.kind} ${issue.foreground} on ${issue.background} = ${issue.ratio} (< ${issue.threshold})`
}

function emptyStats(): AuditStats {
  return {
    filesScanned: 0,
    elements: 0,
    pairsChecked: 0,
    skippedUnknownBackground: 0,
    dynamicClassAttrs: 0,
  }
}

describe('对比度公式（WCAG 2.x）', () => {
  it('黑白对比度为 21，同色为 1', () => {
    const black = parseHexColor('#000000')
    const white = parseHexColor('#ffffff')
    expect(black).not.toBeNull()
    expect(white).not.toBeNull()
    expect(contrastRatio(black!, white!)).toBeCloseTo(21, 5)
    expect(contrastRatio(white!, white!)).toBeCloseTo(1, 5)
  })

  it('相对亮度符合 WCAG 系数', () => {
    expect(relativeLuminance({ r: 0, g: 0, b: 0 })).toBe(0)
    expect(relativeLuminance({ r: 255, g: 255, b: 255 })).toBeCloseTo(1, 5)
  })

  it('半透明前景按 alpha 合成到背景后再算比值', () => {
    const white = parseHexColor('#ffffff')!
    const surface = parseHexColor('#f7faf5')!
    const blended = composite({ ...white, a: 0.4 }, surface)
    expect(blended).toEqual({ r: 250, g: 252, b: 249 })
  })
})

describe('色板来源', () => {
  it('tailwind.config.js 的自定义 token 不会静默漏读', () => {
    expect(countCustomTokens(configPath)).toBeGreaterThanOrEqual(40)
    expect(palette.tokens.get('surface')).toBe('#f7faf5')
    expect(palette.tokens.get('primary')).toBe('#4b6455')
    expect(palette.tokens.get('error-container')).toBe('#ffdad6')
  })

  it('tailwind 默认色兜底可用', () => {
    expect(palette.tokens.get('red-600')).toBe('#dc2626')
    expect(palette.tokens.get('amber-800')).toBe('#92400e')
  })
})

describe('扫描器行为', () => {
  it('按标签栈继承背景，并跳过未知背景', () => {
    const inherited = auditSource(
      `<template>
  <div class="bg-primary p-4"><span class="text-white">ok</span></div>
</template>`,
      'fixture.vue',
      palette,
    )
    expect(inherited.issues).toEqual([])

    const failing = auditSource(
      `<template>
  <div class="bg-primary p-4"><span class="text-primary">bad</span></div>
</template>`,
      'fixture.vue',
      palette,
    )
    expect(failing.issues).toHaveLength(1)
    expect(failing.issues[0].line).toBe(2)
    expect(failing.issues[0].foreground).toBe('text-primary')

    const gradient = auditSource(
      `<template>
  <div class="bg-gradient-to-r from-primary to-secondary"><span class="text-primary">skip</span></div>
</template>`,
      'fixture.vue',
      palette,
    )
    expect(gradient.issues).toEqual([])
    expect(gradient.stats.skippedUnknownBackground).toBe(1)
  })

  it('跨行 class 属性也能给出准确行号', () => {
    const result = auditSource(
      `<template>
  <div
    class="bg-primary-container
      text-primary"
  >bad</div>
</template>`,
      'fixture.vue',
      palette,
    )
    expect(result.issues).toHaveLength(1)
    expect(result.issues[0].line).toBe(2)
    expect(result.issues[0].ratio).toBeCloseTo(2.37, 1)
  })

  it('data-contrast-ignore 跳过媒体叠层及其子树', () => {
    const result = auditSource(
      `<template><div data-contrast-ignore><span class="text-white">媒体标题</span></div><span class="text-white">普通白字</span></template>`,
      'fixture.vue',
      palette,
    )
    expect(result.issues).toHaveLength(1)
    expect(result.issues[0].classes).toBe('text-white')
  })

  it('占位符按 placeholder: 变体单独配对', () => {
    const result = auditSource(
      `<template>
  <input class="bg-white/40 placeholder:text-outline/50" />
</template>`,
      'fixture.vue',
      palette,
    )
    expect(result.issues).toHaveLength(1)
    expect(result.issues[0].kind).toBe('placeholder')
    expect(result.issues[0].foreground).toBe('placeholder:text-outline/50')
  })
})

describe('暗色色板来源', () => {
  it('style.css 的 .dark 覆盖被解析成背景/文字两套 token', () => {
    expect(darkPalette.pageBackground).toBe('#191c1a')
    expect(darkPalette.inputBackground).toBe('#2d312e')
    expect(darkPalette.inputText).toBe('#e0e3df')
    expect(darkPalette.background.get('surface-container')).toBe('#2d312e')
    expect(darkPalette.background.get('white')).toBe('#252925')
    expect(darkPalette.text.get('on-surface')).toBe('#e0e3df')
    expect(darkPalette.text.get('primary')).toBe('#89a392')
    expect(darkPalette.backgroundAlpha.get('bg-white/80')?.a).toBeCloseTo(0.8, 5)
    expect(darkPalette.glass.get('glass-card')?.a).toBeCloseTo(0.7, 5)
    expect(darkPalette.background.size + darkPalette.text.size).toBeGreaterThanOrEqual(12)
  })
})

describe('暗色模式扫描', () => {
  const dark = (source: string) =>
    auditSource(source, 'fixture.vue', palette, { mode: 'dark', darkPalette })

  it('带透明度的 bg-white/80 有专用暗色覆盖后可以配对', () => {
    const result = dark(`<template><div class="bg-white/80 text-on-surface">ok</div></template>`)
    expect(result.issues).toEqual([])
  })

  it('没有暗色覆盖的透明度浅色底会保持浅色', () => {
    const result = dark(`<template><div class="bg-white/90 text-on-surface">bad</div></template>`)
    expect(result.issues).toHaveLength(1)
    expect(result.issues[0].background).toBe('bg-white/90')
  })

  it('不带透明度的 bg 在暗色下走 .dark 覆盖', () => {
    const result = dark(`<template><div class="bg-surface-container text-on-surface">ok</div></template>`)
    expect(result.issues).toEqual([])
  })

  it('dark:bg-* 是构建期固化的浅色值', () => {
    const result = dark(
      `<template><div class="dark:bg-surface-container/80 text-on-surface">bad</div></template>`,
    )
    expect(result.issues).toHaveLength(1)
    expect(result.issues[0].background).toBe('dark:bg-surface-container/80')
  })

  it('输入框在暗色下使用 .dark input 的底色与文字色', () => {
    const result = dark(`<template><input class="bg-white text-on-surface" /></template>`)
    expect(result.issues).toEqual([])
  })

  it('输入框占位符在暗色下使用专用占位符色，而不是浅色工具类', () => {
    const result = dark(
      `<template><input class="bg-white text-on-surface placeholder:text-on-surface-variant" placeholder="hi" /></template>`,
    )
    expect(result.issues).toEqual([])
  })
})

describe('全站模板亮色对比度', () => {
  it('所有 .vue 模板的静态文字/占位符配对照 WCAG AA', () => {
    const files = walkVueFiles(path.join(appRoot, 'src'))
    const stats = emptyStats()
    const issues: AuditIssue[] = []
    for (const file of files) {
      const source = fs.readFileSync(file, 'utf8')
      const result = auditSource(source, file, palette)
      stats.filesScanned += 1
      stats.elements += result.stats.elements
      stats.pairsChecked += result.stats.pairsChecked
      stats.skippedUnknownBackground += result.stats.skippedUnknownBackground
      stats.dynamicClassAttrs += result.stats.dynamicClassAttrs
      issues.push(...result.issues)
    }
    // 统计写进测试输出，报告直接引用这里的真实数字。
    console.log(
      `[contrast-audit] files=${stats.filesScanned} elements=${stats.elements} pairs=${stats.pairsChecked} skipped=${stats.skippedUnknownBackground} dynamicClass=${stats.dynamicClassAttrs} violations=${issues.length}`,
    )
    expect(stats.filesScanned).toBeGreaterThanOrEqual(50)
    expect(stats.pairsChecked).toBeGreaterThanOrEqual(200)
    expect(issues, issues.map(formatIssue).join('\n')).toEqual([])
  })
})

describe('全站模板暗色对比度', () => {
  it('所有 .vue 模板在暗色主题下的静态文字/占位符配对照 WCAG AA', () => {
    const files = walkVueFiles(path.join(appRoot, 'src'))
    const stats = emptyStats()
    const issues: AuditIssue[] = []
    for (const file of files) {
      const source = fs.readFileSync(file, 'utf8')
      const result = auditSource(source, file, palette, { mode: 'dark', darkPalette })
      stats.filesScanned += 1
      stats.elements += result.stats.elements
      stats.pairsChecked += result.stats.pairsChecked
      stats.skippedUnknownBackground += result.stats.skippedUnknownBackground
      stats.dynamicClassAttrs += result.stats.dynamicClassAttrs
      issues.push(...result.issues)
    }
    console.log(
      `[contrast-audit:dark] files=${stats.filesScanned} elements=${stats.elements} pairs=${stats.pairsChecked} skipped=${stats.skippedUnknownBackground} dynamicClass=${stats.dynamicClassAttrs} violations=${issues.length}`,
    )
    const grouped = new Map<string, number>()
    for (const issue of issues) {
      const key = `${issue.foreground} on ${issue.background}`
      grouped.set(key, (grouped.get(key) ?? 0) + 1)
    }
    console.log(
      `[contrast-audit:dark:top] ${[...grouped.entries()]
        .sort((first, second) => second[1] - first[1])
        .slice(0, 20)
        .map(([key, count]) => `${count}× ${key}`)
        .join(' | ')}`,
    )
    expect(stats.filesScanned).toBeGreaterThanOrEqual(50)
    expect(stats.pairsChecked).toBeGreaterThanOrEqual(150)
    expect(issues, issues.map(formatIssue).join('\n')).toEqual([])
  })
})
