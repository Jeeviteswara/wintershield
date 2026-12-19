// Gold theme motion: 3D card tilt, cursor light, magnetic buttons and scroll reveal.
// Works by event delegation and a MutationObserver, so React components need no changes.
// Everything is skipped for people who prefer reduced motion.

const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
const TILT = ".stat, .hero-city, .lane";          // small cards: full 3D tilt
const LIGHT = ".panel, .stat, .hero-city, .lane";  // every card: gold light follows the cursor
const REVEAL = ".panel, .stat, .hero-city, .lane";

function tiltMax(el) {
  // 14° for small cards; big cards (with tables or controls) tilt less so they stay readable and clickable
  const w = el.offsetWidth;
  return el.matches(".lane") ? 5 : w > 420 ? 4 : 14;
}

function onMove(e) {
  const light = e.target.closest?.(LIGHT);
  if (light) {
    const r = light.getBoundingClientRect();
    light.style.setProperty("--mx", `${e.clientX - r.left}px`);
    light.style.setProperty("--my", `${e.clientY - r.top}px`);
  }
  const card = e.target.closest?.(TILT);
  if (card) {
    const r = card.getBoundingClientRect(), max = tiltMax(card);
    const px = (e.clientX - r.left) / r.width - 0.5, py = (e.clientY - r.top) / r.height - 0.5;
    card.style.transform = `rotateX(${(-py * 2 * max).toFixed(2)}deg) rotateY(${(px * 2 * max).toFixed(2)}deg)`;
  }
  const btn = e.target.closest?.(".btn");
  if (btn && !btn.disabled) {
    const r = btn.getBoundingClientRect();
    btn.style.setProperty("--tx", `${((e.clientX - r.left - r.width / 2) * 0.12).toFixed(1)}px`);
    btn.style.setProperty("--ty", `${((e.clientY - r.top - r.height / 2) * 0.2).toFixed(1)}px`);
  }
}

function onOut(e) {
  // mouseout bubbles; only reset when the pointer really leaves the element
  const card = e.target.closest?.(TILT);
  if (card && !card.contains(e.relatedTarget)) card.style.transform = "";
  const btn = e.target.closest?.(".btn");
  if (btn && !btn.contains(e.relatedTarget)) { btn.style.removeProperty("--tx"); btn.style.removeProperty("--ty"); }
}

function setupReveal() {
  if (!("IntersectionObserver" in window)) return;
  const io = new IntersectionObserver((entries) => {
    for (const en of entries) {
      if (!en.isIntersecting) continue;
      en.target.classList.add("shown");
      io.unobserve(en.target);
    }
  }, { threshold: 0.2 });
  const prepare = (el) => {
    if (el.dataset.rv) return;
    el.dataset.rv = "1";
    const sibs = el.parentElement ? [...el.parentElement.children].filter((c) => c.matches(REVEAL)) : [el];
    el.style.setProperty("--rd", `${(sibs.indexOf(el) % 3) * 0.12}s`); // small stagger in groups of three
    el.classList.add("reveal");
    io.observe(el);
    setTimeout(() => el.classList.add("shown"), 2500); // safety net: never leave a card hidden
  };
  const scan = (root) => {
    if (root.nodeType !== 1) return;
    if (root.matches(REVEAL)) prepare(root);
    root.querySelectorAll(REVEAL).forEach(prepare);
  };
  scan(document.body);
  new MutationObserver((muts) => muts.forEach((m) => m.addedNodes.forEach(scan)))
    .observe(document.body, { childList: true, subtree: true });
}

if (!reduce) {
  document.addEventListener("mousemove", onMove, { passive: true });
  document.addEventListener("mouseout", onOut, { passive: true });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", setupReveal);
  else setupReveal();
}
