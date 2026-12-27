import { useEffect, useState } from 'react';

interface BookThumbnailProps {
  src?: string;
  title?: string;
  /** When true, only allow http(s) URLs (default false allows local /api/covers/... URLs too). */
  requireHttp?: boolean;
}

const isValidSrc = (src: string | undefined, requireHttp: boolean): boolean => {
  if (!src) return false;
  if (requireHttp) {
    return src.startsWith('http://') || src.startsWith('https://');
  }
  return true;
};

export const BookThumbnail = ({ src, title, requireHttp = false }: BookThumbnailProps) => {
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    setFailed(false);
  }, [src]);

  if (failed || !isValidSrc(src, requireHttp)) {
    return (
      <div
        className="w-16 h-24 rounded-tl bg-gray-200 dark:bg-gray-700 flex items-center justify-center text-[8px] font-medium text-gray-500 dark:text-gray-400"
        style={{ aspectRatio: '2/3' }}
      >
        No Cover
      </div>
    );
  }

  return (
    <img
      src={src}
      loading="lazy"
      alt={title || 'Book cover'}
      className="w-16 h-24 object-cover rounded-tl shadow-sm"
      style={{ aspectRatio: '2/3' }}
      onError={() => setFailed(true)}
    />
  );
};
