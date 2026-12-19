// Canonical, static game metadata. postCount is attached live by the API.
export const GAMES = [
  {
    id: 'pgr',
    name: 'Punishing: Gray Raven',
    shortName: 'PGR',
    studio: 'Kuro Games',
    year: 2019,
    color: '#E5484D',
    tagline: 'Tenderness at the end of the world.',
    description:
      'Humanity watches a frozen, ruined Earth from the orbital station Babylonia while Constructs and their Commandants fight the Punishing virus. Fast, exact action with a surprisingly warm heart.',
  },
  {
    id: 'wuwa',
    name: 'Wuthering Waves',
    shortName: 'WuWa',
    studio: 'Kuro Games',
    year: 2024,
    color: '#1E9E8A',
    tagline: 'A coastline that keeps its own pace.',
    description:
      'An amnesiac Rover crosses Solaris-3 with a gift for resonance, parrying Tacet Discords and listening to the people left in the wake of the Lament. An open world that prefers quiet confidence to noise.',
  },
  {
    id: 'genshin',
    name: 'Genshin Impact',
    shortName: 'Genshin',
    studio: 'HoYoverse',
    year: 2020,
    color: '#C98A2E',
    tagline: 'Seven nations, a thousand small stories.',
    description:
      'A Traveler and a floating companion walk the seven nations of Teyvat in search of a lost sibling, finding Archons, visions and ordinary people with stories worth slowing down for.',
  },
  {
    id: 'hsr',
    name: 'Honkai: Star Rail',
    shortName: 'HSR',
    studio: 'HoYoverse',
    year: 2023,
    color: '#6F5BD3',
    tagline: 'Next stop: somewhere that dreams in neon.',
    description:
      'The Astral Express rides between worlds with a Trailblazer, a crew of misfits and a conductor who takes the timetable very seriously. Turn-based battles, cosmic detours, and a hotel with no checkout time.',
  },
  {
    id: 'zzz',
    name: 'Zenless Zone Zero',
    shortName: 'ZZZ',
    studio: 'HoYoverse',
    year: 2024,
    color: '#A8C63A',
    tagline: 'The apocalypse has a dress code.',
    description:
      'In New Eridu, the last city standing against the Hollows, Proxies, Bangboo and fashionable freelancers keep the lights on. Street-level swagger, cassette futurism and very fast punches.',
  },
];

export const GAME_IDS = GAMES.map((g) => g.id);
export const GAME_ID_SET = new Set(GAME_IDS);
