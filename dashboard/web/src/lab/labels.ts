export const POLICIES: Record<string, string> = {
  no_retry: "No retries",
  naive: "Immediate retries",
  sdk_default: "SDK default",
  backoff_jitter: "Backoff with jitter",
  retry_budget: "Retry budget",
  circuit_breaker: "Circuit breaker",
  admission_control: "Admission control",
};

export const TOGGLES: Record<string, { name: string; short: string; note: string }> = {
  failed_costs_quota: {
    name: "Failed requests cost quota",
    short: "Quota",
    note: "Rejected requests still count against the rate limit, as OpenAI documents.",
  },
  key_cooldown: {
    name: "Key cooldown",
    short: "Cooldown",
    note: "If half of recent requests are rejected, the API key is locked for 15 s.",
  },
  context_inflation: {
    name: "Context growth",
    short: "Context growth",
    note: "Each retry adds the error message to the prompt.",
  },
};

/** Simulated time as mm:ss. */
export function clock(seconds: number): string {
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${pad(Math.floor(seconds / 60))}:${pad(Math.floor(seconds % 60))}`;
}

export function percent(share: number): string {
  return `${Math.round(share * 100)}%`;
}
