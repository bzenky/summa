const INTERVAL_MS = 2000;

export interface Poller {
  refresh: () => Promise<void>;
  stop: () => void;
}

/**
 * Loads once, then reloads every 2 s for as long as `isActive` says the
 * loaded data is still changing. Call `refresh` after an action that may
 * start new work.
 */
export function startPolling<T>(
  load: () => Promise<T>,
  isActive: (data: T) => boolean,
  onData: (data: T) => void,
  onError: (error: unknown) => void,
): Poller {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let stopped = false;

  async function refresh() {
    clearTimeout(timer);
    try {
      const data = await load();
      if (stopped) return;
      onData(data);
      if (isActive(data)) timer = setTimeout(refresh, INTERVAL_MS);
    } catch (error) {
      if (stopped) return;
      onError(error);
      timer = setTimeout(refresh, INTERVAL_MS);
    }
  }

  void refresh();
  return {
    refresh,
    stop() {
      stopped = true;
      clearTimeout(timer);
    },
  };
}

export const isActiveStatus = (status: string) => status === 'queued' || status === 'running';
