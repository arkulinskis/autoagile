/* Screenshots of member pages (new-dawn nd.py check): signs a new person up; they land in the demo crew NOVA on #deck. */
(async function () {
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  async function until(fn, what, ms) {
    const end = Date.now() + (ms || 40000);
    while (Date.now() < end) { try { const v = fn(); if (v) return v; } catch (e) {} await sleep(150); }
    throw new Error('timed out waiting for: ' + what);
  }
  const $ = (s) => document.querySelector(s), $$ = (s) => Array.from(document.querySelectorAll(s));
  function type(i, v) { i.focus(); i.value = v; i.dispatchEvent(new Event('input', { bubbles: true })); i.dispatchEvent(new Event('change', { bubbles: true })); }
  try {
    window.UI_READY = false; location.hash = '#auth/signup';
    const inputs = await until(() => { const l = $$('.au-card input[type=text], .au-card input[type=email], .au-card input[type=password]'); return window.UI_READY && l.length >= 3 && l; }, 'sign-up form');
    type(inputs[0], 'Sam Rivera'); type(inputs[1], 'shots' + Date.now() + Math.floor(Math.random() * 1e6) + '@example.com'); type(inputs[2], 'Hb-' + Math.random().toString(36).slice(2) + '-Kq7');
    const tick = $('.au-card input[type=checkbox]'); if (tick && !tick.checked) tick.click();
    $$('.anvil-role-btn-block button').find((b) => /Create account/.test(b.textContent)).click();
    await until(() => location.hash.indexOf('#deck') === 0 && window.UI_READY, 'the deck', 60000);
    async function first(page, sel) {   // open a member page and take the address of the first link that fits
      window.UI_READY = false; location.hash = page;
      return (await until(() => window.UI_READY && $(sel), page + ' ' + sel)).getAttribute('href');
    }
    const compare = await first('#compare', '.wr-go a[href^="#compare/"]');
    const rec = await first('#agents', '.ag-card a[href^="#card/"], a[href^="#card/"]');
    window.SEED = { compare: compare, story: rec, attempt: compare.replace('#compare/', '#card/') };
    return window.SEED;
  } catch (e) {
    return { error: String(e && e.message || e) };
  }
})();
