import { getGame } from '../data/games';

export default function GamePill({ game, tone = 'light', as = 'span', className = '' }) {
  const g = typeof game === 'object' && game ? game : getGame(game);
  const Tag = as;
  return (
    <Tag
      className={`game-pill game-pill--${tone} ${className}`.trim()}
      style={{ '--accent': g.color }}
    >
      <i className="game-pill__dot" aria-hidden="true" />
      <span>{g.shortName}</span>
    </Tag>
  );
}
