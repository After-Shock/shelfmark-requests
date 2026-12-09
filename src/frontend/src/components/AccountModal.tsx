import { FormEvent, useEffect, useRef, useState } from 'react';
import {
  addLibraryAccount,
  changePassword,
  getLibraryAccounts,
  LibraryAccounts,
  LibraryService,
} from '../services/api';
import { Dialog, ModalRoot, ignoreToastClicks, focusDialog } from './shared/ModalRoot';
import { theme } from '../theme';

interface AccountModalProps {
  isOpen: boolean;
  onClose: () => void;
  onShowToast: (message: string, type: 'success' | 'error' | 'info') => void;
}

const LIBRARY_LABELS: [LibraryService, string][] = [
  ['audiobookshelf', 'Audiobooks'],
  ['calibre_web', 'Ebooks'],
];

export const AccountModal = ({ isOpen, onClose, onShowToast }: AccountModalProps) => {
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [libraryAccounts, setLibraryAccounts] = useState<LibraryAccounts | null>(null);
  const [addingService, setAddingService] = useState<LibraryService | null>(null);
  const [libraryPassword, setLibraryPassword] = useState('');
  const [appPassword, setAppPassword] = useState('');
  const [isAddingLibrary, setIsAddingLibrary] = useState(false);
  const [addedNotice, setAddedNotice] = useState<
    { label: string; linked: boolean; appUrl?: string | null; username?: string } | null
  >(null);

  useEffect(() => {
    if (!isOpen) return;
    getLibraryAccounts().then(setLibraryAccounts).catch(() => setLibraryAccounts(null));
  }, [isOpen]);

  const isLinking = Boolean(addingService && libraryAccounts?.[addingService].has_account);
  const addingLabel = LIBRARY_LABELS.find(([k]) => k === addingService)?.[1];
  const cancelLibrary = () => {
    setAddingService(null);
    setLibraryPassword('');
    setAppPassword('');
  };

  const handleAddLibrary = async (e: FormEvent) => {
    e.preventDefault();
    if (!addingService) return;
    setIsAddingLibrary(true);
    try {
      const result = await addLibraryAccount({
        service: addingService,
        password: libraryPassword,
        ...(isLinking ? { app_password: appPassword } : {}),
      });
      onShowToast(result.message, 'success');
      setAddedNotice({ label: addingLabel ?? '', linked: isLinking, appUrl: result.app_url, username: result.username });
      setLibraryAccounts((prev) =>
        prev ? { ...prev, [addingService]: { ...prev[addingService], has_account: true, linked: true } } : prev,
      );
      setAddingService(null);
      setLibraryPassword('');
      setAppPassword('');
    } catch (err) {
      onShowToast(err instanceof Error ? err.message : 'Could not create the account', 'error');
    } finally {
      setIsAddingLibrary(false);
    }
  };

  const addFormRef = useRef<HTMLFormElement>(null);
  useEffect(() => {
    // On phones the form opens below the fold; bring it into view.
    if (addingService) addFormRef.current?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, [addingService]);

  const linkedApps = libraryAccounts
    ? (['calibre_web', 'audiobookshelf'] as LibraryService[])
        .filter((s) => libraryAccounts[s]?.linked)
        .map((s) => (s === 'calibre_web' ? 'Ebooks' : 'Audiobooks'))
    : [];

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();

    if (!currentPassword) {
      onShowToast('Current password is required', 'error');
      return;
    }

    if (newPassword.length < 4) {
      onShowToast('New password must be at least 4 characters', 'error');
      return;
    }

    if (newPassword !== confirmPassword) {
      onShowToast('New passwords do not match', 'error');
      return;
    }

    setIsLoading(true);
    try {
      const result = await changePassword({
        current_password: currentPassword,
        new_password: newPassword,
      });
      onShowToast(
        (linkedApps.length > 0
          ? `Password changed here and on ${linkedApps.join(' and ')}.`
          : 'Password changed.') + result.message,
        result.message ? 'info' : 'success',
      );
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      onClose();
    } catch (err) {
      onShowToast(err instanceof Error ? err.message : 'Failed to change password', 'error');
    } finally {
      setIsLoading(false);
    }
  };

  const handleClose = () => {
    setAddedNotice(null);
    setCurrentPassword('');
    setNewPassword('');
    setConfirmPassword('');
    cancelLibrary();
    onClose();
  };

  if (!isOpen) return null;

  return (
    <ModalRoot onClose={handleClose}>
    <Dialog.Overlay
      className="fixed inset-0 z-50 flex items-center justify-center p-4 animate-fade-in"
      style={{ backgroundColor: 'rgba(0, 0, 0, 0.5)' }}
    >
      <Dialog.Content
        aria-describedby={undefined} onOpenAutoFocus={focusDialog}
        onPointerDownOutside={ignoreToastClicks}
        className="relative rounded-lg shadow-2xl max-w-md w-full border settings-modal-enter"
        style={{
          backgroundColor: 'var(--bg)',
          borderColor: 'var(--border-muted)',
          maxHeight: '90vh',
          overflow: 'auto',
        }}
      >
        {/* Header */}
        <div
          className="flex items-center justify-between px-6 py-4 border-b"
          style={{ borderColor: 'var(--border-muted)' }}
        >
          <Dialog.Title className="text-xl font-semibold">Account Settings</Dialog.Title>
          <button
            type="button"
            onClick={handleClose}
            aria-label="Close"
            className="p-1 hover:opacity-70 transition-opacity"
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        {/* Content */}
        <div className="px-6 py-6">
          {libraryAccounts && LIBRARY_LABELS.some(([key]) => libraryAccounts[key].offered || libraryAccounts[key].unavailable) && (
            <div className="mb-6 pb-6 border-b" style={{ borderColor: 'var(--border-muted)' }}>
              <h3 className="text-lg font-medium mb-1">Library Access</h3>
              <p className="text-sm opacity-70 mb-4">
                Linked apps use your password from this site. Changing or resetting it here updates them too.
              </p>
              {LIBRARY_LABELS.filter(([key]) => libraryAccounts[key].offered || libraryAccounts[key].unavailable).map(([key, label]) => (
                <div key={key} className="flex items-center justify-between gap-3 py-2">
                  <div>
                    <div className="font-medium">{label}</div>
                    {!libraryAccounts[key].linked && (
                      <div className="text-xs opacity-70">
                        {libraryAccounts[key].unavailable
                          ? "Couldn't check right now. Try again later."
                          : libraryAccounts[key].has_account
                            ? 'Not linked yet'
                            : 'No account yet'}
                      </div>
                    )}
                    {key === 'audiobookshelf' && libraryAccounts[key].linked && libraryAccounts[key].app_url && (
                      <div className="text-xs opacity-70">
                        Server address for apps like Prologue:{' '}
                        <span className="font-medium select-all break-all">{libraryAccounts[key].app_url}</span>{' '}
                        <button
                          type="button"
                          onClick={() =>
                            // clipboard is undefined over plain http; the .catch covers that too.
                            Promise.resolve()
                              .then(() => navigator.clipboard.writeText(libraryAccounts[key].app_url ?? ''))
                              .then(() => onShowToast('Server address copied', 'success'))
                              .catch(() => onShowToast("Couldn't copy. Tap the address to select it.", 'error'))
                          }
                          className="underline font-medium"
                          style={{ color: theme.primary.turquoise }}
                        >
                          Copy
                        </button>
                      </div>
                    )}
                    {key === 'calibre_web' && libraryAccounts[key].linked && libraryAccounts[key].kindle_sender && (
                      <div className="text-xs opacity-70 mt-1">
                        To send books to your Kindle, open Amazon's{' '}
                        <a href="https://www.amazon.com/mycd" target="_blank" rel="noreferrer" className="underline">
                          Manage Your Content and Devices
                        </a>{' '}
                        → Preferences → Personal Document Settings and add{' '}
                        <span className="font-medium select-all break-all">{libraryAccounts[key].kindle_sender}</span> to
                        the Approved Personal Document E-mail List. Then enter your Kindle's email address in your
                        Ebooks profile.
                      </div>
                    )}
                  </div>
                  {libraryAccounts[key].unavailable ? null : libraryAccounts[key].linked ? (
                    <span className="px-2.5 py-1 rounded-lg text-sm font-semibold bg-green-500/20 text-green-700 dark:text-green-300">
                      &#10003; Linked
                    </span>
                  ) : (
                    <button
                      type="button"
                      onClick={() => {
                        setAddedNotice(null);
                        setAddingService(key);
                      }}
                      disabled={isAddingLibrary}
                      className="px-3 py-1.5 rounded-lg text-sm font-medium text-white disabled:opacity-50"
                      style={{ backgroundColor: theme.button.secondary }}
                    >
                      {libraryAccounts[key].has_account ? `Link ${label}` : `Add ${label}`}
                    </button>
                  )}
                </div>
              ))}
              {addedNotice && (
                <div
                  role="status"
                  className="mt-3 p-3 rounded-lg text-sm border"
                  style={{ borderColor: theme.primary.turquoise, backgroundColor: 'rgba(20, 184, 166, 0.1)' }}
                >
                  <p className="font-medium mb-1">
                    {addedNotice.linked
                      ? `✓ Your ${addedNotice.label} account is linked`
                      : `🎉 You're signed up for ${addedNotice.label}!`}
                  </p>
                  <p className="opacity-80">
                    {addedNotice.linked ? 'It now uses your password from this site. ' : ''}
                    Sign in
                    {addedNotice.appUrl ? (
                      <>
                        {' at '}
                        <a href={addedNotice.appUrl} target="_blank" rel="noreferrer" className="font-medium underline" style={{ color: theme.primary.turquoise }}>
                          {addedNotice.appUrl.replace(/^https?:\/\//, '')}
                        </a>
                      </>
                    ) : (
                      ` to ${addedNotice.label}`
                    )}
                    {' with username '}
                    <span className="font-medium">{addedNotice.username}</span> and your password from this site.
                  </p>
                </div>
              )}
              {addingService && (
                <form
                  onSubmit={handleAddLibrary}
                  className="mt-3"
                  ref={addFormRef}
                >
                  {isLinking && (
                    <>
                      <label htmlFor="app-password" className="block text-sm font-medium mb-2">
                        Your current {addingLabel} password
                      </label>
                      <input
                        type="password"
                        id="app-password"
                        autoFocus
                        value={appPassword}
                        onChange={(e) => setAppPassword(e.target.value)}
                        disabled={isAddingLibrary}
                        className="w-full px-4 py-2.5 rounded-lg border focus:outline-none focus:ring-2 disabled:opacity-50 mb-3"
                        style={{
                          backgroundColor: 'var(--input-background, var(--bg-soft))',
                          borderColor: 'var(--border-muted)',
                          color: 'var(--text-color)',
                          '--tw-ring-color': theme.primary.turquoise,
                        } as React.CSSProperties}
                        autoComplete="off"
                        required
                      />
                    </>
                  )}
                  <label htmlFor="library-password" className="block text-sm font-medium mb-2">
                    {isLinking
                      ? `Your password on this site (${addingLabel} will switch to it)`
                      : `Confirm your password to create your ${addingLabel} account`}
                  </label>
                  <input
                    type="password"
                    id="library-password"
                    autoFocus={!isLinking}
                    value={libraryPassword}
                    onChange={(e) => setLibraryPassword(e.target.value)}
                    disabled={isAddingLibrary}
                    className="w-full px-4 py-2.5 rounded-lg border focus:outline-none focus:ring-2 disabled:opacity-50 mb-3"
                    style={{
                      backgroundColor: 'var(--input-background, var(--bg-soft))',
                      borderColor: 'var(--border-muted)',
                      color: 'var(--text-color)',
                      '--tw-ring-color': theme.primary.turquoise,
                    } as React.CSSProperties}
                    autoComplete="current-password"
                    required
                  />
                  <div className="flex gap-3">
                    <button
                      type="button"
                      onClick={cancelLibrary}
                      disabled={isAddingLibrary}
                      className="flex-1 px-4 py-2 rounded-lg font-medium disabled:opacity-50"
                      style={{ backgroundColor: 'var(--bg-soft)', color: 'var(--text-color)' }}
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      disabled={isAddingLibrary}
                      className="flex-1 px-4 py-2 rounded-lg font-medium text-white disabled:opacity-50"
                      style={{ backgroundColor: theme.button.secondary }}
                    >
                      {isAddingLibrary ? 'Working...' : isLinking ? 'Link Account' : 'Create Account'}
                    </button>
                  </div>
                </form>
              )}
            </div>
          )}

          <h3 className="text-lg font-medium mb-1">Set Password</h3>
          <p className="text-sm opacity-70 mb-4">
            {linkedApps.length > 0
              ? `This also changes your password on your linked ${linkedApps.join(' and ')} account${linkedApps.length > 1 ? 's' : ''}.`
              : 'This changes your password on this site. It also applies to any Ebooks or Audiobooks accounts you link later.'}
          </p>
          <form onSubmit={handleSubmit}>
            <div className="mb-4">
              <label htmlFor="current-password" className="block text-sm font-medium mb-2">
                Current Password
              </label>
              <input
                type="password"
                id="current-password"
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                disabled={isLoading}
                placeholder="Enter current password"
                className="w-full px-4 py-2.5 rounded-lg border focus:outline-none focus:ring-2 disabled:opacity-50 transition-colors"
                style={{
                  backgroundColor: 'var(--input-background, var(--bg-soft))',
                  borderColor: 'var(--border-muted)',
                  color: 'var(--text-color)',
                  '--tw-ring-color': theme.primary.turquoise,
                } as React.CSSProperties}
                autoComplete="current-password"
                required
              />
            </div>

            <div className="mb-4">
              <label htmlFor="new-password" className="block text-sm font-medium mb-2">
                New Password
              </label>
              <input
                type="password"
                id="new-password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                disabled={isLoading}
                placeholder="Enter new password"
                className="w-full px-4 py-2.5 rounded-lg border focus:outline-none focus:ring-2 disabled:opacity-50 transition-colors"
                style={{
                  backgroundColor: 'var(--input-background, var(--bg-soft))',
                  borderColor: 'var(--border-muted)',
                  color: 'var(--text-color)',
                  '--tw-ring-color': theme.primary.turquoise,
                } as React.CSSProperties}
                autoComplete="new-password"
                required
              />
            </div>

            <div className="mb-6">
              <label htmlFor="confirm-new-password" className="block text-sm font-medium mb-2">
                Confirm Password
              </label>
              <input
                type="password"
                id="confirm-new-password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                disabled={isLoading}
                placeholder="Confirm new password"
                className="w-full px-4 py-2.5 rounded-lg border focus:outline-none focus:ring-2 disabled:opacity-50 transition-colors"
                style={{
                  backgroundColor: 'var(--input-background, var(--bg-soft))',
                  borderColor: 'var(--border-muted)',
                  color: 'var(--text-color)',
                  '--tw-ring-color': theme.primary.turquoise,
                } as React.CSSProperties}
                autoComplete="new-password"
                required
              />
            </div>

            <div className="flex gap-3">
              <button
                type="button"
                onClick={handleClose}
                disabled={isLoading}
                className="flex-1 px-4 py-2.5 rounded-lg font-medium transition-colors disabled:opacity-50"
                style={{
                  backgroundColor: 'var(--bg-soft)',
                  color: 'var(--text-color)',
                }}
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={isLoading}
                className="flex-1 px-4 py-2.5 rounded-lg font-medium text-white transition-colors disabled:opacity-50 bg-accent enabled:hover:bg-accent-hover"
              >
                {isLoading ? 'Changing...' : 'Change Password'}
              </button>
            </div>
          </form>
        </div>
      </Dialog.Content>
    </Dialog.Overlay>
    </ModalRoot>
  );
};
