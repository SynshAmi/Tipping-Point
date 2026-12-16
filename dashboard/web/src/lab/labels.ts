import type { LiveEvent } from "./useLiveRun";

export const POLICIES: Record<string, { label: string; note: string }> = {
  no_retry: { label: "No retries", note: "Gives up on the first rejection." },
  naive: {
    label: "Immediate retries",
    note: "Retries right away, again and again, until the task's 60 s deadline.",
  },
  sdk_default: {
    label: "SDK default",
    note: "Retries up to 2 times, waiting the provider's Retry-After (5 s). Mirrors common SDK defaults.",
  },
  backoff_jitter: {
    label: "Backoff with jitter",
    note: "Up to 5 retries with a random, growing wait (never shorter than Retry-After).",
  },
  retry_budget: {
    label: "Retry budget",
    note: "Retries only while retries stay within 10% of recent requests; otherwise gives up.",
  },
  circuit_breaker: {
    label: "Circuit breaker",
    note: "Stops sending when half of recent calls fail, pauses 10 s, then tests with a few tasks.",
  },
  admission_control: {
    label: "Admission control",
    note: "Turns away new tasks in proportion to the recent rejection rate.",
  },
};

export const TOGGLES: Record<string, { name: string; note: string }> = {
  failed_costs_quota: {
    name: "Failed requests cost quota",
    note: "Rejected requests still count against the rate limit, as OpenAI documents.",
  },
  key_cooldown: {
    name: "Key cooldown",
    note: "If half of recent requests are rejected, the API key is locked for 15 s.",
  },
  context_inflation: {
    name: "Context growth",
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

export function describeEvent(event: LiveEvent): string {
  switch (event.type) {
    case "burst_start":
      return `Burst started: ${percent(event.fraction)} capacity for ${event.duration_s} s`;
    case "burst_end":
      return "Burst ended";
    case "policy_switch":
      return `Policy changed: ${POLICIES[event.policy].label}`;
    case "cooldown_trigger":
      return "Key cooldown started";
  }
}
