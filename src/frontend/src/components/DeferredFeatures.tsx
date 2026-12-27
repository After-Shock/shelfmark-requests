import { lazy, Suspense, useEffect, useState, type ComponentProps, type FC } from 'react';

// Keep the current page interactive while an optional control loads. An old tab
// can refer to a chunk removed during a deployment, so offer a safe refresh.
function defer<P extends object>(load: () => Promise<FC<P>>) {
  const Feature = lazy<FC<{ value: P }>>(async () => {
    try {
      const Loaded = await load();
      return { default: ({ value }) => <Loaded {...value} /> };
    } catch (error) {
      console.error('Could not load feature', error);
      return { default: RefreshPrompt };
    }
  });

  return function Deferred(props: P) {
    return (
      <Suspense fallback={
        <span role="status" className="fixed top-4 left-1/2 z-[1100] -translate-x-1/2 rounded bg-[var(--bg)] px-3 py-2 shadow">
          Loading…
        </span>
      }>
        <Feature value={props} />
      </Suspense>
    );
  };
}

function RefreshPrompt() {
  return (
    <div role="alert" className="fixed inset-x-0 top-0 z-[1100] bg-[var(--bg)] p-4 text-center">
      Couldn’t load this feature.{' '}
      <button className="underline" onClick={() => window.location.reload()}>Refresh page</button>
    </div>
  );
}

// Keep sidebar state and closing transitions after the first open. Rendering
// either sidebar before then would also fetch covers for invisible rows.
function deferredSidebar<P extends { isOpen: boolean }>(load: () => Promise<FC<P>>) {
  const Sidebar = defer(load);
  return function DeferredSidebar(props: P) {
    const [opened, setOpened] = useState(false);
    useEffect(() => {
      if (props.isOpen) setOpened(true);
    }, [props.isOpen]);
    return props.isOpen || opened ? <Sidebar {...props} /> : null;
  };
}

export const DownloadsSidebar = deferredSidebar(async () => (await import('./DownloadsSidebar')).DownloadsSidebar);
export const RequestsSidebar = deferredSidebar(async () => (await import('./RequestsSidebar')).RequestsSidebar);
export const AdvancedFilters = defer(async () => (await import('./AdvancedFilters')).AdvancedFilters);
export const ResultsSection = defer(async () => (await import('./ResultsSection')).ResultsSection);
export const DetailsModal = defer(async () => (await import('./DetailsModal')).DetailsModal);
export const ManualRequestModal = defer(async () => (await import('./ManualRequestModal')).ManualRequestModal);
export const ReportProblemModal = defer(async () => (await import('./ReportProblemModal')).ReportProblemModal);
export const AccountModal = defer(async () => (await import('./AccountModal')).AccountModal);
export const SettingsModal = defer(async () => (await import('./settings/SettingsModal')).SettingsModal);
export const ConfigSetupBanner = defer(async () => (await import('./ConfigSetupBanner')).ConfigSetupBanner);
export const LoginPage = defer(async () => (await import('../pages/LoginPage')).LoginPage);
export const SetupPage = defer(async () => (await import('../pages/SetupPage')).SetupPage);
export const RegisterPage = defer(async () => (await import('../pages/RegisterPage')).RegisterPage);
export const ResetPasswordPage = defer(async () => (await import('../pages/ResetPasswordPage')).ResetPasswordPage);

const Palette = defer(async () => (await import('./CommandPalette')).CommandPalette);

export function CommandPalette(props: ComponentProps<typeof Palette>) {
  const { open, onOpenChange } = props;
  // The keyboard shortcut must work even before the dialog code has loaded.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() === 'k' && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        onOpenChange(!open);
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [open, onOpenChange]);

  return open ? <Palette {...props} /> : null;
}
