import assert from 'node:assert/strict'

const date = offset => new Date(Date.UTC(2026, 0, 1 + offset)).toISOString().slice(0, 10)
const series = Array.from({ length: 60 }, (_, i) => ({
  date: date(i), close: 100 + i, open: 99 + i, high: 102 + i, low: 98 + i, volume: 5000,
}))
const stock = {
  symbol: 'AAPL', name: 'Apple Inc.', companyName: 'Apple Inc.', assetCategory: 'stocks',
  exchange: 'NASDAQ', tradable: true, chartReady: true, availableRanges: ['1M', '6M', 'MAX'],
  defaultRange: '6M', historyPointCount: 1800, earliestAvailableDate: '2010-01-01',
  price: 159, change_percent: '+2%', change_amount: 3, sparklineSeries: series,
}
const quote = { price: 159, change: 3, changePercent: '+2%' }
const instrument = {
  ...stock, latestQuote: quote, historicalSeries: series,
  rangeSummary: {
    firstClose: 100, latestClose: 159, highClose: 159, lowClose: 100, change: 59,
    changePercent: 59, pointCount: 60, rangeStart: date(0), rangeEnd: date(59),
  },
}

function movers(sign) {
  const groups = { stocks: ['AAPL', 'BRK.B', 'LONGSYMBOL'], crypto: ['BTC/USD', 'ETH/USD', 'AVAX/USD'], etfs: ['SPY', 'IVV', 'SCHD'] }
  return Object.fromEntries(Object.entries(groups).map(([assetCategory, symbols]) =>
    [assetCategory, symbols.map((symbol, i) => ({
      ...stock, assetCategory, symbol, name: i === 2 ? 'International Semiconductor Holdings' : symbol,
      price: i === 2 ? 1234567.89 : 159, change_amount: sign * 123.45,
      change_percent: sign > 0 ? '+12.34%' : '-12.34%',
    }))],
  ))
}
const gainersByCategory = movers(1)
const losersByCategory = movers(-1)

function forecast({ horizonDays }) {
  return {
    symbol: 'AAPL', lastActualClose: 159, predictedNextDayClose: 160,
    predictedReturnPctOverHorizon: 5, forecastHorizonDays: horizonDays, historicalSeries: series,
    forecastSeries: Array.from({ length: horizonDays }, (_, i) => ({
      date: date(60 + i), predictedClose: 160 + i, predictedReturnPct: 1,
    })),
    metrics: { maePrice: 1, rmsePrice: 2, maeReturn: 1, directionalAccuracy: 0.6 },
    featureImportances: [], modelVersion: 'fixture',
  }
}

function projection({ years, initialAmount, recurringContribution }, { median, probability }) {
  const projectedContributionTotal = recurringContribution * years * 12
  const totalInvested = initialAmount + projectedContributionTotal
  const values = { pessimistic: 900, baseline: 1500, optimistic: 2000, monteCarloP10: 800, monteCarloP50: median, monteCarloP90: median + 1000 }
  const scenario = { annualReturnUsed: 0.05, projectedEndValue: 1500, projectedGrowthPct: 50 }
  return {
    symbol: 'AAPL', companyName: stock.name, lastActualClose: 159, projectionYears: years,
    projectionMonths: years * 12, initialAmount, totalInvested, projectedContributionTotal,
    assumptionsUsed: { source: 'historical', expectedAnnualReturn: 0.05, annualVolatility: 0.2, inflationRate: 0, historyWindowYearsUsed: 5 },
    monthlyChartData: Array.from({ length: years * 12 + 1 }, (_, i) => ({
      date: new Date(Date.UTC(2026, i, 1)).toISOString().slice(0, 10), investedCapital: initialAmount + i * recurringContribution,
      pessimisticValue: 1000 - i, baselineValue: 1000 + i, optimisticValue: 1000 + i * 2,
      monteCarloP10: 1000 - i * 2, monteCarloP50: initialAmount + (median - initialAmount) * i / (years * 12), monteCarloP90: 1000 + i * 40,
    })),
    deterministicScenarios: { pessimistic: scenario, baseline: scenario, optimistic: scenario },
    monteCarloSummary: { runs: 1000, p10EndValue: 800, p50EndValue: median, p90EndValue: median + 1000, probabilityOfProfit: probability, bestCaseEndValue: median + 2000, worstCaseEndValue: 500 },
    nominalEndValues: values,
    nominalProfitGain: { ...values, monteCarloP50: median - totalInvested },
    nominalGrowthPct: { ...values, monteCarloP50: (median - totalInvested) / totalInvested * 100 },
  }
}

export async function installFixtures(context, origin) {
  const errors = []
  const calls = []
  const failures = new Map()
  const featured = { emptyWeek: false, partial: false, fail: false }
  const daily = { partial: false }
  const simulation = { median: 4651, probability: 0.96 }
  const histories = { alice: [], bob: [] }
  await context.routeWebSocket('**/*', socket => {
    if (new URL(socket.url()).host === new URL(origin).host) return socket.connectToServer()
    errors.push('Unexpected WebSocket')
    return socket.close()
  })
  await context.route('**/*', async route => {
    const request = route.request()
    const url = new URL(request.url())
    if (url.origin === origin) return route.continue()
    const path = url.pathname
    const method = request.method()
    if (url.origin === 'https://www.google.com' && path === '/s2/favicons') {
      return route.fulfill({ contentType: 'image/svg+xml', body: '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"/>' })
    }
    if (url.origin === 'https://api.coingecko.com' && path.startsWith('/api/v3/coins/')) {
      return route.fulfill({ json: { image: null }, headers: { 'Access-Control-Allow-Origin': origin } })
    }
    const headers = { 'Access-Control-Allow-Origin': origin, 'Access-Control-Allow-Headers': 'authorization,content-type',
      'Access-Control-Allow-Methods': 'GET,POST,OPTIONS', 'Access-Control-Expose-Headers': 'Retry-After' }
    if (url.origin !== 'http://127.0.0.1:8000') {
      errors.push('Unexpected external request ' + url.origin)
      return route.abort()
    }
    if (method === 'OPTIONS') return route.fulfill({ status: 204, headers })
    const auth = request.headers().authorization
    const user = auth?.replace('Bearer ', '')
    calls.push({ path, method, user })
    const send = json => route.fulfill({ json, headers })
    if (auth) assert.ok(Object.hasOwn(histories, user))
    if (failures.get(path) > 0) {
      failures.set(path, failures.get(path) - 1)
      return route.fulfill({ status: 429, headers: { ...headers, 'Retry-After': '0.01' }, json: { detail: 'Capacity reached' } })
    }
    switch (path) {
      case '/auth/login': {
        const email = new URLSearchParams(request.postData()).get('username')
        const account = email.split('@')[0]
        assert.ok(Object.hasOwn(histories, account))
        return send({ access_token: account, token_type: 'bearer' })
      }
      case '/auth/me':
        return send({ userID: user, email: user + '@example.test', displayName: user, createdAt: date(0), primaryAuthProvider: 'password', accountStatus: 'active' })
      case '/search/companies': {
        const query = url.searchParams.get('q')
        if (query === 'ZZZZZZZZ') return send({ query, results: [] })
        const results = query === 'AAPL'
          ? [stock, { ...stock, symbol: 'XPL', name: 'Solitario Resources', companyName: 'Solitario Resources' }]
          : [stock]
        return send({ query, results })
      }
      case '/quotes/':
        return send({
          quotes: url.searchParams.get('symbols').split(',').map(symbol => ({ ...quote, symbol })),
        })
      case '/instruments/AAPL': return send({ ...instrument, range: url.searchParams.get('range') })
      case '/instruments/similar/AAPL': return send({ symbol: 'AAPL', results: [] })
      case '/movers/': return send({ gainers: gainersByCategory.stocks, losers: losersByCategory.stocks, gainersByCategory, losersByCategory, source: 'fixture', partial: daily.partial })
      case '/movers/featured': {
        const selection = Object.fromEntries(url.searchParams)
        calls.at(-1).featured = selection
        if (featured.fail) {
          return route.fulfill({ status: 502, headers, json: { detail: 'Market data unavailable' } })
        }
        const empty = featured.emptyWeek && selection.period === 'week'
        const prices = selection.direction === 'loser' ? [159, 156, 153, 150] : [150, 153, 156, 159]
        const history = selection.period === 'week'
          ? [24, 28, 29, 30].map((day, i) => ({ date: `2026-12-${day}`, close: prices[i] }))
          : series
        const mover = selection.direction === 'loser'
          ? { ...stock, symbol: 'MSFT', name: 'Microsoft', price: 150, change_percent: '-5.66%', change_amount: -9 }
          : { ...stock, change_percent: '+6%', change_amount: 9 }
        return send({
          ...selection,
          title: featured.partial ? 'Best available gainer' : `Top ${selection.direction}${selection.period === 'week' ? ' this week' : ''}`,
          chartableOnly: featured.chartableOnly,
          mover: empty ? null : mover, historicalSeries: empty ? [] : history, source: 'fixture', partial: featured.partial,
        })
      }
      case '/alerts/': return send({ activeAlerts: [], pausedAlerts: [], triggeredAlerts: [], totalCount: 0 })
      case '/watchlist/': return send([])
      case '/predict/forecast': return send(forecast(request.postDataJSON()))
      case '/project/long-term': {
        const result = projection(request.postDataJSON(), simulation)
        if (user) histories[user].push({
          simulationId: user + '-run', userID: user, assetSymbol: 'AAPL', assetName: stock.name,
          projectionYears: result.projectionYears, initialAmount: result.initialAmount, monthlyContribution: 0,
          inflationRate: 0, totalInvested: result.totalInvested, baselineEndValue: 1500, pessimisticEndValue: 900,
          optimisticEndValue: 2000, baselineGrowthPct: 50, probabilityOfProfit: simulation.probability, notes: user + ' private note', createdAt: date(0),
        })
        return send(result)
      }
      case '/simulate/history':
        assert.ok(user)
        assert.equal(method, 'GET')
        return send(histories[user])
      default:
        errors.push(method + ' ' + path)
        return route.abort()
    }
  })
  return { calls, errors, failures, simulation, featured, daily }
}
