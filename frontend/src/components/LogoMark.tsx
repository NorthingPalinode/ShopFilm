import { useId } from "react";

/**
 * 小店导演 logo — a coffee cup whose lid lifts like a clapperboard.
 * Traced from the approved reference mark; colour follows `currentColor`.
 */
export function LogoMark({ className }: { className?: string }) {
  const uid = useId();
  const mask = `${uid}-arm`;
  const clip = `${uid}-cells`;
  return (
    <svg viewBox="14 6.5 60 60" className={className} fill="currentColor" aria-hidden="true">
      <defs>
        <clipPath id={clip}>
          <rect x="3" y="3.8" width="36.3" height="6.4" rx="1.4" />
        </clipPath>
        <mask id={mask} maskUnits="userSpaceOnUse" x="0" y="0" width="90" height="80">
          <g transform="matrix(1 -0.305 0 1 17.5 20.2)">
            <rect width="43" height="14.3" rx="2.6" fill="#fff" />
            <path
              clipPath={`url(#${clip})`}
              fill="#000"
              d="M-7.3 0h7l7.87 14.3h-7z M4.9 0h7l7.87 14.3h-7z M17.1 0h7l7.87 14.3h-7z M29.3 0h7l7.87 14.3h-7z"
            />
          </g>
          <rect y="30" width="90" height="50" fill="#000" />
        </mask>
      </defs>
      <rect width="90" height="80" mask={`url(#${mask})`} />
      <rect x="17.5" y="28.3" width="44" height="3.7" rx="1.85" />
      <path d="M18 37a2.5 2.5 0 0 1 2.5-2.5h39a2.5 2.5 0 0 1 2.5 2.5v13c0 8.5-9 14.5-22 14.5S18 58.5 18 50z" />
      <path
        fillRule="evenodd"
        d="M61 35.8c6 0 10.5 2.6 10.5 8.2v2.5c0 5-3.8 8-10 8z M62 41h3a2.5 2.5 0 0 1 2.5 2.5v5a2.5 2.5 0 0 1-2.5 2.5h-3z"
      />
    </svg>
  );
}
