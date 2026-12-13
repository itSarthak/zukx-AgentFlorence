# Contract: configuration files

Both files are versioned. Their content hash is recorded with each run.

## config/models.yaml

```yaml
models:
  - id: claude-sonnet-5-5           # unique id shown in the panel
    provider: anthropic             # anthropic | gemini | deepseek | openai_compat | fake
    endpoint: null                  # required for openai_compat
    api_key_env: ANTHROPIC_API_KEY  # name only, never the value
    capabilities:
      image_input: true
      native_tools: true
      structured_output: true
      params: [max_output_tokens, effort]
      effort_levels: [low, medium, high]
    max_output_tokens: 64000
    context_tokens: 1000000
    output_contract: json_schema    # expected output schema or type
    price_ref: anthropic/claude-sonnet-5-5
reviewer: claude-sonnet-5-5         # fixed reviewer; must accept images
```

## config/prices.yaml

```yaml
version: 2026-12-13.1
prices:
  - ref: anthropic/claude-sonnet-5-5
    currency: USD
    effective_from: 2026-12-13
    effective_to: null
    per_million: {input: 2.00, cache_read: 0.10, cache_write: 2.50, output: 10.00}
    window: null                    # or {timezone, days, hours, excluded_dates} for peak rates
```

Voice, transcription and search entries use `per_1k_characters`, `per_audio_minute` or
`per_request`. An explicit `0` is a known free price; a missing entry blocks dispatch.

## Preflight rules

| Missing capability | Result |
|---|---|
| Image input, scene writer | Degrade: written diagnostics from the reviewer, marked as assisted |
| Native tools | Degrade: validated JSON actions, recorded |
| Image input, reviewer | Reject |
| Structured output | Degrade: validate the text and allow one repair call, recorded |
| API key, price, or FX rate for a non-USD price | Reject |

## Environment

LLM, voice and search keys (including `TAVILY_API_KEY`) are given to the worker only. The worker publishes which variables are
set (never their values) to `readiness`. `INR_PER_USD` converts rupee prices.
