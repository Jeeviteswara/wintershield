import React, { useEffect, useRef } from "react";

// Background scene: gentle snowfall on a canvas plus layered snowy plains.
// Sits behind the app (pointer-events: none) and pauses for users who prefer reduced motion.
export default function Snow() {
  const ref = useRef(null);

  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas.getContext("2d");
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    let w = 0, h = 0, raf = 0, flakes = [];
    const dpr = Math.min(window.devicePixelRatio || 1, 2);

    const make = (y) => ({
      x: Math.random() * w, y: y ?? Math.random() * h, r: 1 + Math.random() * 2.6,
      vy: 0.35 + Math.random() * 0.9, vx: -0.2 + Math.random() * 0.4, phase: Math.random() * Math.PI * 2,
      a: 0.45 + Math.random() * 0.5,
    });
    const resize = () => {
      w = window.innerWidth; h = window.innerHeight;
      canvas.width = w * dpr; canvas.height = h * dpr;
      canvas.style.width = `${w}px`; canvas.style.height = `${h}px`;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const target = Math.round(Math.min(160, (w * h) / 11000));
      flakes = Array.from({ length: target }, () => make());
    };
    const draw = (t) => {
      ctx.clearRect(0, 0, w, h);
      for (const f of flakes) {
        f.y += f.vy;
        f.x += f.vx + Math.sin(t / 1600 + f.phase) * 0.3;
        if (f.y > h + 4) Object.assign(f, make(-4));
        if (f.x < -4) f.x = w + 4; else if (f.x > w + 4) f.x = -4;
        ctx.beginPath();
        ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(246, 227, 166, ${(f.a * 0.45).toFixed(3)})`; // gold dust
        ctx.fill();
      }
      if (!reduce) raf = requestAnimationFrame(draw);
    };
    resize();
    draw(0);
    window.addEventListener("resize", resize);
    return () => { cancelAnimationFrame(raf); window.removeEventListener("resize", resize); };
  }, []);

  return (
    <div className="scene" aria-hidden="true">
      <canvas ref={ref} className="snowfall" />
      <svg className="plains" viewBox="0 0 1440 260" preserveAspectRatio="none">
        <path d="M0 150 C 180 90 320 120 480 100 S 820 40 1000 90 S 1300 70 1440 110 V260 H0Z" fill="#e7eef6" />
        <path d="M0 190 C 200 150 360 175 560 150 S 900 120 1100 160 S 1340 150 1440 165 V260 H0Z" fill="#f1f5fa" />
        <path d="M0 225 C 240 200 480 215 720 205 S 1180 195 1440 212 V260 H0Z" fill="#ffffff" />
        <g fill="#c9d6e3">
          <path d="M120 150 l14 -36 l14 36z" /><path d="M150 155 l10 -26 l10 26z" />
          <path d="M1180 120 l16 -40 l16 40z" /><path d="M1215 125 l11 -28 l11 28z" /><path d="M1250 130 l9 -22 l9 22z" />
        </g>
      </svg>
    </div>
  );
}
