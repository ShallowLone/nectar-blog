import { Link } from 'react-router-dom';
import { Heart, MessageCircle } from 'lucide-react';
import SmartImage from './SmartImage';
import GamePill from './GamePill';
import { formatDate, formatNumber, pad2 } from '../lib/format';

/**
 * Editorial article card.
 * variants: "vertical" (default grid card), "wide" (horizontal bento lead),
 * "compact" (numbered rail list with small thumbnail).
 */
export default function PostCard({
  post,
  variant = 'vertical',
  eager = false,
  index,
  showExcerpt = true,
  showTags = false,
  headingLevel = 'h3',
  className = '',
}) {
  const Heading = headingLevel;
  const to = `/journal/${post.slug}`;
  const alt = post.coverAlt || post.title;

  if (variant === 'compact') {
    return (
      <article className={`post-card post-card--compact ${className}`.trim()}>
        {typeof index === 'number' ? (
          <span className="post-card__num" aria-hidden="true">
            {pad2(index)}
          </span>
        ) : null}
        <div className="post-card__body">
          <div className="post-card__kicker">
            <GamePill game={post.game} />
            <span className="post-card__read">{post.readTime} min</span>
          </div>
          <Heading className="post-card__title">
            <Link to={to} className="post-card__link">
              {post.title}
            </Link>
          </Heading>
        </div>
        <div className="post-card__thumb">
          <SmartImage src={post.cover} alt={alt} game={post.game} />
        </div>
      </article>
    );
  }

  if (variant === 'wide') {
    return (
      <article className={`post-card post-card--wide ${className}`.trim()}>
        <div className="post-card__media">
          <SmartImage src={post.cover} alt={alt} game={post.game} eager={eager} />
        </div>
        <div className="post-card__body">
          <div className="post-card__meta">
            <GamePill game={post.game} />
            <span className="post-card__sep" aria-hidden="true">
              ·
            </span>
            <span>{post.readTime} min read</span>
          </div>
          <Heading className="post-card__title">
            <Link to={to} className="post-card__link">
              {post.title}
            </Link>
          </Heading>
          {showExcerpt && post.excerpt ? <p className="post-card__excerpt">{post.excerpt}</p> : null}
          <div className="post-card__foot">
            <span className="post-card__author">{post.author}</span>
            <span className="post-card__sep" aria-hidden="true">
              ·
            </span>
            <span>{formatDate(post.createdAt)}</span>
            <span className="post-card__likes">
              <Heart size={12} aria-hidden="true" /> {formatNumber(post.likes)}
            </span>
          </div>
        </div>
      </article>
    );
  }

  const tags = Array.isArray(post.tags) ? post.tags.slice(0, 2) : [];

  return (
    <article className={`post-card post-card--vertical ${className}`.trim()}>
      <div className="post-card__media">
        <SmartImage src={post.cover} alt={alt} game={post.game} eager={eager} />
      </div>
      <div className="post-card__body">
        <div className="post-card__meta">
          <GamePill game={post.game} />
          <span className="post-card__sep" aria-hidden="true">
            ·
          </span>
          <span>{post.readTime} min read</span>
        </div>
        <Heading className="post-card__title">
          <Link to={to} className="post-card__link">
            {post.title}
          </Link>
        </Heading>
        {showExcerpt && post.excerpt ? <p className="post-card__excerpt">{post.excerpt}</p> : null}
        {showTags && tags.length ? (
          <p className="post-card__tags">
            {tags.map((tag) => (
              <span key={tag} className="post-card__tag">
                {tag}
              </span>
            ))}
          </p>
        ) : null}
        <div className="post-card__foot">
          <span className="post-card__author">{post.author}</span>
          <span className="post-card__sep" aria-hidden="true">
            ·
          </span>
          <span>{formatDate(post.createdAt)}</span>
          <span className="post-card__stats">
            <span className="post-card__likes" title={`${formatNumber(post.likes)} likes`}>
              <Heart size={12} aria-hidden="true" /> {formatNumber(post.likes)}
            </span>
            {typeof post.commentCount === 'number' && post.commentCount > 0 ? (
              <span className="post-card__comments" title={`${post.commentCount} comments`}>
                <MessageCircle size={12} aria-hidden="true" /> {post.commentCount}
              </span>
            ) : null}
          </span>
        </div>
      </div>
    </article>
  );
}
