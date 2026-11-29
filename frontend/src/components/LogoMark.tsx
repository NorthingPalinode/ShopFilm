import { useId } from "react";

/**
 * 小店导演 logo — coffee cup with a lifted clapperboard lid.
 * Vectorized cleanly from the user's brand mark; colour follows `currentColor`.
 */
export function LogoMark({ className }: { className?: string }) {
  const uid = useId();
  const maskId = `${uid}-clapper`;
  return (
    <svg viewBox="13 3 64 62" className={className} fill="currentColor" aria-hidden="true">
      <defs>
        <mask id={maskId} maskUnits="userSpaceOnUse" x="0" y="0" width="84" height="74">
          <g transform="translate(16.2 18.4) rotate(-16.7)">
            <rect x="0" y="0" width="45" height="12.6" rx="4.4" fill="#fff" />
            {/* Tiny left hinge dot */}
            <circle cx="4.0" cy="6.6" r="1.35" fill="#000" />
            {/* Three slanted clapperboard cutouts */}
            <path
              fill="#000"
              d="M9.6 3.0 h6.8 l3.0 6.6 h-6.8 z M21.4 3.0 h6.8 l3.0 6.6 h-6.8 z M33.2 3.0 h5.8 a1.8 1.8 0 0 1 1.6 1.0 l2.0 4.4 a1.2 1.2 0 0 1 -1.1 1.2 h-5.3 z"
            />
          </g>
          {/* Trim bottom of tilted hinge cleanly at horizontal base bar */}
          <rect x="0" y="29.3" width="84" height="45" fill="#000" />
        </mask>
      </defs>

      {/* Tilted clapperboard lid */}
      <rect x="0" y="0" width="84" height="32" mask={`url(#${maskId})`} />

      {/* Horizontal clapperboard base bar */}
      <rect x="17.8" y="25.6" width="44.2" height="3.7" rx="1.85" />

      {/* Plump rounded coffee cup body */}
      <path d="M17.4 34.4 C17.4 32.7 18.8 32.3 20.6 32.7 C27.2 33.6 51.8 33.6 58.4 32.7 C60.2 32.3 61.6 32.7 61.6 34.4 C61.6 49.8 55.2 61.2 39.5 61.2 C23.8 61.2 17.4 49.8 17.4 34.4 Z" />

      {/* Smooth rounded cup handle */}
      <path
        d="M60.0 37.4 C68.4 36.9 71.1 40.0 71.1 43.4 C71.1 47.3 67.6 50.0 59.0 49.6"
        fill="none"
        stroke="currentColor"
        strokeWidth="4.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
