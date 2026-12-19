// Canonical game metadata (mirrors GET /api/games). Used as static fallback so
// accents, pills and monograms still render if the API is briefly unavailable.

export const GAMES = [
  {
    id: 'pgr',
    name: 'Punishing: Gray Raven',
    shortName: 'PGR',
    studio: 'Kuro Games',
    year: 2019,
    color: '#E5484D',
    tagline: 'Bleak skies, stubborn tenderness.',
    description:
      'A snowbound post-human epic where every construct is still learning how to feel.',
  },
  {
    id: 'wuwa',
    name: 'Wuthering Waves',
    shortName: 'WuWa',
    studio: 'Kuro Games',
    year: 2024,
    color: '#1E9E8A',
    tagline: 'Open horizons and the quiet after the storm.',
    description:
      'Tide-worn ruins, restless traversal and a world that rewards listening closely.',
  },
  {
    id: 'genshin',
    name: 'Genshin Impact',
    shortName: 'Genshin',
    studio: 'HoYoverse',
    year: 2020,
    color: '#C98A2E',
    tagline: 'Seven nations, a thousand small human stories.',
    description:
      'A vast continent of small rituals, roadside meals and quiet acts of defiance.',
  },
  {
    id: 'hsr',
    name: 'Honkai: Star Rail',
    shortName: 'HSR',
    studio: 'HoYoverse',
    year: 2023,
    color: '#6F5BD3',
    tagline: 'A train through the dream-lit dark.',
    description:
      'Space-opera vignettes, neon dreamscapes and a crew that bickers like family.',
  },
  {
    id: 'zzz',
    name: 'Zenless Zone Zero',
    shortName: 'ZZZ',
    studio: 'HoYoverse',
    year: 2024,
    color: '#A8C63A',
    tagline: 'Neon streets, loud style, softer hearts.',
    description:
      'Street-level swagger, cassette futurism and a city that never quite sleeps.',
  },
];

export const GAME_IDS = GAMES.map((g) => g.id);

const FALLBACK_ACCENT = '#8C7A55';

export function getGame(id) {
  return (
    GAMES.find((g) => g.id === id) || {
      id: id || 'unknown',
      name: id || 'Unknown world',
      shortName: (id || 'N').toString().slice(0, 6).toUpperCase(),
      studio: '',
      year: null,
      color: FALLBACK_ACCENT,
      tagline: '',
      description: '',
    }
  );
}

export function isGameId(id) {
  return GAME_IDS.includes(id);
}

export function gameCover(gameId) {
  return `/images/gallery/${gameId}-cover.jpg`;
}
