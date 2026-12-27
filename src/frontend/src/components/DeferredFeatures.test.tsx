// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { CommandPalette, RequestsSidebar } from './DeferredFeatures';
import type { BookRequest } from '../types';

const noop = async () => {};
const request: BookRequest = {
  id: 1, user_id: 2, requester_username: 'reader', title: 'Dune', status: 'approved', content_type: 'ebook',
  created_at: '2026-11-01', updated_at: '2026-11-01', cover_url: 'https://example.com/dune.jpg',
};

function sidebar(isOpen: boolean, linkedRequestId?: number) {
  return (
    <RequestsSidebar
      isOpen={isOpen} linkedRequestId={linkedRequestId} onClose={noop} isAdmin={false} requests={[request]}
      onApprove={noop} onDeny={noop} onRetry={noop} onActivatePrerelease={noop}
      onMoveToPrerelease={noop} onSetStatus={noop} onDelete={noop}
      onMarkCompleted={noop} onRefresh={noop}
    />
  );
}

afterEach(cleanup);

describe('deferred features', () => {
  it('keeps hidden rows and covers off the initial page, then preserves the chosen tab', async () => {
    const { container, rerender } = render(sidebar(false));
    expect(container.childElementCount).toBe(0);
    rerender(sidebar(true));
    const image = await screen.findByAltText('Dune');
    expect(image.getAttribute('loading')).toBe('lazy');
    fireEvent.click(screen.getByRole('button', { name: 'History' }));
    rerender(sidebar(false));
    rerender(sidebar(true));
    expect(screen.getByText('No requests (history)')).toBeTruthy();
  });

  it('opens immediately for a request deep link', async () => {
    render(sidebar(true, request.id));
    const title = await screen.findByText('Dune');
    expect(title.closest('[aria-current="true"]')).toBeTruthy();
  });

  it.each(['ctrlKey', 'metaKey'])('listens for %s + K before loading the palette', key => {
    const onOpenChange = vi.fn();
    const { container, unmount } = render(
      <CommandPalette open={false} onOpenChange={onOpenChange} requests={[]}
        theme="light" onToggleTheme={noop} onSearch={noop} />
    );
    expect(container.childElementCount).toBe(0);
    fireEvent.keyDown(document, { key: 'K', [key]: true });
    expect(onOpenChange).toHaveBeenCalledWith(true);
    unmount();
    fireEvent.keyDown(document, { key: 'K', [key]: true });
    expect(onOpenChange).toHaveBeenCalledTimes(1);
  });
});
