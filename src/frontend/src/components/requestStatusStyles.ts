import type { RequestStatus } from '../types';
import { theme } from '../theme';

export const STATUS_STYLES: Record<RequestStatus, { bg: string; text: string; label: string; customStyle?: React.CSSProperties }> = {
  pending: { bg: 'bg-amber-500/20', text: 'text-amber-700 dark:text-amber-300', label: 'Pending' },
  prerelease_requested: {
    bg: '',
    text: '',
    label: 'Pre-release',
    customStyle: {
      backgroundColor: 'rgba(245, 158, 11, 0.2)',
      color: '#d97706'
    }
  },
  approved: {
    bg: '',
    text: '',
    label: 'Approved',
    customStyle: {
      backgroundColor: 'var(--accent-muted)',
      color: theme.primary.turquoise
    }
  },
  denied: { bg: 'bg-red-500/20', text: 'text-red-700 dark:text-red-300', label: 'Denied' },
  downloading: { bg: 'bg-indigo-500/20', text: 'text-indigo-700 dark:text-indigo-300', label: 'Downloading' },
  no_sources_requested: {
    bg: '',
    text: '',
    label: 'Requested',
    customStyle: {
      backgroundColor: 'rgba(249, 115, 22, 0.2)',
      color: '#ea580c'
    }
  },
  fulfilled: { bg: 'bg-green-500/20', text: 'text-green-700 dark:text-green-300', label: 'Fulfilled' },
  // What users see; admins get FAILED_ADMIN_STYLE.
  failed: { bg: 'bg-amber-500/20', text: 'text-amber-700 dark:text-amber-300', label: 'Needs review' },
  cancelled: { bg: 'bg-gray-500/20', text: 'text-gray-700 dark:text-gray-300', label: 'Cancelled' },
};
