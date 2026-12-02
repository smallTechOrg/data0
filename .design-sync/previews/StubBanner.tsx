import { StubBanner } from 'agent-frontend'

// The LLM-status banner. Renders only when no LLM is configured
// (provider === 'none', red) or the offline stub is selected explicitly
// (provider === 'stub', yellow) — those are the states worth previewing.
export const NotConfigured = () => <StubBanner provider="none" />

export const StubMode = () => <StubBanner provider="stub" />
