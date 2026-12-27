import './match-fixes.css';

import {
  useCallback,
  useEffect,
  useState,
  type FormEvent
} from 'react';

import {
  Link,
  Navigate,
  Route,
  Routes
} from 'react-router-dom';

import {
  Activity,
  CalendarDays,
  CircleDot,
  Trophy,
  LogIn,
  LogOut,
  RefreshCw,
  Search,
  Users,
  ShieldCheck
} from 'lucide-react';

import {
  api,
  setToken,
  type CricketCategory
} from './services/api';

// ========================================
// TYPES
// ========================================

type Score = {
  r?: number;
  w?: number;
  o?: number;
  inning?: string;
};

type RealMatch = {
  id: string;
  name: string;
  status?: string;
  venue?: string;
  date?: string;
  dateTimeGMT?: string;
  matchType?: string;
  teams?: string[];
  score?: Score[];
  matchStarted?: boolean;
  matchEnded?: boolean;
  category?: string;
};

type MatchStatus =
  | 'live'
  | 'upcoming'
  | 'completed'
  | 'other';

type CategoryOption = {
  id: CricketCategory;
  label: string;
  search: string;
};

type Player = {
  name?: string;
  id?: string;
  role?: string;
};

type Squad = {
  team?: string;
  teamName?: string;
  players?: (Player | string)[];
  squad?: (Player | string)[];
};

type BattingRow = {
  batsman?: Player;
  name?: string;
  dismissal?: string;
  dismissalText?: string;
  r?: number;
  b?: number;
  '4s'?: number;
  '6s'?: number;
  fours?: number;
  sixes?: number;
  sr?: number;
};

type BowlingRow = {
  bowler?: Player;
  name?: string;
  o?: number;
  m?: number;
  r?: number;
  w?: number;
  nb?: number;
  wd?: number;
  eco?: number;
};

type Innings = {
  inning?: string;
  batting?: BattingRow[];
  bowling?: BowlingRow[];
  extras?: {
    r?: number;
    b?: number;
    lb?: number;
    w?: number;
    nb?: number;
    p?: number;
  };
  totals?: Score;
  total?: Score;
  r?: number;
  w?: number;
  o?: number;
};

type DetailSection = {
  data?: any;
  error?: string;
  stale?: boolean;
  notice?: string;
  retry_after_seconds?: number;
};

type MatchDetailResponse = {
  info?: DetailSection;
  squad?: DetailSection;
  scorecard?: DetailSection;
};

type DetailTab = 'scorecard' | 'squads';

type AISource = {
  title: string;
  url: string;
};

type MatchComment = {
  id?: number | string;
  username?: string;
  author?: string;
  text?: string;
  comment?: string;
  content?: string;
  created_at?: string;
};

type AdminUser = {
  id: number;
  username: string;
  email?: string;
  role: string;
  created?: string | number;
  last_seen?: number | null;
  online: boolean;
};

// ========================================
// CONFIGURATION
// ========================================

const API_BASE = (
  import.meta.env.VITE_API_URL ||
  'http://localhost:8000'
).replace(/\/+$/, '');

const CATEGORIES: CategoryOption[] = [
  {
    id: 'international_men',
    label: "International Men's",
    search: 'India'
  },
  {
    id: 'international_women',
    label: "International Women's",
    search: 'India'
  },
  {
    id: 'ipl',
    label: 'IPL Men',
    search: 'IPL'
  },
  {
    id: 'wpl',
    label: "Women's Premier League (WPL)",
    search: "Women's Premier League"
  },
  {
    id: 'domestic_men',
    label: "Domestic Men's",
    search: 'Ranji'
  },
  {
    id: 'domestic_women',
    label: "Domestic Women's",
    search: 'Women'
  },
  {
    id: 'youth_a',
    label: 'Youth & A-Team',
    search: 'India'
  }
];

const STATUS_TABS: {
  id: MatchStatus;
  label: string;
}[] = [
  { id: 'live', label: 'Live' },
  { id: 'upcoming', label: 'Upcoming' },
  { id: 'completed', label: 'Completed' },
  { id: 'other', label: 'Other' }
];

function emptyGroups(): Record<MatchStatus, RealMatch[]> {
  return {
    live: [],
    upcoming: [],
    completed: [],
    other: []
  };
}

// ========================================
// DATE AND TIME
// ========================================

function formatIST(
  dateTime?: string,
  dateOnly?: string
): string {
  if (dateTime) {
    let value = dateTime.trim();

    if (!/(Z|[+-]\d{2}:\d{2})$/i.test(value)) {
      value += 'Z';
    }

    const date = new Date(value);

    if (!Number.isNaN(date.getTime())) {
      return new Intl.DateTimeFormat('en-IN', {
        timeZone: 'Asia/Kolkata',
        day: 'numeric',
        month: 'short',
        year: 'numeric',
        hour: 'numeric',
        minute: '2-digit',
        hour12: true
      }).format(date) + ' IST';
    }
  }

  return dateOnly || 'Time unavailable';
}

function formatAdminDate(value?: string | number | null): string {
  if (value === undefined || value === null || value === '') {
    return 'Not available';
  }

  let date: Date;

  if (typeof value === 'number') {
    date = new Date(
      value < 1000000000000 ? value * 1000 : value
    );
  } else {
    const numeric = Number(value);

    date = Number.isFinite(numeric) && value.trim() !== ''
      ? new Date(
          numeric < 1000000000000
            ? numeric * 1000
            : numeric
        )
      : new Date(value);
  }

  if (Number.isNaN(date.getTime())) {
    return String(value);
  }

  return date.toLocaleString('en-IN');
}

// ========================================
// MATCH STATUS
// ========================================

function getMatchStatus(match: RealMatch): MatchStatus {
  const status = (match.status || '').toLowerCase();

  if (
    match.matchEnded === true ||
    status.includes('won by') ||
    status.includes('drawn') ||
    status.includes('tied') ||
    status.includes('no result') ||
    status.includes('abandoned') ||
    status.includes('completed')
  ) {
    return 'completed';
  }

  if (
    status.includes('not started') ||
    status.includes('upcoming') ||
    status.includes('scheduled') ||
    status.includes('starts at')
  ) {
    return 'upcoming';
  }

  if (
    match.matchStarted === true ||
    status.includes('live') ||
    status.includes('in progress') ||
    status.includes('innings break')
  ) {
    return 'live';
  }

  if (match.matchStarted === false) {
    return 'upcoming';
  }

  return 'other';
}

function getMatchesFromResponse(result: any): {
  matches: RealMatch[];
  groups: Record<MatchStatus, RealMatch[]>;
} {
  const groups = emptyGroups();
  const seen = new Set<string>();

  const addMatches = (
    items: any[],
    forcedStatus?: MatchStatus
  ) => {
    if (!Array.isArray(items)) return;

    items.forEach((item, index) => {
      if (!item || typeof item !== 'object') return;

      const id = String(
        item.id ||
        item.matchId ||
        `unknown-${index}`
      );

      if (seen.has(id)) return;

      seen.add(id);

      const match: RealMatch = {
        ...item,
        id
      };

      const status =
        forcedStatus || getMatchStatus(match);

      groups[status].push(match);
    });
  };

  addMatches(result.live, 'live');
  addMatches(result.upcoming, 'upcoming');
  addMatches(result.completed, 'completed');
  addMatches(result.unclassified, 'other');
  addMatches(result.data);

  return {
    groups,
    matches: [
      ...groups.live,
      ...groups.upcoming,
      ...groups.completed,
      ...groups.other
    ]
  };
}

// ========================================
// SCORE HELPERS
// ========================================

function getPlayerName(
  player?: Player,
  fallback?: string
): string {
  return player?.name || fallback || 'Unknown player';
}

function cleanInningsName(
  name: string | undefined,
  teams: string[],
  index: number
): string {
  const fallback =
    teams[index] || `Innings ${index + 1}`;

  if (!name) return fallback;

  const cleaned = name
    .replace(/\s+innings?\s*\*\d*\*/gi, '')
    .trim();

  if (cleaned.includes(',')) {
    const parts = cleaned
      .split(',')
      .map(part => part.trim())
      .filter(Boolean);

    return parts[parts.length - 1] || fallback;
  }

  return cleaned || fallback;
}

function strikeRate(row: BattingRow): string {
  if (row.sr !== undefined && row.sr !== null) {
    return Number(row.sr).toFixed(2);
  }

  if (
    row.b !== undefined &&
    row.b > 0 &&
    row.r !== undefined
  ) {
    return ((row.r / row.b) * 100).toFixed(2);
  }

  return '-';
}

function economy(row: BowlingRow): string {
  if (row.eco !== undefined && row.eco !== null) {
    return Number(row.eco).toFixed(2);
  }

  if (row.o !== undefined && row.r !== undefined) {
    const overs = Math.floor(row.o);
    const balls = Math.round((row.o - overs) * 10);
    const totalBalls = overs * 6 + balls;

    if (totalBalls > 0) {
      return ((row.r * 6) / totalBalls).toFixed(2);
    }
  }

  return '-';
}

function extractInnings(card: any, info: any): Innings[] {
  if (Array.isArray(card?.scorecard)) {
    return card.scorecard;
  }

  if (Array.isArray(card)) {
    return card;
  }

  if (Array.isArray(info?.scorecard)) {
    return info.scorecard;
  }

  return [];
}

function findInningsScore(
  innings: Innings,
  scores: Score[],
  index: number,
  teams: string[]
): Score {
  const name = cleanInningsName(
    innings.inning,
    teams,
    index
  ).toLowerCase();

  const matched = scores.find(score => {
    if (!score.inning) return false;

    const scoreName = cleanInningsName(
      score.inning,
      teams,
      index
    ).toLowerCase();

    return scoreName === name;
  });

  const source = matched || scores[index] || {};
  const total = innings.totals || innings.total || {};

  return {
    r: source.r ?? total.r ?? innings.r,
    w: source.w ?? total.w ?? innings.w,
    o: source.o ?? total.o ?? innings.o,
    inning: innings.inning || source.inning
  };
}

function getExtras(
  innings: Innings,
  score: Score
): string {
  const extras = innings.extras;

  if (extras?.r !== undefined && extras.r !== null) {
    return String(extras.r);
  }

  if (extras) {
    const values = [
      extras.b,
      extras.lb,
      extras.w,
      extras.nb,
      extras.p
    ];

    if (values.some(value => value !== undefined)) {
      return String(
        values.reduce<number>(
          (sum, value) => sum + (value || 0),
          0
        )
      );
    }
  }

  const batting = innings.batting || [];

  if (
    score.r !== undefined &&
    batting.length > 0 &&
    batting.every(row => typeof row.r === 'number')
  ) {
    const batterRuns = batting.reduce(
      (sum, row) => sum + (row.r || 0),
      0
    );

    const difference = score.r - batterRuns;

    if (difference >= 0) {
      return `${difference} (estimated)`;
    }
  }

  return 'Unavailable';
}

// ========================================
// AUTHENTICATION
// ========================================



function AuthBox({
  close,
  onLogin
}: {
  close: () => void;
  onLogin: (name: string, role: string) => void;
}) {
  const [mode, setMode] =
    useState<'login' | 'signup'>('login');

  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);

    try {
      if (mode === 'signup') {
        const username = name
          .trim()
          .replace(/\s+/g, '_')
          .replace(/[^A-Za-z0-9_]/g, '')
          .replace(/_+/g, '_');

        if (!/^[A-Za-z0-9_]{3,32}$/.test(username)) {
          throw new Error(
            'Name must produce a username with 3-32 letters, numbers or underscores.'
          );
        }

        if (password.length < 8) {
          throw new Error(
            'Password must contain at least 8 characters.'
          );
        }

        const result = await api.signup(
  email.trim().toLowerCase(),
  password,
  name.trim()
);
        setToken(result.token);

        const role = result.user.role || 'fan';
        const displayName = result.user.username || username;

        localStorage.setItem('krikbuzz_user', displayName);
        localStorage.setItem('krikbuzz_role', role);

        onLogin(displayName, role);
        close();
      } else {
        const result = await api.login(
          email.trim().toLowerCase(),
          password
        );

        setToken(result.token);

        const role = result.user.role || 'fan';
        const displayName = result.user.username || email;

        localStorage.setItem('krikbuzz_user', displayName);
        localStorage.setItem('krikbuzz_role', role);

        onLogin(displayName, role);
        close();
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Authentication failed'
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={close}>
      <form
        className="auth-modal"
        onSubmit={submit}
        onClick={e => e.stopPropagation()}
      >
        <button
          type="button"
          className="modal-close"
          onClick={close}
        >
          ×
        </button>

        <span className="eyebrow">KRiKBUZZ ACCOUNT</span>

        <h2>
          {mode === 'login'
            ? 'Welcome back'
            : 'Create your account'}
        </h2>

        {mode === 'signup' && (
          <input
            required
            minLength={3}
            maxLength={32}
            value={name}
            onChange={e => setName(e.target.value)}
            placeholder="Name (e.g. Rohan_Akula)"
          />
        )}

        <input
          required
          type="email"
          value={email}
          onChange={e => setEmail(e.target.value)}
          placeholder="Email address"
        />

        <input
          required
          minLength={8}
          type="password"
          value={password}
          onChange={e => setPassword(e.target.value)}
          placeholder="Password (8+ characters)"
        />

        {error && <p className="notice">{error}</p>}

        <button
          className="btn primary"
          type="submit"
          disabled={submitting}
        >
          {submitting
            ? 'Please wait...'
            : mode === 'login'
              ? 'Login'
              : 'Create account'}
        </button>

        <p className="muted">
          {mode === 'login'
            ? 'New to Krikbuzz?'
            : 'Already registered?'}{' '}

          <button
            type="button"
            className="text-button"
            onClick={() => {
              setMode(
                mode === 'login' ? 'signup' : 'login'
              );
              setError('');
            }}
          >
            {mode === 'login'
              ? 'Create account'
              : 'Login'}
          </button>
        </p>
      </form>
    </div>
  );
}

// ========================================
// MATCH CARD
// ========================================

function MatchCard({
  match,
  onOpen,
  status
}: {
  match: RealMatch;
  onOpen: () => void;
  status: MatchStatus;
}) {
  const teams = match.teams || [];
  const scores = match.score || [];

  return (
    <article
      className="match-card clickable-match"
      role="button"
      tabIndex={0}
      onClick={onOpen}
      onKeyDown={e => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          onOpen();
        }
      }}
    >
      <div className="card-top">
        <span className="live-tag">
          {status.toUpperCase()}
        </span>

        <span>
          {match.matchType?.toUpperCase() || 'CRICKET'}
        </span>
      </div>

      <h3>{match.name || 'Cricket Match'}</h3>

      <div className="teams">
        <div>
          <b>{teams[0] || 'Team 1'}</b>
        </div>

        <strong>VS</strong>

        <div>
          <b>{teams[1] || 'Team 2'}</b>
        </div>
      </div>

      <div className="score-line">
        {scores.length > 0 ? (
          scores.map((score, index) => (
            <p key={index}>
              <b>
                {cleanInningsName(
                  score.inning,
                  teams,
                  index
                )}
              </b>
              {' : '}
              {score.r ?? '-'}/{score.w ?? '-'}
              {' '}({score.o ?? '-'} overs)
            </p>
          ))
        ) : (
          <p>
            {status === 'upcoming'
              ? 'Match yet to start'
              : 'Score unavailable'}
          </p>
        )}
      </div>

      <p className="muted">
        {match.status || 'Status unavailable'}
      </p>

      <div className="card-bottom">
        <span>{match.venue || 'Venue unavailable'}</span>

        <span>
          {formatIST(match.dateTimeGMT, match.date)}
        </span>
      </div>

      <p className="muted">View scorecard →</p>
    </article>
  );
}

// ========================================
// INNINGS SCORECARD
// ========================================

function InningsScorecard({
  innings,
  index,
  scores,
  teams
}: {
  innings: Innings;
  index: number;
  scores: Score[];
  teams: string[];
}) {
  const batting = Array.isArray(innings.batting)
    ? innings.batting
    : [];

  const bowling = Array.isArray(innings.bowling)
    ? innings.bowling
    : [];

  const total = findInningsScore(
    innings,
    scores,
    index,
    teams
  );

  const name = cleanInningsName(
    innings.inning,
    teams,
    index
  );

  return (
    <div className="innings-card">
      <h3>{name}</h3>

      <p className="innings-total">
        <b>
          {total.r ?? '-'}/{total.w ?? '-'}
        </b>
        {' '}({total.o ?? '-'} overs)
      </p>

      <h4>Batting scorecard</h4>

      {batting.length > 0 ? (
        <div className="score-table-wrap">
          <table className="score-table">
            <thead>
              <tr>
                <th>Player</th>
                <th>R</th>
                <th>B</th>
                <th>4s</th>
                <th>6s</th>
                <th>SR</th>
              </tr>
            </thead>

            <tbody>
              {batting.map((row, i) => (
                <tr key={i}>
                  <td>
                    <b>
                      {getPlayerName(row.batsman, row.name)}
                    </b>

                    {(row.dismissalText || row.dismissal) && (
                      <small className="dismissal">
                        {row.dismissalText || row.dismissal}
                      </small>
                    )}
                  </td>

                  <td>{row.r ?? '-'}</td>
                  <td>{row.b ?? '-'}</td>
                  <td>{row['4s'] ?? row.fours ?? '-'}</td>
                  <td>{row['6s'] ?? row.sixes ?? '-'}</td>
                  <td>{strikeRate(row)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="muted">
          Batting statistics unavailable.
        </p>
      )}

      <p>
        <b>Extras:</b> {getExtras(innings, total)}
      </p>

      <h4>Bowling scorecard</h4>

      {bowling.length > 0 ? (
        <div className="score-table-wrap">
          <table className="score-table">
            <thead>
              <tr>
                <th>Bowler</th>
                <th>O</th>
                <th>M</th>
                <th>R</th>
                <th>W</th>
                <th>ECON</th>
              </tr>
            </thead>

            <tbody>
              {bowling.map((row, i) => (
                <tr key={i}>
                  <td>
                    <b>
                      {getPlayerName(row.bowler, row.name)}
                    </b>
                  </td>

                  <td>{row.o ?? '-'}</td>
                  <td>{row.m ?? '-'}</td>
                  <td>{row.r ?? '-'}</td>
                  <td>{row.w ?? '-'}</td>
                  <td>{economy(row)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="muted">
          Bowling statistics unavailable.
        </p>
      )}
    </div>
  );
}

// ========================================
// MATCH DETAILS
// ========================================

function MatchDetails({
  match,
  close
}: {
  match: RealMatch;
  close: () => void;
}) {
  const [data, setData] =
    useState<MatchDetailResponse | null>(null);

  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const [tab, setTab] =
    useState<DetailTab>('scorecard');

  const status = getMatchStatus(match);

  useEffect(() => {
    const controller = new AbortController();

    setData(null);
    setError('');
    setLoading(true);

    const token =
      localStorage.getItem('krikbuzz_token') || '';

    fetch(
      `${API_BASE}/api/real-matches/detail/${encodeURIComponent(match.id)}`,
      {
        signal: controller.signal,
        headers: token
          ? { Authorization: `Bearer ${token}` }
          : {}
      }
    )
      .then(response => {
        if (!response.ok) {
          throw new Error('Unable to load match details.');
        }

        return response.json();
      })
      .then(result => {
        setData(result);
        setLoading(false);
      })
      .catch(err => {
        if (err.name !== 'AbortError') {
          setError(
            err.message || 'Match details unavailable.'
          );

          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [match.id]);

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close();
    };

    window.addEventListener('keydown', handler);

    return () => {
      window.removeEventListener('keydown', handler);
    };
  }, [close]);

  const info = data?.info?.data || {};
  const squadData = data?.squad?.data;

  const squads: Squad[] = Array.isArray(squadData)
    ? squadData
    : Array.isArray(squadData?.squad)
      ? squadData.squad
      : [];

  const innings = extractInnings(
    data?.scorecard?.data,
    info
  );

  const teamScores: Score[] =
    Array.isArray(info.score) && info.score.length > 0
      ? info.score
      : match.score || [];

  const teams: string[] =
    Array.isArray(info.teams) && info.teams.length > 0
      ? info.teams
      : match.teams || [];

  const scorecardError = data?.scorecard?.error;
  const squadError = data?.squad?.error;
  const infoError = data?.info?.error;

  return (
    <div className="match-overlay" onClick={close}>
      <section
        className="match-detail"
        role="dialog"
        aria-modal="true"
        aria-label="Match details"
        onClick={e => e.stopPropagation()}
      >
        <button className="detail-close" onClick={close}>
          Close ×
        </button>

        <span className="eyebrow">MATCH CENTRE</span>

        <h2>{info.name || match.name}</h2>

        <p>
          <b>
            {info.status || match.status || 'Status unavailable'}
          </b>
        </p>

        <p>{info.venue || match.venue || 'Venue unavailable'}</p>

        <p>
          {formatIST(
            info.dateTimeGMT || match.dateTimeGMT,
            info.date || match.date
          )}
        </p>

        {info.tossWinner && (
          <p>
            Toss: {info.tossWinner} {info.tossChoice || ''}
          </p>
        )}

        {teamScores.length > 0 && (
          <div className="detail-team-scores">
            {teamScores.map((score, i) => (
              <p key={i}>
                <b>
                  {cleanInningsName(score.inning, teams, i)}
                </b>
                {' : '}
                {score.r ?? '-'}/{score.w ?? '-'}
                {' '}({score.o ?? '-'} overs)
              </p>
            ))}
          </div>
        )}

        <div className="hero-actions detail-tabs">
          <button
            className={tab === 'scorecard' ? 'btn primary' : 'btn ghost'}
            onClick={() => setTab('scorecard')}
          >
            Scorecard
          </button>

          <button
            className={tab === 'squads' ? 'btn primary' : 'btn ghost'}
            onClick={() => setTab('squads')}
          >
            Squads
          </button>
        </div>

        {loading && (
          <p className="muted">Loading match details...</p>
        )}

        {error && <p className="notice">{error}</p>}

        {!loading && infoError && (
          <p className="notice">{infoError}</p>
        )}

        {!loading && !error && tab === 'scorecard' && (
          <>
            <h3>Player scorecard</h3>

            {innings.length > 0 ? (
              innings.map((inn, i) => (
                <InningsScorecard
                  key={i}
                  innings={inn}
                  index={i}
                  scores={teamScores}
                  teams={teams}
                />
              ))
            ) : (
              <div className="notice">
                <p>
                  {status === 'upcoming'
                    ? 'Match has not started.'
                    : 'Player scorecard is currently unavailable from the provider.'}
                </p>

                {scorecardError && (
                  <small>Provider: {scorecardError}</small>
                )}
              </div>
            )}
          </>
        )}

        {!loading && !error && tab === 'squads' && (
          <>
            <h3>Team squads</h3>

            {squads.length > 0 ? (
              squads.map((team, i) => {
                const players = team.players || team.squad || [];

                return (
                  <div className="squad-team" key={i}>
                    <h4>
                      {team.team || team.teamName || `Team ${i + 1}`}
                    </h4>

                    {players.map((p, j) => (
                      <span className="player-chip" key={j}>
                        {typeof p === 'string'
                          ? p
                          : p.name || 'Unknown player'}
                      </span>
                    ))}
                  </div>
                );
              })
            ) : (
              <div className="notice">
                <p>
                  Squad data is not available from the provider yet.
                </p>

                {squadError && (
                  <small>Provider: {squadError}</small>
                )}
              </div>
            )}
          </>
        )}

        <p className="muted">
          Data source: CricketData.org
        </p>
      </section>
    </div>
  );
}

// ========================================
// AI SEARCH
// ========================================

function CricketAI() {
  const [question, setQuestion] = useState('');
  const [answer, setAnswer] = useState('');
  const [sources, setSources] = useState<AISource[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const askAI = async (e: FormEvent) => {
    e.preventDefault();

    const token = localStorage.getItem('krikbuzz_token');

    if (!token) {
      setError('Please log in to use AI Search.');
      return;
    }

    if (question.trim().length < 3) {
      setError('Enter a cricket question.');
      return;
    }

    setLoading(true);
    setError('');
    setAnswer('');
    setSources([]);

    try {
      const response = await fetch(
        `${API_BASE}/api/ai/search`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${token}`
          },
          body: JSON.stringify({
            question: question.trim()
          })
        }
      );

      const result = await response.json();

      if (!response.ok) {
        throw new Error(
          typeof result.detail === 'string'
            ? result.detail
            : 'AI request failed.'
        );
      }

      setAnswer(result.answer || 'No answer received.');

      setSources(
        Array.isArray(result.sources)
          ? result.sources
          : []
      );
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to connect to AI Search.'
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <section id="cricket-ai" className="section">
      <div className="section-head">
        <div>
          <span className="eyebrow">AI SEARCH</span>
          <h2>AI Search</h2>
        </div>
      </div>

      <form onSubmit={askAI} className="search-box">
        <input
          value={question}
          onChange={e => setQuestion(e.target.value)}
          placeholder="Ask about cricket, matches, players or records..."
          maxLength={1000}
        />

        <button
          type="submit"
          className="btn primary"
          disabled={loading}
        >
          {loading ? 'Searching...' : 'Search'}
        </button>
      </form>

      {error && <p className="notice">{error}</p>}

      {loading && (
        <p className="muted">Searching cricket information...</p>
      )}

      {answer && (
        <div className="feature">
          <h3>Answer</h3>

          <p style={{ whiteSpace: 'pre-wrap' }}>
            {answer}
          </p>

          {sources.length > 0 && (
            <>
              <h4>Sources</h4>

              {sources.map((source, index) => (
                <p key={index}>
                  <a
                    href={source.url}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {source.title || 'Open source'}
                  </a>
                </p>
              ))}
            </>
          )}
        </div>
      )}

      <p className="muted">
        Search cricket matches, players, statistics and records.
      </p>
    </section>
  );
}

// ========================================
// LIVE MATCH COMMENTS
// ========================================

function LiveComments({
  liveMatches,
  username,
  openLogin
}: {
  liveMatches: RealMatch[];
  username: string;
  openLogin: () => void;
}) {
  const [matchId, setMatchId] = useState('');
  const [comments, setComments] = useState<MatchComment[]>([]);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [posting, setPosting] = useState(false);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!liveMatches.some(match => match.id === matchId)) {
      setMatchId(liveMatches[0]?.id || '');
    }
  }, [liveMatches, matchId]);

  const selectedMatch = liveMatches.find(
    match => match.id === matchId
  );

  const loadComments = useCallback(async () => {
    if (!matchId) {
      setComments([]);
      return;
    }

    setLoading(true);
    setError('');

    try {
      const token = localStorage.getItem('krikbuzz_token');

      const response = await fetch(
        `${API_BASE}/api/matches/${encodeURIComponent(matchId)}/chat`,
        {
          headers: token
            ? { Authorization: `Bearer ${token}` }
            : {}
        }
      );

      if (!response.ok) {
        throw new Error('Comments are currently unavailable.');
      }

      const result = await response.json();

      const list = Array.isArray(result)
        ? result
        : result.comments || result.data || [];

      setComments(Array.isArray(list) ? list : []);
    } catch (err) {
      setComments([]);

      setError(
        err instanceof Error
          ? err.message
          : 'Unable to load comments.'
      );
    } finally {
      setLoading(false);
    }
  }, [matchId]);

  useEffect(() => {
    setNotice('');
    setMessage('');
    loadComments();
  }, [loadComments]);

  const postComment = async (e: FormEvent) => {
    e.preventDefault();

    setError('');
    setNotice('');

    const token = localStorage.getItem('krikbuzz_token');

    if (!token || !username) {
      openLogin();
      return;
    }

    if (!selectedMatch || !matchId) {
      setError('Select a live match.');
      return;
    }

    if (!message.trim()) {
      setError('Write a comment first.');
      return;
    }

        setPosting(true);

    try {
      const response = await fetch(
        `${API_BASE}/api/matches/${encodeURIComponent(matchId)}/chat`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${token}`
          },
          body: JSON.stringify({
            text: message.trim(),
            comment: message.trim()
          })
        }
      );

      const result = await response.json();

      if (!response.ok) {
        throw new Error(
          typeof result.detail === 'string'
            ? result.detail
            : 'Unable to post comment.'
        );
      }

      setMessage('');
      setNotice('Comment posted successfully.');

      await loadComments();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to post comment.'
      );
    } finally {
      setPosting(false);
    }
  };

  return (
    <section id="live-comments" className="section">
      <div className="section-head">
        <div>
          <span className="eyebrow">LIVE FAN COMMENTS</span>
          <h2>Match Discussion</h2>
        </div>
      </div>

      {liveMatches.length === 0 ? (
        <div className="feature">
          <p>No live matches available in the selected category.</p>
          <p className="muted">
            Comments open when a match is live.
          </p>
        </div>
      ) : (
        <>
          <select
            className="format-select"
            value={matchId}
            onChange={e => setMatchId(e.target.value)}
          >
            {liveMatches.map(match => (
              <option key={match.id} value={match.id}>
                {match.name}
              </option>
            ))}
          </select>

          {selectedMatch && (
            <div className="feature">
              <span className="live-tag">LIVE</span>
              <h3>{selectedMatch.name}</h3>
              <p className="muted">{selectedMatch.status}</p>
            </div>
          )}

          {!username ? (
            <div className="feature">
              <p>Login to join the live discussion.</p>

              <button
                className="btn primary"
                onClick={openLogin}
              >
                <LogIn size={16} />
                Login to comment
              </button>
            </div>
          ) : (
            <form className="feature" onSubmit={postComment}>
              <p>
                Commenting as <b>{username}</b>
              </p>

              <textarea
                value={message}
                onChange={e => setMessage(e.target.value)}
                placeholder="Write your match comment..."
                maxLength={500}
                rows={3}
                required
                style={{
                  width: '100%',
                  padding: '12px',
                  borderRadius: '10px',
                  marginBottom: '12px'
                }}
              />

              <button
                type="submit"
                className="btn primary"
                disabled={posting || !message.trim()}
              >
                {posting ? 'Posting...' : 'Post Comment'}
              </button>
            </form>
          )}

          {error && <p className="notice">{error}</p>}
          {notice && <p className="notice">{notice}</p>}

          <div className="section-head">
            <h3>Fan Comments</h3>

            <button
              className="auth-trigger"
              onClick={loadComments}
              disabled={loading}
            >
              <RefreshCw size={15} />
              Refresh
            </button>
          </div>

          {loading && (
            <p className="muted">Loading comments...</p>
          )}

          {!loading && comments.length === 0 && (
            <p className="muted">No comments available yet.</p>
          )}

          {comments.map((comment, index) => (
            <div
              className="feature"
              key={comment.id ?? index}
            >
              <b>
                {comment.username || comment.author || 'Fan'}
              </b>

              <p>
                {comment.text ||
                  comment.comment ||
                  comment.content}
              </p>

              {comment.created_at && (
                <small className="muted">
                  {comment.created_at}
                </small>
              )}
            </div>
          ))}
        </>
      )}
    </section>
  );
}

// ========================================
// ADMIN DASHBOARD
// ========================================

function AdminDashboard() {
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [totalUsers, setTotalUsers] = useState(0);
  const [onlineUsers, setOnlineUsers] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadUsers = useCallback(async () => {
    const token = localStorage.getItem('krikbuzz_token');

    if (!token) {
      setError('Please log in as an administrator.');
      setLoading(false);
      return;
    }

    setLoading(true);
    setError('');

    try {
      const response = await fetch(
        `${API_BASE}/api/admin/users`,
        {
          headers: {
            Authorization: `Bearer ${token}`
          }
        }
      );

      const result = await response.json();

      if (!response.ok) {
        throw new Error(
          typeof result.detail === 'string'
            ? result.detail
            : 'Unable to load admin users.'
        );
      }

      setUsers(
        Array.isArray(result.users)
          ? result.users
          : []
      );

      setTotalUsers(result.total_users ?? 0);
      setOnlineUsers(result.online_users ?? 0);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to load users.'
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadUsers();
  }, [loadUsers]);

  return (
    <main className="shell section">
      <div className="section-head">
        <div>
          <span className="eyebrow">
            <ShieldCheck size={14} />
            ADMINISTRATION
          </span>

          <h2>Admin Dashboard</h2>
        </div>

        <button
          className="auth-trigger"
          onClick={loadUsers}
          disabled={loading}
        >
          <RefreshCw size={16} />
          Refresh
        </button>
      </div>

      <div className="feature-grid">
        <div className="feature">
          <Users size={24} />
          <h3>Total Users</h3>
          <h2>{totalUsers}</h2>
        </div>

        <div className="feature">
          <Activity size={24} />
          <h3>Online Users</h3>
          <h2>{onlineUsers}</h2>
        </div>

        <div className="feature">
          <Users size={24} />
          <h3>Registered Users</h3>
          <h2>{users.length}</h2>
        </div>
      </div>

      {error && <p className="notice">{error}</p>}

      {loading && (
        <p className="muted">Loading user information...</p>
      )}

      {!loading && !error && (
        <>
          <h3>User Activity</h3>

          {users.length === 0 ? (
            <p className="muted">No users found.</p>
          ) : (
            <div className="score-table-wrap">
              <table className="score-table">
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Username</th>
                    <th>Role</th>
                    <th>Email</th>
                    <th>Account Created</th>
                    <th>Last Seen</th>
                    <th>Status</th>
                  </tr>
                </thead>

                <tbody>
                  {users.map(user => (
                    <tr key={user.id}>
                      <td>{user.id}</td>
                      <td>
                        <b>{user.username}</b>
                      </td>
                      <td>{user.role}</td>
                      <td>{user.email || 'Not set'}</td>
                      <td>
                        {formatAdminDate(user.created)}
                      </td>
                      <td>
                        {formatAdminDate(user.last_seen)}
                      </td>
                      <td>
                        <span className="live-tag">
                          {user.online ? 'ONLINE' : 'OFFLINE'}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </main>
  );
}

// ========================================
// HOME PAGE
// ========================================

function Home({
  username,
  openLogin
}: {
  username: string;
  openLogin: () => void;
}) {
  const [selectedCategory, setSelectedCategory] =
    useState<CricketCategory>('international_men');

  const [selectedStatus, setSelectedStatus] =
    useState<MatchStatus>('live');

  const [format, setFormat] = useState('');
  const [searchInput, setSearchInput] = useState('India');
  const [search, setSearch] = useState('India');

  const [matches, setMatches] = useState<RealMatch[]>([]);

  const [groups, setGroups] =
    useState<Record<MatchStatus, RealMatch[]>>(
      emptyGroups()
    );

  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  const [selectedMatch, setSelectedMatch] =
    useState<RealMatch | null>(null);

  const [loading, setLoading] = useState(true);

  const loadMatches = useCallback(async () => {
    setLoading(true);
    setError('');
    setNotice('');

    try {
      const result = await api.categoryMatches(
        selectedCategory,
        search,
        format,
        5
      );

      const parsed = getMatchesFromResponse(result);

      if (result.error && parsed.matches.length === 0) {
        throw new Error(result.error);
      }

      setMatches(parsed.matches);
      setGroups(parsed.groups);

      setNotice(
        result.notice ||
        ((result as typeof result & { stale?: boolean }).stale
          ? 'Showing saved match data.'
          : '')
      );

      setSelectedStatus(previous => {
        if (parsed.groups[previous].length > 0) {
          return previous;
        }

        if (parsed.groups.live.length) return 'live';
        if (parsed.groups.upcoming.length) return 'upcoming';
        if (parsed.groups.completed.length) return 'completed';

        return 'other';
      });
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to load cricket matches'
      );

      setMatches([]);
      setGroups(emptyGroups());
    } finally {
      setLoading(false);
    }
  }, [selectedCategory, search, format]);

  useEffect(() => {
    loadMatches();
  }, [loadMatches]);

  const activeMatches = groups[selectedStatus];

  const selectedCategoryName =
    CATEGORIES.find(item => item.id === selectedCategory)?.label ||
    'Cricket';

  const submitSearch = () => {
    const value = searchInput.trim();

    if (!value) return;

    if (value === search) {
      loadMatches();
    } else {
      setSearch(value);
    }
  };

  return (
    <main className="shell">
      <section className="hero">
        <div>
          <span className="eyebrow">
            <CircleDot size={13} />
            REAL CRICKET. REAL MATCHES.
          </span>

          <h1>
            Every match.
            <br />
            <em>Every moment.</em>
          </h1>

          <p>
            Follow international, domestic, IPL and youth cricket
            using real match information from CricketData.org.
          </p>

          <div className="hero-actions">
            <a className="btn primary" href="#matches">
              Explore matches
            </a>
          </div>
        </div>

        <div className="hero-art">
          <div className="orbit orbit-one" />
          <div className="orbit orbit-two" />
          <div className="ball">K</div>

          <div className="art-label">
            MATCH PULSE <b>REAL DATA</b>
          </div>
        </div>
      </section>

      <section id="matches" className="section">
        <div className="section-head">
          <div>
            <span className="eyebrow">CRICKETDATA.ORG</span>
            <h2>Cricket matches</h2>
          </div>

          <button
            className="auth-trigger"
            onClick={loadMatches}
            disabled={loading}
          >
            <RefreshCw size={16} />
            {loading ? 'Loading...' : 'Refresh'}
          </button>
        </div>

        <h3>Select country / competition</h3>

        <div className="category-tabs">
          {CATEGORIES.map(item => (
            <button
              key={item.id}
              className={
                selectedCategory === item.id
                  ? 'btn primary'
                  : 'btn ghost'
              }
              onClick={() => {
                setSelectedCategory(item.id);
                setSelectedStatus('live');
                setFormat('');
                setSearchInput(item.search);
                setSearch(item.search);
              }}
            >
              {item.label}
            </button>
          ))}
        </div>

        <div className="filter-row">
          <div className="search-box">
            <Search size={17} />

            <input
              value={searchInput}
              onChange={e => setSearchInput(e.target.value)}
              onKeyDown={e => {
                if (e.key === 'Enter') submitSearch();
              }}
              placeholder="Search team or competition"
            />

            <button
              className="auth-trigger"
              onClick={submitSearch}
              disabled={loading}
            >
              Search
            </button>
          </div>

          <select
            className="format-select"
            aria-label="Select match format"
            value={format}
            onChange={e => setFormat(e.target.value)}
          >
            <option value="">All formats</option>
            <option value="Test">Test</option>
            <option value="ODI">ODI</option>
            <option value="T20">T20</option>
          </select>
        </div>

        <div className="hero-actions status-tabs">
          {STATUS_TABS.map(tab => (
            <button
              key={tab.id}
              className={
                selectedStatus === tab.id
                  ? 'btn primary'
                  : 'btn ghost'
              }
              onClick={() => setSelectedStatus(tab.id)}
            >
              {tab.label} ({groups[tab.id].length})
            </button>
          ))}
        </div>

        <div className="section-head">
          <div>
            <span className="eyebrow">
              {selectedCategoryName}
            </span>

            <h2>
              {STATUS_TABS.find(
                tab => tab.id === selectedStatus
              )?.label}{' '}
              matches
            </h2>
          </div>
        </div>

        {error && <p className="notice">{error}</p>}

        {loading && (
          <p className="muted">Loading cricket matches...</p>
        )}

        {!loading && !error && (
          <>
            <div className="match-grid">
              {activeMatches.map(match => (
                <MatchCard
                  key={match.id}
                  match={match}
                  status={selectedStatus}
                  onOpen={() => setSelectedMatch(match)}
                />
              ))}
            </div>

            {activeMatches.length === 0 && (
              <p className="muted">
                No {selectedStatus} matches returned for{' '}
                {selectedCategoryName}. Try another category
                or format.
              </p>
            )}
          </>
        )}

        <p className="muted">
          {matches.length} matches returned. Coverage depends
          on the provider.
        </p>

        {notice && <p className="notice">{notice}</p>}
      </section>

      {selectedMatch && (
        <MatchDetails
          key={selectedMatch.id}
          match={selectedMatch}
          close={() => setSelectedMatch(null)}
        />
      )}

      <CricketAI />

      <LiveComments
        liveMatches={groups.live}
        username={username}
        openLogin={openLogin}
      />

      <section id="features" className="feature-grid">
        <div className="feature">
          <Activity />
          <h3>Live Matches</h3>
          <p>Follow matches reported as live by the provider.</p>
        </div>

        <div className="feature">
          <CalendarDays />
          <h3>Upcoming Fixtures</h3>
          <p>Check scheduled cricket matches.</p>
        </div>

        <div className="feature">
          <Trophy />
          <h3>Player Scorecards</h3>
          <p>
            View batting, bowling and match statistics when
            available.
          </p>
        </div>
      </section>
    </main>
  );
}

// ========================================
// MAIN APP
// ========================================

export default function App() {
  const [auth, setAuth] = useState(false);

  const [username, setUsername] = useState(
    localStorage.getItem('krikbuzz_token')
      ? localStorage.getItem('krikbuzz_user') || ''
      : ''
  );

  const [role, setRole] = useState(
    localStorage.getItem('krikbuzz_role') || ''
  );

  useEffect(() => {
    const token = localStorage.getItem('krikbuzz_token');

    if (!token) {
      setUsername('');
      setRole('');
      return;
    }

    api.me()
      .then(result => {
        const user = result;

        if (user.username) {
          setUsername(user.username);
          localStorage.setItem(
            'krikbuzz_user',
            user.username
          );
        }

        if (user.role) {
          setRole(user.role);
          localStorage.setItem(
            'krikbuzz_role',
            user.role
          );
        }
      })
      .catch(() => {
        setToken('');
        setUsername('');
        setRole('');
        localStorage.removeItem('krikbuzz_user');
        localStorage.removeItem('krikbuzz_role');
      });
  }, []);

  const logout = () => {
    setToken('');
    setUsername('');
    setRole('');

    localStorage.removeItem('krikbuzz_user');
    localStorage.removeItem('krikbuzz_token');
    localStorage.removeItem('krikbuzz_role');
  };

  return (
    <>
      <header className="topbar">
        <Link to="/" className="brand">
          <span className="brand-mark">K</span>
          KRIKBUZZ <b>LIVE</b>
        </Link>

        <nav>
          <a href="/#matches">Matches</a>
          <a href="/#cricket-ai">AI Search</a>
          <a href="/#live-comments">Comments</a>
          <a href="/#features">Features</a>

          {role === 'admin' && (
            <Link to="/admin">Admin</Link>
          )}
        </nav>

        <div className="top-actions">
          {username ? (
            <>
              <span className="avatar">
                {username.slice(0, 2).toUpperCase()}
              </span>

              <button title="Logout" onClick={logout}>
                <LogOut size={17} />
              </button>
            </>
          ) : (
            <button
              className="auth-trigger"
              onClick={() => setAuth(true)}
            >
              <LogIn size={16} />
              Login
            </button>
          )}
        </div>
      </header>

      <Routes>
        <Route
          path="/"
          element={
            <Home
              username={username}
              openLogin={() => setAuth(true)}
            />
          }
        />

        <Route
          path="/admin"
          element={
            role === 'admin'
              ? <AdminDashboard />
              : <Navigate to="/" replace />
          }
        />

        <Route
          path="*"
          element={<Navigate to="/" replace />}
        />
      </Routes>

      {auth && (
        <AuthBox
          close={() => setAuth(false)}
          onLogin={(name, userRole) => {
            setUsername(name);
            setRole(userRole);

            localStorage.setItem('krikbuzz_user', name);
            localStorage.setItem('krikbuzz_role', userRole);
          }}
        />
      )}

      <footer>
        <span>© 2026 KRIKBUZZ LIVE</span>
        <span>Real cricket data · CricketData.org</span>
      </footer>
    </>
  );
}