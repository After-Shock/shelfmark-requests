import { useState, useEffect, useCallback, useRef } from 'react';
import { BookRequest, CreateBookRequestResponse, RequestCounts } from '../types';
import {
  createBookRequest,
  getRequests,
  getRequestCounts,
  approveRequest,
  denyRequest,
  retryRequest,
  respondToSeriesPack,
  activatePrereleaseRequest,
  deleteBookRequest,
  moveRequestToPrerelease,
  updateRequestStatus,
} from '../services/api';
import { useSocket } from '../contexts/SocketContext';

interface UseRequestsOptions {
  enabled?: boolean;
}

interface UseRequestsReturn {
  requests: BookRequest[];
  counts: RequestCounts;
  isLoading: boolean;
  submitRequest: (data: Parameters<typeof createBookRequest>[0]) => Promise<CreateBookRequestResponse>;
  handleApprove: (requestId: number) => Promise<void>;
  handleDeny: (requestId: number, adminNote?: string) => Promise<void>;
  handleRetry: (requestId: number) => Promise<void>;
  handleSeriesPack: (requestId: number, accept: boolean) => Promise<void>;
  handleActivatePrerelease: (requestId: number) => Promise<void>;
  handleMoveToPrerelease: (requestId: number, expectedReleaseDate: string) => Promise<void>;
  handleSetStatus: (requestId: number, status: BookRequest['status']) => Promise<void>;
  handleDelete: (requestId: number) => Promise<void>;
  handleMarkCompleted: (requestId: number) => Promise<void>;
  refreshRequests: () => Promise<void>;
}

const EMPTY_COUNTS: RequestCounts = {
  pending: 0,
  prerelease_requested: 0,
  approved: 0,
  denied: 0,
  downloading: 0,
  no_sources_requested: 0,
  fulfilled: 0,
  failed: 0,
  cancelled: 0,
  total: 0,
};

export const useRequests = ({
  enabled = true,
}: UseRequestsOptions = {}): UseRequestsReturn => {
  const { socket, connected } = useSocket();
  const [requests, setRequests] = useState<BookRequest[]>([]);
  const [counts, setCounts] = useState<RequestCounts>(EMPTY_COUNTS);
  const [isLoading, setIsLoading] = useState(false);
  const pollIntervalRef = useRef<NodeJS.Timeout | null>(null);

  // Admin-only tracker offers must never survive logout or a late refresh.
  const session = useRef(0);
  useEffect(() => {
    if (!enabled) {
      session.current++;
      setRequests([]);
      setCounts(EMPTY_COUNTS);
    }
  }, [enabled]);

  const fetchAll = useCallback(async () => {
    if (!enabled) return;
    const started = session.current;
    try {
      const [reqsResult, countsResult] = await Promise.all([
        getRequests(undefined, 1000),
        getRequestCounts(),
      ]);
      if (started !== session.current) return;
      setRequests(reqsResult.requests);
      setCounts(countsResult);
    } catch (err) {
      console.error('Failed to fetch requests:', err);
    }
  }, [enabled]);

  // WebSocket: listen for request_update events
  useEffect(() => {
    if (!enabled || !socket) return;

    const handleRequestUpdate = () => {
      fetchAll();
    };

    socket.on('request_update', handleRequestUpdate);
    return () => {
      socket.off('request_update', handleRequestUpdate);
    };
  }, [socket, enabled, fetchAll]);

  // Polling fallback when WebSocket is unavailable
  useEffect(() => {
    if (!enabled) return;

    if (connected) {
      // WebSocket active - stop polling
      if (pollIntervalRef.current) {
        clearInterval(pollIntervalRef.current);
        pollIntervalRef.current = null;
      }
    } else {
      // No WebSocket - poll every 15s
      if (!pollIntervalRef.current) {
        pollIntervalRef.current = setInterval(fetchAll, 15000);
      }
    }

    return () => {
      if (pollIntervalRef.current) {
        clearInterval(pollIntervalRef.current);
        pollIntervalRef.current = null;
      }
    };
  }, [connected, enabled, fetchAll]);

  // Initial fetch
  useEffect(() => {
    if (enabled) {
      fetchAll();
    }
  }, [enabled, fetchAll]);

  const submitRequest = useCallback(async (data: Parameters<typeof createBookRequest>[0]) => {
    setIsLoading(true);
    try {
      const req = await createBookRequest(data);
      await fetchAll();
      return req;
    } finally {
      setIsLoading(false);
    }
  }, [fetchAll]);

  const handleApprove = useCallback(async (requestId: number) => {
    try {
      // Don't do optimistic update for approve - status changes rapidly (approved->downloading->fulfilled)
      // Let the server and WebSocket handle the updates
      await approveRequest(requestId);
      // Force immediate refresh to show the updated status
      await fetchAll();
    } catch (error) {
      console.error('Failed to approve request:', error);
      throw error;
    }
  }, [fetchAll]);

  const handleDeny = useCallback(async (requestId: number, adminNote?: string) => {
    try {
      // Don't do optimistic update - let server handle it
      await denyRequest(requestId, adminNote);
      // Force immediate refresh to show the updated status
      await fetchAll();
    } catch (error) {
      console.error('Failed to deny request:', error);
      throw error;
    }
  }, [fetchAll]);

  const handleRetry = useCallback(async (requestId: number) => {
    try {
      // Don't do optimistic update for retry - status changes rapidly (approved->downloading->fulfilled)
      // Let the server and WebSocket handle the updates
      await retryRequest(requestId);
      // Force immediate refresh to show the updated status
      await fetchAll();
    } catch (error) {
      console.error('Failed to retry request:', error);
      throw error;
    }
  }, [fetchAll]);

  const handleSeriesPack = useCallback(async (requestId: number, accept: boolean) => {
    try {
      await respondToSeriesPack(requestId, accept);
      await fetchAll();
    } catch (error) {
      console.error('Failed to answer series pack offer:', error);
      throw error;
    }
  }, [fetchAll]);

  const handleDelete = useCallback(async (requestId: number) => {
    // Optimistic update: remove from UI immediately
    const started = session.current;
    const previousRequests = requests;
    const previousCounts = counts;

    // Remove from local state
    setRequests(prev => prev.filter(r => r.id !== requestId));

    // Update counts optimistically
    const deletedRequest = requests.find(r => r.id === requestId);
    if (deletedRequest) {
      setCounts(prev => ({
        ...prev,
        [deletedRequest.status]: Math.max(0, ((prev[deletedRequest.status as keyof RequestCounts] as number | undefined) || 0) - 1),
        total: Math.max(0, prev.total - 1),
      }));
    }

    try {
      // Delete on server in background
      await deleteBookRequest(requestId);
      // Let WebSocket or polling refresh the data naturally
      // No need to await fetchAll() here
    } catch (error) {
      // Rollback on error
      console.error('Failed to delete request:', error);
      if (started === session.current) {
        setRequests(previousRequests);
        setCounts(previousCounts);
      }
      throw error; // Re-throw so caller can handle
    }
  }, [requests, counts]);

  const handleMarkCompleted = useCallback(async (requestId: number) => {
    try {
      await updateRequestStatus(requestId, 'fulfilled');
      await fetchAll();
    } catch (error) {
      console.error('Failed to mark request as completed:', error);
      throw error;
    }
  }, [fetchAll]);

  const handleActivatePrerelease = useCallback(async (requestId: number) => {
    try {
      await activatePrereleaseRequest(requestId);
      await fetchAll();
    } catch (error) {
      console.error('Failed to activate prerelease request:', error);
      throw error;
    }
  }, [fetchAll]);

  const handleMoveToPrerelease = useCallback(async (requestId: number, expectedReleaseDate: string) => {
    try {
      await moveRequestToPrerelease(requestId, expectedReleaseDate);
      await fetchAll();
    } catch (error) {
      console.error('Failed to move request to prerelease:', error);
      throw error;
    }
  }, [fetchAll]);

  const handleSetStatus = useCallback(async (requestId: number, status: BookRequest['status']) => {
    try {
      await updateRequestStatus(requestId, status);
      await fetchAll();
    } catch (error) {
      console.error('Failed to update request status:', error);
      throw error;
    }
  }, [fetchAll]);

  return {
    requests,
    counts,
    isLoading,
    submitRequest,
    handleApprove,
    handleDeny,
    handleRetry,
    handleSeriesPack,
    handleActivatePrerelease,
    handleMoveToPrerelease,
    handleSetStatus,
    handleDelete,
    handleMarkCompleted,
    refreshRequests: fetchAll,
  };
};
