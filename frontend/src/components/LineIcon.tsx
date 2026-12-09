type Name = 'arrow' | 'back' | 'play' | 'message' | 'sound' | 'expand' | 'user' | 'menu' | 'refresh' | 'settings';
export function LineIcon({ name }: { name: Name }) {
  const paths: Record<Name, string> = {
    arrow: 'M5 12h14m-6-6 6 6-6 6', back: 'M19 12H5m6-6-6 6 6 6',
    play: 'm9 5 11 7-11 7V5Z', message: 'M5 4h14a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H9l-5 4V5a1 1 0 0 1 1-1Z',
    sound: 'm11 5-5 4H3v6h3l5 4V5Zm4 3c3 2 3 6 0 8m3-11c5 4 5 10 0 14',
    expand: 'M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5',
    user: 'M20 21v-2a8 8 0 0 0-16 0v2M16 7a4 4 0 1 1-8 0a4 4 0 0 1 8 0',
    menu: 'M4 6h16M4 12h16M4 18h16',
    refresh: 'M20 4v6h-6m6 0a8 8 0 1 0 .3 5',
    settings: 'M10 3h4l.6 2.7 1.5.9 2.7-.8 2 3.4-2 2 .1 1.8 2 2-2 3.4-2.7-.8-1.6.9-.6 2.5h-4l-.6-2.5-1.6-.9-2.7.8-2-3.4 2-2 .1-1.8-2-2 2-3.4 2.7.8 1.5-.9L10 3Zm5 9a3 3 0 1 0-6 0 3 3 0 0 0 6 0Z',
  };
  return <svg className="line-icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name]} /></svg>;
}
