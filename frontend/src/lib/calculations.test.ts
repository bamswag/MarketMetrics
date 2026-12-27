import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'
import { fetchForecast, fetchGrowthProjection } from './api'

const project = (signal?: AbortSignal) =>
  fetchGrowthProjection('fixture', { symbol: 'AAPL', years: 5, initialAmount: 1000 }, signal)

function busy() {
  return Response.json({ detail: 'Busy' }, { status: 429, headers: { 'Retry-After': '2' } })
}

describe('calculation capacity recovery', () => {
  const request = vi.fn()

  beforeEach(() => {
    vi.useFakeTimers()
    request.mockReset()
    vi.stubGlobal('fetch', request)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.useRealTimers()
  })

  test('retries a rejected projection once, with the original account and inputs', async () => {
    request.mockResolvedValueOnce(busy()).mockResolvedValueOnce(Response.json({ symbol: 'AAPL' }))
    const result = project()
    await vi.advanceTimersByTimeAsync(1999)
    expect(request).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(1)
    await expect(result).resolves.toMatchObject({ symbol: 'AAPL' })
    expect(request).toHaveBeenCalledTimes(2)
    expect(request.mock.calls[1]).toEqual(request.mock.calls[0])
  })

  test('stops after a second busy forecast and keeps guest requests anonymous', async () => {
    request.mockImplementation(async () => busy())
    const result = expect(fetchForecast(undefined, 'AAPL', 14)).rejects.toMatchObject({ status: 429 })
    await vi.advanceTimersByTimeAsync(5000)
    await result
    expect(request).toHaveBeenCalledTimes(2)
    expect(request.mock.calls[1][1].headers).not.toHaveProperty('Authorization')
  })

  test('cancelling during the wait prevents a stale projection from being saved', async () => {
    request.mockResolvedValueOnce(busy())
    const controller = new AbortController()
    const result = expect(project(controller.signal)).rejects.toMatchObject({ name: 'AbortError' })
    await vi.advanceTimersByTimeAsync(1)
    controller.abort()
    await vi.advanceTimersByTimeAsync(3000)
    await result
    expect(request).toHaveBeenCalledTimes(1)
  })

  test.each([400, 401, 500, 503])('does not replay HTTP %i', async (status) => {
    request.mockResolvedValueOnce(Response.json({ detail: 'Failed' }, { status }))
    await expect(project()).rejects.toMatchObject({ status })
    expect(request).toHaveBeenCalledTimes(1)
  })
})
