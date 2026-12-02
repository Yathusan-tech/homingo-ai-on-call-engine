import { act, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { initMock, setOptionMock, resizeMock, disposeMock } = vi.hoisted(() => ({
  initMock: vi.fn(),
  setOptionMock: vi.fn(),
  resizeMock: vi.fn(),
  disposeMock: vi.fn(),
}));

vi.mock('echarts', () => ({
  init: initMock,
}));

import { EChart } from '../components/EChart';

describe('EChart ResizeObserver lifecycle', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    initMock.mockReturnValue({
      setOption: setOptionMock,
      resize: resizeMock,
      dispose: disposeMock,
    });
  });

  it('defers initialization when container is 0x0, initializes once measurable, resizes without duplicating, and cleans up on unmount', () => {
    let resizeCallback: ResizeObserverCallback | null = null;
    const observeSpy = vi.fn();
    const disconnectSpy = vi.fn();
    const originalResizeObserver = globalThis.ResizeObserver;

    class MockResizeObserver {
      constructor(cb: ResizeObserverCallback) {
        resizeCallback = cb;
      }
      observe = observeSpy;
      unobserve = vi.fn();
      disconnect = disconnectSpy;
    }

    globalThis.ResizeObserver = MockResizeObserver as unknown as typeof ResizeObserver;

    try {
      const { unmount } = render(
        <EChart option={{ series: [] }} ariaLabel="Deferred init chart" />,
      );
      const chartEl = screen.getByRole('img', { name: 'Deferred init chart' });

      // Container is initially 0x0 in jsdom -> no premature ECharts initialization
      expect(initMock).not.toHaveBeenCalled();
      expect(observeSpy).toHaveBeenCalledWith(chartEl);

      // Layout becomes measurable
      Object.defineProperty(chartEl, 'clientWidth', { configurable: true, value: 420 });
      Object.defineProperty(chartEl, 'clientHeight', { configurable: true, value: 220 });

      act(() => {
        resizeCallback?.([], {} as ResizeObserver);
      });

      expect(initMock).toHaveBeenCalledTimes(1);
      expect(setOptionMock).toHaveBeenCalledTimes(1);

      // Subsequent resize calls resize() on the existing instance without recreating it
      act(() => {
        resizeCallback?.([], {} as ResizeObserver);
      });

      expect(initMock).toHaveBeenCalledTimes(1);
      expect(resizeMock).toHaveBeenCalledTimes(1);

      // Clean teardown on unmount
      unmount();
      expect(disconnectSpy).toHaveBeenCalledTimes(1);
      expect(disposeMock).toHaveBeenCalledTimes(1);
    } finally {
      globalThis.ResizeObserver = originalResizeObserver;
    }
  });
});
