import { useEffect, useRef } from 'react';
import { useLocation } from 'react-router-dom';

// Scrolls to top on route change, or to the #hash target when one is present.
// Same-page hash changes (e.g. "Join the hive" on the home page) glide; cross-
// page hash navigations land instantly once the destination has rendered.
export default function ScrollToTop() {
  const { pathname, hash } = useLocation();
  const previousPathRef = useRef(pathname);

  useEffect(() => {
    const samePage = previousPathRef.current === pathname;
    previousPathRef.current = pathname;

    if (hash) {
      const id = decodeURIComponent(hash.slice(1));
      let raf1 = 0;
      let raf2 = 0;
      let timer = 0;
      let smooth = false;
      try {
        smooth = samePage && !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      } catch {
        smooth = false;
      }
      const jump = () => {
        const el = document.getElementById(id);
        if (el) el.scrollIntoView({ behavior: smooth ? 'smooth' : 'auto', block: 'start' });
        else window.scrollTo(0, 0);
      };
      raf1 = window.requestAnimationFrame(() => {
        raf2 = window.requestAnimationFrame(jump);
      });
      if (!smooth) {
        timer = window.setTimeout(() => {
          const el = document.getElementById(id);
          if (el && el.getBoundingClientRect().top > window.innerHeight * 0.6) {
            el.scrollIntoView({ behavior: 'auto', block: 'start' });
          }
        }, 260);
      }
      return () => {
        window.cancelAnimationFrame(raf1);
        window.cancelAnimationFrame(raf2);
        window.clearTimeout(timer);
      };
    }
    window.scrollTo(0, 0);
    return undefined;
  }, [pathname, hash]);

  return null;
}
