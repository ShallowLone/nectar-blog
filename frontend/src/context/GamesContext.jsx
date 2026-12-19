import { createContext, useContext, useEffect, useMemo, useState } from 'react';
import { GAMES, getGame as getStaticGame } from '../data/games';
import { api, isAbortError } from '../lib/api';

const GamesContext = createContext(null);

export function GamesProvider({ children }) {
  const [games, setGames] = useState(GAMES);

  useEffect(() => {
    const controller = new AbortController();
    api
      .getGames({ signal: controller.signal })
      .then((data) => {
        if (!Array.isArray(data) || !data.length) return;
        setGames(
          GAMES.map((base) => {
            const live = data.find((g) => g && g.id === base.id);
            if (!live) return base;
            return {
              ...base,
              ...live,
              color: base.color,
              tagline: live.tagline || base.tagline,
              description: live.description || base.description,
              postCount: Number.isFinite(live.postCount) ? live.postCount : base.postCount,
            };
          })
        );
      })
      .catch((err) => {
        if (!isAbortError(err)) {
          // Keep static metadata — fail soft, the rest of the page still works.
        }
      });
    return () => controller.abort();
  }, []);

  const value = useMemo(
    () => ({
      games,
      getGame: (id) => games.find((g) => g.id === id) || getStaticGame(id),
    }),
    [games]
  );

  return <GamesContext.Provider value={value}>{children}</GamesContext.Provider>;
}

export function useGames() {
  const ctx = useContext(GamesContext);
  if (ctx) return ctx;
  return { games: GAMES, getGame: getStaticGame };
}
