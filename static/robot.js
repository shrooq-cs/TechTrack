// حركة الروبوت: كل قطعة 3D طبقة لحالها، تتحرك حسب بعدها عن الكاميرا
{
  const $ = (id) => document.getElementById(id);
  let stage = null, LAYERS = [], running = false;
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  // العمق: القريب يتحرك أكثر من البعيد. w = وقت الدخول
  const build = () => [
    { id: "floor", z: 4 }, { id: "monitor", z: 7, w: .35 }, { id: "pinA", z: 6, bob: 9, w: 1.0 }, { id: "printer", z: 9, w: .5 }, { id: "pinB", z: 8, bob: 9, w: 1.15 },
    { id: "armL", z: 14, w: 0 }, { id: "armR", z: 14, w: 0 }, { id: "robot", z: 14, w: 0 }, { id: "laptop", z: 24, w: .65 }, { id: "phone", z: 25, w: .8 },
  ].map((l) => ({ bob: 0, w: 0, lift: 0, ...l, el: $("l-" + l.id) }));
  // الأجهزة اللي يناظرها: المنطقة على رسمة 2000 × 1060
  const DEVICES = {
    monitor: { box: [45, 395, 640, 730], pin: "pinA" }, laptop: { box: [365, 640, 820, 980] },
    phone: { box: [1310, 632, 1472, 938] }, printer: { box: [1482, 540, 1860, 880], pin: "pinB" },
  };
  const TOUR = ["laptop", "phone", "monitor", "printer"];
  const EYE = { x: 1000, y: 490, sx: 850, sy: 416, ball: 131, max: 43 };
  const ease = (k) => { k = Math.min(1, Math.max(0, k)); const c = 1.4; return 1 + (c + 1) * (k - 1) ** 3 + c * (k - 1) ** 2; };
  const mid = (d) => { const [a, b, c, e] = DEVICES[d].box; return [(a + c) / 2, (b + e) / 2]; };

  let mouse = null, mouseAt = -1e9, camX = 0, camY = 0, gx = 0, gy = 0, focus = null, blinkAt = 3000, blinkFrom = -1e9, waveFrom = 1500, tour = 0, nextTour = 3600, from = null, beam = 0, last = 0;

  // يبدأ الحركة إذا كانت شاشة الروبوت مفتوحة، ويوقفها إذا انتقلت لصفحة ثانية
  function wake() {
    const now = $("stage");
    if (!now) { stage = null; return; }
    if (now !== stage) {
      stage = now; LAYERS = build();
      from = null; last = 0; focus = null; beam = 0; tour = 0; nextTour = 3600; blinkAt = 3000; blinkFrom = -1e9; waveFrom = performance.now() + 1500;
    }
    if (!running) { running = true; requestAnimationFrame(frame); }
  }

  function toScene(e) {
    const r = stage.getBoundingClientRect();
    return [(e.clientX - r.left) / r.width * 2000, (e.clientY - r.top) / r.height * 1060];
  }
  const deviceAt = ([x, y]) => ["laptop", "phone", "printer", "monitor"].find((d) => { const [a, b, c, e] = DEVICES[d].box; return x > a && x < c && y > b && y < e; });
  function point(e) { if (!stage) return; mouse = toScene(e); mouseAt = performance.now(); if (still.matches) wake(); }
  addEventListener("pointermove", point, { passive: true });
  addEventListener("pointerdown", (e) => { point(e); if (!stage) return; const [x, y] = mouse; if (Math.hypot(x - 1000, y - 470) < 300) waveFrom = performance.now(); }, { passive: true });

  function frame(now) {
    if (document.hidden || !stage?.isConnected) { running = false; from = null; if (!document.hidden) setTimeout(wake, 0); return; }
    const quiet = still.matches;
    if (from === null) { from = now - (last || 0); }
    const t = now - from, s = t / 1000, step = Math.min(3, (t - last) / 16.7 || 1); last = t;
    const live = mouse && now - mouseAt < 2600;

    // وين يناظر
    if (live) focus = deviceAt(mouse) || null;
    else if (!quiet && t > nextTour) {
      focus = focus ? null : TOUR[tour++ % TOUR.length];
      nextTour = t + (focus ? 2600 : 750);
    }
    const goal = live ? mouse : focus ? mid(focus) : [1000, 520];

    // الكاميرا تتمايل بهدوء، وتلحق المؤشر
    const aim = live ? [(mouse[0] - 1000) / 1000, (mouse[1] - 530) / 530] : quiet ? [0, 0] : [Math.sin(s * .45) * .6, Math.sin(s * .33) * .35];
    const k = quiet ? 1 : 1 - Math.pow(.94, step), k2 = quiet ? 1 : 1 - Math.pow(.84, step);
    camX += (Math.max(-1.2, Math.min(1.2, aim[0])) - camX) * k; camY += (Math.max(-1.2, Math.min(1.2, aim[1])) - camY) * k;
    const px = stage.clientWidth / 1000;

    const wv = (now - waveFrom) / 1900, waving = !quiet && wv > 0 && wv < 1;
    for (const l of LAYERS) {
      const inn = quiet ? 1 : ease((s - l.w) / .8), on = l.id === focus || (focus && DEVICES[focus].pin === l.id);
      l.lift += ((on && !quiet ? 1 : 0) - l.lift) * k2;
      const bob = quiet ? 0 : l.bob ? Math.sin(s * 1.9 + l.z) * l.bob : l.id === "robot" || l.id.startsWith("arm") ? Math.sin(s * 1.5) * 3 : 0;
      const x = -camX * l.z * px, y = (-camY * l.z * .45 + bob - l.lift * 14 + (l.id === "floor" ? 0 : (1 - inn) * 90)) * px;
      let turn = l.bob ? Math.sin(s * 1.3 + l.z) * 3 : 0, at = "50% 50%", scale = 1 + l.lift * .035;
      if (l.id === "armR") { at = "60.36% 51.67%"; turn = waving ? -Math.sin(Math.min(1, wv * 5, (1 - wv) * 5) * Math.PI / 2) * (96 + Math.sin(wv * Math.PI * 8) * 13) : Math.sin(s * 1.5) * 2; scale = 1; }
      else if (l.id === "armL") { at = "39.64% 51.67%"; turn = -Math.sin(s * 1.5) * 2; scale = 1; }
      else if (DEVICES[l.id]) { const m = mid(l.id); at = `${m[0] / 20}% ${m[1] / 10.6}%`; }
      else if (l.id === "pinA") at = "17.6% 24%"; else if (l.id === "pinB") at = "84% 36%";
      if (quiet) turn = 0;
      l.el.style.transformOrigin = at;
      l.el.style.transform = `translate3d(${x.toFixed(2)}px,${y.toFixed(2)}px,0) rotate(${turn.toFixed(2)}deg) scale(${scale.toFixed(4)})`;
      l.el.style.opacity = l.id === "floor" ? (quiet ? 1 : Math.min(1, s / 1.4)) : Math.min(1, Math.max(0, (quiet ? 1 : (s - l.w) / .35)));
    }

    // العين
    const dx = goal[0] - EYE.x, dy = goal[1] - EYE.y, far = Math.hypot(dx, dy) || 1, reach = EYE.max * Math.min(1, far / 330);
    gx += (dx / far * reach - gx) * k2; gy += (dy / far * reach - gy) * k2;
    const off = Math.hypot(gx, gy), a = Math.atan2(gy, gx) * 180 / Math.PI;
    $("iris").setAttribute("transform", `translate(${EYE.sx + gx} ${EYE.sy + gy}) rotate(${a}) scale(${Math.sqrt(1 - (off / EYE.ball) ** 2)} 1) rotate(${-a})`);
    $("pupil").setAttribute("r", 36 - (focus ? beam * 6 : 0));
    if (!quiet && t > blinkAt) { blinkFrom = t; blinkAt = t + 2600 + Math.random() * 3200; }
    const b = (t - blinkFrom) / 230;
    $("lid").setAttribute("transform", `translate(0 ${b >= 0 && b <= 1 ? Math.sin(b * Math.PI) * 236 : 0})`);

    // شعاع الفحص من العين للجهاز
    beam += ((focus ? 1 : 0) - beam) * k2;
    const ray = $("beam");
    ray.style.opacity = beam * (quiet ? .8 : .8 + Math.sin(s * 9) * .08);
    if (focus) {
      const [x1, y1, x2, y2] = DEVICES[focus].box, left = x1 < 1000, ex = EYE.x + gx * 1.2, ey = EYE.y + gy * 1.2;
      const ends = left ? [[x2, y1], [x1, y2]] : [[x1, y1], [x2, y2]];
      ray.lastElementChild.setAttribute("points", [[ex, ey - 26], ...ends, [ex, ey + 26]].map((p) => p.join()).join(" "));
      const g = ray.querySelector("linearGradient"), m = mid(focus);
      g.setAttribute("x1", ex); g.setAttribute("y1", ey); g.setAttribute("x2", m[0]); g.setAttribute("y2", m[1]);
    }
    if (quiet) running = false; else requestAnimationFrame(frame);
  }
  document.addEventListener("visibilitychange", wake);
  still.addEventListener("change", wake);
  addEventListener("hashchange", () => setTimeout(wake, 0));
  wake();
}
