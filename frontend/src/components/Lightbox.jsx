import { useCallback, useEffect, useRef } from 'react';
import { createPortal } from 'react-dom';
import { ChevronLeft, ChevronRight, ExternalLink, Star, X } from 'lucide-react';
import SmartImage from './SmartImage';
import GamePill from './GamePill';
import { useDialog } from '../lib/hooks';
import { pad2 } from '../lib/format';

export default function Lightbox({ items, index, onClose, onIndexChange }) {
  const closeRef = useRef(null);
  const containerRef = useDialog(onClose, closeRef);
  const item = items[index];
  const total = items.length;
  const multiple = total > 1;

  const goPrev = useCallback(() => {
    if (total < 2) return;
    onIndexChange((index - 1 + total) % total);
  }, [index, total, onIndexChange]);

  const goNext = useCallback(() => {
    if (total < 2) return;
    onIndexChange((index + 1) % total);
  }, [index, total, onIndexChange]);

  useEffect(() => {
    function onKeyDown(event) {
      if (event.key === 'ArrowLeft') {
        event.preventDefault();
        goPrev();
      } else if (event.key === 'ArrowRight') {
        event.preventDefault();
        goNext();
      }
    }
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [goPrev, goNext]);

  if (!item) return null;

  return createPortal(
    <div
      className="lightbox"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        className="lightbox__dialog"
        ref={containerRef}
        role="dialog"
        aria-modal="true"
        aria-label={`Image ${index + 1} of ${total}: ${item.title}`}
        tabIndex={-1}
      >
        <div className="lightbox__top">
          <span className="lightbox__counter" aria-live="polite">
            {pad2(index + 1)} <span aria-hidden="true">/</span> {pad2(total)}
          </span>
          <span className="lightbox__hints" aria-hidden="true">
            ← → to browse · Esc to close
          </span>
          <button
            ref={closeRef}
            type="button"
            className="icon-btn lightbox__close"
            onClick={onClose}
            aria-label="Close image viewer"
          >
            <X size={22} aria-hidden="true" />
          </button>
        </div>

        <div
          className="lightbox__stage"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) onClose();
          }}
        >
          {multiple ? (
            <button
              type="button"
              className="lightbox__nav lightbox__nav--prev"
              onClick={goPrev}
              aria-label="Previous image"
            >
              <ChevronLeft size={26} aria-hidden="true" />
            </button>
          ) : null}

          <div
            className="lightbox__media"
            onMouseDown={(event) => {
              if (event.target === event.currentTarget) onClose();
            }}
          >
            <SmartImage
              key={item.id ?? item.src}
              src={item.src}
              alt={item.caption || item.title}
              game={item.game}
              fit="contain"
              eager
            />
          </div>

          {multiple ? (
            <button
              type="button"
              className="lightbox__nav lightbox__nav--next"
              onClick={goNext}
              aria-label="Next image"
            >
              <ChevronRight size={26} aria-hidden="true" />
            </button>
          ) : null}
        </div>

        <div className="lightbox__info">
          <div className="lightbox__info-main">
            <div className="lightbox__badges">
              <GamePill game={item.game} tone="dark" />
              {item.featured ? (
                <span className="flag-featured flag-featured--dark">
                  <Star size={11} fill="currentColor" aria-hidden="true" /> Featured
                </span>
              ) : null}
            </div>
            <h2 className="lightbox__title">{item.title}</h2>
            {item.caption ? <p className="lightbox__caption">{item.caption}</p> : null}
          </div>
          <div className="lightbox__info-side">
            {item.credit ? <p className="lightbox__credit">{item.credit}</p> : null}
            {item.sourceUrl ? (
              <a
                className="lightbox__source"
                href={item.sourceUrl}
                target="_blank"
                rel="noopener noreferrer"
              >
                Source <ExternalLink size={13} aria-hidden="true" />
              </a>
            ) : null}
          </div>
        </div>
      </div>
    </div>,
    document.body
  );
}
