import { useEffect, useState, type ReactNode } from 'react';

function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined' || !window.matchMedia) return false;
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

/**
 * BlurText: Subtle, restrained page-title reveal.
 */
export function BlurText({
  text,
  className = '',
}: {
  text: string;
  className?: string;
}) {
  const [visible, setVisible] = useState(() => prefersReducedMotion());

  useEffect(() => {
    if (prefersReducedMotion()) {
      setVisible(true);
      return;
    }
    setVisible(false);
    const id = requestAnimationFrame(() => setVisible(true));
    return () => cancelAnimationFrame(id);
  }, [text]);

  return (
    <span
      className={`inline-block transition-all duration-300 ease-out ${
        visible ? 'opacity-100 blur-0 translate-y-0' : 'opacity-0 blur-[2px] translate-y-0.5'
      } ${className}`}
    >
      {text}
    </span>
  );
}

/**
 * CountUp: Animates numeric KPI values on initial display or value change.
 */
export function CountUp({
  value,
  suffix = '',
  decimals = 0,
  className = '',
}: {
  value: number;
  suffix?: string;
  decimals?: number;
  className?: string;
}) {
  const [display, setDisplay] = useState<number>(value);

  useEffect(() => {
    if (prefersReducedMotion()) {
      setDisplay(value);
      return;
    }

    const start = display;
    const diff = value - start;
    if (diff === 0) return;

    const duration = 350;
    const startTime = performance.now();
    let rafId = 0;

    const step = (now: number) => {
      const elapsed = Math.min((now - startTime) / duration, 1);
      const eased = 1 - Math.pow(1 - elapsed, 3);
      setDisplay(start + diff * eased);
      if (elapsed < 1) {
        rafId = requestAnimationFrame(step);
      }
    };

    rafId = requestAnimationFrame(step);
    return () => cancelAnimationFrame(rafId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);

  const formatted =
    decimals > 0 ? display.toFixed(decimals) : Math.round(display).toString();

  return (
    <span className={`tabular-nums ${className}`}>
      {formatted}
      {suffix}
    </span>
  );
}

/**
 * AnimatedContent: Restrained section / evidence-panel entrance.
 */
export function AnimatedContent({
  children,
  className = '',
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={`transition-opacity duration-200 ease-out ${className}`}>
      {children}
    </div>
  );
}

/**
 * AnimatedList: Clean vertical list container for recent incidents and review history.
 */
export function AnimatedList({
  children,
  className = '',
}: {
  children: ReactNode;
  className?: string;
}) {
  return <div className={`space-y-2 ${className}`}>{children}</div>;
}

/**
 * OrbitMark: TrinetraAI three-aperture geometric mark (Observe / Investigate / Decide).
 */
export function OrbitMark({ className = 'w-7 h-7' }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 32 32"
      fill="none"
      aria-hidden="true"
      className={className}
    >
      <rect
        x="1"
        y="1"
        width="30"
        height="30"
        rx="4"
        className="fill-espresso stroke-muted-olive/60"
        strokeWidth="1.2"
      />
      <circle cx="16" cy="10" r="2.75" className="fill-muted-olive" />
      <circle cx="10.5" cy="20.5" r="2.75" className="fill-porcelain" />
      <circle cx="21.5" cy="20.5" r="2.75" className="fill-porcelain/70" />
    </svg>
  );
}
