'use client'

/**
 * <StubBanner provider /> : the LLM-status banner, driven by GET /health's
 * `provider`.
 *
 * - `none`  → red "LLM not configured" banner: no router0 key is set, so the
 *             LLM features (ask, clean, notes) are disabled — never faked.
 * - `stub`  → yellow "stub mode" banner: the offline provider was selected
 *             explicitly (AGENT_LLM_PROVIDER=stub) and returns canned answers.
 * - anything else (router0 / anthropic) or still loading → nothing.
 */

const codeCls = 'rounded px-1 py-0.5 text-xs'

export function StubBanner({ provider }: { provider?: string | null }) {
  if (provider === 'none') {
    return (
      <div
        role="alert"
        className="border-b border-red-300 bg-red-100 px-4 py-2 text-center text-sm text-red-900"
      >
        <span className="font-semibold">LLM not configured</span> — set{' '}
        <code className={`${codeCls} bg-red-200/70`}>AGENT_ROUTER0_API_KEY</code> to
        enable questions, cleaning and dataset notes. Uploads and browsing still work.
      </div>
    )
  }

  if (provider !== 'stub') return null

  return (
    <div
      role="status"
      className="border-b border-yellow-300 bg-yellow-100 px-4 py-2 text-center text-sm text-yellow-900"
    >
      <span className="font-semibold">Stub mode</span> — the offline stub provider is
      selected (<code className={`${codeCls} bg-yellow-200/70`}>AGENT_LLM_PROVIDER=stub</code>),
      so the agent returns canned answers. Set{' '}
      <code className={`${codeCls} bg-yellow-200/70`}>AGENT_ROUTER0_API_KEY</code> and
      unset the stub for real analysis.
    </div>
  )
}
