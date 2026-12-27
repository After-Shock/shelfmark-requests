// @vitest-environment jsdom
import { act, renderHook, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { getRequests } from '../services/api';
import { useRequests } from './useRequests';
import type { RequestsListResponse } from '../types';

vi.mock('../contexts/SocketContext', () => ({ useSocket: () => ({ connected: true }) }));
vi.mock('../services/api', () => ({ getRequests: vi.fn(), getRequestCounts: async () => ({ total: 1 }) }));

it('clears request data on logout and ignores a late response from the old session', async () => {
  const requestList: RequestsListResponse = {
    total: 1, limit: 1000, offset: 0,
    requests: [{
      id: 8, user_id: 1, requester_username: 'reader', status: 'failed', content_type: 'ebook',
      title: 'North', created_at: '2026-01-01', updated_at: '2026-01-01',
    }],
  };
  let resolve!: (value: RequestsListResponse) => void;
  const late = new Promise<RequestsListResponse>(done => { resolve = done; });
  vi.mocked(getRequests).mockResolvedValueOnce(requestList).mockReturnValueOnce(late);
  const { result, rerender, unmount } = renderHook(enabled => useRequests({ enabled }), { initialProps: true });
  await waitFor(() => expect(result.current.requests).toHaveLength(1));
  const refresh = result.current.refreshRequests();
  rerender(false);
  expect(result.current.requests).toEqual([]);
  await act(async () => { resolve(requestList); await refresh; });
  expect(result.current.requests).toEqual([]);
  unmount();
});

it('merges changes in server order, removes absent rows and falls back to a full snapshot', async () => {
  const first = {
    id: 8, user_id: 1, requester_username: 'reader', status: 'failed', content_type: 'ebook',
    title: 'North', created_at: '2026-01-01', updated_at: '2026-01-01', admin_note: 'Retry',
  } as const;
  const second = { ...first, id: 9, title: 'West' };
  const updated = { ...first, status: 'approved' as const, admin_note: undefined };
  const page = { total: 2, limit: 1000, offset: 0, counts: {
    pending: 0, prerelease_requested: 0, approved: 0, denied: 0, downloading: 0,
    no_sources_requested: 0, fulfilled: 0, failed: 2, total: 2,
  } };
  vi.mocked(getRequests).mockReset()
    .mockResolvedValueOnce({ ...page, requests: [first, second], snapshot: 'initial' })
    .mockResolvedValueOnce({ ...page, requests: [], snapshot: 'initial', delta: true })
    .mockResolvedValueOnce({ ...page, requests: [updated], snapshot: 'changed', delta: true })
    .mockResolvedValueOnce({ ...page, requests: [{ ...first, id: 10 }], order: [10, 8], snapshot: 'new', delta: true })
    .mockResolvedValueOnce({ ...page, requests: [second], snapshot: 'reset' });

  const { result, unmount } = renderHook(() => useRequests());
  await waitFor(() => expect(result.current.requests).toEqual([first, second]));
  expect(result.current.counts.total).toBe(2);
  const previous = result.current.requests;
  await act(async () => result.current.refreshRequests());
  expect(getRequests).toHaveBeenLastCalledWith(undefined, 1000, 0, 'initial');
  expect(result.current.requests).toBe(previous);
  await act(async () => result.current.refreshRequests());
  expect(result.current.requests).toEqual([updated, second]);
  await act(async () => result.current.refreshRequests());
  expect(getRequests).toHaveBeenLastCalledWith(undefined, 1000, 0, 'changed');
  expect(result.current.requests).toEqual([{ ...first, id: 10 }, updated]);
  await act(async () => result.current.refreshRequests());
  expect(result.current.requests).toEqual([second]);
  unmount();
});

it('coalesces overlapping updates and polls against the last applied snapshot', async () => {
  let resolve!: (value: RequestsListResponse) => void;
  const pending = new Promise<RequestsListResponse>(done => { resolve = done; });
  const first = { total: 0, limit: 1000, offset: 0, requests: [], snapshot: 'first' };
  vi.mocked(getRequests).mockReset().mockReturnValueOnce(pending)
    .mockResolvedValueOnce({ ...first, delta: true });
  const { result, unmount } = renderHook(() => useRequests());
  const refresh = result.current.refreshRequests();
  const again = result.current.refreshRequests();
  expect(getRequests).toHaveBeenCalledTimes(1);
  await act(async () => {
    resolve(first);
    await Promise.all([refresh, again]);
  });
  expect(getRequests).toHaveBeenCalledTimes(2);
  expect(getRequests).toHaveBeenLastCalledWith(undefined, 1000, 0, 'first');
  unmount();
});
