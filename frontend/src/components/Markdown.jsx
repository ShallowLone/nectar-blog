import { Children, isValidElement, useMemo, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Link } from 'react-router-dom';
import SmartImage from './SmartImage';
import { extractHeadings, slugify } from '../lib/format';

function textOf(node) {
  if (node === null || node === undefined || typeof node === 'boolean') return '';
  if (typeof node === 'string' || typeof node === 'number') return String(node);
  if (Array.isArray(node)) return node.map(textOf).join('');
  if (isValidElement(node)) return textOf(node.props?.children);
  return '';
}

// Fold a standalone italic caption paragraph that directly follows an image
// into the image's Markdown title. The paragraph renderer then emits one
// semantic <figure> with a <figcaption> instead of a bare <img> plus a
// look-alike italic paragraph.
function foldFigureCaptions(markdown) {
  return markdown.replace(
    /(!\[[^\]]*\]\([^)\s]+\))[ \t]*\n[ \t]*\n[ \t]*(\*[^*\n]+\*|_[^_\n]+_)(?=[ \t]*(?:\n|$))/g,
    (match, image, wrapped) => {
      const caption = wrapped.slice(1, -1).trim();
      if (!caption) return match;
      return image.replace(/\)\s*$/, ` "${caption.replace(/"/g, '&quot;')}")`);
    }
  );
}

function MDImg({ src, alt, title, game }) {
  // Portrait artwork gets a 3:4 frame biased toward the top, so faces stay in
  // view instead of being cropped to the torso by the default 16:10 figure.
  const [portrait, setPortrait] = useState(false);
  return (
    <span className={`md-figure-media${portrait ? ' md-figure-media--portrait' : ''}`}>
      <SmartImage
        src={src}
        alt={alt || ''}
        title={title}
        game={game}
        onLoad={(event) => {
          const img = event.currentTarget;
          if (img.naturalHeight > img.naturalWidth) setPortrait(true);
        }}
      />
    </span>
  );
}

function isBlankString(child) {
  return typeof child === 'string' && child.trim() === '';
}

/**
 * Shared Markdown renderer for article bodies and the Studio preview.
 * Headings share IDs with extractHeadings() so the TOC links land correctly.
 */
export default function Markdown({ content, game, className = '' }) {
  const source = typeof content === 'string' ? content : '';
  const renderedSource = useMemo(() => foldFigureCaptions(source), [source]);
  const headings = useMemo(() => extractHeadings(source), [source]);
  const cursors = new Map();

  function headingId(level, children) {
    const text = textOf(children).trim();
    const key = `${level}:${text}`;
    const n = cursors.get(key) || 0;
    cursors.set(key, n + 1);
    const matches = headings.filter((h) => h.level === level && h.text === text);
    return matches[n]?.id || slugify(text) || 'section';
  }

  const components = {
    h1({ children }) {
      return (
        <h2 id={headingId(1, children)} className="md-h1">
          {children}
        </h2>
      );
    },
    h2({ children }) {
      return (
        <h2 id={headingId(2, children)} className="md-h2">
          {children}
        </h2>
      );
    },
    h3({ children }) {
      return (
        <h3 id={headingId(3, children)} className="md-h3">
          {children}
        </h3>
      );
    },
    h4({ children }) {
      return <h4 className="md-h4">{children}</h4>;
    },
    p({ children }) {
      const items = Children.toArray(children).filter((c) => !isBlankString(c));
      const first = items[0];
      // react-markdown passes the custom `img` component element to `p` before
      // it is rendered, so detect image elements by their props rather than by
      // the host tag name. An image on its own line (optionally followed by an
      // italic caption in the same paragraph) becomes a <figure>.
      const isImageEl =
        isValidElement(first) &&
        first.type !== MDImg &&
        typeof first.props?.src === 'string' &&
        (first.type === 'img' || typeof first.type === 'function');
      const isFigure =
        isImageEl ||
        (isValidElement(first) &&
          (first.type === MDImg ||
            (typeof first.props?.className === 'string' && first.props.className.includes('md-figure-media'))));
      if (isFigure) {
        const rest = items.slice(1);
        // Captions: an italic line in the same paragraph becomes a <figcaption>.
        // If the image stands alone, the next block (often an italic caption
        // paragraph) is left untouched so it isn't duplicated; we never mirror
        // alt text into a visible figcaption.
        let caption =
          typeof first.props.title === 'string' && first.props.title.trim() ? first.props.title.trim() : '';
        let consumedRest = rest.length === 0;
        if (rest.length === 1 && isValidElement(rest[0]) && (rest[0].type === 'em' || rest[0].type === 'i')) {
          caption = textOf(rest[0]).trim();
          consumedRest = true;
        }
        if (consumedRest) {
          const media = isImageEl ? (
            <MDImg src={first.props.src} alt={first.props.alt} title={first.props.title} game={game} />
          ) : (
            first
          );
          return (
            <figure className="md-figure">
              {media}
              {caption ? <figcaption>{caption}</figcaption> : null}
            </figure>
          );
        }
      }
      return <p>{children}</p>;
    },
    a({ href = '', title, children }) {
      if (/^https?:\/\//i.test(href)) {
        return (
          <a href={href} title={title} target="_blank" rel="noopener noreferrer">
            {children}
          </a>
        );
      }
      if (href.startsWith('/')) {
        return (
          <Link to={href} title={title}>
            {children}
          </Link>
        );
      }
      return (
        <a href={href} title={title}>
          {children}
        </a>
      );
    },
    img({ src, alt, title }) {
      return <MDImg src={src} alt={alt} title={title} game={game} />;
    },
    blockquote({ children }) {
      return <blockquote className="md-quote">{children}</blockquote>;
    },
    ul({ children }) {
      return <ul className="md-list">{children}</ul>;
    },
    ol({ children }) {
      return <ol className="md-list md-list--ordered">{children}</ol>;
    },
    pre({ children }) {
      return <pre className="md-pre">{children}</pre>;
    },
    code({ className, children }) {
      return <code className={className}>{children}</code>;
    },
    hr() {
      return <hr className="md-hr" />;
    },
    table({ children }) {
      return (
        <div className="md-table-wrap">
          <table>{children}</table>
        </div>
      );
    },
  };

  return (
    <div className={`prose ${className}`.trim()}>
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {renderedSource}
      </ReactMarkdown>
    </div>
  );
}
