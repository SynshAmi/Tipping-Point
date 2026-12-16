/**
 * A tipping T on a lemon badge, the same in both themes and as in public/icon.svg.
 * The T sits off center before the rotation, so that its margins are equal after it.
 */
export function Logo() {
  return (
    <svg className="logo" viewBox="0 0 64 64" aria-hidden="true">
      <rect width="64" height="64" fill="var(--accent)" />
      <g fill="var(--on-accent)" transform="rotate(-14 32 32)">
        <rect x="14.5" y="16.1" width="40" height="12" />
        <rect x="28.5" y="16.1" width="12" height="36.5" />
      </g>
    </svg>
  );
}
