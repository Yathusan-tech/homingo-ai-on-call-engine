import { useEffect, useRef } from 'react';
import * as echarts from 'echarts';
import type { EChartsOption } from 'echarts';
import { useTheme } from '../context/ThemeContext';

interface EChartProps {
  option: EChartsOption;
  className?: string;
  height?: number | string;
  ariaLabel?: string;
}

export function EChart({
  option,
  className = '',
  height = 240,
  ariaLabel = 'Operational telemetry chart',
}: EChartProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);
  const optionRef = useRef<EChartsOption>(option);
  const { theme } = useTheme();

  optionRef.current = option;

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const initOrResize = () => {
      if (el.clientWidth === 0 || el.clientHeight === 0) {
        return;
      }
      if (!chartRef.current) {
        const instance = echarts.init(el, undefined, { renderer: 'canvas' });
        chartRef.current = instance;
        instance.setOption(optionRef.current, { notMerge: true });
      } else {
        chartRef.current.resize();
      }
    };

    initOrResize();

    let observer: ResizeObserver | undefined;
    if (typeof ResizeObserver !== 'undefined') {
      observer = new ResizeObserver(() => {
        initOrResize();
      });
      observer.observe(el);
    }

    return () => {
      observer?.disconnect();
      if (chartRef.current) {
        chartRef.current.dispose();
        chartRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    const instance = chartRef.current;
    if (!instance) return;
    instance.setOption(option, { notMerge: true });
  }, [option, theme]);

  return (
    <div
      ref={containerRef}
      role="img"
      aria-label={ariaLabel}
      className={className}
      style={{ width: '100%', height }}
    />
  );
}
