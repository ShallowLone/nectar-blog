import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { prefersReducedMotion, scrollToId } from './scroll';

export function usePageTitle(title) {
  useEffect(() => {
    document.title = title ? `${title} — NECTAR` : 'NECTAR — Field notes from the worlds we get lost in';
  }, [title]);
}

export function useBodyScrollLock(locked) {
  useEffect(() => {
    if (!locked) return undefined;
    const prev = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = prev;
    };
  }, [locked]);
}

// Shared dialog behaviour: Esc to close, Tab focus trapping, body scroll lock,
// initial focus (set before paint so dialogs are instantly ready for typing)
// and focus restore on close. Mount the dialog conditionally.
export function useDialog(onClose, initialFocusRef) {
  const containerRef = useRef(null);
  const closeRef = useRef(onClose);
  const previousFocusRef = useRef(null);
  closeRef.current = onClose;

  useLayoutEffect(() => {
    previousFocusRef.current = document.activeElement;
    const target = initialFocusRef?.current || containerRef.current;
    if (target && typeof target.focus === 'function') {
      try {
        target.focus({ preventScroll: true });
      } catch {
        target.focus();
      }
    }
    return () => {
      const previous = previousFocusRef.current;
      if (previous && typeof previous.focus === 'function' && document.contains(previous)) {
        window.setTimeout(() => {
          if (document.contains(previous)) previous.focus({ preventScroll: true });
        }, 0);
      }
    };
    // initialFocusRef is a stable ref object; dialog mounts once per open.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';

    function onKeyDown(event) {
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        closeRef.current?.();
        return;
      }
      if (event.key !== 'Tab') return;
      const root = containerRef.current;
      if (!root) return;
      const nodes = Array.from(
        root.querySelectorAll(
          'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'
        )
      ).filter((el) => el.getClientRects().length > 0);
      if (!nodes.length) {
        event.preventDefault();
        root.focus?.();
        return;
      }
      const first = nodes[0];
      const last = nodes[nodes.length - 1];
      const active = document.activeElement;
      if (event.shiftKey) {
        if (active === first || !root.contains(active)) {
          event.preventDefault();
          last.focus();
        }
      } else if (active === last || !root.contains(active)) {
        event.preventDefault();
        first.focus();
      }
    }

    document.addEventListener('keydown', onKeyDown, true);
    return () => {
      document.removeEventListener('keydown', onKeyDown, true);
      document.body.style.overflow = prevOverflow;
    };
  }, []);

  return containerRef;
}

// Subtle scroll-reveal. Returns a ref and the className to apply.
export function useReveal(options = {}) {
  const ref = useRef(null);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const node = ref.current;
    if (!node) return undefined;
    if (typeof IntersectionObserver === 'undefined' || prefersReducedMotion()) {
      setVisible(true);
      return undefined;
    }
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            setVisible(true);
            observer.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.08, rootMargin: '0px 0px -6% 0px', ...(options.rootMargin ? { rootMargin: options.rootMargin } : {}) }
    );
    observer.observe(node);
    return () => observer.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return { ref, className: visible ? 'reveal is-visible' : 'reveal' };
}

export function useScrollTop() {
  return useCallback(() => {
    window.scrollTo({ top: 0, left: 0, behavior: prefersReducedMotion() ? 'auto' : 'smooth' });
  }, []);
}

export { scrollToId };
