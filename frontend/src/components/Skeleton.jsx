export default function Skeleton({ className = '', style, dark = false }) {
  return (
    <span
      className={`skeleton ${dark ? 'skeleton--dark' : ''} ${className}`.trim()}
      style={style}
      aria-hidden="true"
    />
  );
}

export function PostCardSkeleton({ variant = 'vertical' }) {
  if (variant === 'compact') {
    return (
      <div className="post-card post-card--compact post-card--skeleton" aria-hidden="true">
        <Skeleton className="sk-line" style={{ width: 26, height: 14 }} />
        <div className="post-card__body">
          <Skeleton className="sk-line" style={{ width: 70, height: 10 }} />
          <Skeleton className="sk-line" style={{ width: '92%', height: 18, marginTop: 10 }} />
          <Skeleton className="sk-line" style={{ width: '58%', height: 18, marginTop: 6 }} />
        </div>
        <Skeleton className="post-card__thumb" style={{ borderRadius: 6 }} />
      </div>
    );
  }
  if (variant === 'wide') {
    return (
      <div className="post-card post-card--wide post-card--skeleton" aria-hidden="true">
        <Skeleton className="sk-media" style={{ minHeight: 320 }} />
        <div className="post-card__body">
          <Skeleton className="sk-line" style={{ width: 90, height: 12 }} />
          <Skeleton className="sk-line" style={{ width: '94%', height: 30, marginTop: 18 }} />
          <Skeleton className="sk-line" style={{ width: '76%', height: 30, marginTop: 8 }} />
          <Skeleton className="sk-line" style={{ width: '100%', height: 13, marginTop: 20 }} />
          <Skeleton className="sk-line" style={{ width: '84%', height: 13, marginTop: 8 }} />
          <Skeleton className="sk-line" style={{ width: 150, height: 12, marginTop: 26 }} />
        </div>
      </div>
    );
  }
  return (
    <div className="post-card post-card--vertical post-card--skeleton" aria-hidden="true">
      <Skeleton className="sk-media" style={{ aspectRatio: '4 / 3' }} />
      <div className="post-card__body">
        <Skeleton className="sk-line" style={{ width: 96, height: 12 }} />
        <Skeleton className="sk-line" style={{ width: '96%', height: 24, marginTop: 14 }} />
        <Skeleton className="sk-line" style={{ width: '70%', height: 24, marginTop: 8 }} />
        <Skeleton className="sk-line" style={{ width: '100%', height: 12, marginTop: 16 }} />
        <Skeleton className="sk-line" style={{ width: '88%', height: 12, marginTop: 8 }} />
        <Skeleton className="sk-line" style={{ width: 140, height: 11, marginTop: 20 }} />
      </div>
    </div>
  );
}
