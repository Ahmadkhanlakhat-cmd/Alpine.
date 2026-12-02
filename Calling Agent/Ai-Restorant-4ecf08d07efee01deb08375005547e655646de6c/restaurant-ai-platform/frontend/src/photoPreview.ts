import type {DashboardRequest} from './dashboardIdentity';

export async function uploadPhotoAndRefresh(
  request: DashboardRequest,
  api: string,
  restaurantId: number,
  data: FormData,
  refresh: () => Promise<void>,
): Promise<boolean> {
  const response = await request(`${api}/api/admin/photos?restaurant_id=${restaurantId}`, {
    method: 'POST',
    body: data,
  });
  if (!response.ok) return false;
  await refresh();
  return true;
}

export function replacePhotoPreview(
  request: DashboardRequest,
  api: string,
  restaurantId: number,
  filename: string,
  onPreview: (url: string | null) => void,
): () => void {
  onPreview(null);
  return watchPhotoPreview(request, api, restaurantId, filename, onPreview);
}

export function watchPhotoPreview(
  request: DashboardRequest,
  api: string,
  restaurantId: number,
  filename: string,
  onPreview: (url: string) => void,
): () => void {
  const controller = new AbortController();
  let objectUrl: string | undefined;
  const path = `/media/${restaurantId}/${encodeURIComponent(filename)}`;

  void (async () => {
    const response = await request(api + path, {signal: controller.signal, cache: 'no-store', redirect: 'error'});
    if (!response.ok) return;
    const blob = await response.blob();
    if (controller.signal.aborted) return;
    objectUrl = URL.createObjectURL(blob);
    onPreview(objectUrl);
  })().catch(() => {
    // A missing or unavailable photo leaves the preview placeholder in place.
  });

  return () => {
    controller.abort();
    if (objectUrl) URL.revokeObjectURL(objectUrl);
  };
}
