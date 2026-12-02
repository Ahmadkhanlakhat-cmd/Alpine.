const SESSION_KEY = 'rap-session';

export type Restaurant = {
  id: number;
  name: string;
  currency: string;
  phone?: string;
  address?: string;
  delivery_fee?: string;
  is_demo?: boolean;
  has_access_code?: boolean;
  photo_count?: number;
  whatsapp_status?: string;
  whatsapp_phone?: string;
};

export type ShopSession = Readonly<{
  token: string;
  role: 'shop';
  restaurantId: number;
  restaurant: Restaurant;
}>;
export type SuperSession = Readonly<{token: string; role: 'super'; restaurant: null}>;
export type Session = ShopSession | SuperSession;
export type DashboardRequest = (url: string, init?: RequestInit) => Promise<Response>;

export function loadSessionToken(storage?: Pick<Storage, 'getItem'>): string | null {
  try {
    const stored = JSON.parse((storage ?? sessionStorage).getItem(SESSION_KEY) || 'null');
    return typeof stored?.token === 'string' && stored.token.trim() ? stored.token : null;
  } catch {
    return null;
  }
}

export function saveSessionToken(token: string | null, storage?: Pick<Storage, 'setItem' | 'removeItem'>) {
  try {
    const target = storage ?? sessionStorage;
    if (token === null) target.removeItem(SESSION_KEY);
    else target.setItem(SESSION_KEY, JSON.stringify({token}));
  } catch {
    // A session can still work in memory if browser storage is unavailable.
  }
}

export function dashboardRequest(
  token: string,
  isCurrent: () => boolean,
  onUnauthorized: () => void,
  request: DashboardRequest = fetch,
): DashboardRequest {
  return async (url, init) => {
    if (!isCurrent()) return Response.json({detail: 'Sign in again.'}, {status: 401});
    const headers = new Headers(init?.headers);
    headers.set('Authorization', `Bearer ${token}`);
    const response = await request(url, {...init, headers});
    if (response.status === 401 && isCurrent()) onUnauthorized();
    return response;
  };
}

export async function restoreSession(
  identityUrl: string,
  token: string,
  request: DashboardRequest = fetch,
  signal?: AbortSignal,
): Promise<Session | null> {
  const response = await request(identityUrl, {headers: {Authorization: `Bearer ${token}`}, signal});
  if (response.status === 401 || response.status === 403) return null;
  if (!response.ok) throw new Error('Could not verify your dashboard session.');

  const identity = await response.json().catch(() => null);
  if (identity?.role === 'super' && identity.restaurant === null) {
    return {token, role: 'super', restaurant: null};
  }

  const restaurant = identity?.restaurant;
  if (identity?.role !== 'shop' || !restaurant ||
      !Number.isSafeInteger(restaurant.id) || restaurant.id < 1 ||
      typeof restaurant.name !== 'string' || typeof restaurant.currency !== 'string' ||
      restaurant.has_access_code !== true) {
    return null;
  }

  return {token, role: 'shop', restaurantId: restaurant.id, restaurant};
}

export function shopChatBody(session: ShopSession, message: string, customerKey: string) {
  return {restaurant_id: session.restaurantId, message, customer_key: customerKey};
}
