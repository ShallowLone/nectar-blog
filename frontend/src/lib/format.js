// Formatting helpers shared across pages.

export const ISSUE = {
  number: '07',
  label: 'Issue 07',
  name: 'The Winter Dispatch',
  season: 'Winter 2026',
};

function toDate(value) {
  if (!value) return null;
  const d = value instanceof Date ? value : new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export function formatDate(value, { withYear = true, withTime = false } = {}) {
  const d = toDate(value);
  if (!d) return '';
  const base = `${MONTHS[d.getMonth()]} ${d.getDate()}`;
  const year = withYear ? `, ${d.getFullYear()}` : '';
  if (!withTime) return base + year;
  const hh = String(d.getHours()).padStart(2, '0');
  const mm = String(d.getMinutes()).padStart(2, '0');
  return `${base}${year} · ${hh}:${mm}`;
}

export function formatRelative(value) {
  const d = toDate(value);
  if (!d) return '';
  const diff = Date.now() - d.getTime();
  const abs = Math.abs(diff);
  const min = 60 * 1000;
  const hour = 60 * min;
  const day = 24 * hour;
  if (abs < min) return 'Just now';
  if (abs < hour) {
    const n = Math.round(abs / min);
    return diff > 0 ? `${n} min ago` : `in ${n} min`;
  }
  if (abs < day) {
    const n = Math.round(abs / hour);
    return diff > 0 ? `${n} hr ago` : `in ${n} hr`;
  }
  if (abs < 2 * day) return diff > 0 ? 'Yesterday' : 'Tomorrow';
  if (abs < 7 * day) {
    const n = Math.round(abs / day);
    return diff > 0 ? `${n} days ago` : `in ${n} days`;
  }
  return formatDate(d);
}

export function formatNumber(value) {
  const n = Number(value) || 0;
  return n.toLocaleString('en-US');
}

export function formatCount(n, singular, plural) {
  return `${n} ${n === 1 ? singular : plural || `${singular}s`}`;
}

export function pluralize(n, singular, plural) {
  return n === 1 ? singular : plural || `${singular}s`;
}

const pad2 = (n) => String(n).padStart(2, '0');
export { pad2 };

export function initials(name) {
  const parts = String(name || '')
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (!parts.length) return 'N';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

// Deterministic slug for headings, anchors and Studio slug suggestions.
export function slugify(text, maxLength = 80) {
  let s = String(text || '')
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/['’]/g, '')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
  if (s.length > maxLength) {
    s = s.slice(0, maxLength).replace(/-+$/g, '');
  }
  return s;
}

export function stripMarkdown(text) {
  return String(text || '')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/\*([^*]+)\*/g, '$1')
    .replace(/_([^_]+)_/g, '$1')
    .replace(/~~([^~]+)~~/g, '$1')
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1');
}

// Extract h2/h3 headings for the article table of contents. IDs are
// deterministic and shared with the Markdown heading renderer.
export function extractHeadings(markdown) {
  const lines = String(markdown || '').split(/\r?\n/);
  const out = [];
  const used = new Map();
  let inFence = false;
  let fenceMarker = '';
  for (const line of lines) {
    const fence = /^\s*(```|~~~)/.exec(line);
    if (fence) {
      if (!inFence) {
        inFence = true;
        fenceMarker = fence[1];
      } else if (fence[1] === fenceMarker) {
        inFence = false;
      }
      continue;
    }
    if (inFence) continue;
    const m = /^(#{2,3})\s+(.+?)\s*#*\s*$/.exec(line);
    if (!m) continue;
    const level = m[1].length;
    const text = stripMarkdown(m[2]).trim();
    if (!text) continue;
    const base = slugify(text) || 'section';
    let id = base;
    let i = 2;
    while (used.has(id)) {
      id = `${base}-${i}`;
      i += 1;
    }
    used.set(id, true);
    out.push({ id, text, level });
  }
  return out;
}

export function readingMinutesLabel(minutes) {
  const m = Number(minutes) || 1;
  return `${m} min read`;
}

export function truncate(text, max = 140) {
  const s = String(text || '').trim();
  if (s.length <= max) return s;
  return `${s.slice(0, max - 1).trimEnd()}…`;
}
