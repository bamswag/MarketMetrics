import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright'
import { createServer } from 'vite'
import { installFixtures } from './fixtures.mjs'

let server, browser, origin
before(async () => {
  process.env.VITE_API_BASE_URL = 'http://127.0.0.1:8000'
  server = await createServer({
    server: { host: '127.0.0.1', port: 5173, strictPort: false, hmr: false },
    logLevel: 'error',
  })
  await server.listen()
  origin = server.resolvedUrls.local[0].replace(/\/$/, '')
  browser = await chromium.launch({ executablePath: process.env.BROWSER_EXECUTABLE })
})
after(async () => {
  await browser?.close()
  await server?.close()
})

async function open(t, width, theme) {
  const context = await browser.newContext({
    locale: 'en-US',
    viewport: { width, height: 844 }, reducedMotion: 'reduce', serviceWorkers: 'block',
    hasTouch: width < 600, isMobile: width < 600,
  })
  t.after(() => context.close())
  const fixture = await installFixtures(context, origin)
  const page = await context.newPage()
  page.setDefaultTimeout(10000)
  page.on('pageerror', error => fixture.errors.push(error.message))
  page.on('console', message => {
    if (message.type() !== 'error') return
    if (fixture.featured.fail && message.text().includes('502') && message.location().url.includes('/movers/featured')) return
    // Chromium logs the two deliberately injected capacity rejections.
    if (message.text().includes('429') && fixture.failures.has(new URL(message.location().url).pathname)) return
    fixture.errors.push(message.text())
  })
  t.after(() => assert.deepEqual([...new Set(fixture.errors)], []))
  await page.addInitScript(backgroundTheme => {
    if (!localStorage.getItem('marketmetrics.marketPreferences')) {
      localStorage.setItem('marketmetrics.marketPreferences', JSON.stringify({ backgroundTheme }))
    }
  }, theme)
  return { page, ...fixture }
}

async function checkLayout(page, theme) {
  await page.evaluate(() => document.fonts.ready)
  const issues = await page.evaluate(expected => {
    const problems = []
    const root = document.documentElement
    if (root.dataset.backgroundTheme !== expected) problems.push('Incorrect theme')
    if (root.scrollWidth > root.clientWidth + 1) problems.push('Horizontal overflow')
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
    const boxes = []
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const el = node.parentElement
      if (!node.data.trim() || el.closest('style,script,.sr-only,.visually-hidden,svg title,.recharts-tooltip-wrapper')) continue
      if (!el.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue
      const range = document.createRange()
      range.selectNodeContents(node)
      for (const rect of range.getClientRects()) {
        if (rect.width > 2 && rect.height > 2 && rect.right > 0 && rect.left < innerWidth) {
          boxes.push({ rect, node })
        }
      }
    }
    boxes.sort((a, b) => a.rect.top - b.rect.top)
    for (const [i, { rect: a, node }] of boxes.entries()) {
      for (let j = i + 1; j < boxes.length && boxes[j].rect.top < a.bottom - 3; j++) {
        const { rect: b, node: other } = boxes[j]
        if (node.parentElement === other.parentElement || Math.min(a.right, b.right) - Math.max(a.left, b.left) <= 3) continue
        if (Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 3) {
          problems.push(node.data.trim() + ' overlaps ' + other.data.trim())
        }
      }
    }
    return problems
  }, theme)
  assert.deepEqual(issues, [], page.url() + ' ' + issues.join(', '))
}

const button = (page, name) => page.getByRole('button', { name, exact: true })
const link = (page, name) => page.getByRole('link', { name, exact: true })
const heading = (page, name) => page.getByRole('heading', { name }).waitFor()

async function login(page, name) {
  await page.getByLabel('Email address').fill(name + '@example.test')
  await page.getByPlaceholder('Enter your password').fill('SyntheticPassword123!')
  await page.keyboard.press('Enter')
  await button(page, 'Log out').waitFor()
  assert.equal(await page.evaluate(() => localStorage.getItem('marketmetrics.token')), name)
  await page.goto(origin + '/simulation-history')
}

for (const width of [320, 1440]) {
  for (const theme of ['dark', 'light']) {
    test('guest navigation and calculations ' + width + ' ' + theme, async t => {
      const { page, calls } = await open(t, width, theme)
      await page.goto(origin + '/')
      await page.getByText('LONGSYMBOL', { exact: true }).first().waitFor()
      await checkLayout(page, theme)
      const search = page.getByRole('textbox', { name: 'Search instruments' })
      await search.fill('Apple')
      const suggestion = page.getByRole('button', { name: /Apple Inc/ })
      await suggestion.waitFor()
      await search.press('Escape')
      assert.equal(await search.evaluate(el => el === document.activeElement), true)
      await suggestion.waitFor({ state: 'hidden' })
      await search.fill('AAPL')
      await suggestion.waitFor()
      await search.press('ArrowDown')
      await search.press('Tab')
      assert.equal(await suggestion.evaluate(el => el === document.activeElement), true)
      await page.keyboard.press('Enter')
      await heading(page, 'Price History')
      await button(page, '1M').click()
      await page.getByText('over 1M', { exact: true }).waitFor()
      await checkLayout(page, theme)
      await link(page, 'Run forecast').click()
      await heading(page, /day outlook/)
      await page.getByText(/Guest forecast/).waitFor()
      await checkLayout(page, theme)
      const beforeSimulation = await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))
      await link(page, 'Simulate').click()
      await heading(page, /Portfolio growth/)
      await page.getByText(/Guest simulation/).waitFor()
      await checkLayout(page, theme)
      const storage = await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))
      assert.equal(storage, beforeSimulation)
      assert.doesNotMatch(storage, /predictedClose|monteCarlo|simulationId|marketmetrics.token/)
      const beforeReload = calls.length
      await page.reload()
      await heading(page, /Portfolio growth/)
      assert.ok(calls.slice(beforeReload).some(call => call.path === '/project/long-term'))
      assert.ok(calls.every(call => !call.user && call.path !== '/simulate/history'))
      await page.goto(origin + '/simulation-history')
      await heading(page, 'Sign in to continue')
      await checkLayout(page, theme)
    })
  }
}

test('four-session holiday chart draws a line and follows the selected filters', async t => {
  const { page, calls, featured } = await open(t, 390, 'dark')
  featured.chartableOnly = true
  await page.goto(origin + '/')
  const card = page.locator('.featured-mover-shell')
  await card.getByText(/AAPL week chart/).waitFor({ state: 'attached' })
  await card.getByText('Top gainer this week', { exact: true }).waitFor()
  await card.getByText('Ranked among movers with usable chart history.').waitFor()
  await checkLayout(page, 'dark')
  const line = card.locator('path.recharts-area-curve')
  await line.waitFor()
  assert.ok(await line.evaluate(el => el.getTotalLength() > 0))
  assert.match(await card.locator('.hero-gainer-chart .sr-only').textContent(), /First .*150.*latest .*159/)
  await page.getByLabel('Featured mover direction').selectOption('loser')
  await card.getByText(/MSFT week chart/).waitFor({ state: 'attached' })
  await page.getByLabel('Featured mover asset type').selectOption('stocks')
  await page.getByLabel('Featured mover time range').selectOption('month')
  await card.getByText(/MSFT month chart/).waitFor({ state: 'attached' })
  assert.ok(calls.some(call => call.featured?.period === 'month' &&
    call.featured.direction === 'loser' && call.featured.asset === 'stocks'))
})

test('empty weekly selection recovers when switching to a populated period', async t => {
  const { page, featured } = await open(t, 1440, 'light')
  featured.emptyWeek = true
  await page.goto(origin + '/')
  const card = page.locator('.featured-mover-shell')
  await card.getByText(/No featured mover/).waitFor()
  assert.equal(await card.locator('svg.recharts-surface').count(), 0)
  await page.getByLabel('Featured mover time range').selectOption('month')
  await card.getByText(/AAPL month chart/).waitFor({ state: 'attached' })
  await card.locator('path.recharts-area-curve').waitFor()
  assert.equal(await card.getByText(/No featured mover/).count(), 0)
})

for (const width of [320, 1440]) {
  test('homepage mover retry and partial data at ' + width, async t => {
    const { page, featured, daily, calls } = await open(t, width, 'dark')
    featured.emptyWeek = true
    daily.partial = true
    await page.goto(origin + '/')
    const card = page.locator('.featured-mover-shell')
    const board = page.locator('.daily-movers-section')
    await card.getByText(/No featured mover/).waitFor()
    await board.getByText(/Partial data/).waitFor()
    const controls = card.locator('select')
    assert.equal(await controls.count(), 3)
    const rows = await controls.evaluateAll(elements => new Set(elements.map(el => el.offsetTop)).size)
    assert.equal(rows, 1)
    await checkLayout(page, 'dark')
    featured.emptyWeek = false
    featured.partial = true
    await button(card, 'Retry featured mover').click()
    await card.getByText(/Partial data/).waitFor()
    await card.getByText('Best available gainer').waitFor()
    await card.locator('path.recharts-area-curve').waitFor()
    featured.partial = false
    await button(card, 'Retry featured mover').click()
    await card.getByText(/Partial data/).waitFor({ state: 'hidden' })
    await card.locator('path.recharts-area-curve').waitFor()
    assert.equal(calls.filter(call => call.featured).length, 3)
    daily.partial = false
    await button(board, 'Retry daily movers').click()
    await board.getByText(/Partial data/).waitFor({ state: 'hidden' })
    assert.equal(calls.filter(call => call.path === '/movers/').length, 2)
    await link(board, 'View all gainers').click()
    await page.getByRole('tab', { name: 'Crypto' }).click()
    await page.locator('.mover-card-symbol').first().waitFor()
    assert.deepEqual(await page.locator('.mover-card-symbol').allInnerTexts(), ['BTC/USD', 'ETH/USD', 'AVAX/USD'])
  })
}

test('featured failure is distinct from empty and recovers without changing filters', async t => {
  const { page, featured } = await open(t, 390, 'light')
  featured.fail = true
  await page.goto(origin + '/')
  const card = page.locator('.featured-mover-shell')
  await card.getByText('Market data unavailable').waitFor()
  assert.equal(await card.getByText(/No featured mover/).count(), 0)
  featured.fail = false
  await button(card, 'Retry featured mover').click()
  await card.getByText(/AAPL week chart/).waitFor({ state: 'attached' })
})

test('exact search opens the matching chart rather than a fuzzy alternative', async t => {
  const { page } = await open(t, 390, 'light')
  await page.goto(origin + '/search-results/AAPL')
  const top = page.locator('.top-result-card')
  await top.getByRole('link', { name: /AAPL/ }).click()
  await page.waitForURL('**/instrument/AAPL')
  await page.getByText(/Latest close.*159.*chart high.*159.*chart low.*100/).waitFor({ state: 'attached' })
  const line = page.locator('.instrument-chart-frame path.recharts-area-curve')
  await line.waitFor()
  assert.ok(await line.evaluate(el => el.getTotalLength() > 0))
})

test('an empty search does not show a stale result', async t => {
  const { page } = await open(t, 320, 'dark')
  await page.goto(origin + '/search-results/ZZZZZZZZ')
  await page.getByText(/No results for "ZZZZZZZZ"/).waitFor()
  assert.equal(await page.locator('.top-result-card').count(), 0)
})

for (const user of [undefined, 'alice']) {
  test('median and profit threshold for ' + (user ?? 'guest'), async t => {
    const { page, simulation } = await open(t, user ? 1440 : 320, 'dark')
    if (user) {
      await page.goto(origin + '/login')
      await login(page, user)
    }
    const check = async (median, percent, invested) => {
      await heading(page, /Portfolio growth/)
      const summary = page.locator('.projection-summary-sentence')
      assert.equal(await summary.innerText(),
        `The median ending value after 10 years is ${median}. In ${percent} of simulations, the portfolio finished above the ${invested} invested.`)
      const cards = await page.locator('.projection-summary-card').allInnerTexts()
      assert.match(cards[0], /Median ending value/)
      assert.ok(cards[0].includes(median))
      assert.ok(cards[1].includes(percent))
      assert.ok(cards[1].includes(invested))
      assert.match(cards[2], /Median gain or loss/)
      assert.match(await page.locator('.projection-legend').innerText(), /Median value/)
      assert.match(await page.locator('.projection-chart-wrap .sr-only').textContent(), /median portfolio value/)
      assert.doesNotMatch(await page.locator('body').textContent(), /most[- ]likely|grows to at least/i)
      await checkLayout(page, 'dark')
    }
    await page.goto(origin + '/instrument/AAPL/project')
    await check('$4,651', '96%', '$1,000')
    await page.locator('.projection-chart-wrap .recharts-surface').first().hover()
    await page.locator('.projection-tooltip').waitFor()
    assert.match(await page.locator('.projection-tooltip').innerText(), /Median value/)
    for (const [median, probability, label, percent] of [[800, 0.12, '$800', '12%'], [1000, 0, '$1,000', '0%']]) {
      Object.assign(simulation, { median, probability })
      await page.reload()
      await check(label, percent, '$1,000')
    }
    Object.assign(simulation, { median: 2000, probability: 0.47 })
    await page.getByPlaceholder('0', { exact: true }).fill('10')
    await page.getByText(/above the \$2,200 invested/).waitFor()
    await check('$2,000', '47%', '$2,200')
  })

  test('capacity retry and manual recovery for ' + (user ?? 'guest'), async t => {
    const { page, calls, failures } = await open(t, user ? 1440 : 390, 'dark')
    if (user) {
      await page.goto(origin + '/login')
      await login(page, user)
    }
    for (const [path, endpoint, result] of [
      ['/forecast/AAPL', '/predict/forecast', /day outlook/],
      ['/instrument/AAPL/project', '/project/long-term', /Portfolio growth/],
    ]) {
      failures.set(endpoint, 2)
      await page.goto(origin + path)
      await button(page, 'Try again').waitFor()
      const attempts = () => calls.filter(call => call.path === endpoint && call.user === user).length
      assert.equal(attempts(), 2)
      await button(page, 'Try again').click()
      await heading(page, result)
      assert.equal(attempts(), 3)
    }
  })
}

test('guest results stay temporary and signed-in history follows the active account', async t => {
  const { page, calls } = await open(t, 390, 'light')
  await page.goto(origin + '/instrument/AAPL/project')
  await heading(page, /Portfolio growth/)
  await page.goto(origin + '/simulation-history')
  await login(page, 'alice')
  await page.getByText('No simulations yet').waitFor()
  await page.goto(origin + '/instrument/AAPL/project')
  await heading(page, /Portfolio growth/)
  await page.goto(origin + '/simulation-history')
  await page.getByText('alice private note').waitFor()
  assert.match(await page.locator('.sim-result-main').innerText(), /Fixed-rate baseline/)
  assert.match(await page.locator('.sim-result-prob').innerText(), /96%\s+of runs above \$1,000\.00 invested/)
  await checkLayout(page, 'light')
  await button(page, 'alice private note').press('Enter')
  const note = page.getByPlaceholder('Add a note about this simulation…')
  await note.waitFor()
  await page.waitForFunction(() => document.activeElement?.tagName === 'TEXTAREA')
  assert.equal(await note.inputValue(), 'alice private note')
  await button(page, 'Cancel').click()
  const dialog = page.waitForEvent('dialog').then(async prompt => {
    assert.equal(prompt.type(), 'confirm')
    assert.match(prompt.message(), /Delete all simulation history/)
    await prompt.dismiss()
  })
  await button(page, 'Clear all').click()
  await dialog
  await page.getByText('alice private note').waitFor()
  await button(page, 'Log out').click()
  await page.goto(origin + '/simulation-history')
  await login(page, 'bob')
  await page.getByText('No simulations yet').waitFor()
  assert.equal(await page.getByText('alice private note').count(), 0)
  assert.deepEqual(calls.filter(call => call.path === '/project/long-term').map(call => call.user), [undefined, 'alice'])
  assert.ok(calls.some(call => call.path === '/simulate/history' && call.user === 'bob'))
})
