import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import { RequestsSidebar } from './RequestsSidebar';
import { BookRequest, MediaReport, ReportStatus, RequestStatus } from '../types';

const tab = vi.hoisted(() => ({ value: 'all' as string }));
vi.mock('react', async (importOriginal) => {
  const original = await importOriginal<typeof import('react')>();
  return {
    ...original,
    useState: (initial: unknown) => original.useState(initial === 'default' ? tab.value : initial),
  };
});

const noop = async () => {};
function render(status: RequestStatus, isAdmin: boolean, extra: Partial<BookRequest> = {}, linkedRequestId?: number) {
  return renderToStaticMarkup(<RequestsSidebar
    isOpen linkedRequestId={linkedRequestId} onClose={() => {}} isAdmin={isAdmin} onReportProblem={() => {}}
    requests={[{ id: 1, title: 'Future book', status, content_type: 'ebook',
      created_at: '2026-11-01', updated_at: '2026-11-01', ...extra } as BookRequest]}
    onApprove={noop} onDeny={noop} onRetry={noop} onActivatePrerelease={noop}
    onMoveToPrerelease={noop} onSetStatus={noop} onDelete={noop}
    onMarkCompleted={noop} onRefresh={noop} onSeriesPack={noop}
  />);
}

describe('request removal', () => {
  it.each([true, false])('omits removal outside History (admin=%s)', (isAdmin) => {
    for (const [filter, status] of [
      ['all', 'approved'], ['all', 'no_sources_requested'],
      ['all', 'downloading'],
      ['prerelease', 'prerelease_requested'], ['pending', 'pending'],
    ] as const) {
      tab.value = filter;
      const html = render(status, isAdmin);
      expect(html).toContain('Future book');
      expect(html).not.toContain('aria-label="Remove from history"');
      expect(html).not.toContain('aria-label="Cancel request"');
    }
  });

  it.each([true, false])('allows removal in History (admin=%s)', (isAdmin) => {
    tab.value = 'history';
    for (const status of ['fulfilled', 'denied', 'cancelled'] as const) {
      expect(render(status, isAdmin)).toContain('aria-label="Remove from history"');
    }
  });
});

describe('pre-release lifecycle', () => {
  it.each([true, false])('shows pre-releases only in their own tab (admin=%s)', (isAdmin) => {
    tab.value = 'all';
    expect(render('prerelease_requested', isAdmin)).not.toContain('Future book');
    tab.value = 'prerelease';
    expect(render('prerelease_requested', isAdmin)).toContain('Future book');
    tab.value = 'all';
    expect(render('approved', isAdmin)).toContain('Future book');
  });

  it.each([true, false])('keeps pending requests out of Active (admin=%s)', (isAdmin) => {
    tab.value = 'all';
    expect(render('pending', isAdmin)).not.toContain('Future book');
    tab.value = 'pending';
    expect(render('pending', isAdmin)).toContain('Future book');
  });
});

describe('pre-release permissions', () => {
  it('gives regular users a view-only pre-release tab', () => {
    tab.value = 'prerelease';
    const html = render('prerelease_requested', false);
    expect(html).toContain('Future book');
    expect(html).not.toMatch(/<(?:input|select|textarea)\b/);
    for (const action of ['Activate Now', 'Deny', 'Apply', 'Clear Completed', 'Remove from history']) {
      expect(html).not.toContain(action);
    }
  });

  it('preserves admin pre-release controls', () => {
    tab.value = 'prerelease';
    const html = render('prerelease_requested', true);
    expect(html).toContain('Activate Now');
    expect(html).toContain('Deny');
    expect(html).toContain('Status for Future book');
    expect(html).toContain('Release date for Future book');
    expect(html).toContain('Apply');
  });
});

describe('needs action', () => {
  it('counts a series pack once and offers it to the admin', () => {
    const offer = { series_pack_offer: 'Book series' };
    tab.value = 'needs_action';
    const html = render('failed', true, offer);
    expect(html).toContain('Future book');
    expect(html).toContain('Needs action (1)');
    expect(html).toContain('aria-label="Dismiss from Needs action"');
    expect(html).toContain('>Release available<');
    expect(html).toContain('Grab Series');
    tab.value = 'all';
    expect(render('failed', true, offer)).not.toContain('Future book');
    expect(render('approved', true, offer)).not.toContain('Needs action (');
  });

  it.each([
    {}, { series_pack_offer: '  ' },
  ])('keeps failed requests without an offer retryable in Active', (extra) => {
    tab.value = 'needs_action';
    const empty = render('failed', true, extra);
    expect(empty).not.toContain('Future book');
    expect(empty).not.toContain('Needs action (');
    expect(empty).toContain('No releases awaiting approval');
    tab.value = 'all';
    const active = render('failed', true, extra);
    expect(active).toContain('Future book');
    expect(active).toContain('>Failed<');
    expect(active).toContain('Retry');
    expect(active).toContain('aria-label="Dismiss from Active"');
    expect(active).not.toContain('Grab Series');
  });

  it('opens on Needs action for admins and Active for users', () => {
    tab.value = 'default';
    expect(render('failed', true, { series_pack_offer: 'Series' })).toContain('Future book');
    expect(render('failed', true)).not.toContain('Future book');
    expect(render('approved', true)).not.toContain('Future book');
    expect(render('approved', false)).toContain('Future book');
  });

  it('shows users a failed request as Needs review in Active, without a Needs action tab', () => {
    tab.value = 'all';
    const html = render('failed', false);
    expect(html).toContain('Future book');
    expect(html).toContain('Needs review');
    expect(html).toContain('Your request is still open');
    expect(html).not.toContain('Needs action');
    expect(html).not.toContain('aria-label="Remove from history"');
  });

  it('only shows the Pending tab while pending requests exist', () => {
    tab.value = 'all';
    const pendingTab = /rounded-full[^"]*"[^>]*>Pending</;
    expect(render('approved', true)).not.toMatch(pendingTab);
    expect(render('pending', true)).toMatch(pendingTab);
  });
});

describe('reports', () => {
  const report = (status: ReportStatus, problem_type = 'wrong_language'): MediaReport => ({
    id: 7, library: 'abs', library_item_id: 'x', content_type: 'audiobook', title: 'Reported book',
    author: 'A', request_id: null, problem_type, status, note: null, resolution_note: null,
    reporter: 'sam', joined_count: 0, created_at: '2026-11-01', updated_at: '2026-11-01',
  } as MediaReport);
  const renderReports = (isAdmin: boolean, reports: MediaReport[], adminReports: MediaReport[] = []) =>
    renderToStaticMarkup(<RequestsSidebar
      isOpen onClose={() => {}} isAdmin={isAdmin} requests={[]} reports={reports} adminReports={adminReports}
      onReportProblem={() => {}} onReportAgain={() => {}} onReportAction={noop}
      onApprove={noop} onDeny={noop} onRetry={noop} onActivatePrerelease={noop}
      onMoveToPrerelease={noop} onSetStatus={noop} onDelete={noop} onMarkCompleted={noop} onRefresh={noop}
    />);

  it('offers Report a problem on fulfilled history items only', () => {
    tab.value = 'history';
    expect(render('fulfilled', false)).toContain('Report a problem');
    expect(render('denied', false)).not.toContain('Report a problem');
  });

  it.each([
    ['open', "We&#x27;re on it"], ['fixing', "We&#x27;re on it"],
    ['awaiting_approval', 'Waiting on admin'], ['needs_action', 'Waiting on admin'],
    ['fixed', 'Fixed'], ['dismissed', 'Closed'],
  ] as const)('shows %s as "%s"', (status, copy) => {
    tab.value = 'all';
    const html = renderReports(false, [report(status)]);
    expect(html).toContain('Reported book');
    expect(html).toContain(copy);
  });

  it('offers Still wrong only on fixed cover reports', () => {
    tab.value = 'all';
    expect(renderReports(false, [report('fixed', 'wrong_cover')])).toContain('Still wrong?');
    expect(renderReports(false, [report('fixed', 'wrong_language')])).not.toContain('Still wrong?');
  });

  it('keeps report actions and counts in Reports', () => {
    tab.value = 'needs_action';
    const empty = renderReports(true, [], [report('needs_action')]);
    expect(empty).not.toContain('Reported book');
    expect(empty).not.toContain('Needs action (');
    expect(empty).toContain('Reports (1)');
    tab.value = 'reports';
    const html = renderReports(true, [], [report('awaiting_approval'), { ...report('needs_action'), id: 8 }]);
    expect(html).toContain('Reports (2)');
    expect(html).toContain('>Approve<');
    expect(html).toContain('>Retry<');
    expect(html.match(/>Dismiss</g)).toHaveLength(2);
  });

  it('counts waiting reports separately before the list loads', () => {
    tab.value = 'all';
    const html = renderToStaticMarkup(<RequestsSidebar
      isOpen onClose={() => {}} isAdmin reportsNeedingAction={3}
      requests={[{ id: 1, title: 'F', status: 'failed', content_type: 'ebook', created_at: '2026-11-01', updated_at: '2026-11-01' } as BookRequest]}
      onApprove={noop} onDeny={noop} onRetry={noop} onActivatePrerelease={noop}
      onMoveToPrerelease={noop} onSetStatus={noop} onDelete={noop} onMarkCompleted={noop} onRefresh={noop}
    />);
    expect(html).toContain('Reports (3)');
    expect(html).not.toContain('Needs action (');
  });

  it('gives admins Undo on recently fixed reports in History', () => {
    tab.value = 'history';
    const recent = { ...report('fixed'), updated_at: new Date().toISOString() };
    expect(renderReports(true, [], [recent])).toContain('>Undo<');
    expect(renderReports(true, [], [{ ...recent, updated_at: '2020-01-01 00:00:00' }])).not.toContain('>Undo<');
  });
});

it('opens a linked request on its current tab and highlights it', () => {
  tab.value = 'default';
  expect(render('failed', true, {}, 1)).toContain('aria-current="true"');
  expect(render('failed', true, { series_pack_offer: 'Pack' }, 1)).toContain('aria-current="true"');
  expect(render('fulfilled', true, {}, 1)).toContain('aria-current="true"');
  expect(render('failed', true, {}, 2)).not.toContain('aria-current="true"');
});

it('offers encoded manual catalog searches only on failed admin ebooks without a pack', () => {
  tab.value = 'all';
  const book = { title: 'A & B/#?' };
  const html = render('failed', true, book);
  expect(html).toContain('https://library.memoryoftheworld.org/#/search/titles/A%20%26%20B%2F%23%3F');
  expect(html).toContain('https://randombook.org/search?query=A%20%26%20B%2F%23%3F');
  expect(html).toContain('https://www.gutenberg.org/ebooks/search/?query=A%20%26%20B%2F%23%3F');
  expect(html).toContain('noreferrer');
  expect(render('failed', false, book)).not.toContain('Randombook');
  expect(render('failed', true, { content_type: 'audiobook' })).not.toContain('Randombook');
  expect(render('approved', true)).not.toContain('Randombook');
});
