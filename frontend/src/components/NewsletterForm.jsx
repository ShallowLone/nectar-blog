import { useId, useState } from 'react';
import { ArrowRight, CheckCircle2, AlertCircle, Loader2 } from 'lucide-react';
import { api, isAbortError } from '../lib/api';

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export default function NewsletterForm({ variant = 'panel', idPrefix = 'newsletter' }) {
  const autoId = useId();
  const inputId = `${idPrefix}-${autoId.replace(/[^a-zA-Z0-9_-]/g, '')}`;
  const [email, setEmail] = useState('');
  const [status, setStatus] = useState('idle'); // idle | loading | success | error
  const [message, setMessage] = useState('');
  const [fieldError, setFieldError] = useState('');

  const dark = variant === 'dark';

  async function handleSubmit(event) {
    event.preventDefault();
    if (status === 'loading') return;
    const value = email.trim();
    if (!value) {
      setFieldError('Please enter your email address.');
      setStatus('error');
      setMessage('');
      return;
    }
    if (!EMAIL_RE.test(value) || value.length > 254) {
      setFieldError('That email address does not look right.');
      setStatus('error');
      setMessage('');
      return;
    }
    setFieldError('');
    setMessage('');
    setStatus('loading');
    try {
      const res = await api.subscribe(value.toLowerCase());
      setStatus('success');
      setMessage(
        res?.alreadySubscribed
          ? 'You are already part of the hive — the next dispatch is on its way.'
          : 'You are in the hive. Look out for Issue 07 in your inbox.'
      );
      setEmail('');
    } catch (err) {
      if (isAbortError(err)) return;
      setStatus('error');
      setMessage(err.message || 'Could not add you to the list just now. Please try again.');
    }
  }

  return (
    <form
      className={`newsletter-form newsletter-form--${variant}`}
      onSubmit={handleSubmit}
      noValidate
      aria-label="Subscribe to the NECTAR letter"
    >
      <div className="newsletter-form__row">
        <label htmlFor={inputId} className="sr-only">
          Email address
        </label>
        <input
          id={inputId}
          type="email"
          name="email"
          className={`newsletter-form__input ${fieldError ? 'has-error' : ''}`}
          placeholder="you@example.com"
          value={email}
          onChange={(e) => {
            setEmail(e.target.value);
            if (fieldError) setFieldError('');
            if (status === 'error') {
              setStatus('idle');
              setMessage('');
            }
          }}
          autoComplete="email"
          inputMode="email"
          aria-invalid={fieldError ? 'true' : undefined}
          aria-describedby={`${inputId}-msg`}
          disabled={status === 'loading'}
        />
        <button
          type="submit"
          className={`btn ${dark ? 'btn--honey' : 'btn--ink'} newsletter-form__btn`}
          disabled={status === 'loading'}
        >
          {status === 'loading' ? (
            <>
              <Loader2 size={15} className="spin" aria-hidden="true" /> Joining…
            </>
          ) : (
            <>
              {dark ? 'Subscribe' : 'Join the hive'} <ArrowRight size={15} aria-hidden="true" />
            </>
          )}
        </button>
      </div>
      <div id={`${inputId}-msg`} className="newsletter-form__feedback" aria-live="polite">
        {fieldError ? (
          <p className="form-msg form-msg--error" role="alert">
            <AlertCircle size={14} aria-hidden="true" /> {fieldError}
          </p>
        ) : null}
        {message ? (
          <p className={`form-msg ${status === 'success' ? 'form-msg--ok' : 'form-msg--error'}`} role={status === 'success' ? 'status' : 'alert'}>
            {status === 'success' ? (
              <CheckCircle2 size={14} aria-hidden="true" />
            ) : (
              <AlertCircle size={14} aria-hidden="true" />
            )}
            {message}
          </p>
        ) : null}
      </div>
      {variant === 'panel' ? (
        <p className="newsletter-form__note">
          One letter per issue. No noise, no spam, no selling your address — unsubscribe whenever you like.
        </p>
      ) : null}
    </form>
  );
}
