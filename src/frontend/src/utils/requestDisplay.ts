import type { BookRequest } from '../types';

// A failed search alone has no release to approve. Private hits are scoped to the viewer by the API.
export const hasReleaseOffer = (req: BookRequest): boolean =>
  req.status === 'failed' && Boolean(req.series_pack_offer?.trim() || req.mam_review?.hits.length);

export const formatRelativeTime = (dateString: string): string => {
  const date = new Date(dateString + (dateString.endsWith('Z') ? '' : 'Z'));
  const now = new Date();
  const diffMs = now.getTime() - date.getTime();
  const diffMin = Math.floor(diffMs / 60000);
  const diffHr = Math.floor(diffMin / 60);
  const diffDay = Math.floor(diffHr / 24);

  if (diffMin < 1) return 'just now';
  if (diffMin < 60) return `${diffMin}m ago`;
  if (diffHr < 24) return `${diffHr}h ago`;
  if (diffDay < 30) return `${diffDay}d ago`;
  return date.toLocaleDateString();
};
