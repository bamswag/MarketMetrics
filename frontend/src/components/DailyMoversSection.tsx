import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'

import { useMarketPreferences } from '../app/MarketPreferencesContext'
import type { MoversResponse } from '../lib/api'
import { assetCategoryLabel, isAssetCategoryEnabled } from '../lib/marketPreferences'
import { DailyMoverCard, DEFAULT_MOVER_CATEGORIES } from './DailyMoverCard'

type DailyMoversSectionProps = {
  betweenPanels?: ReactNode
  error?: string
  isLoading: boolean
  movers: MoversResponse | null
  onRetry: () => void
  variant: 'dashboard' | 'landing'
}

export function DailyMoversSection({
  betweenPanels,
  error = '',
  isLoading,
  movers,
  onRetry,
  variant,
}: DailyMoversSectionProps) {
  const { preferences } = useMarketPreferences()
  const visibleCategories = DEFAULT_MOVER_CATEGORIES.filter(({ key }) =>
    isAssetCategoryEnabled(key, preferences.preferredAssetClasses),
  )
  const categoryTag =
    visibleCategories.length > 0
      ? visibleCategories.map(({ key }) => assetCategoryLabel(key)).join(' + ')
      : undefined
  const sectionClassName =
    variant === 'landing'
      ? 'daily-movers-section daily-movers-section--landing page-section'
      : 'daily-movers-section daily-movers-section--dashboard'

  return (
    <section
      className={sectionClassName}
      data-scroll-reveal="fade"
      data-scroll-tone="neutral"
    >
      {error ? <p className="error-text">{error}</p> : null}
      {!isLoading && (error || movers?.partial) ? (
        <div role="status">
          {movers?.partial ? <p className="panel-note">Partial data. Some daily movers could not be verified.</p> : null}
          <button className="ghost-action" onClick={onRetry} type="button">Retry daily movers</button>
        </div>
      ) : null}
      {isLoading && !movers ? (
        <p className="empty-state">
          Loading today&apos;s strongest gainers and weakest decliners...
        </p>
      ) : null}

      {!error && !isLoading && !movers ? (
        <p className="empty-state">Daily movers will appear here once live market data is ready.</p>
      ) : null}

      {movers && (!movers.partial || movers.gainers.length > 0 || movers.losers.length > 0) ? (
        <>
          <div className="daily-movers-columns" data-scroll-stagger>
            <section
              className="daily-mover-panel daily-mover-panel--positive"
              data-scroll-item
              data-scroll-reveal="rise"
              data-scroll-tone="positive"
            >
              <div className="daily-mover-panel-header" data-scroll-stagger>
                <div className="daily-mover-panel-copy" data-scroll-item>
                  <p className="section-label">{movers.partial ? 'Available gainers' : 'Top 3 gainers'}</p>
                  <p className="daily-mover-card-description">Largest daily percentage gains in each asset class.</p>
                </div>

                {categoryTag ? (
                  <span className="panel-tag daily-mover-card-tag" data-scroll-item>
                    {categoryTag}
                  </span>
                ) : null}
              </div>

              <DailyMoverCard
                action={(
                  <Link className="ghost-action daily-mover-card-link" to="/movers/gainers">
                    View all gainers
                  </Link>
                )}
                categoryItems={movers.gainersByCategory}
                fallbackItems={movers.gainers}
                visibleCategories={visibleCategories}
                title="Leading today"
                tone="positive"
              />
            </section>

            {betweenPanels ? (
              <div className="daily-movers-between" data-scroll-item>
                {betweenPanels}
              </div>
            ) : null}

            <section
              className="daily-mover-panel daily-mover-panel--negative"
              data-scroll-item
              data-scroll-reveal="rise"
              data-scroll-tone="negative"
            >
              <div className="daily-mover-panel-header" data-scroll-stagger>
                <div className="daily-mover-panel-copy" data-scroll-item>
                  <p className="section-label">{movers.partial ? 'Available losers' : 'Bottom 3 losers'}</p>
                  <p className="daily-mover-card-description">Largest daily percentage declines in each asset class.</p>
                </div>

                {categoryTag ? (
                  <span className="panel-tag daily-mover-card-tag" data-scroll-item>
                    {categoryTag}
                  </span>
                ) : null}
              </div>

              <DailyMoverCard
                action={(
                  <Link className="ghost-action daily-mover-card-link" to="/movers/losers">
                    View all losers
                  </Link>
                )}
                categoryItems={movers.losersByCategory}
                fallbackItems={movers.losers}
                visibleCategories={visibleCategories}
                title="Lagging today"
                tone="negative"
              />
            </section>
          </div>
          {variant === 'landing' ? (
            <p
              className="movers-guest-cta"
              data-scroll-reveal="rise"
              data-scroll-tone="neutral"
            >
              <Link className="movers-guest-cta-link" to="/signup">Create a free account</Link>
              {' '}to track these symbols and get notified when they hit a price you set.
            </p>
          ) : null}
        </>
      ) : null}
    </section>
  )
}
