import { Link } from 'react-router-dom';
import { BeeMark } from './Motifs';

export default function Logo({ tone = 'ink', size = 'md', asLink = true, className = '' }) {
  const inner = (
    <>
      <BeeMark size={size === 'lg' ? 46 : 34} className="logo__mark" />
      <span className="logo__type">
        <span className="logo__word">NECTAR</span>
        <span className="logo__sup">Field Journal</span>
      </span>
    </>
  );
  const classes = `logo logo--${tone} logo--${size} ${className}`.trim();

  if (!asLink) {
    return (
      <span className={classes}>
        {inner}
      </span>
    );
  }
  return (
    <Link to="/" className={classes} aria-label="NECTAR Field Journal — home">
      {inner}
    </Link>
  );
}
