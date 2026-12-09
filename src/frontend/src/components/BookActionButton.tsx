import { CSSProperties } from 'react';
import { Book } from '../types';
import { useReportContext } from '../contexts/ReportContext';
import { useLibraryMatches } from '../hooks/useLibraryMatches';

type ButtonSize = 'sm' | 'md';

interface BookActionButtonProps {
  book: Book;
  size?: ButtonSize;
  fullWidth?: boolean;
  className?: string;
  style?: CSSProperties;
  showRequestButton?: boolean;
  onRequest?: (book: Book) => void;
}

export function BookActionButton({
  book,
  size,
  fullWidth,
  className,
  style,
  showRequestButton,
  onRequest,
}: BookActionButtonProps) {
  const reports = useReportContext();
  const matches = useLibraryMatches(
    book.title,
    book.author,
    reports?.contentType,
    !!(showRequestButton && onRequest && reports),
  );

  if (!showRequestButton || !onRequest) {
    return null;
  }

  const sizeClasses = size === 'sm' ? 'px-3 py-1.5 text-xs' : 'px-4 py-2 text-sm';

  // In the library: report a problem instead of requesting it again.
  if (reports && matches?.length) {
    return (
      <div className={`flex items-center gap-1 ${fullWidth ? 'w-full' : ''} ${className || ''}`} style={style}>
        <span className={`${sizeClasses} rounded font-medium text-white inline-block`} style={{ backgroundColor: '#6B7280' }}>
          In library
        </span>
        <button
          type="button"
          onClick={() => reports.openReport({
            title: book.title,
            author: book.author,
            contentType: reports.contentType,
            matches,
            provider: book.provider,
            providerId: book.provider_id,
          })}
          className={`${sizeClasses} flex-1 rounded font-medium transition-colors bg-accent-muted text-accent hover:bg-accent-muted-strong`}
        >
          Report a problem
        </button>
      </div>
    );
  }

  return (
    <button
      onClick={() => onRequest(book)}
      className={`${sizeClasses} rounded font-medium text-white transition-colors bg-accent hover:bg-accent-hover ${fullWidth ? 'w-full' : ''} ${className || ''}`}
      style={{
        boxShadow: '0 2px 8px var(--accent-muted-strong)',
        ...style,
      }}
    >
      Request
    </button>
  );
}
