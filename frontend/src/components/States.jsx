import { RefreshCw, AlertCircle } from 'lucide-react';
import { HiveMark } from './Motifs';

export function EmptyState({ title, message, action, tone = 'light', mark = true, className = '' }) {
  return (
    <div className={`state state--empty state--${tone} ${className}`.trim()} role="status">
      {mark ? (
        <div className="state__mark">
          <HiveMark size={92} tone={tone === 'dark' ? 'light' : 'ink'} />
        </div>
      ) : null}
      <h3 className="state__title">{title}</h3>
      {message ? <p className="state__text">{message}</p> : null}
      {action ? <div className="state__actions">{action}</div> : null}
    </div>
  );
}

export function ErrorState({
  title = 'The signal dropped',
  message = 'We could not reach the hive just now. Check your connection and try again.',
  onRetry,
  retryLabel = 'Try again',
  tone = 'light',
  compact = false,
  className = '',
}) {
  return (
    <div
      className={`state state--error state--${tone} ${compact ? 'state--compact' : ''} ${className}`.trim()}
      role="alert"
    >
      <div className="state__icon" aria-hidden="true">
        <AlertCircle size={compact ? 20 : 26} />
      </div>
      <h3 className="state__title">{title}</h3>
      {message ? <p className="state__text">{message}</p> : null}
      {onRetry ? (
        <div className="state__actions">
          <button type="button" className={`btn btn--sm ${tone === 'dark' ? 'btn--light' : 'btn--ink'}`} onClick={onRetry}>
            <RefreshCw size={14} aria-hidden="true" /> {retryLabel}
          </button>
        </div>
      ) : null}
    </div>
  );
}

export function InlineError({ message, onRetry, retryLabel = 'Retry' }) {
  return (
    <div className="inline-error" role="alert">
      <AlertCircle size={16} aria-hidden="true" />
      <span>{message}</span>
      {onRetry ? (
        <button type="button" className="inline-error__retry" onClick={onRetry}>
          <RefreshCw size={13} aria-hidden="true" /> {retryLabel}
        </button>
      ) : null}
    </div>
  );
}
