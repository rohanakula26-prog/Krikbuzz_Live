const BASE = (
  import.meta.env.VITE_API_URL || 'http://localhost:8000'
).replace(/\/$/, '');

let authToken = localStorage.getItem('krikbuzz_token') || '';

// =========================================
// TOKEN MANAGEMENT
// =========================================

export function setToken(token: string) {
  authToken = token;

  if (token) {
    localStorage.setItem('krikbuzz_token', token);
  } else {
    localStorage.removeItem('krikbuzz_token');
  }
}

export function getToken() {
  return authToken;
}

// =========================================
// API REQUEST
// =========================================

async function request<T>(
  path: string,
  init?: RequestInit
): Promise<T> {
  const headers = new Headers(init?.headers);

  headers.set('Content-Type', 'application/json');

  if (authToken) {
    headers.set('Authorization', `Bearer ${authToken}`);
  }

  const response = await fetch(`${BASE}${path}`, {
    ...init,
    headers
  });

  const data = await response.json().catch(() => ({
    detail: `HTTP ${response.status}`
  }));

  if (!response.ok) {
    throw new Error(
      typeof data.detail === 'string'
        ? data.detail
        : data.error || `API error ${response.status}`
    );
  }

  return data as T;
}

// =========================================
// TYPES
// =========================================

export type CricketCategory =
  | 'international_men'
  | 'international_women'
  | 'ipl'
  | 'wpl'
  | 'domestic_men'
  | 'domestic_women'
  | 'youth_a';

export type AuthUser = {
  id?: number;
  username: string;
  email?: string | null;
  role: string;
};

export type AuthResponse = {
  token: string;
  user: AuthUser;
};

export type MatchComment = {
  id: number;
  username: string;
  message: string;
  created: string;
};

export type CommentsResponse = {
  match_id: string;
  comments: MatchComment[];
};

export type AdminUser = {
  id: number;
  username: string;
  email: string | null;
  role: string;
  created: string;
  last_seen: number | null;
  online: boolean;
};

export type AdminUsersResponse = {
  total_users: number;
  online_users: number;
  users: AdminUser[];
};

export type CategoryMatchesResponse = {
  configured?: boolean;
  source?: string;
  category?: string;
  category_name?: string;
  total_matches?: number;
  total_series_found?: number;
  live?: any[];
  upcoming?: any[];
  completed?: any[];
  unclassified?: any[];
  data?: any[];
  error?: string;
  notice?: string;
  cached?: boolean;
  stale?: boolean;
};

// =========================================
// API FUNCTIONS
// =========================================

export const api = {

  // =====================================
  // HEALTH
  // =====================================

  health: () =>
    request<any>('/api/health'),

  // =====================================
  // LOGIN
  // =====================================

  login: (username: string, password: string) =>
    request<AuthResponse>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({
        username,
        password
      })
    }),

  // =====================================
  // SIGNUP WITH EMAIL
  // =====================================

  
signup: (
  email: string,
  password: string,
  name: string
) =>
  request<AuthResponse>('/api/auth/signup', {
    method: 'POST',
    body: JSON.stringify({
      email,
      password,
      name
    })
  }),


  // =====================================
  // CURRENT LOGGED-IN USER
  // =====================================

  me: () =>
    request<AuthUser>('/api/me'),

  // =====================================
  // CURRENT MATCHES
  // =====================================

  currentMatches: () =>
    request<any>('/api/real-matches/current'),

  allMatches: () =>
    request<any>('/api/real-matches/all'),

  // =====================================
  // CATEGORY MATCHES
  // =====================================

  categoryMatches: (
    category: CricketCategory,
    search: string,
    format = '',
    maxSeries = 5
  ) => {
    const params = new URLSearchParams({
      category,
      search,
      max_series: String(maxSeries)
    });

    if (format) {
      params.set('format', format);
    }

    return request<CategoryMatchesResponse>(
      `/api/real-matches/category-matches?${params.toString()}`
    );
  },

  // =====================================
  // CATEGORY SERIES
  // =====================================

  categorySeries: (
    category: CricketCategory,
    search: string,
    format = ''
  ) => {
    const params = new URLSearchParams({
      category,
      search
    });

    if (format) {
      params.set('format', format);
    }

    return request<any>(
      `/api/real-matches/category-series?${params.toString()}`
    );
  },

  // =====================================
  // SERIES INFORMATION
  // =====================================

  seriesInfo: (seriesId: string) =>
    request<any>(
      `/api/real-matches/series-info?series_id=${encodeURIComponent(seriesId)}`
    ),

  // =====================================
  // SERIES MATCHES
  // =====================================

  seriesMatches: (
    seriesId: string,
    format = ''
  ) => {
    const params = new URLSearchParams({
      series_id: seriesId
    });

    if (format) {
      params.set('format', format);
    }

    return request<any>(
      `/api/real-matches/series-matches?${params.toString()}`
    );
  },

  // =====================================
  // MATCH DETAILS AND SCORECARD
  // =====================================

  matchDetail: (matchId: string) =>
    request<any>(
      `/api/real-matches/detail/${encodeURIComponent(matchId)}`
    ),

  // =====================================
  // STORED MATCH DETAILS
  // =====================================

  storedMatch: (matchId: string) =>
    request<any>(
      `/api/stored-matches/${encodeURIComponent(matchId)}`
    ),

  // =====================================
  // LIVE MATCH COMMENTS
  // =====================================

  getComments: (matchId: string) =>
    request<CommentsResponse>(
      `/api/comments/${encodeURIComponent(matchId)}`
    ),

  // =====================================
  // POST COMMENT
  // =====================================

  postComment: (
    matchId: string,
    message: string
  ) =>
    request<{
      success: boolean;
      id: number;
      message: string;
    }>(
      `/api/comments/${encodeURIComponent(matchId)}`,
      {
        method: 'POST',
        body: JSON.stringify({
          message
        })
      }
    ),

  // =====================================
  // ADMIN ACCESS CHECK
  // =====================================

  adminCheck: () =>
    request<{
      authorized: boolean;
      username: string;
      role: string;
    }>('/api/admin/check'),

  // =====================================
  // ADMIN USERS AND ACTIVITY
  // =====================================

  adminUsers: () =>
    request<AdminUsersResponse>(
      '/api/admin/users'
    ),

  // =====================================
  // ADMIN DELETE COMMENT
  // =====================================

  deleteComment: (commentId: number) =>
    request<{
      success: boolean;
    }>(
      `/api/admin/comments/${commentId}`,
      {
        method: 'DELETE'
      }
    )
};