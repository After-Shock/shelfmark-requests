import { useState } from 'react';
import { toast } from 'sonner';
import { downloadMamTorrent } from '../services/api';
import type { MamReviewData } from '../types';

export function MamReview({ requestId, review, onRefresh }: {
  requestId: number;
  review: MamReviewData;
  onRefresh: () => Promise<void>;
}) {
  const [selected, setSelected] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const hit = review.hits.find(item => item.id === selected);

  async function approve() {
    if (!hit || !confirmed || busy) return;
    setBusy(true);
    try {
      await downloadMamTorrent(requestId, hit.id);
      const saved = 'Open in your approved client. After importing a copy, mark the request completed in Active. Keep seeding until MyAnonamouse confirms the requirement is met.';
      setMessage(saved);
      toast.success(saved);
    } catch (error) {
      const warning = error instanceof Error ? error.message : 'Check your account before trying again.';
      setMessage(warning);
      toast.error(warning);
    } finally {
      setBusy(false);
      // Even timeouts can consume the offer. Refresh only the local request list.
      void onRefresh();
    }
  }

  if (message || !review.hits.length) {
    return <p className="mt-2 text-xs" role="status">MyAnonamouse · {message || review.error || 'No matches'}</p>;
  }

  return (
    <details className="my-2 text-xs">
      <summary className="cursor-pointer font-semibold">MyAnonamouse · Review matches ({review.hits.length})</summary>
      <div className="mt-2 max-h-52 overflow-y-auto space-y-1">
        {review.hits.map(item => (
          <label key={item.id} className="flex items-start gap-2 rounded border p-2 cursor-pointer"
            style={{ borderColor: selected === item.id ? 'var(--accent)' : 'var(--border-muted)' }}>
            <input type="radio" className="mt-1" name={`mam-${requestId}`} checked={selected === item.id}
              onChange={() => { setSelected(item.id); setConfirmed(false); }} disabled={busy} />
            <span className="min-w-0 break-words">
              <strong>{item.title}</strong> {item.author}
              <span className="block opacity-80">
                {[item.formats, item.language, item.size && `${(item.size / 1048576).toFixed(1)} MiB`,
                  `${item.seeders} seeders`, item.vip && 'VIP', item.free && 'Freeleech'].filter(Boolean).join(' · ')}
              </span>
            </span>
          </label>
        ))}
      </div>
      {hit && (
        <div className="mt-2 space-y-2">
          <p>Check your ratio and available slots. Use an approved client with automatic stopping and
            removal disabled. Shelfmark saves the .torrent file and cannot verify seed time.</p>
          <label className="flex items-start gap-2">
            <input type="checkbox" className="mt-1" checked={confirmed} disabled={busy}
              onChange={event => setConfirmed(event.target.checked)} />
            <span>I’ll download every file and seed for at least <strong>72 hours</strong> within 30 days
              after completion, until MyAnonamouse confirms the requirement is met.</span>
          </label>
          <button type="button" onClick={approve} disabled={busy || !confirmed}
            className="px-2 py-1 font-medium rounded-lg bg-blue-500/20 text-blue-800 dark:text-blue-200 disabled:opacity-50">
            {busy ? 'Saving…' : 'Approve and save .torrent'}
          </button>
        </div>
      )}
    </details>
  );
}
