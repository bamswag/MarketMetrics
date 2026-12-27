import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import { MoverLogo } from '../components/MoverLogo'
import { SimilarInstrumentsSection } from '../components/SimilarInstrumentsSection'
import {
  ApiError,
  fetchForecast,
  fetchInstrumentDetail,
  type ForecastResponse,
  type InstrumentDetailResponse,
} from '../lib/api'
import { formatCurrency, formatLongDate, formatShortDate } from '../lib/formatters'
import { readStoredMarketPreferences } from '../lib/marketPreferences'
import { buildFiveTickScale, buildTimeTicks, formatAxisNumber, parseChartTimestamp, summarizeChartRange } from '../lib/chartUtils'
import '../styles/components/ChartTooltip.css'
import '../styles/pages/ForecastPage.css'

type ForecastPageProps = {
  token?: string
}

const HORIZON_OPTIONS = [
  { label: '7 days', value: 7 },
  { label: '14 days', value: 14 },
  { label: '30 days', value: 30 },
  { label: '60 days', value: 60 },
  { label: '90 days', value: 90 },
]

const AXIS_TICK = { fill: 'var(--chart-axis)', fontSize: 11 } as const
const HISTORY_BARS = 60

type ConfidenceLevel = 'low' | 'medium' | 'high'

type LastForecastReview = {
  actualClose: number
  date?: string | null
  predictedClose: number
}

type ForecastResponseWithMetadata = ForecastResponse & {
  trainedThroughDate?: string | null
  lastResolvedForecast?: Partial<LastForecastReview> | null
  previousForecast?: Partial<LastForecastReview> | null
  lastForecastEvaluation?: Partial<LastForecastReview> | null
}

// ── Ticker / concept dictionary for humanizing feature names ───────────────
const TICKER_LABELS: Record<string, string> = {
  spy: 'S&P 500',
  qqq: 'Nasdaq 100',
  dia: 'Dow Jones',
  iwm: 'Russell 2000',
  vxx: 'Volatility (VXX)',
  vix: 'VIX',
  tlt: '20Y Treasury',
  ief: '10Y Treasury',
  shy: '2Y Treasury',
  gld: 'Gold',
  slv: 'Silver',
  uso: 'Oil',
  uup: 'US Dollar',
  hyg: 'High-yield bonds',
  lqd: 'Investment-grade bonds',
  btc: 'Bitcoin',
  eth: 'Ethereum',
}

// Translates a raw model feature name (e.g. "qqq_sma_ratio_50") into plain English.
function humanizeFeatureName(raw: string): string {
  let s = raw.toLowerCase().trim()

  // Pull off a leading known ticker prefix
  let prefix = ''
  for (const [key, label] of Object.entries(TICKER_LABELS)) {
    if (s === key) return label
    if (s.startsWith(`${key}_`)) {
      prefix = label
      s = s.substring(key.length + 1)
      break
    }
  }

  // Known patterns (order matters — longest first)
  const patterns: Array<[RegExp, string]> = [
    [/^sma_ratio_(\d+)$/, 'price compared with $1-day average'],
    [/^ema_ratio_(\d+)$/, 'price compared with $1-day EMA'],
    [/^sma_(\d+)$/, '$1-day moving average'],
    [/^ema_(\d+)$/, '$1-day exponential avg'],
    [/^rsi_?(\d+)?$/, 'RSI momentum'],
    [/^macd(_signal)?$/, 'MACD trend'],
    [/^bollinger_?.*$/, 'Bollinger band position'],
    [/^intraday_return$/, 'movement today'],
    [/^overnight_return$/, 'overnight movement'],
    [/^return_(\d+)d$/, 'return over $1 days'],
    [/^return$/, 'recent return'],
    [/^log_return_(\d+)d$/, '$1-day log return'],
    [/^log_return$/, 'log return'],
    [/^volatility_(\d+)d?$/, '$1-day volatility'],
    [/^volatility$/, 'recent volatility'],
    [/^realized_vol_(\d+)$/, '$1-day realized volatility'],
    [/^volume_ratio_(\d+)?$/, 'volume vs average'],
    [/^volume_ratio$/, 'volume vs average'],
    [/^volume$/, 'trading volume'],
    [/^high_low_range$/, 'daily high-low range'],
    [/^close$/, 'close price'],
    [/^open$/, 'open price'],
    [/^day_of_week$/, 'day of week'],
    [/^month$/, 'month of year'],
    [/^gap$/, 'overnight gap'],
  ]

  let label: string | null = null
  for (const [re, template] of patterns) {
    const m = s.match(re)
    if (m) {
      label = template.replace(/\$(\d+)/g, (_full, idx) => m[Number(idx)] ?? '')
      break
    }
  }

  if (!label) {
    // Fallback: underscores → spaces, capitalize
    label = s.replace(/_/g, ' ').trim()
  }

  const combined = prefix ? `${prefix} · ${label}` : label
  return combined.charAt(0).toUpperCase() + combined.slice(1)
}

// Short user-friendly description for each metric
const METRIC_DESCRIPTIONS: Record<string, string> = {
  directional:
    'How often the model correctly guessed whether the price would go up or down. 50% is about the same as guessing.',
  maePrice:
    'On average, the forecast was about this far away from the real price. Lower is better.',
  rmsePrice:
    'This highlights bigger mistakes more strongly than the typical price miss.',
}

function resolveConfidenceLevel(dirAcc: number): ConfidenceLevel {
  const pct = dirAcc * 100
  if (pct <= 55) return 'low'
  if (pct <= 70) return 'medium'
  return 'high'
}

function describeConfidence(level: ConfidenceLevel): string {
  if (level === 'high') return 'High confidence'
  if (level === 'medium') return 'Medium confidence'
  return 'Low confidence'
}

function buildDirectionalExplanation(dirAcc: number): string {
  const pct = dirAcc * 100
  if (pct < 50) return 'Worse than random guessing on historical data.'
  if (pct <= 55) return 'About as good as random guessing.'
  if (pct <= 70) return 'Better than random, but not highly reliable.'
  return 'Consistently better than random on historical data.'
}

function getModelUpdatedDate(result: ForecastResponse): string | null {
  return (result as ForecastResponseWithMetadata).trainedThroughDate ?? null
}

function getLastForecastReview(result: ForecastResponse): LastForecastReview | null {
  const typed = result as ForecastResponseWithMetadata
  const candidate =
    typed.lastResolvedForecast ?? typed.previousForecast ?? typed.lastForecastEvaluation ?? null

  if (
    candidate?.predictedClose == null ||
    candidate.actualClose == null ||
    !Number.isFinite(candidate.predictedClose) ||
    !Number.isFinite(candidate.actualClose)
  ) {
    return null
  }

  return {
    actualClose: candidate.actualClose,
    date: candidate.date ?? null,
    predictedClose: candidate.predictedClose,
  }
}

function formatPriceAxis(value: number, step: number): string {
  const currency = readStoredMarketPreferences().currency
  const sym = currency === 'GBP' ? '£' : '$'
  return formatAxisNumber(value, step, 'currency', sym)
}

function WarningIcon() {
  return (
    <svg
      aria-hidden
      className="forecast-disclaimer-icon"
      fill="none"
      height="16"
      viewBox="0 0 20 20"
      width="16"
    >
      <path
        d="M9.1 3.2 2.2 15.1A1.2 1.2 0 0 0 3.2 17h13.6a1.2 1.2 0 0 0 1-1.9L10.9 3.2a1.05 1.05 0 0 0-1.8 0Z"
        stroke="currentColor"
        strokeLinejoin="round"
        strokeWidth="1.5"
      />
      <path d="M10 7.4v4.2" stroke="currentColor" strokeLinecap="round" strokeWidth="1.5" />
      <circle cx="10" cy="14.1" fill="currentColor" r="1" />
    </svg>
  )
}

// Builds a plain-language verdict summarising the forecast.
function buildVerdict(
  symbol: string,
  horizon: number,
  returnPct: number | null,
  dirAcc: number,
): {
  caveat: string
  confidence: ConfidenceLevel
  headline: string
  sub: string
  tone: 'positive' | 'negative' | 'neutral'
} {
  const confidence = resolveConfidenceLevel(dirAcc)
  if (returnPct == null) {
    return {
      caveat: 'There is not enough model output to estimate confidence for this horizon.',
      confidence,
      headline: 'Forecast unavailable',
      sub: 'The model could not produce a reliable forecast for this horizon.',
      tone: 'neutral',
    }
  }

  const mag = Math.abs(returnPct)
  const direction = returnPct >= 0 ? 'rise' : 'fall'
  const directionalLean =
    returnPct > 0.25 ? 'bullish' : returnPct < -0.25 ? 'bearish' : 'mostly neutral'
  const tone: 'positive' | 'negative' | 'neutral' =
    returnPct > 0.5 ? 'positive' : returnPct < -0.5 ? 'negative' : 'neutral'

  let strength: string
  if (mag < 0.75) strength = `stay roughly flat`
  else if (mag < 2.5) strength = `${direction} slightly`
  else if (mag < 6) strength = `${direction} moderately`
  else strength = `${direction} sharply`

  const accPct = dirAcc * 100
  return {
    caveat: `Directional accuracy in backtesting is ${accPct.toFixed(0)}%, so treat this as a probability-weighted estimate rather than a guarantee.`,
    confidence,
    headline: confidence === 'low'
      ? `The model leans ${directionalLean} on ${symbol} — but with low confidence`
      : `The model leans ${directionalLean} on ${symbol}`,
    sub: `It projects ${symbol} could ${strength} over the next ${horizon} days.`,
    tone,
  }
}

// ── Tooltip factory — closes over the current (today's) price for % change calc ──
function makeForecastTooltip(currentPrice: number) {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  return function ForecastTooltip(props: any) {
    const { active, payload } = props ?? {}
    if (!active || !payload?.length) return null
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const actual    = payload.find((p: any) => p.dataKey === 'close')
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const forecast  = payload.find((p: any) => p.dataKey === 'predictedClose')
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const highEntry = payload.find((p: any) => p.dataKey === 'predictedCloseHigh')
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const lowEntry  = payload.find((p: any) => p.dataKey === 'predictedCloseLow')

    const forecastVal = forecast?.value != null ? Number(forecast.value) : null
    const row = forecast?.payload ?? actual?.payload ?? null
    const pctChange =
      forecastVal != null && currentPrice > 0
        ? ((forecastVal - currentPrice) / currentPrice) * 100
        : null
    const highVal =
      highEntry?.value != null
        ? Number(highEntry.value)
        : row?.predictedCloseHigh != null
          ? Number(row.predictedCloseHigh)
          : null
    const lowVal =
      lowEntry?.value != null
        ? Number(lowEntry.value)
        : row?.predictedCloseLow != null
          ? Number(row.predictedCloseLow)
          : null
    const formattedDate = typeof row?.date === 'string' ? formatLongDate(row.date) : ''

    return (
      <div className="instrument-tooltip forecast-tooltip">
        {actual?.value != null && (
          <span className="forecast-tooltip-value-row">
            Actual · {formattedDate} · {formatCurrency(Number(actual.value))}
          </span>
        )}

        {forecastVal != null && (
          <div className="forecast-tooltip-block">
            <span className="forecast-tooltip-tag">
              Forecast · {formattedDate} · {formatCurrency(forecastVal)}
            </span>
            <span className="forecast-tooltip-price">{formatCurrency(forecastVal)}</span>
            {pctChange != null && (
              <span
                className={`forecast-tooltip-change ${
                  pctChange >= 0 ? 'forecast-tooltip-change--up' : 'forecast-tooltip-change--down'
                }`}
              >
                {pctChange >= 0 ? '↑' : '↓'} {Math.abs(pctChange).toFixed(2)}% from today
              </span>
            )}
            {highVal != null && lowVal != null && (
              <span className="forecast-tooltip-range">
                Range: {formatCurrency(lowVal)} – {formatCurrency(highVal)}
              </span>
            )}
          </div>
        )}
      </div>
    )
  }
}

// ── "Today" label component for the ReferenceLine ─────────────────────────
function TodayLabel(props: { viewBox?: { x: number; y: number; height: number } }) {
  const { viewBox } = props
  if (!viewBox) return null
  const { x, y } = viewBox
  return (
    <g>
      <rect
        fill="var(--soft-bg)"
        height={18}
        rx={5}
        stroke="var(--panel-border)"
        strokeWidth={0.5}
        width={46}
        x={x - 23}
        y={y}
      />
      <text
        dominantBaseline="middle"
        fill="var(--chart-axis)"
        fontSize={9}
        fontWeight={700}
        letterSpacing={0.8}
        textAnchor="middle"
        x={x}
        y={y + 9}
      >
        TODAY
      </text>
    </g>
  )
}

// ── Chart data builder ──────────────────────────────────────────────────────
function buildChartData(result: ForecastResponse) {
  const sliced = result.historicalSeries.slice(-HISTORY_BARS)

  const history = sliced.map((p, i) => {
    const isLast = i === sliced.length - 1
    // At the last history point seed predictedClose + band at the close price.
    // This anchors the blue dot and the uncertainty band right at "Today" with
    // zero width, then both expand naturally into the forecast zone.
    return {
      date: p.date,
      close: p.close,
      predictedClose:    isLast ? (p.close as number | null) : (null as number | null),
      predictedCloseLow: isLast ? (p.close as number | null) : (null as number | null),
      predictedCloseHigh:isLast ? (p.close as number | null) : (null as number | null),
      uncertaintyRange:  isLast ? ([p.close, p.close] as [number, number]) : (null as [number, number] | null),
    }
  })

  const forecast = result.forecastSeries.map((p, i) => {
    // Use API bounds when available, otherwise synthesise an expanding band
    // that widens ±0.6% per step — communicates growing uncertainty over time
    const expansionRate = 0.006 * (i + 1)
    const high = p.predictedCloseHigh ?? p.predictedClose * (1 + expansionRate)
    const low  = p.predictedCloseLow  ?? Math.max(0, p.predictedClose * (1 - expansionRate))
    return {
      date: p.date,
      close:              null as number | null,
      predictedClose:     p.predictedClose,
      predictedCloseLow:  low,
      predictedCloseHigh: high,
      uncertaintyRange:   [low, high] as [number, number],
    }
  })

  return [...history, ...forecast]
}

// ── Main component ──────────────────────────────────────────────────────────
export function ForecastPage({ token }: ForecastPageProps) {
  const { symbol: rawSymbol } = useParams<{ symbol: string }>()
  const [searchParams] = useSearchParams()
  const symbol = rawSymbol?.toUpperCase() ?? ''

  const initialHorizon = parseInt(searchParams.get('horizon') ?? '14', 10)
  const validInitial = HORIZON_OPTIONS.some((o) => o.value === initialHorizon)
    ? initialHorizon
    : 14

  const [horizon, setHorizon] = useState(validInitial)
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState<ForecastResponse | null>(null)
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState('')
  const [statusCode, setStatusCode] = useState<number | null>(null)
  const [instrument, setInstrument] = useState<InstrumentDetailResponse | null>(null)
  const [viewportWidth, setViewportWidth] = useState(() => typeof window === 'undefined' ? 1440 : window.innerWidth)

  const abortRef = useRef<AbortController | null>(null)

  useEffect(() => {
    const updateWidth = () => setViewportWidth(window.innerWidth)
    window.addEventListener('resize', updateWidth, { passive: true })
    return () => window.removeEventListener('resize', updateWidth)
  }, [])

  // Fetch lightweight instrument context (name + logo)
  useEffect(() => {
    if (!symbol) return
    void fetchInstrumentDetail(token, symbol, '1M').then(setInstrument).catch(() => null)
  }, [symbol, token])

  // Auto-run forecast whenever horizon changes (or on first load)
  useEffect(() => {
    if (!symbol) return

    if (abortRef.current) abortRef.current.abort()
    const controller = new AbortController()
    abortRef.current = controller
    let cancelled = false

    setIsLoading(true)
    setError('')
    setStatusCode(null)

    fetchForecast(token, symbol, horizon, controller.signal)
      .then((data) => {
        if (!cancelled) {
          setResult(data)
        }
      })
      .catch((err) => {
        if (err instanceof DOMException && err.name === 'AbortError') {
          cancelled = true
          return
        }
        if (!cancelled) {
          const msg =
            err instanceof ApiError
              ? err.message
              : err instanceof Error
                ? err.message
                : 'Unable to generate forecast right now.'
          if (err instanceof ApiError) setStatusCode(err.status ?? null)
          setError(msg)
          setResult(null)
        }
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false)
      })

    return () => {
      cancelled = true
      controller.abort()
    }
  }, [symbol, token, horizon, attempt])

  // Chart data
  const chartData = useMemo(
    () => (result ? buildChartData(result).map((point) => ({ ...point, timestamp: parseChartTimestamp(point.date) })) : []),
    [result],
  )
  const todayDate = result?.historicalSeries.at(-1)?.date ?? null
  const todayTimestamp = todayDate ? parseChartTimestamp(todayDate) : null
  // Band is always shown — we synthesise expanding bounds if the API doesn't provide them
  const showBand = (result?.forecastSeries.length ?? 0) > 0

  // Tooltip renderer closes over current price for % change calculation
  const tooltipComponent = useMemo(
    () => (result ? makeForecastTooltip(result.lastActualClose) : undefined),
    [result],
  )

  const allPrices = chartData.flatMap((p) => {
    const vals: number[] = []
    if (p.close != null) vals.push(p.close)
    if (p.predictedClose != null) vals.push(p.predictedClose)
    if (p.predictedCloseLow != null) vals.push(p.predictedCloseLow)
    if (p.predictedCloseHigh != null) vals.push(p.predictedCloseHigh)
    return vals
  })
  const yScale = buildFiveTickScale(allPrices)
  const xTicks = buildTimeTicks(chartData, viewportWidth)
  const chartSummary = summarizeChartRange(
    chartData
      .map((point) => point.predictedClose ?? point.close)
      .filter((value): value is number => typeof value === 'number' && Number.isFinite(value))
      .map((close) => ({ close })),
  )

  // Feature importances
  const topFeatures = result
    ? [...result.featureImportances].sort((a, b) => b.importance - a.importance).slice(0, 7)
    : []
  const maxImportance = topFeatures[0]?.importance ?? 1

  // Derived stats
  const predictedEndPrice = result?.forecastSeries.at(-1)?.predictedClose ?? null
  const returnPct = result?.predictedReturnPctOverHorizon ?? null
  const verdict = result
    ? buildVerdict(symbol, horizon, returnPct, result.metrics.directionalAccuracy)
    : null
  const priceDelta =
    result && predictedEndPrice != null
      ? predictedEndPrice - result.lastActualClose
      : null

  const companyName = instrument?.companyName ?? symbol
  const modelUpdatedDate = result ? getModelUpdatedDate(result) : null
  const lastForecastReview = result ? getLastForecastReview(result) : null
  const is503 = statusCode === 503 || error.toLowerCase().includes('model') || error.toLowerCase().includes('not available')

  return (
    <section className="forecast-page page-section">
      {/* ── Hero ── */}
      <div className="forecast-hero" data-scroll-reveal="rise">
        <Link className="forecast-back-link" to={`/instrument/${encodeURIComponent(symbol)}`}>
          ← Back to {symbol}
        </Link>

        <div className="forecast-hero-row">
          <div className="forecast-hero-identity">
            <MoverLogo name={companyName} symbol={symbol} />
            <div className="forecast-hero-text">
              <h1 className="forecast-hero-symbol">{symbol}</h1>
              {companyName !== symbol && (
                <span className="forecast-hero-name">{companyName}</span>
              )}
              {modelUpdatedDate && (
                <span className="forecast-hero-meta">
                  Model updated {formatLongDate(modelUpdatedDate)}
                </span>
              )}
            </div>
          </div>
        </div>
      </div>


      {!token && <p className="forecast-hero-meta">Guest forecast · This result is temporary and won’t be saved.</p>}

      {/* ── Error ── */}
      {!isLoading && error && (
        <div className="forecast-error-card" data-scroll-reveal="scale" data-scroll-tone="negative">
          <span className="forecast-error-icon">{is503 ? '🤖' : '⚠️'}</span>
          <h2 className="forecast-error-title">
            {is503 ? 'Model not available yet' : 'Forecast unavailable'}
          </h2>
          <p className="forecast-error-sub">
            {is503
              ? `The prediction model hasn\u2019t been trained for ${symbol} yet. Try a major stock or crypto symbol.`
              : error}
          </p>
          <button className="ghost-action" type="button" onClick={() => setAttempt((v) => v + 1)}>
            Try again
          </button>
        </div>
      )}

      {/* ── Loading skeleton ── */}
      {isLoading && (
        <div className="forecast-loading">
          <div className="forecast-skeleton" style={{ height: 180, borderRadius: 22 }} />
          <div className="forecast-skeleton" style={{ height: 360, borderRadius: 22 }} />
          <div className="forecast-bottom-grid">
            <div className="forecast-skeleton" style={{ height: 220, borderRadius: 22 }} />
            <div className="forecast-skeleton" style={{ height: 220, borderRadius: 22 }} />
          </div>
        </div>
      )}

      {/* ── Verdict / summary card ── */}
      {!isLoading && !error && result && verdict && (
        <div
          className={`forecast-verdict-card forecast-verdict-card--${verdict.tone}`}
          data-scroll-reveal="illuminate"
          data-scroll-tone={verdict.tone}
        >
          <div className="forecast-verdict-main">
            <span className="forecast-verdict-eyebrow">
              In the next {horizon} days
            </span>
            <h2 className="forecast-verdict-headline">{verdict.headline}</h2>
            <p className="forecast-verdict-sub">{verdict.sub}</p>
            <p className="forecast-verdict-caveat">{verdict.caveat}</p>
            <div
              aria-label={`${describeConfidence(verdict.confidence)} based on directional accuracy`}
              className={`forecast-confidence-meter forecast-confidence-meter--${verdict.confidence}`}
            >
              {(['low', 'medium', 'high'] as const).map((level) => (
                <span
                  className={`forecast-confidence-segment${
                    verdict.confidence === level ? ' is-active' : ''
                  }`}
                  key={level}
                >
                  {level}
                </span>
              ))}
            </div>
          </div>

          <div className="forecast-verdict-figures">
            {/* Row 1 — labels */}
            <span className="forecast-figure-label">Today</span>
            {/* Arrow: col 2, spans both rows — auto-placement skips it for subsequent items */}
            <span className="forecast-figure-arrow" aria-hidden>→</span>
            <span className="forecast-figure-label">{horizon}-day forecast</span>

            {/* Row 2 — values (col 2 is occupied; auto-placement jumps to col 3) */}
            <span className="forecast-figure-value">
              {formatCurrency(result.lastActualClose)}
            </span>
            <div className="forecast-figure-right">
              <span className="forecast-figure-value forecast-figure-value--forecast">
                {predictedEndPrice != null ? formatCurrency(predictedEndPrice) : '—'}
              </span>
              {priceDelta != null && returnPct != null && (
                <span className={`forecast-figure-delta forecast-figure-delta--${verdict.tone}`}>
                  {priceDelta >= 0 ? '+' : '−'}
                  {formatCurrency(Math.abs(priceDelta))} (
                  {returnPct >= 0 ? '+' : ''}
                  {returnPct.toFixed(2)}%)
                </span>
              )}
            </div>
          </div>
        </div>
      )}

      {!isLoading && !error && result && (
        <div className="forecast-last-check" data-scroll-reveal="fade">
          <span className="forecast-last-check-title">How did the last forecast do?</span>
          {lastForecastReview ? (
            <>
              <span>
                Previous forecast: <strong>{formatCurrency(lastForecastReview.predictedClose)}</strong>
              </span>
              <span>
                Actual{lastForecastReview.date ? ` on ${formatShortDate(lastForecastReview.date)}` : ''}:{' '}
                <strong>{formatCurrency(lastForecastReview.actualClose)}</strong>
              </span>
              <span>
                Miss:{' '}
                <strong>
                  {formatCurrency(Math.abs(lastForecastReview.predictedClose - lastForecastReview.actualClose))}
                  {' · '}
                  {lastForecastReview.actualClose
                    ? (
                        (Math.abs(lastForecastReview.predictedClose - lastForecastReview.actualClose) /
                          lastForecastReview.actualClose) *
                        100
                      ).toFixed(2)
                    : '0.00'}
                  %
                </strong>
              </span>
            </>
          ) : (
            <span>
              Resolved prior-forecast data is not available yet. Current backtest average miss:{' '}
              <strong>±{formatCurrency(result.metrics.maePrice)}</strong>.
            </span>
          )}
        </div>
      )}

      {/* ── Chart ── */}
      {!isLoading && !error && result && chartData.length > 0 && (
        <div className="forecast-chart-card" data-scroll-reveal="chart" data-scroll-tone={verdict?.tone ?? 'neutral'}>
          <div className="forecast-chart-header">
            <div className="forecast-chart-header-top">
              <div className="forecast-horizon-row">
                {HORIZON_OPTIONS.map((opt) => (
                  <button
                    className={`forecast-horizon-btn${horizon === opt.value ? ' is-active' : ''}`}
                    disabled={isLoading}
                    key={opt.value}
                    onClick={() => setHorizon(opt.value)}
                    type="button"
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
              <div className="forecast-chart-legend">
                <span className="forecast-legend-item">
                  <svg aria-hidden fill="none" height="12" viewBox="0 0 28 12" width="28">
                    <line stroke="var(--brand-green)" strokeWidth="2.5" x1="0" x2="28" y1="6" y2="6" />
                  </svg>
                  Actual
                </span>
                <span className="forecast-legend-item">
                  <svg aria-hidden fill="none" height="12" viewBox="0 0 28 12" width="28">
                    <line
                      opacity="0.9"
                      stroke="#2563EB"
                      strokeDasharray="3 4"
                      strokeWidth="1.5"
                      x1="0"
                      x2="28"
                      y1="6"
                      y2="6"
                    />
                  </svg>
                  Forecast
                </span>
                <span className="forecast-legend-item">
                  <svg aria-hidden fill="none" height="12" viewBox="0 0 28 12" width="28">
                    <rect fill="rgba(147,197,253,0.35)" height="8" rx="2" width="28" x="0" y="2" />
                  </svg>
                  Uncertainty
                </span>
              </div>
            </div>
            <h2 className="forecast-chart-title">Recent price + {horizon}-day outlook</h2>
          </div>

          <div className="forecast-chart-wrap">
            {chartSummary ? (
              <p className="sr-only">
                {symbol} recent-price and {horizon}-day forecast chart. First {formatCurrency(chartSummary.first)}, latest {formatCurrency(chartSummary.latest)}, high {formatCurrency(chartSummary.high)}, low {formatCurrency(chartSummary.low)}. The combined series {chartSummary.change >= 0 ? 'rises' : 'falls'} by {Math.abs(chartSummary.changePercent).toFixed(2)} percent.
              </p>
            ) : null}
            <ResponsiveContainer
              height="100%"
              initialDimension={{ width: 1, height: 340 }}
              minHeight={0}
              minWidth={0}
              width="100%"
            >
              <ComposedChart data={chartData} margin={{ top: 6, right: 16, bottom: 0, left: 0 }}>
                <defs>
                  {/* Confidence band fill: transparent at Today, pale blue at horizon */}
                  <linearGradient id="fc-band-h" x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%"   stopColor="rgb(147,197,253)" stopOpacity={0.00} />
                    <stop offset="30%"  stopColor="rgb(147,197,253)" stopOpacity={0.12} />
                    <stop offset="100%" stopColor="rgb(147,197,253)" stopOpacity={0.25} />
                  </linearGradient>
                  {/* Forecast line stroke: cobalt blue fading as uncertainty grows */}
                  <linearGradient id="fc-forecast-line" x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%"   stopColor="#2563EB" stopOpacity={1.00} />
                    <stop offset="100%" stopColor="#2563EB" stopOpacity={0.45} />
                  </linearGradient>
                </defs>
                <CartesianGrid
                  stroke="var(--chart-grid)"
                  strokeDasharray="4 4"
                  vertical={false}
                />
                <XAxis
                  axisLine={false}
                  dataKey="timestamp"
                  domain={['dataMin', 'dataMax']}
                  scale="time"
                  tick={AXIS_TICK}
                  tickFormatter={(value: number) => formatShortDate(new Date(value).toISOString())}
                  tickMargin={10}
                  tickLine={false}
                  ticks={xTicks}
                  type="number"
                />
                <YAxis
                  axisLine={false}
                  domain={yScale.domain}
                  orientation="left"
                  tick={AXIS_TICK}
                  tickFormatter={(v: number) => formatPriceAxis(v, yScale.step)}
                  tickLine={false}
                  ticks={yScale.ticks}
                  width={80}
                />
                <Tooltip content={tooltipComponent} />

                {/* ── Uncertainty band (render before lines so lines sit on top) ── */}
                {showBand && (
                  <Area
                    connectNulls
                    dataKey="uncertaintyRange"
                    dot={false}
                    fill="url(#fc-band-h)"
                    fillOpacity={1}
                    isAnimationActive={false}
                    stroke="none"
                    type="monotone"
                  />
                )}

                {/* ── Today boundary ── */}
                {todayTimestamp && (
                  <ReferenceLine
                    stroke="var(--chart-axis)"
                    strokeDasharray="2 4"
                    strokeWidth={1}
                    x={todayTimestamp}
                    label={<TodayLabel />}
                  />
                )}

                {/* ── Price lines (render last so they sit above band) ── */}

                {/* 1. Historical close — solid teal, 2.5px */}
                <Line
                  connectNulls
                  dataKey="close"
                  dot={false}
                  isAnimationActive={false}
                  stroke="var(--brand-green)"
                  strokeWidth={2.5}
                  type="monotone"
                />
                {/* 2. Forecast — dotted cobalt, fading with distance.
                    A filled circle is rendered only at todayDate (the anchor point where
                    the teal line ends and the forecast begins). */}
                <Line
                  connectNulls
                  dataKey="predictedClose"
                  isAnimationActive={false}
                  stroke="url(#fc-forecast-line)"
                  strokeDasharray="3 4"
                  strokeWidth={1.5}
                  type="monotone"
                  activeDot={{ r: 4, fill: '#2563EB', stroke: 'var(--bg-elevated)', strokeWidth: 1.5 }}
                  // eslint-disable-next-line @typescript-eslint/no-explicit-any
                  dot={(dotProps: any) => {
                    if (dotProps.payload?.date !== todayDate) return <g key={dotProps.key} />
                    return (
                      <circle
                        key={dotProps.key}
                        cx={dotProps.cx}
                        cy={dotProps.cy}
                        fill="#2563EB"
                        r={4}
                        stroke="var(--bg-elevated)"
                        strokeWidth={1.5}
                      />
                    )
                  }}
                />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      {/* ── Bottom grid: accuracy + signals ── */}
      {!isLoading && !error && result && (
        <div className="forecast-bottom-grid" data-scroll-stagger>
          {/* Accuracy */}
          <div className="forecast-accuracy-card" data-scroll-item>
            <div className="forecast-card-heading">
              <p className="forecast-card-title">How much should I trust this forecast?</p>
              <p className="forecast-card-subtitle">
                These checks compare the model's past predictions with what actually happened.
              </p>
            </div>
            <div className="forecast-metrics-grid forecast-metrics-grid--reliability">
              <div
                className={`forecast-metric-tile forecast-metric-tile--directional${
                  result.metrics.directionalAccuracy < 0.55
                    ? ' forecast-metric-tile--low-confidence'
                    : ''
                }`}
                title={METRIC_DESCRIPTIONS.directional}
              >
                <span className="forecast-metric-label">
                  Direction accuracy
                  <span className="forecast-metric-hint" aria-hidden>ⓘ</span>
                </span>
                <span
                  className={`forecast-metric-value${
                    result.metrics.directionalAccuracy >= 0.55
                      ? ' forecast-metric-value--positive'
                      : ''
                  }`}
                >
                  {(result.metrics.directionalAccuracy * 100).toFixed(1)}%
                </span>
                <span className="forecast-metric-sub">of the time (50% = random)</span>
                <span className="forecast-metric-explain">
                  {buildDirectionalExplanation(result.metrics.directionalAccuracy)}
                </span>
              </div>
              <div className="forecast-metric-tile" title={METRIC_DESCRIPTIONS.maePrice}>
                <span className="forecast-metric-label">
                  Typical price miss
                  <span className="forecast-metric-hint" aria-hidden>ⓘ</span>
                </span>
                <span className="forecast-metric-value">
                  ±{formatCurrency(result.metrics.maePrice)}
                </span>
                <span className="forecast-metric-sub">on average</span>
                {result.metrics.naiveMaePrice != null && (
                  <span className="forecast-metric-sub" style={{ marginTop: '2px' }}>
                    Naïve baseline: ±{formatCurrency(result.metrics.naiveMaePrice)}
                    {result.metrics.maePrice < result.metrics.naiveMaePrice
                      ? ' ✓ model wins'
                      : ' model trails baseline'}
                  </span>
                )}
                <span className="forecast-metric-explain">
                  On average, the forecast was about this far away from the real price.
                  {result.metrics.naiveMaePrice != null && ' The naïve baseline simply predicts no price change.'}
                </span>
              </div>
              <div className="forecast-metric-tile" title={METRIC_DESCRIPTIONS.rmsePrice}>
                <span className="forecast-metric-label">
                  Large-error score
                  <span className="forecast-metric-hint" aria-hidden>ⓘ</span>
                </span>
                <span className="forecast-metric-value">
                  ±{formatCurrency(result.metrics.rmsePrice)}
                </span>
                <span className="forecast-metric-sub">penalizes big misses</span>
                <span className="forecast-metric-explain">
                  This highlights bigger mistakes more strongly than the typical price miss.
                </span>
              </div>
            </div>
          </div>

          {/* Feature importances */}
          {topFeatures.length > 0 && (
            <div className="forecast-features-card" data-scroll-item data-scroll-tone="positive">
              <div className="forecast-card-heading">
                <p className="forecast-card-title">What influenced the forecast?</p>
                <p className="forecast-card-subtitle">
                  These are the market signals the model relied on most when making this prediction.
                </p>
              </div>
              <div className="forecast-features-list">
                {topFeatures.map((f, i) => (
                  <div className="forecast-feature-row" key={f.feature}>
                    <span className="forecast-feature-rank">{i + 1}</span>
                    <span
                      className="forecast-feature-name"
                      title={f.feature}
                    >
                      {humanizeFeatureName(f.feature)}
                    </span>
                    <div className="forecast-feature-bar-track">
                      <div
                        className="forecast-feature-bar-fill"
                        style={{
                          width: `${Math.min(100, maxImportance > 0 ? (f.importance / maxImportance) * 100 : 0)}%`,
                        }}
                      />
                    </div>
                    <span className="forecast-feature-pct">
                      {(f.importance * 100).toFixed(1)}%
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {!isLoading && !error && result && (
        <div className="forecast-page-note" data-scroll-reveal="fade" style={{ marginTop: '24px', padding: '16px 20px', borderRadius: '20px', background: 'rgba(148, 163, 184, 0.08)', border: '1px solid rgba(148, 163, 184, 0.16)' }}>
          <p style={{ margin: 0, fontSize: '0.95rem', color: 'var(--muted)', lineHeight: '1.5' }}>
            Forecasts are estimates, not guarantees. Use them as learning support, not financial advice.
          </p>
        </div>
      )}

      {!isLoading && !error && result && (
        <SimilarInstrumentsSection
          assetCategory={instrument?.assetCategory}
          instrumentName={instrument?.companyName ?? companyName}
          symbol={instrument?.symbol ?? symbol}
        />
      )}

      {/* ── Related tools ── */}
      {!isLoading && !error && result && (
        <div className="forecast-page-cta-group" data-scroll-stagger>
          <div className="forecast-page-cta-card" data-scroll-item data-scroll-tone="dual">
            <div className="forecast-page-cta-info">
              <h3 className="forecast-page-cta-heading">Investment Simulator</h3>
              <p className="forecast-page-cta-sub">
                Project long-term growth with 1,000 computer-run scenarios — up to 50 years out.
              </p>
            </div>
            <Link
              className="primary-action primary-action--teal"
              to={`/instrument/${encodeURIComponent(symbol)}/project`}
            >
              Simulate
            </Link>
          </div>
          <div className="forecast-page-cta-card forecast-page-cta-card--chart" data-scroll-item data-scroll-tone="positive">
            <div className="forecast-page-cta-info">
              <h3 className="forecast-page-cta-heading">Price chart</h3>
              <p className="forecast-page-cta-sub">
                See {symbol}'s recent price history, indicators, and market data.
              </p>
            </div>
            <Link
              className="primary-action primary-action--teal"
              to={`/instrument/${encodeURIComponent(symbol)}`}
            >
              View chart
            </Link>
          </div>
        </div>
      )}

      {/* ── Disclaimer ── */}
      {!isLoading && !error && result && (
        <div className="forecast-disclaimer" data-scroll-reveal="fade">
          <WarningIcon />
          <p>
            Forecasts are generated by a machine learning model trained on historical price data.
            They are not financial advice and should not be used as the sole basis for investment decisions.
            Past model performance does not guarantee future accuracy. Always do your own research.
          </p>
        </div>
      )}
    </section>
  )
}
