"use client";
import { useEffect, useRef } from "react";

// Project rows of evenly spaced samples across two folded surfaces.
export default function ScanField() {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const canvas = ref.current!,
      ctx = canvas.getContext("2d")!;
    const draw = () => {
      const w = canvas.clientWidth,
        h = canvas.clientHeight,
        ratio = Math.min(2, devicePixelRatio);
      canvas.width = w * ratio;
      canvas.height = h * ratio;
      ctx.scale(ratio, ratio);
      ctx.fillStyle = getComputedStyle(canvas).getPropertyValue("--wave");
      const span = Math.min(w * 0.46, 830);
      for (const side of [-1, 1]) {
        for (let j = 0; j < 60; j++) {
          const v = j / 60;
          for (let x = -55; x < span; x += 5) {
            const u = x / span;
            const phase = side === 1 ? 0.42 : 0;
            const crest = Math.sin(u * 6.4 + v * 2.6 - 1.1 + phase);
            const y =
              209 +
              122 * (v - 0.5) +
              82 * crest +
              36 * Math.sin(u * 10.5 - v * 2.6 + phase) +
              (side === 1 ? -26 : 0);
            const ridge = Math.pow(
              (Math.cos(v * 6 + u * 5 + phase) + 1) / 2,
              4,
            );
            const a =
              Math.max(0, 1 - Math.abs(u) ** 1.3) *
              Math.min(1, (1 - u) * 2) *
              (0.44 + 0.56 * ridge) *
              Math.pow(1 - v, 0.34);
            ctx.globalAlpha = a;
            const r = (0.55 + 0.48 * ridge) * (1 - u * 0.48);
            const xx = x + 36 * Math.sin(6 * u + v * 3.6);
            ctx.beginPath();
            ctx.arc(side < 0 ? xx : w - xx, y, r, 0, Math.PI * 2);
            ctx.fill();
          }
        }
      }
    };
    const observer = new ResizeObserver(draw);
    observer.observe(canvas);
    return () => observer.disconnect();
  }, []);
  return <canvas ref={ref} aria-hidden className="scan-field" />;
}
