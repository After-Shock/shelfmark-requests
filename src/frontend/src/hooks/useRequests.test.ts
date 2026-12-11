// @vitest-environment jsdom
import { act, renderHook, waitFor } from '@testing-library/react';
import { expect, it, vi } from 'vitest';
import { getRequests } from '../services/api';
import { useRequests } from './useRequests';
import type { RequestsListResponse } from '../types';

vi.mock('../contexts/SocketContext', () => ({ useSocket: () => ({ connected: true }) }));
vi.mock('../services/api', () => ({ getRequests: vi.fn(), getRequestCounts: async () => ({ total: 1 }) }));

it('clears private results on logout and ignores a late response from the old session', async () => {
  const privateList: RequestsListResponse = {
    total: 1, limit: 1000, offset: 0,
    requests: [{
      id: 8, user_id: 1, requester_username: 'reader', status: 'failed', content_type: 'ebook',
      title: 'North', created_at: '2026-01-01', updated_at: '2026-01-01', mam_review: { hits: [] },
    }],
  };
  let resolve!: (value: RequestsListResponse) => void;
  const late = new Promise<RequestsListResponse>(done => { resolve = done; });
  vi.mocked(getRequests).mockResolvedValueOnce(privateList).mockReturnValueOnce(late);
  const { result, rerender, unmount } = renderHook(enabled => useRequests({ enabled }), { initialProps: true });
  await waitFor(() => expect(result.current.requests).toHaveLength(1));
  const refresh = result.current.refreshRequests();
  rerender(false);
  expect(result.current.requests).toEqual([]);
  await act(async () => { resolve(privateList); await refresh; });
  expect(result.current.requests).toEqual([]);
  unmount();
});
