import { getGame } from '../data/games';
import { initials } from '../lib/format';

export default function Monogram({ name, game, size = 'md', tone = 'auto', className = '' }) {
  const g = game ? getGame(game) : null;
  const hasAccent = Boolean(g);
  const style = hasAccent ? { '--mono-bg': g.color } : undefined;
  return (
    <span
      className={`monogram monogram--${size} monogram--${tone} ${hasAccent ? 'monogram--accent' : ''} ${className}`.trim()}
      style={style}
      aria-hidden="true"
    >
      {initials(name)}
    </span>
  );
}
