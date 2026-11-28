import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { auditSource, type AuditIssue, type AuditStats } from './contrast-audit'
import { composite, contrastRatio, parseHexColor, relativeLuminance } from './contrast'
import { countCustomTokens, loadPalette } from './palette'

const appRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..')
const configPath = path.join(appRoot, 'tailwind.config.js')
const palette = loadPalette(configPath)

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
