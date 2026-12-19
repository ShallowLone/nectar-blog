import { HexGlyph } from './Motifs';

const ITEMS = [
  { kind: 'issue', text: 'Issue 07 — The Winter Dispatch' },
  { kind: 'text', text: 'Punishing: Gray Raven' },
  { kind: 'text', text: 'Wuthering Waves' },
  { kind: 'text', text: 'Genshin Impact' },
  { kind: 'text', text: 'Honkai: Star Rail' },
  { kind: 'text', text: 'Zenless Zone Zero' },
  { kind: 'new', pill: 'New', text: 'The Long Winter of Babylonia' },
  { kind: 'text', text: 'Field notes from the worlds we get lost in' },
];

function TickerGroup({ hidden }) {
  return (
    <div className="ticker__group" aria-hidden={hidden ? 'true' : undefined}>
      {ITEMS.map((item, i) => (
        <span className={`ticker__item ticker__item--${item.kind}`} key={`${item.text}-${i}`}>
          {item.kind === 'new' ? <span className="ticker__pill">{item.pill}</span> : null}
          <span>{item.text}</span>
          <HexGlyph size={9} className="ticker__hex" />
        </span>
      ))}
    </div>
  );
}

export default function Ticker() {
  return (
    <div className="ticker" role="region" aria-label="Announcement ticker">
      <div className="ticker__track">
        <TickerGroup />
        <TickerGroup hidden />
      </div>
    </div>
  );
}
