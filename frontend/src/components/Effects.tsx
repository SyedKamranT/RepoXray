"use client";

import {
  useEffect,
  useRef,
  useSyncExternalStore,
  type PointerEvent,
} from "react";

let paused = false;
const listeners = new Set<() => void>();
function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
export function usePaused() {
  return useSyncExternalStore(
    subscribe,
    () => paused,
    () => false,
  );
}
export function setPaused(value: boolean) {
  paused = value;
  listeners.forEach((listener) => listener());
}

// Lightweight adaptations of React Bits' BlurText, SpotlightCard and Threads.
// See THIRD_PARTY.md. Keep the heading readable even before hydration.
export function BlurText({ text }: { text: string }) {
  return (
    <h1 aria-label={text}>
      {Array.from(text).map((letter, i) => (
        <span
          key={i}
          aria-hidden="true"
          style={{ animationDelay: `${i * 36}ms` }}
        >
          {letter}
        </span>
      ))}
    </h1>
  );
}

export function spotlight(e: PointerEvent<HTMLElement>) {
  if (
    e.pointerType === "touch" ||
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  )
    return;
  const node = e.currentTarget,
    rect = node.getBoundingClientRect();
  node.style.setProperty("--light-x", `${e.clientX - rect.left}px`);
  node.style.setProperty("--light-y", `${e.clientY - rect.top}px`);
}

// Render two tapered thread bundles with Canvas2D so the effect also works
// without WebGL. Curve displacement falls off with distance from the pointer.
export function Threads() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current!,
      ctx = canvas.getContext("2d");
    if (!ctx) return;
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    let width = 0,
      height = 0,
      frame = 0,
      last = 0,
      time = 0,
      visible = true;
    let x = -500,
      y = 0,
      tx = x,
      ty = y,
      inside = false,
      presence = 0;
    const paint = () => {
      ctx.clearRect(0, 0, width, height);
      const span = Math.min(width * 0.475, 1000),
        mobile = width < 720;
      const lines = mobile ? 32 : 64;
      for (const right of [false, true]) {
        ctx.save();
        if (right) {
          ctx.translate(width, 0);
          ctx.scale(-1, 1);
        }
        const px = right ? width - x : x;
        const beam = ctx.createLinearGradient(0, 0, span, 0);
        beam.addColorStop(0, right ? "#6d96ff" : "#28caff");
        beam.addColorStop(0.21, right ? "#45ceff" : "#26eac5");
        beam.addColorStop(0.49, "#5cffd3");
        beam.addColorStop(0.74, "#3bffd972");
        beam.addColorStop(1, "#24e6bc00");
        ctx.strokeStyle = beam;
        ctx.fillStyle = beam;
        const t = time + (right ? 1.7 : 0);
        for (let i = 0; i < lines; i++) {
          const v = i / lines,
            f = v - 0.5;
          const pulse = Math.sin(t * 0.9 + v * 6);
          const point = (u: number) => {
            const sx = u * span;
            const wave = Math.sin(u * 7.8 + f * 1.85 + t * 0.36 + 0.5);
            const lift = right ? -0.8 : 1;
            let sy =
              height *
              (0.46 +
                lift *
                  (0.17 * wave +
                    0.16 * f +
                    0.08 * Math.sin(12 * u - 3 * f + t * 0.52)) +
                0.035 * pulse);
            const dist = ((sx - px) ** 2 + (sy - y) ** 2) / 13000;
            if (presence > 0.01 && dist < 6)
              sy += (sy - y) * Math.exp(-dist) * presence * 0.86;
            return [sx, sy] as const;
          };
          ctx.beginPath();
          const count = mobile ? 48 : 110;
          for (let j = 0; j <= count; j++) {
            const [sx, sy] = point(j / count);
            ctx.lineTo(sx, sy);
          }
          ctx.globalAlpha =
            (0.13 + 0.37 * (1 - v) ** 2 + 0.1 * pulse) *
            (i % 9 === 0 ? 1.45 : 1);
          ctx.lineWidth = i % 9 === 0 ? 1.18 : 0.72;
          ctx.stroke();
          if (i % 4 === 0) {
            const u = (i * 0.618 + time * (0.035 + 0.002 * i)) % 1;
            const [sx, sy] = point(u);
            ctx.globalAlpha = 0.87;
            ctx.beginPath();
            ctx.arc(sx, sy, 1.45, 0, Math.PI * 2);
            ctx.fill();
          }
        }
        ctx.restore();
      }
    };
    function tick(now: number) {
      frame = 0;
      if (!visible || document.hidden || motion.matches || paused) return;
      if (now - last >= 1000 / 40) {
        const dt = last ? Math.min(0.08, (now - last) / 1000) : 0;
        last = now;
        time += dt * 0.53;
        const ease = 1 - Math.exp(-dt * 9);
        x += (tx - x) * ease;
        y += (ty - y) * ease;
        presence += ((inside ? 1 : 0) - presence) * ease;
        paint();
      }
      frame = requestAnimationFrame(tick);
    }
    function sync() {
      cancelAnimationFrame(frame);
      last = 0;
      if (motion.matches) {
        presence = 0;
        paint();
      } else if (visible && !document.hidden && !paused)
        frame = requestAnimationFrame(tick);
    }
    function move(e: globalThis.PointerEvent) {
      if (!visible || paused || motion.matches || e.pointerType === "touch")
        return;
      const rect = canvas.getBoundingClientRect();
      tx = e.clientX - rect.left;
      ty = e.clientY - rect.top;
      if (!inside) {
        x = tx;
        y = ty;
      }
      inside = ty >= 0 && ty < height;
    }
    const leave = () => {
      inside = false;
    };
    const resize = new ResizeObserver(() => {
      const ratio = Math.min(
        2,
        devicePixelRatio,
        2400 / Math.max(1, canvas.clientWidth),
      );
      width = canvas.clientWidth;
      height = canvas.clientHeight;
      canvas.width = width * ratio;
      canvas.height = height * ratio;
      ctx.scale(ratio, ratio);
      paint();
    });
    const observer = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      sync();
    });
    resize.observe(canvas);
    observer.observe(canvas);
    window.addEventListener("pointermove", move, { passive: true });
    document.documentElement.addEventListener("pointerleave", leave);
    document.addEventListener("visibilitychange", sync);
    motion.addEventListener("change", sync);
    const unsubscribe = subscribe(sync);
    return () => {
      unsubscribe();
      cancelAnimationFrame(frame);
      resize.disconnect();
      observer.disconnect();
      window.removeEventListener("pointermove", move);
      document.documentElement.removeEventListener("pointerleave", leave);
      document.removeEventListener("visibilitychange", sync);
      motion.removeEventListener("change", sync);
    };
  }, []);
  return <canvas className="scan-field" ref={ref} aria-hidden="true" />;
}
