import { useReveal } from '../lib/hooks';

// Wraps content in a restrained rise/fade that plays when scrolled into view.
// Content stays visible by default, so nothing is ever hidden if JS observers
// or screenshots never scroll that far.
export default function Reveal({ as: Tag = 'div', className = '', delay = 0, children, ...rest }) {
  const { ref, className: revealClass } = useReveal();
  return (
    <Tag
      ref={ref}
      className={`${revealClass} ${className}`.trim()}
      style={delay ? { animationDelay: `${delay}ms` } : undefined}
      {...rest}
    >
      {children}
    </Tag>
  );
}
