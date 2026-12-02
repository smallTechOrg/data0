import { SettingsPanelView } from 'agent-frontend'

// Agent settings: pick the LLM model, cap the agent's iteration budget, and set
// per-million token pricing used to cost each data-analysis run.
export const Settings = () => (
  <SettingsPanelView
    open={true}
    form={{
      llm_model: 'claude-haiku-5-5',
      max_iterations: '12',
      price_input_per_million: '0.10',
      price_output_per_million: '0.50',
    }}
    models={[
      {
        value: 'claude-haiku-5-5',
        label: 'Claude Haiku 5.5 (default)',
        input: 0.1,
        output: 0.5,
      },
      {
        value: 'claude-sonnet-5-5',
        label: 'Claude Sonnet 5.5',
        input: 2,
        output: 10,
      },
    ]}
    saving={false}
    error={null}
    saved={false}
    priceAutoFilled={false}
    onClose={() => {}}
    onModelChange={() => {}}
    onMaxIterationsChange={() => {}}
    onPriceChange={() => () => {}}
    onSave={() => {}}
  />
)
