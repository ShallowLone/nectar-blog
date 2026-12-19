export default function SectionHead({ index, eyebrow, title, description, action, tone = 'light', id }) {
  return (
    <div className={`section-head section-head--${tone}`} id={id}>
      <div className="section-head__rule" aria-hidden="true" />
      <div className="section-head__row">
        <div className="section-head__main">
          <p className="eyebrow section-head__eyebrow">
            {index ? <span className="section-head__index">{index}</span> : null}
            {index ? <span className="section-head__dash" aria-hidden="true" /> : null}
            <span>{eyebrow}</span>
          </p>
          <h2 className="section-head__title">{title}</h2>
        </div>
        {(description || action) && (
          <div className="section-head__aside">
            {description ? <p className="section-head__desc">{description}</p> : null}
            {action}
          </div>
        )}
      </div>
    </div>
  );
}
