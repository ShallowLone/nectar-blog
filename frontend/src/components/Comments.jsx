import { useEffect, useRef, useState } from 'react';
import { AlertCircle, CheckCircle2, Loader2, Send } from 'lucide-react';
import { api, isAbortError } from '../lib/api';
import Monogram from './Monogram';
import Skeleton from './Skeleton';
import { ErrorState } from './States';
import { formatDate, formatRelative } from '../lib/format';

const AUTHOR_MIN = 2;
const AUTHOR_MAX = 40;
const BODY_MIN = 2;
const BODY_MAX = 800;

export default function Comments({ slug }) {
  const [list, setList] = useState({ status: 'loading', items: [], total: 0, error: null });
  const [reloadTick, setReloadTick] = useState(0);

  const [author, setAuthor] = useState('');
  const [body, setBody] = useState('');
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitError, setSubmitError] = useState('');
  const [success, setSuccess] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const successTimer = useRef(0);
  const submitLock = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    setList((prev) => ({ ...prev, status: 'loading', error: null }));
    api
      .getComments(slug, { signal: controller.signal })
      .then((data) => {
        setList({
          status: 'ready',
          items: Array.isArray(data?.items) ? data.items : [],
          total: typeof data?.total === 'number' ? data.total : (data?.items?.length ?? 0),
          error: null,
        });
      })
      .catch((err) => {
        if (isAbortError(err)) return;
        setList((prev) => ({ ...prev, status: 'error', error: err }));
      });
    return () => controller.abort();
  }, [slug, reloadTick]);

  useEffect(
    () => () => {
      window.clearTimeout(successTimer.current);
    },
    []
  );

  useEffect(() => {
    setAuthor('');
    setBody('');
    setFieldErrors({});
    setSubmitError('');
    setSuccess('');
  }, [slug]);

  function validate() {
    const errs = {};
    const a = author.trim();
    const b = body.trim();
    if (a.length < AUTHOR_MIN) errs.author = 'Please add a name of at least 2 characters.';
    else if (a.length > AUTHOR_MAX) errs.author = `Names are capped at ${AUTHOR_MAX} characters.`;
    if (b.length < BODY_MIN) errs.body = 'Your note needs at least 2 characters.';
    else if (b.length > BODY_MAX) errs.body = `Notes are capped at ${BODY_MAX} characters.`;
    return errs;
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (submitLock.current) return;
    setSuccess('');
    setSubmitError('');
    const errs = validate();
    setFieldErrors(errs);
    if (Object.keys(errs).length) {
      const first = document.getElementById(errs.author ? 'comment-author' : 'comment-body');
      first?.focus();
      return;
    }
    submitLock.current = true;
    setSubmitting(true);
    try {
      const res = await api.addComment(slug, { author: author.trim(), body: body.trim() });
      const comment =
        res?.comment || {
          id: `local-${Date.now()}`,
          postSlug: slug,
          author: author.trim(),
          body: body.trim(),
          createdAt: new Date().toISOString(),
        };
      if (list.status === 'ready') {
        setList((prev) => ({
          ...prev,
          items: [comment, ...prev.items.filter((c) => c.id !== comment.id)],
          total: prev.total + 1,
        }));
      } else {
        setReloadTick((t) => t + 1);
      }
      setBody('');
      setSuccess('Note posted — thanks for joining the thread.');
      window.clearTimeout(successTimer.current);
      successTimer.current = window.setTimeout(() => setSuccess(''), 6000);
    } catch (err) {
      if (isAbortError(err)) return;
      if (err.fields && typeof err.fields === 'object') {
        const mapped = {};
        if (err.fields.author) mapped.author = err.fields.author;
        if (err.fields.body) mapped.body = err.fields.body;
        setFieldErrors(mapped);
        if (!Object.keys(mapped).length) setSubmitError(err.message);
      } else {
        setSubmitError(err.message || 'Your note could not be posted. Please try again.');
      }
    } finally {
      submitLock.current = false;
      setSubmitting(false);
    }
  }

  const countLabel =
    list.status === 'ready'
      ? `${list.total} ${list.total === 1 ? 'note' : 'notes'}`
      : list.status === 'loading'
        ? '…'
        : '—';

  return (
    <section className="comments" aria-labelledby="comments-heading" id="comments">
      <div className="comments__head">
        <div>
          <p className="eyebrow">The conversation</p>
          <h2 id="comments-heading" className="comments__title">
            Notes from the hive
          </h2>
        </div>
        <span className="comments__count" aria-live="polite">
          {countLabel}
        </span>
      </div>

      <form className="comment-form" onSubmit={handleSubmit} noValidate>
        <div className={`field ${fieldErrors.author ? 'has-error' : ''}`}>
          <label htmlFor="comment-author" className="field__label">
            Your name
          </label>
          <input
            id="comment-author"
            name="author"
            type="text"
            className="input"
            placeholder="How should we call you?"
            value={author}
            maxLength={AUTHOR_MAX + 20}
            onChange={(e) => {
              setAuthor(e.target.value);
              if (fieldErrors.author) setFieldErrors((f) => ({ ...f, author: undefined }));
            }}
            autoComplete="name"
            aria-invalid={fieldErrors.author ? 'true' : undefined}
            aria-describedby={fieldErrors.author ? 'comment-author-error' : undefined}
            disabled={submitting}
          />
          {fieldErrors.author ? (
            <p className="field__error" id="comment-author-error" role="alert">
              <AlertCircle size={13} aria-hidden="true" /> {fieldErrors.author}
            </p>
          ) : null}
        </div>

        <div className={`field ${fieldErrors.body ? 'has-error' : ''}`}>
          <div className="field__label-row">
            <label htmlFor="comment-body" className="field__label">
              Add a note
            </label>
            <span className={`field__count ${body.length > BODY_MAX ? 'is-over' : ''}`}>
              {body.length}/{BODY_MAX}
            </span>
          </div>
          <textarea
            id="comment-body"
            name="body"
            className="textarea"
            rows={4}
            placeholder="What stayed with you after reading?"
            value={body}
            onChange={(e) => {
              setBody(e.target.value);
              if (fieldErrors.body) setFieldErrors((f) => ({ ...f, body: undefined }));
            }}
            aria-invalid={fieldErrors.body ? 'true' : undefined}
            aria-describedby={fieldErrors.body ? 'comment-body-error' : undefined}
            disabled={submitting}
          />
          {fieldErrors.body ? (
            <p className="field__error" id="comment-body-error" role="alert">
              <AlertCircle size={13} aria-hidden="true" /> {fieldErrors.body}
            </p>
          ) : null}
        </div>

        <div className="comment-form__feedback" aria-live="polite">
          {submitError ? (
            <p className="form-msg form-msg--error" role="alert">
              <AlertCircle size={14} aria-hidden="true" /> {submitError}
            </p>
          ) : null}
          {success ? (
            <p className="form-msg form-msg--ok" role="status">
              <CheckCircle2 size={14} aria-hidden="true" /> {success}
            </p>
          ) : null}
        </div>

        <div className="comment-form__actions">
          <p className="comment-form__note">Be generous. Spoilers happen — flag them kindly.</p>
          <button type="submit" className="btn btn--ink" disabled={submitting}>
            {submitting ? (
              <>
                <Loader2 size={15} className="spin" aria-hidden="true" /> Posting…
              </>
            ) : (
              <>
                Post comment <Send size={14} aria-hidden="true" />
              </>
            )}
          </button>
        </div>
      </form>

      <div className="comments__list" aria-busy={list.status === 'loading'}>
        {list.status === 'loading' ? (
          <div className="comment-skeletons" role="status" aria-label="Loading comments">
            {[0, 1].map((i) => (
              <div className="comment comment--skeleton" key={i}>
                <Skeleton style={{ width: 40, height: 40, borderRadius: '50%' }} />
                <div className="comment__skeleton-body">
                  <Skeleton style={{ width: 130, height: 12 }} />
                  <Skeleton style={{ width: '92%', height: 12, marginTop: 12 }} />
                  <Skeleton style={{ width: '64%', height: 12, marginTop: 8 }} />
                </div>
              </div>
            ))}
          </div>
        ) : null}

        {list.status === 'error' ? (
          <ErrorState
            compact
            title="Comments could not load"
            message={list.error?.message || 'The conversation is out of reach right now.'}
            onRetry={() => setReloadTick((t) => t + 1)}
            retryLabel="Reload comments"
          />
        ) : null}

        {list.status === 'ready' && list.items.length === 0 ? (
          <div className="comments__empty">
            <p className="comments__empty-title">No notes yet.</p>
            <p className="comments__empty-text">Be the first to leave a thought for the next reader.</p>
          </div>
        ) : null}

        {list.status === 'ready' && list.items.length > 0 ? (
          <ul className="comment-list">
            {list.items.map((comment) => (
              <li className="comment" key={comment.id ?? `${comment.author}-${comment.createdAt}`}>
                <Monogram name={comment.author} size="sm" />
                <div className="comment__body">
                  <div className="comment__head">
                    <span className="comment__author">{comment.author}</span>
                    <time
                      className="comment__time"
                      dateTime={comment.createdAt}
                      title={formatDate(comment.createdAt, { withTime: true })}
                    >
                      {formatRelative(comment.createdAt)}
                    </time>
                  </div>
                  <p className="comment__text">{comment.body}</p>
                </div>
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </section>
  );
}
