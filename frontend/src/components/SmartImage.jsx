import { useEffect, useState } from 'react';
import { getGame } from '../data/games';
import { assetUrl } from '../lib/asset';

function FallbackPattern() {
  const hex = (cx, cy, r) => {
    const pts = [];
    for (let i = 0; i < 6; i += 1) {
      const a = (Math.PI / 180) * (60 * i - 90);
      pts.push(`${(cx + r * Math.cos(a)).toFixed(1)},${(cy + r * Math.sin(a)).toFixed(1)}`);
    }
    return pts.join(' ');
  };
  return (
    <svg
      className="smart-img__pattern"
      viewBox="0 0 200 140"
      preserveAspectRatio="xMidYMid slice"
      aria-hidden="true"
      focusable="false"
    >
      <g fill="none" stroke="rgba(251,248,242,.28)" strokeWidth="1.1">
        <polygon points={hex(24, 22, 24)} />
        <polygon points={hex(66, 22, 24)} />
        <polygon points={hex(150, 26, 24)} />
        <polygon points={hex(192, 60, 24)} />
        <polygon points={hex(24, 104, 24)} />
        <polygon points={hex(108, 128, 24)} />
        <polygon points={hex(178, 122, 24)} />
        <polygon points={hex(128, 62, 24)} fill="rgba(251,248,242,.06)" />
      </g>
    </svg>
  );
}

/**
 * Image with an elegant, game-coloured fallback. The wrapper should be a
 * positioned box with a fixed aspect ratio (or absolute-filled parent) — the
 * image fills it with object-fit: cover (or contain in the lightbox).
 */
export default function SmartImage({
  src,
  alt = '',
  game,
  className = '',
  fit = 'cover',
  position,
  eager = false,
  sizes,
  monogram,
  ...rest
}) {
  const [failed, setFailed] = useState(false);
  const resolvedSrc = assetUrl(src);

  useEffect(() => {
    setFailed(false);
  }, [resolvedSrc]);

  const g = getGame(game);
  const style = { '--accent': g.color };

  if (!resolvedSrc || failed) {
    const mono = monogram || g.shortName || 'N';
    return (
      <span
        className={`smart-img smart-img--fallback smart-img--fallback-${fit} ${className}`.trim()}
        style={style}
        role="img"
        aria-label={alt || `${g.name} artwork`}
      >
        <FallbackPattern />
        <svg
          className="smart-img__monogram"
          viewBox="0 0 200 140"
          preserveAspectRatio="xMidYMid meet"
          aria-hidden="true"
          focusable="false"
        >
          <text
            x="100"
            y="73"
            textAnchor="middle"
            dominantBaseline="central"
            fontSize="38"
            fontFamily="'Fraunces Variable', Fraunces, Georgia, serif"
            fontStyle="italic"
            fontWeight="560"
            letterSpacing="1"
            fill="rgba(251,248,242,.94)"
          >
            {mono}
          </text>
        </svg>
      </span>
    );
  }

  return (
    <img
      src={resolvedSrc}
      alt={alt}
      className={`smart-img smart-img--${fit} ${className}`.trim()}
      style={position ? { objectPosition: position } : undefined}
      loading={eager ? 'eager' : 'lazy'}
      decoding="async"
      fetchpriority={eager ? 'high' : undefined}
      sizes={sizes}
      onError={() => setFailed(true)}
      {...rest}
    />
  );
}
