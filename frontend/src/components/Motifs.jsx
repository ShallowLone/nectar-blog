// Hand-drawn-ish bee / honeycomb motifs used sparingly across the site.

function hexPoints(cx, cy, r) {
  const pts = [];
  for (let i = 0; i < 6; i += 1) {
    const angle = (Math.PI / 180) * (60 * i - 90);
    pts.push(`${(cx + r * Math.cos(angle)).toFixed(2)},${(cy + r * Math.sin(angle)).toFixed(2)}`);
  }
  return pts.join(' ');
}

export function BeeMark({ size = 36, className = '', title }) {
  return (
    <svg
      className={className}
      width={size}
      height={size}
      viewBox="0 0 40 40"
      fill="none"
      aria-hidden={title ? undefined : 'true'}
      role={title ? 'img' : undefined}
      focusable="false"
    >
      {title ? <title>{title}</title> : null}
      <g transform="rotate(-8 20 20)">
        <path
          d="M20 2.8 L35.1 11.5 L35.1 28.5 L20 37.2 L4.9 28.5 L4.9 11.5 Z"
          stroke="currentColor"
          strokeWidth="1.9"
          strokeLinejoin="round"
        />
        <ellipse
          cx="16.1"
          cy="14.4"
          rx="6.1"
          ry="3.3"
          transform="rotate(-28 16.1 14.4)"
          fill="#FBF8F2"
          stroke="currentColor"
          strokeWidth="1.1"
        />
        <ellipse
          cx="23.7"
          cy="14.1"
          rx="5.9"
          ry="3.2"
          transform="rotate(24 23.7 14.1)"
          fill="#FBF8F2"
          stroke="currentColor"
          strokeWidth="1.1"
        />
        <path
          d="M18.1 15.3 C17.5 13.4 16.6 12.3 15.5 11.7 M21.9 15.3 C22.5 13.4 23.4 12.3 24.5 11.7"
          stroke="currentColor"
          strokeWidth="1.2"
          strokeLinecap="round"
        />
        <ellipse cx="20" cy="22.6" rx="5.3" ry="7.5" fill="#F2B233" stroke="currentColor" strokeWidth="1.4" />
        <path
          d="M15.3 21.2 C17.6 20.4 22.4 20.4 24.7 21.2 M15.2 24.6 C17.6 25.5 22.4 25.5 24.8 24.6"
          stroke="#14120E"
          strokeWidth="1.7"
          strokeLinecap="round"
        />
        <path d="M20 29.9 L18.9 33.2 L21.1 33.2 Z" fill="currentColor" />
      </g>
    </svg>
  );
}

export function HiveMark({ size = 84, className = '', tone = 'ink' }) {
  const line = tone === 'light' ? '#F3EDE2' : '#14120E';
  const h = Math.round(size * 0.84);
  return (
    <svg
      className={className}
      width={size}
      height={h}
      viewBox="0 0 124 102"
      fill="none"
      aria-hidden="true"
      focusable="false"
    >
      <polygon
        points={hexPoints(29, 48, 21)}
        fill="#F2B233"
        stroke={line}
        strokeWidth="2.4"
        strokeLinejoin="round"
      />
      <polygon
        points={hexPoints(62, 29, 21)}
        fill="#E4592D"
        stroke={line}
        strokeWidth="2.4"
        strokeLinejoin="round"
      />
      <polygon
        points={hexPoints(62, 67, 21)}
        fill="none"
        stroke={line}
        strokeWidth="2.4"
        strokeLinejoin="round"
      />
      <polygon
        points={hexPoints(95, 48, 21)}
        fill="none"
        stroke={line}
        strokeWidth="2.4"
        strokeLinejoin="round"
      />
      <path
        d="M99 21 C93 25 88 27 82 27"
        stroke={line}
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeDasharray="0.5 5.5"
      />
      <g transform="rotate(-14 108 13)">
        <ellipse cx="108" cy="10.5" rx="5" ry="2.6" transform="rotate(-28 108 10.5)" fill="#FBF8F2" stroke={line} strokeWidth="1.1" />
        <ellipse cx="108" cy="10.5" rx="5" ry="2.6" transform="rotate(28 108 10.5)" fill="#FBF8F2" stroke={line} strokeWidth="1.1" />
        <ellipse cx="108" cy="13.5" rx="4.2" ry="2.8" fill="#F2B233" stroke={line} strokeWidth="1.2" />
      </g>
    </svg>
  );
}

export function HexGlyph({ size = 10, className = '' }) {
  return (
    <svg
      className={className}
      width={size}
      height={size}
      viewBox="0 0 12 12"
      aria-hidden="true"
      focusable="false"
    >
      <polygon points={hexPoints(6, 6, 5)} fill="currentColor" />
    </svg>
  );
}

// Seamless-looking honeycomb field used behind dark sections / panels.
export function HoneycombField({ className = '' }) {
  const r = 32;
  const w = Math.sqrt(3) * r;
  const vstep = 1.5 * r;
  const polys = [];
  for (let row = -1; row < 9; row += 1) {
    const offset = Math.abs(row % 2) ? w / 2 : 0;
    for (let col = -1; col < 12; col += 1) {
      polys.push(
        <polygon
          key={`${row}-${col}`}
          points={hexPoints(col * w + offset, row * vstep, r - 2.5)}
        />
      );
    }
  }
  return (
    <svg
      className={`honeycomb-field ${className}`}
      viewBox="0 0 560 420"
      preserveAspectRatio="xMidYMid slice"
      aria-hidden="true"
      focusable="false"
    >
      {polys}
    </svg>
  );
}

export function FlightTrail({ className = '' }) {
  return (
    <svg
      className={className}
      viewBox="0 0 220 90"
      fill="none"
      aria-hidden="true"
      focusable="false"
    >
      <path
        d="M6 72 C 44 20, 82 82, 122 42 S 182 12, 208 34"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeDasharray="0.5 7"
      />
      <g transform="translate(204 24) rotate(18)">
        <ellipse cx="0" cy="-4" rx="7" ry="3.4" transform="rotate(-26 0 -4)" fill="#FBF8F2" stroke="currentColor" strokeWidth="1.2" />
        <ellipse cx="0" cy="-4" rx="7" ry="3.4" transform="rotate(26 0 -4)" fill="#FBF8F2" stroke="currentColor" strokeWidth="1.2" />
        <ellipse cx="0" cy="1" rx="5.6" ry="3.8" fill="#F2B233" stroke="currentColor" strokeWidth="1.4" />
      </g>
    </svg>
  );
}
