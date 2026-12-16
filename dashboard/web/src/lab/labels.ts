import type { LiveEvent } from "./useLiveRun";

export const POLICIES: Record<string, string> = {
  no_retry: "No retries",
  naive: "Immediate retries",
  sdk_default: "SDK default",
  backoff_jitter: "Backoff with jitter",
  retry_budget: "Retry budget",
  circuit_breaker: "Circuit breaker",
  admission_control: "Admission control",
};

export const TOGGLES: Record<string, { name: string; help: string }> = {
  failed_costs_quota: {
    name: "Failed requests cost quota",
    help: "A rejected request still uses up the rate limit.",
  },
  key_cooldown: {
    name: "Key cooldown",
    help: "Too many 429s in a short time block the API key for a while.",
  },
  context_inflation: {
    name: "Context inflation",
    help: "Every failed call adds error text to the agent's context, so later calls cost more tokens.",
  },
};

export function percent(share: number): string {
  return `${Math.round(share * 100)}%`;
}

export function describeEvent(event: LiveEvent): string {
  switch (event.type) {
    case "burst_start":
      return `Burst started: ${percent(event.fraction)} capacity for ${event.duration_s} s`;
    case "burst_end":
      return "Burst ended";
    case "policy_switch":
      return `Policy changed: ${POLICIES[event.policy]}`;
    case "cooldown_trigger":
      return "Key cooldown started";
  }
}
