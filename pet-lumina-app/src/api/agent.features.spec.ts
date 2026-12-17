import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { AgentRequestError, fetchFeatures } from './agent'

function mockResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
    headers: { get: () => null },
  } as unknown as Response
}

const fetchMock = vi.fn<typeof fetch>()

beforeEach(() => {
  localStorage.clear()
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('fetchFeatures（GET /agent/features）', () => {
  it('拼接编码后的上下文参数，携带 satoken，并丢弃非布尔值', async () => {
    localStorage.setItem('satoken', 'tok-feature')
    fetchMock.mockResolvedValue(
      mockResponse({
        flags: { 'app.memory_entry': true, 'other.flag': false, bad: 'yes', numeric: 1 },
        source: 'file',
      }),
    )

    const result = await fetchFeatures({ channel: 'app', region: 'zh-cn', device: 'mobile' })

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(String(url)).toMatch(/\/agent\/features\?channel=app&region=zh-cn&device=mobile$/)
    expect(init?.headers).toEqual({ Accept: 'application/json', satoken: 'tok-feature' })
    expect(result).toEqual({
      flags: { 'app.memory_entry': true, 'other.flag': false },
      source: 'file',
    })
  })

  it('无上下文时不带查询串；source 缺失按 unknown 处理', async () => {
    fetchMock.mockResolvedValue(mockResponse({ flags: {} }))

    const result = await fetchFeatures()

    const [url, init] = fetchMock.mock.calls[0]
    expect(String(url)).toMatch(/\/agent\/features$/)
    expect(init?.headers).toEqual({ Accept: 'application/json' })
    expect(result).toEqual({ flags: {}, source: 'unknown' })
  })

  it('HTTP 错误抛带后端 code/message 的 AgentRequestError', async () => {
    fetchMock.mockResolvedValue(
      mockResponse({ code: 'unauthorized', message: '请先登录' }, 401),
    )

    await expect(fetchFeatures()).rejects.toMatchObject({
      name: 'AgentRequestError',
      code: 'unauthorized',
      message: '请先登录',
    })
  })

  it('响应体不是对象或 flags 非对象时按 invalid_response 拒绝', async () => {
    const invalidPayloads = [null, 'oops', [], { flags: null }, { flags: [] }, { flags: 'all' }]
    for (const payload of invalidPayloads) {
      fetchMock.mockResolvedValueOnce(mockResponse(payload))
      const error = await fetchFeatures().catch((reason: unknown) => reason)
      expect(error).toBeInstanceOf(AgentRequestError)
      expect(error).toMatchObject({ code: 'invalid_response' })
    }
  })
})
