/* aa-nd.js: the pipeline in 3D (drawing engine; the page around it is Python, Components/Pipeline).
     AAND.pipe(el, data, opts) -> { play(), at(day), dispose() }
   data = Flow.snapshot(): stages, cards (with their dates), line (one count per day), brake, days.
   opts = { agents: 2, asleep: 1, auto: true (replay once on arrival), loop: false, guest: false (example data), link: true (a click opens the card) }
   Every block is one card. Blocks lie in piles on four trays: Ready, Doing, Review, Done. The posts beside a pile stand
   as high as the stage's WIP limit, blocks above it turn amber, blocked cards are red. Going back in time moves the same
   blocks back along the belts. The numbers, the time slider and the stage links are normal HTML on top. */
(function () {
  'use strict';
  var IDS = ['ready', 'doing', 'review', 'done'], NAMES = { ready: 'Ready', doing: 'Doing', review: 'Review', done: 'Done' };
  var LAYER = 0.27, MAX = 40;
  function h(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function ms(x) { return x ? Date.parse(x) : NaN; }

  /* the same rule as Flow.stage_at on the server */
  function stageAt(c, t) {
    if (c.stage === 'done' && c.t3 <= t) return 'done';
    if ((c.stage === 'review' || c.stage === 'done') && c.t2 <= t) return 'review';
    if (c.stage !== 'ready' && c.t1 <= t) return 'doing';
    return c.t0 <= t ? 'ready' : null;
  }

  function pipe(el, data, opts) {
    opts = opts || {};
    if (opts.link) opts.open = function (key) { location.hash = '#card/' + encodeURIComponent(key); };
    if (el.__pp) el.__pp.dispose();
    var line = data.line, last = line.length - 1, dead = false, day = last, playing = false, timer = 0, stage = null, scene = null, wait = 0;
    var T0 = ms(line[0].at), T1 = ms(line[last].at), limit = {}, calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
    data.stages.forEach(function (s) { limit[s.id] = s.limit; });
    var cards = data.cards.map(function (c, i) {
      return { i: i, key: c.key, title: c.title, stage: c.stage, blocked: c.blocked, agent: c.agent, t0: ms(c.created), t1: ms(c.started), t2: ms(c.review_at), t3: ms(c.done_at) };
    });
    var most = 1;
    line.forEach(function (l) { IDS.forEach(function (s) { most = Math.max(most, l[s]); }); });
    var per = most > 16 ? 4 : 2;

    // ---- the HTML: still picture, stage links, time controls
    el.textContent = ''; el.classList.add('pp');
    var view = h('div', 'pp-view'), still = h('div', 'nd-still pp-still'), tags = h('div', 'pp-tags'), tip = h('div', 'pp-tip'), tag = {};
    IDS.forEach(function (s) {
      var a = h('a', 'pp-tag'); a.href = s === 'review' && !opts.guest ? '#review' : (opts.guest ? '#auth/signup' : '#board');
      a.appendChild(h('span', '', NAMES[s])); a.appendChild(h('b')); a.appendChild(h('small'));
      if (opts.guest) { a.removeAttribute('href'); }
      tags.appendChild(a); tag[s] = a;
    });
    tip.hidden = true; view.appendChild(still); view.appendChild(tags); view.appendChild(tip); el.appendChild(view);
    var range, out, btn;
    if (last > 0 && opts.controls !== false) {
      var ctl = h('div', 'pp-ctl'); btn = h('button', 'pp-play', 'Replay'); btn.type = 'button';
      range = h('input'); range.type = 'range'; range.min = 0; range.max = last; range.step = last > 14 ? 1 : 0.25; range.value = last;
      range.setAttribute('aria-label', 'Go back in time'); out = h('output');
      btn.onclick = function () { if (playing) stop(); else play(); };
      range.oninput = function () { stop(); go(+range.value); };
      ctl.appendChild(btn); ctl.appendChild(range); ctl.appendChild(out); el.appendChild(ctl);
    }

    function piles(d) {
      var t = d >= last ? Infinity : T0 + (T1 - T0) * d / Math.max(1, last), p = { ready: [], doing: [], review: [], done: [] };
      cards.forEach(function (c) { var s = stageAt(c, t); if (s) p[s].push(c); });
      var at = { ready: 't0', doing: 't1', review: 't2', done: 't3' };
      IDS.forEach(function (s) { p[s].sort(function (a, b) { return (a[at[s]] || 0) - (b[at[s]] || 0) || a.i - b.i; }); });
      return p;
    }
    function go(d) {
      day = Math.max(0, Math.min(last, d));
      var now = line[Math.round(day)];
      IDS.forEach(function (s) {
        var lim = limit[s], over = lim && now[s] > lim, full = lim && now[s] === lim;
        tag[s].children[1].textContent = now[s];
        tag[s].children[2].textContent = lim ? (over ? (now[s] - lim) + ' over the limit of ' + lim : (full ? 'full, limit ' : 'limit ') + lim) : 'in ' + last + ' days';
        tag[s].classList.toggle('over', !!over); tag[s].classList.toggle('full', !!full);
      });
      if (range) {
        range.value = day;
        out.textContent = day >= last ? 'Now' : new Date(T0 + (T1 - T0) * day / last).toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short' });
        range.setAttribute('aria-valuetext', out.textContent);
      }
      if (scene) scene.lay(piles(day)); else drawStill(piles(day));
      if (opts.onday) opts.onday(day, day >= last);
    }
    function play() {
      if (last < 1) return;
      stop(); playing = true; if (btn) btn.textContent = 'Pause';
      if (day >= last) go(0);
      var step = Math.max(0.25, last / 48);
      timer = setInterval(function () {
        if (!el.isConnected) return dispose();
        if (document.hidden) return;
        if (wait > 0) { wait--; return; }
        if (day >= last) { if (opts.loop) { wait = 18; go(0); wait = 6; return; } return stop(); }
        go(day + step); if (day >= last && opts.loop) wait = 24;
      }, Math.max(110, 6500 * step / last));
    }
    function stop() { clearInterval(timer); playing = false; if (btn) btn.textContent = 'Replay'; }
    function drawStill(p) {
      var W = 880, s = '';
      IDS.forEach(function (id, k) {
        var x = 60 + k * 205, n = Math.min(MAX, p[id].length);
        s += '<rect x="' + (x - 14) + '" y="296" width="166" height="16" rx="8" fill="var(--c-brand)" opacity=".85"/>';
        for (var i = 0; i < n; i++) {
          var c = p[id][i], w = 134 / per, over = limit[id] && i >= limit[id];
          s += '<rect x="' + (x + (i % per) * (w + 3)) + '" y="' + (282 - Math.floor(i / per) * 15) + '" width="' + w + '" height="12" rx="4" fill="var(' +
            (c.blocked ? '--c-bad' : id === 'done' ? '--c-good' : over ? '--c-warn' : '--c-edge') + ')"/>';
        }
      });
      still.innerHTML = '<svg viewBox="0 0 ' + W + ' 330" preserveAspectRatio="xMidYMid meet" aria-hidden="true">' + s + '</svg>';
    }

    // ---- the scene
    function build(ctx) {
      var T = ctx.THREE, S = ctx.scene, small = el.clientWidth < 620, col = ctx.color;
      var dark = (function () { var c = col('--c-bg', '#fff'); return c.r + c.g + c.b < 1; })();
      var P = small ? [[-1.75, -3], [1.75, -3], [1.75, 3], [-1.75, 3]] : [[-6.3, 0], [-2.1, 0], [2.1, 0], [6.3, 0]];
      var paper = new T.Color(dark ? '#cfe3df' : '#eef3f2'), amber = new T.Color(dark ? '#f2b530' : '#eda71c'), red = new T.Color('#d8405a'), green = new T.Color(dark ? '#35b98b' : '#3fbf93');
      var teal = new T.Color(dark ? '#1f9c8f' : '#0f766e'), violet = new T.Color('#7a5ce0'), slate = new T.Color(dark ? '#2f5551' : '#c3dad6'), deep = new T.Color('#12302f');
      function mat(c, r, m) { return new T.MeshStandardMaterial({ color: c, roughness: r == null ? 0.55 : r, metalness: m || 0 }); }
      function rbox(w, hh, d, r, b) {   // a box with round corners and bevelled edges, lying flat, bottom at y = 0
        b = Math.min(b || 0.03, hh / 2.2);
        var sh = new T.Shape(), x = w / 2 - b, y = d / 2 - b; r = Math.min(r, x, y);
        sh.moveTo(-x + r, -y); sh.lineTo(x - r, -y); sh.absarc(x - r, -y + r, r, -Math.PI / 2, 0); sh.lineTo(x, y - r); sh.absarc(x - r, y - r, r, 0, Math.PI / 2);
        sh.lineTo(-x + r, y); sh.absarc(-x + r, y - r, r, Math.PI / 2, Math.PI); sh.lineTo(-x, -y + r); sh.absarc(-x + r, -y + r, r, Math.PI, Math.PI * 1.5);
        var g = new T.ExtrudeGeometry(sh, { depth: hh - 2 * b, bevelEnabled: true, bevelSize: b, bevelThickness: b, bevelSegments: 3, curveSegments: 6 });
        g.rotateX(-Math.PI / 2); g.translate(0, b, 0); return g;
      }
      function add(g, m, x, y, z, parent) { var o = new T.Mesh(g, m); o.position.set(x, y, z); o.castShadow = o.receiveShadow = true; (parent || S).add(o); return o; }

      S.add(new T.HemisphereLight(0xffffff, dark ? 0x17403c : 0xb9d8d2, dark ? 1.5 : 1.65));
      var key = new T.DirectionalLight(0xfff4e2, dark ? 2.1 : 2.4); key.position.set(-6, 12, 8); key.castShadow = true;
      key.shadow.mapSize.set(small ? 1024 : 2048, small ? 1024 : 1024); key.shadow.camera.left = -10; key.shadow.camera.right = 10; key.shadow.camera.top = 7; key.shadow.camera.bottom = -7;
      key.shadow.camera.far = 40; key.shadow.normalBias = 0.03; key.shadow.radius = 5; S.add(key);
      var rim = new T.DirectionalLight(0x9fe8dc, 1.1); rim.position.set(8, 5, -9); S.add(rim);
      ctx.renderer.shadowMap.enabled = true; ctx.renderer.shadowMap.type = T.PCFSoftShadowMap;

      // soft contact shadow under everything that stands on the ground
      var bc = document.createElement('canvas'); bc.width = bc.height = 128; var bx = bc.getContext('2d'), bg = bx.createRadialGradient(64, 64, 8, 64, 64, 62);
      var sh = dark ? 'rgba(0,0,0,' : 'rgba(6,30,28,'; bg.addColorStop(0, sh + (dark ? '.6)' : '.42)')); bg.addColorStop(0.6, sh + '.18)'); bg.addColorStop(1, sh + '0)'); bx.fillStyle = bg; bx.fillRect(0, 0, 128, 128);
      var blobT = new T.CanvasTexture(bc), blobM = new T.MeshBasicMaterial({ map: blobT, transparent: true, depthWrite: false }), blobG = new T.PlaneGeometry(1, 1);
      function blob(x, z, w, d) { var b = new T.Mesh(blobG, blobM); b.rotation.x = -Math.PI / 2; b.position.set(x, 0.005, z); b.scale.set(w, d, 1); S.add(b); }

      // trays
      var TW = 2.55, TD = 2.2, top = 0.42, trayG = rbox(TW, 0.3, TD, 0.32, 0.07), padG = rbox(TW - 0.3, 0.06, TD - 0.3, 0.24, 0.025), legG = new T.CylinderGeometry(0.1, 0.13, 0.16, 16);
      var trayM = mat(teal, 0.5), padM = mat(dark ? '#17403c' : '#dcefeb', 0.8), legM = mat(deep, 0.6);
      P.forEach(function (p) {
        blob(p[0], p[1] + 0.1, TW * 1.5, TD * 1.6); add(trayG, trayM, p[0], 0.1, p[1]); add(padG, padM, p[0], top - 0.05, p[1]);
        [[-1, -1], [1, -1], [-1, 1], [1, 1]].forEach(function (k) { add(legG, legM, p[0] + k[0] * 0.95, 0.08, p[1] + k[1] * 0.75); });
      });
      // belts with rollers between the trays
      var rollers = [], rollG = new T.CylinderGeometry(0.1, 0.1, 0.92, 14), railG, n = 0, m4 = new T.Matrix4(), q = new T.Quaternion(), e3 = new T.Euler(), v = new T.Vector3(), one = new T.Vector3(1, 1, 1);
      var mids = [];
      for (var i = 0; i < 3; i++) {
        var a = P[i], b = P[i + 1], alongX = a[1] === b[1], gap = (alongX ? Math.abs(a[0] - b[0]) - TW : Math.abs(a[1] - b[1]) - TD) + 0.1, cx = (a[0] + b[0]) / 2, cz = (a[1] + b[1]) / 2;
        mids.push([cx, cz]);
        railG = alongX ? rbox(gap, 0.12, 0.1, 0.04, 0.03) : rbox(0.1, 0.12, gap, 0.04, 0.03);
        [-1, 1].forEach(function (k) { add(railG, trayM, cx + (alongX ? 0 : k * 0.52), 0.27, cz + (alongX ? k * 0.52 : 0)); });
        blob(cx, cz + 0.1, alongX ? gap * 1.3 : 1.7, alongX ? 1.7 : gap * 1.3);
        var cnt = Math.max(3, Math.round(gap / 0.27));
        for (var j = 0; j < cnt; j++) { var off = (j + 0.5) / cnt * gap - gap / 2; rollers.push({ x: cx + (alongX ? off : 0), z: cz + (alongX ? 0 : off), ax: alongX }); n++; }
      }
      var roll = new T.InstancedMesh(rollG, mat(slate, 0.35, 0.25), n); roll.receiveShadow = roll.castShadow = true; S.add(roll);
      rollers.forEach(function (r, i) { e3.set(r.ax ? Math.PI / 2 : 0, 0, r.ax ? 0 : Math.PI / 2); q.setFromEuler(e3); m4.compose(v.set(r.x, 0.33, r.z), q, one); roll.setMatrixAt(i, m4); });

      // limit posts: as high as the pile may get
      var bars = {}, postG = new T.CylinderGeometry(0.045, 0.045, 1, 12), okM = mat(teal, 0.4), overM = mat(amber, 0.4);
      IDS.forEach(function (s, i) {
        if (!limit[s]) return;
        var y = Math.min(MAX, Math.ceil(limit[s] / per * 2) / 2 * per) / per * LAYER + 0.05, g = new T.Group(); g.position.set(P[i][0], top, P[i][1]); S.add(g);
        var barG = rbox(TW - 0.12, 0.07, 0.09, 0.03, 0.025), ms = [];
        [-1, 1].forEach(function (k) { var p = add(postG, okM, k * (TW / 2 - 0.12), y / 2, -0.72, g); p.scale.y = y; ms.push(p); });
        ms.push(add(barG, okM, 0, y - 0.03, -0.72, g)); bars[s] = ms;
      });

      // the crew: robots by Doing, people by Review
      var eyes = [], bots = [];
      function robot(x, z, s, asleep, k) {
        var g = new T.Group(); g.position.set(x, 0, z); g.scale.setScalar(s); S.add(g); blob(x, z + 0.05, 1.25 * s, 1.1 * s);
        add(rbox(0.62, 0.66, 0.46, 0.17, 0.08), mat(k % 2 ? violet : teal, 0.42), 0, 0.12, 0, g);
        add(new T.CapsuleGeometry(0.17, 0.3, 4, 12).rotateZ(Math.PI / 2), legM, 0, 0.13, 0.02, g);
        var hd = new T.Group(); hd.position.y = 0.84; g.add(hd);
        add(rbox(0.74, 0.54, 0.5, 0.17, 0.09), mat(dark ? '#d9ebe8' : '#fdfefe', 0.35), 0, 0, 0, hd);
        var face = add(rbox(0.56, 0.32, 0.06, 0.03, 0.028), mat('#102a2a', 0.25), 0, 0.11, 0.235, hd);
        var eM = new T.MeshBasicMaterial({ color: asleep ? 0x5f8f89 : 0x5eead4 });
        [-0.13, 0.13].forEach(function (ex) { var ey = new T.Mesh(new T.SphereGeometry(0.052, 12, 10), eM); ey.position.set(ex, 0.27, 0.272); ey.scale.set(1, asleep ? 0.18 : 1.15, 0.4); hd.add(ey); if (!asleep) eyes.push(ey); });
        add(new T.CylinderGeometry(0.022, 0.022, 0.2, 8), legM, 0, 0.62, 0, hd); add(new T.SphereGeometry(0.06, 14, 10), mat(asleep ? slate : amber, 0.4), 0, 0.75, 0, hd);
        [-1, 1].forEach(function (k2) { var arm = add(new T.CapsuleGeometry(0.075, 0.26, 4, 10), mat(slate, 0.5), k2 * 0.39, 0.5, 0.07, g); arm.rotation.set(-0.5, 0, k2 * 0.22); });
        if (asleep) { hd.rotation.x = 0.28; hd.rotation.z = 0.1; }
        bots.push({ head: hd, asleep: asleep, k: k }); return face;
      }
      function person(x, z, s, c, k) {
        var g = new T.Group(); g.position.set(x, 0, z); g.scale.setScalar(s); S.add(g); blob(x, z + 0.05, 1.1 * s, 1.0 * s);
        var pts = [[0, 0], [0.33, 0], [0.36, 0.05], [0.34, 0.12], [0.3, 0.42], [0.21, 0.72], [0.12, 0.84], [0, 0.88]].map(function (p) { return new T.Vector2(p[0], p[1]); });
        add(new T.LatheGeometry(new T.SplineCurve(pts).getPoints(28), 28), mat(c, 0.5), 0, 0.02, 0, g);
        var hd = add(new T.SphereGeometry(0.25, 24, 18), mat(k % 2 ? '#a9714b' : '#e6b48e', 0.6), 0, 1.04, 0, g);
        var hair = add(new T.SphereGeometry(0.262, 24, 14, 0, Math.PI * 2, 0, 1.45), mat(k % 2 ? '#2a1d18' : '#6b4226', 0.75), 0, 1.06, -0.02, g); hair.rotation.x = -0.42;
        bots.push({ head: hd, person: true, k: k });
      }
      var nb = Math.min(small ? 2 : 3, opts.agents || 0), sl = Math.min(nb, opts.asleep || 0), hold = data.brake.holding;
      for (var r = 0; r < nb; r++) robot(mids[0][0] + (r - (nb - 1) / 2) * 0.95, mids[0][1] - 1.35 - (r % 2) * 0.2, 0.95, r < sl || hold, r);
      person(mids[2][0] - 0.42, mids[2][1] - 1.35, 0.98, '#e2725b', 0); person(mids[2][0] + 0.5, mids[2][1] - 1.5, 0.98, '#2f7fb5', 1);

      // the review brake: a barrier over the first belt
      var arm = null;
      if (data.brake.on) {
        var bz = mids[0][1], bxp = mids[0][0];
        add(rbox(0.26, 1.0, 0.26, 0.08, 0.05), legM, bxp, 0, bz + 0.78); arm = new T.Group(); arm.position.set(bxp, 0.86, bz + 0.78); S.add(arm);
        for (var k = 0; k < 5; k++) add(rbox(0.12, 0.12, 0.31, 0.04, 0.03), k % 2 ? mat('#ffffff', 0.5) : mat(red, 0.5), 0, -0.06, -0.12 - k * 0.3, arm);
        arm.rotation.x = hold ? 0 : 1.15; }

      // the cards: one instanced slab each, plus a coloured tab that says who works on it
      var SW = per === 2 ? 1.0 : 1.0, SD = per === 2 ? 1.36 : 0.74, count = Math.max(1, cards.length);
      var slabs = new T.InstancedMesh(rbox(SW, LAYER - 0.045, SD, 0.12, 0.05), mat('#ffffff', 0.5), count), tabs = new T.InstancedMesh(rbox(0.34, 0.1, 0.05, 0.02, 0.018), mat('#ffffff', 0.45), count);
      slabs.castShadow = slabs.receiveShadow = true; slabs.frustumCulled = tabs.frustumCulled = false; S.add(slabs); S.add(tabs); ctx.pickables.push(slabs);
      var st = cards.map(function (c) {
        tabs.setColorAt(c.i, c.agent ? violet : new T.Color('#e2725b')); slabs.setColorAt(c.i, paper);
        return { x: 0, y: 0, z: 0, s: 0, col: paper.clone(), a: null, b: null, u: 1, d: 0, turn: ((c.i * 37) % 11 - 5) * 0.011 };
      });
      var busy = true, first = true, spin = 0;
      function lay(p) {
        var seen = {};
        IDS.forEach(function (s, i) {
          var over = false;
          p[s].forEach(function (c, k) {
            seen[c.i] = 1; var hid = k >= MAX, ox = (k % 2 - 0.5) * 1.1, oz = per === 2 ? 0.12 : (Math.floor(k / 2) % 2 - 0.5) * -0.84 + 0.1;
            if (limit[s] && k >= limit[s]) over = true;
            aim(c.i, P[i][0] + ox, top + Math.floor(Math.min(k, MAX - 1) / per) * LAYER, P[i][1] + oz, hid ? 0 : 1, c.blocked && c.stage === s ? red : s === 'done' ? green : limit[s] && k >= limit[s] ? amber : paper, first ? k * 0.035 : 0);
          });
          (bars[s] || []).forEach(function (m) { m.material = over ? overM : okM; });
        });
        st.forEach(function (o, i) { if (!seen[i]) aim(i, o.x, o.y, o.z, 0, null, 0); });
        first = false; busy = true;
      }
      function aim(i, x, y, z, s, c, wait) {
        var o = st[i], b = o.b;
        if (b && b.x === x && b.y === y && b.z === z && b.s === s && b.c === c) return;
        if (o.s === 0 && s) { o.x = x; o.z = z; o.y = y + 1.6; }
        o.a = { x: o.x, y: o.y, z: o.z, s: o.s, c: o.col.clone() }; o.b = { x: x, y: y, z: z, s: s, c: c };
        o.far = Math.abs(o.x - x) + Math.abs(o.z - z) > 1.5; o.u = ctx.still ? 1 : 0; o.d = wait;
      }
      function put(o, i) {
        e3.set(0, o.turn, 0); q.setFromEuler(e3); m4.compose(v.set(o.x, o.y, o.z), q, one.setScalar(Math.max(0.0001, o.s))); slabs.setMatrixAt(i, m4);
        v.set(-SW / 2 + 0.28, 0.06, SD / 2 + 0.004).applyQuaternion(q).multiplyScalar(o.s); m4.compose(new T.Vector3(o.x + v.x, o.y + v.y, o.z + v.z), q, one); tabs.setMatrixAt(i, m4); slabs.setColorAt(i, o.col); one.set(1, 1, 1);
      }
      function frame(t, dt) {
        if (busy || ctx.still) {
          var any = false, moved = false;
          st.forEach(function (o, i) {
            if (o.u >= 1 && !ctx.still) return;
            if (o.d > 0) { o.d -= dt; any = true; return; }
            if (!o.b) return;
            o.u = Math.min(1, o.u + dt / (o.far ? 0.85 : 0.42)); if (ctx.still) o.u = 1;
            var e = o.u < 0.5 ? 2 * o.u * o.u : 1 - Math.pow(-2 * o.u + 2, 2) / 2;
            o.x = o.a.x + (o.b.x - o.a.x) * e; o.z = o.a.z + (o.b.z - o.a.z) * e; o.y = o.a.y + (o.b.y - o.a.y) * e + (o.far ? Math.sin(Math.PI * o.u) * 0.7 : 0);
            o.s = o.a.s + (o.b.s - o.a.s) * e; if (o.b.c) o.col.copy(o.a.c).lerp(o.b.c, e);
            put(o, i); if (o.far) moved = true; if (o.u < 1) any = true;
          });
          slabs.instanceMatrix.needsUpdate = tabs.instanceMatrix.needsUpdate = true; if (slabs.instanceColor) slabs.instanceColor.needsUpdate = true; slabs.boundingSphere = null;
          if (moved) spin += dt * 5; busy = any;
        }
        bots.forEach(function (b) {
          if (b.asleep || ctx.still) return;
          b.head.rotation.y = Math.sin(t * 0.55 + b.k * 2.1) * 0.32; if (!b.person) b.head.position.y = 0.84 + Math.sin(t * 1.7 + b.k) * 0.012;
        });
        var bl = (t % 4.3) < 0.13 ? 0.12 : 1.15; if (!ctx.still) eyes.forEach(function (e) { e.scale.y = bl; });
        if (arm && !hold && !ctx.still) arm.rotation.x = 1.15 + Math.sin(t * 0.8) * 0.015;
      }
      st.forEach(put);
      function resize(w, hh) {
        var tall = 0, C = ctx.camera, pts = [], pitch = small ? 0.74 : 0.42, yaw = small ? 0.12 : 0.2, foot = small ? 46 : 80, dist, x0, x1, y0, y1;
        IDS.forEach(function (s) { line.forEach(function (l) { tall = Math.max(tall, Math.min(MAX, l[s]) / per * LAYER); }); });
        P.forEach(function (p, i) { [-1, 1].forEach(function (k) { pts.push([p[0] + k * TW / 2, 0, p[1] + TD / 2], [p[0] + k * TW / 2, top + (small && i < 2 ? 1.2 : Math.max(1.5, tall)), p[1] - TD / 2]); }); });
        C.clearViewOffset();
        for (dist = 9; dist < 70; dist *= 1.03) {   // the nearest distance at which everything fits, with room for the tags
          C.position.set(Math.sin(yaw) * Math.cos(pitch) * dist, 0.6 + Math.sin(pitch) * dist, Math.cos(yaw) * Math.cos(pitch) * dist); C.lookAt(0, 0.6, 0); C.updateMatrixWorld(); C.updateProjectionMatrix();
          x0 = y0 = 9; x1 = y1 = -9;
          pts.forEach(function (p) { v.set(p[0], p[1], p[2]).project(C); x0 = Math.min(x0, v.x); x1 = Math.max(x1, v.x); y0 = Math.min(y0, v.y); y1 = Math.max(y1, v.y); });
          if ((x1 - x0) / 2 * w < w - 20 && (y1 - y0) / 2 * hh < hh - foot - 14) break;
        }
        C.setViewOffset(w, hh, (x0 + x1) / 4 * w, -(y0 + y1) / 4 * hh + foot / 2 - 4, w, hh); C.updateProjectionMatrix();
        IDS.forEach(function (s, i) {   // the tags sit under their tray
          v.set(P[i][0], 0, P[i][1] + TD / 2 + 0.2).project(ctx.camera);
          tag[s].style.left = ((v.x + 1) / 2 * 100) + '%'; tag[s].style.top = ((1 - v.y) / 2 * 100) + '%';
        });
      }
      var ray = new T.Raycaster(), pt = new T.Vector2();
      function hit(e) {
        var b = ctx.renderer.domElement.getBoundingClientRect(); pt.set((e.clientX - b.left) / b.width * 2 - 1, -(e.clientY - b.top) / b.height * 2 + 1); ray.setFromCamera(pt, ctx.camera);
        var x = ray.intersectObject(slabs)[0]; return x ? { c: cards[x.instanceId], x: e.clientX - b.left, y: e.clientY - b.top, w: b.width } : null;
      }
      view.onpointermove = function (e) {
        if (e.pointerType === 'touch' || e.target.closest('a')) { tip.hidden = true; return; }
        var x = hit(e); tip.hidden = !x; view.style.cursor = x && opts.open ? 'pointer' : '';
        if (x) { tip.textContent = x.c.key + ' ' + x.c.title; tip.style.left = Math.min(x.x + 14, x.w - 230) + 'px'; tip.style.top = (x.y + 16) + 'px'; }
      };
      view.onpointerleave = function () { tip.hidden = true; };
      scene = { lay: lay };
      lay(piles(day));
      return { frame: frame, resize: resize, pick: function (o, x) { if (opts.open && x) opts.open(cards[x.instanceId].key); }, dispose: function () { scene = null; } };
    }
    function mount() { stage = window.ND ? ND.stage(view, { build: build, fov: 26, camera: [0, 6, 16], look: [0, 1, 0] }) : null; }
    var mo = new MutationObserver(function () { if (stage && !dead) { scene = null; mount(); go(day); } });
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    function dispose() { if (dead) return; dead = true; stop(); mo.disconnect(); if (stage) stage.dispose(); el.__pp = null; }
    go(opts.auto && !calm ? 0 : last); mount();
    if (opts.auto && !calm) { var io = new IntersectionObserver(function (es) { if (es[0].isIntersecting) { io.disconnect(); setTimeout(function () { if (!dead && !playing) play(); }, 1500); } }, { threshold: 0.3 }); io.observe(view); }
    return (el.__pp = { play: play, stop: stop, at: function (d) { stop(); go(d); }, dispose: dispose });
  }

  /* The labelled example for visitors: a crew whose agents hand in faster than people can review. Made from a fixed list
     of steps (days ago: created, started, handed in, approved), so it is the same for everyone. */
  function example() {
    var now = Date.now(), D = 864e5, iso = function (d) { return d == null ? null : new Date(now - d * D).toISOString(); };
    var names = ['Song requests', 'Pin a chat message', 'Slot reminders', 'Volume keeps resetting', 'Export the playlist', 'Listener count', 'Search the archive', 'Dark mode for charts', 'Guest DJ invites', 'Jingle upload',
      'Schedule by week', 'Sleep timer', 'Mute a listener', 'Show notes', 'Skip silence'];
    var rows = [[9, 8, 7.6, 6.2, 1], [9, 7.8, 6.8, 5.6, 0], [8.5, 7.4, 6.4, 5.1, 1], [8, 6.6, 5.9, 4.3, 1], [8, 6.2, 5.3, 3.4, 0], [8, 5.9, 5.2, 2.7, 1], [8, 5.4, 4.9, 1.6, 1], [8, 5.1, 4.4, 0.7, 1],
      [7.7, 4.9, 4.1, null, 1], [7.6, 4.5, 3.8, null, 1], [7.5, 4.2, 3.6, null, 0], [7.4, 3.9, 3.2, null, 1], [7.2, 3.5, 2.9, null, 1], [7.1, 3.1, 2.5, null, 1], [6.4, 2.8, 2.2, null, 1], [6.2, 2.4, 1.8, null, 1], [6, 2.1, 1.3, null, 1],
      [5.8, 1.7, 0.8, null, 0], [5.6, 1.4, 0.4, null, 1], [5.2, 2.6, null, null, 0, 1], [5, 1.1, null, null, 1], [4.6, 0.7, null, null, 1], [4.1, null, null, null, 0], [3.6, null, null, null, 1], [3, null, null, null, 0], [2.2, null, null, null, 0], [1.2, null, null, null, 0]];
    var cards = rows.map(function (r, i) {
      return { key: 'DEMO-' + (i + 11), title: names[i % names.length], stage: r[3] != null ? 'done' : r[2] != null ? 'review' : r[1] != null ? 'doing' : 'ready', blocked: !!r[5], agent: !!r[4],
        created: iso(r[0]), started: iso(r[1]), review_at: iso(r[2]), done_at: iso(r[3]) };
    });
    var line = [];
    for (var d = 7; d >= 0; d--) {
      var n = { ready: 0, doing: 0, review: 0, done: 0, at: iso(d) }, t = now - d * D;
      cards.forEach(function (c) { var s = stageAt({ stage: c.stage, t0: ms(c.created), t1: ms(c.started), t2: ms(c.review_at), t3: ms(c.done_at) }, t); if (s) n[s]++; });
      line.push(n);
    }
    return { stages: [{ id: 'ready', limit: 8 }, { id: 'doing', limit: 4 }, { id: 'review', limit: 5 }], cards: cards, line: line, days: 7, brake: { on: true, holding: true } };
  }
  window.AAND = { pipe: pipe, example: example };
})();
