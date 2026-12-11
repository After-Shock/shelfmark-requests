// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { MamReview } from './MamReview';

const send = vi.fn();
const refresh = vi.fn();
const hit = { id: '123', title: 'North', author: 'Jane Reader', language: 'eng', formats: 'epub',
  seeders: 4, size: 1048576, free: false, vip: true };

beforeEach(() => { vi.stubGlobal('fetch', send); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.restoreAllMocks(); send.mockReset(); refresh.mockReset(); });

it('requires explicit approval for the selected release and disables a second download', async () => {
  send.mockResolvedValue(new Response('test', { headers: { 'Content-Type': 'application/x-bittorrent' } }));
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL() { return 'blob:test'; }
    static revokeObjectURL() {}
  });
  const save = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});
  render(<MamReview onRefresh={refresh} requestId={8} review={{ hits: [hit, { ...hit, id: '456', title: 'South' }] }} />);
  fireEvent.click(screen.getByText('South'));
  expect(screen.getByText(/72 hours/)).toBeTruthy();
  expect(send).not.toHaveBeenCalled();
  const approve = screen.getByRole('button', { name: 'Approve and save .torrent' });
  fireEvent.click(approve);
  expect(send).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('checkbox'));
  fireEvent.click(approve);
  await waitFor(() => expect(save).toHaveBeenCalledTimes(1));
  expect(send).toHaveBeenCalledTimes(1);
  expect(send).toHaveBeenCalledWith('/api/requests/8/mam/download', expect.objectContaining({
    method: 'POST', credentials: 'same-origin', redirect: 'error',
    body: JSON.stringify({ tid: '456', confirm_seeding: true }),
  }));
  expect(await screen.findByText(/After importing/)).toBeTruthy();
  expect(refresh).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole('button')).toBeNull();
});

it('offers no download after an empty or failed search', () => {
  render(<MamReview onRefresh={refresh} requestId={8} review={{ hits: [], error: 'Search paused' }} />);
  expect(screen.getByText(/Search paused/)).toBeTruthy();
  expect(screen.queryByRole('button')).toBeNull();
  expect(send).not.toHaveBeenCalled();
});

it('does not retry an uncertain download', async () => {
  send.mockRejectedValue(new Error('Session expired'));
  render(<MamReview onRefresh={refresh} requestId={8} review={{ hits: [hit] }} />);
  fireEvent.click(screen.getByText('North'));
  const approve = screen.getByRole('button', { name: 'Approve and save .torrent' });
  fireEvent.click(approve);
  expect(send).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('checkbox'));
  fireEvent.click(approve);
  expect(await screen.findByText(/Session expired/)).toBeTruthy();
  expect(refresh).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole('button')).toBeNull();
  expect(send).toHaveBeenCalledTimes(1);
});
