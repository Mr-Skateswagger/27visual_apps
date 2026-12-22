#!/usr/bin/env node
// Checks a built website in a phone-size and a desktop-size browser.
// Usage: node check-site.js <repo folder> [--dist dist] [--build "node build.js"] [--external] [--report docs/check-report.md] [--shots <folder>]
// Exit code 0 = no failures, 1 = something must be fixed, 2 = could not run.
// Needs Playwright with Chromium. It never submits a form and never changes the site.
const fs = require('fs'), path = require('path'), http = require('http'), cp = require('child_process');

const argv = process.argv.slice(2), opt = {}, pos = [];
for (let i = 0; i < argv.length; i++) {
  if (!argv[i].startsWith('--')) { pos.push(argv[i]); continue; }
  const k = argv[i].slice(2);
  opt[k] = ['external', 'help'].includes(k) ? true : argv[++i];
}
if (opt.help || !pos[0]) { console.log(fs.readFileSync(__filename, 'utf8').split('\n').slice(1, 6).join('\n')); process.exit(2); }
const repo = path.resolve(pos[0]);
let playwright; try { playwright = require('playwright'); } catch { console.error('Playwright is not installed, so the browser checks cannot run.'); process.exit(2); }

const build = opt.build || (fs.existsSync(path.join(repo, 'build.mjs')) ? 'node build.mjs' : fs.existsSync(path.join(repo, 'build.js')) ? 'node build.js' : '');
if (build) {
  const r = cp.spawnSync(build, { cwd: repo, shell: true, encoding: 'utf8' });
  if (r.status) { console.error('The site did not build:\n' + r.stdout + r.stderr); process.exit(2); }
}
const dist = path.resolve(repo, opt.dist || 'dist');
if (!fs.existsSync(dist)) { console.error('No built site at ' + dist); process.exit(2); }

const fails = [], warns = [], forms = new Map(), hosts = new Set(), outside = new Set();
const fail = (what, where) => fails.push([what, where]), warn = (what, where) => warns.push([what, where]);

const isFile = f => fs.existsSync(f) && fs.statSync(f).isFile();
const find = url => {
  let p; try { p = decodeURIComponent(url.split(/[?#]/)[0]); } catch { return null; }
  for (const c of [p, p.replace(/\/$/, '') + '.html', p.replace(/\/$/, '') + '/index.html']) {
    const f = path.join(dist, c);
    if (f.startsWith(dist) && isFile(f)) return f;
  }
  return null;
};
const redirects = isFile(path.join(dist, '_redirects')) ? fs.readFileSync(path.join(dist, '_redirects'), 'utf8').split('\n')
  .map(l => l.trim()).filter(l => l && l[0] !== '#').map(l => l.split(/\s+/)) : [];
const redirectFor = p => redirects.find(([from]) => from === p || (from.endsWith('/*') && (p + '/').startsWith(from.slice(0, -1))));
const resolves = p => { if (find(p)) return true; const r = redirectFor(p.split(/[?#]/)[0]); return !!r; };
for (const [from, to] of redirects) if (to && to.startsWith('/') && !to.includes(':') && !to.startsWith('/.netlify') && !find(to)) fail('Redirect goes to a missing page', `${from} -> ${to}`);

const TYPES = { '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript', '.mjs': 'text/javascript', '.json': 'application/json', '.svg': 'image/svg+xml', '.webp': 'image/webp', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif', '.ico': 'image/x-icon', '.woff2': 'font/woff2', '.woff': 'font/woff' };
const server = http.createServer((q, s) => {
  const f = find(q.url);
  if (!f) { s.writeHead(404); return s.end(); }
  s.writeHead(200, { 'content-type': TYPES[path.extname(f).toLowerCase()] || 'application/octet-stream' });
  fs.createReadStream(f).pipe(s);
});

const pages = [];
(function walk(d) {
  for (const e of fs.readdirSync(d)) {
    const f = path.join(d, e);
    if (fs.statSync(f).isDirectory()) walk(f);
    else if (e.endsWith('.html') && !e.startsWith('_')) pages.push('/' + path.relative(dist, f).split(path.sep).join('/').replace(/(^|\/)index\.html$/, '$1').replace(/\.html$/, ''));
  }
})(dist);

const TRACKER = /googletagmanager|google-analytics|doubleclick|connect\.facebook|clarity\.ms|hotjar|tiktok\.com|snap\.licdn|pinimg|plausible|segment\.(io|com)/;
const LEFTOVER = [[/lorem ipsum/i, 'lorem ipsum'], [/\(?\b555\)?[-. ]\d{3}[-. ]\d{4}\b|\b\d{3}\)?[-. ]555[-. ]\d{4}\b/, '555 phone number'], [/mymail@mailservice|you@example|@example\.(com|org)/i, 'sample email'], [/\bTODO\b|\[(your|insert|add)[^\]]*\]/i, 'unfinished text'], [/write your caption here|slide title/i, 'template text']];
const CLAIMS = /testimonial|\b(#1|number one|best in|top[- ]rated|award[- ]winning|guaranteed|certified|licensed|5[- ]star|five[- ]star)\b|\b\d[\d,]*\+/i;

(async () => {
  await new Promise(r => server.listen(0, '127.0.0.1', r));
  const base = 'http://127.0.0.1:' + server.address().port;
  const browser = await playwright.chromium.launch();
  const sizes = [
    ['phone', { ...playwright.devices['iPhone 13'], deviceScaleFactor: 1 }],
    ['small phone', { viewport: { width: 360, height: 740 }, isMobile: true, hasTouch: true }],
    ['desktop', { viewport: { width: 1280, height: 800 } }],
  ];
  const titles = {}, descs = {};
  let hasPrivacy = pages.some(p => /privacy/.test(p.split('/').pop())), privacyText = '';

  await Promise.all(sizes.map(async ([size, o]) => {
    const ctx = await browser.newContext(o);
    // Ask not to be tracked, so any tracker that still loads is ignoring the signal.
    await ctx.addInitScript(() => { try { Object.defineProperty(Navigator.prototype, 'globalPrivacyControl', { get: () => true, configurable: true }); Object.defineProperty(Navigator.prototype, 'doNotTrack', { get: () => '1', configurable: true }); } catch {} });
    await ctx.route('**/*', r => r.request().url().startsWith(base) || /^(data|blob):/.test(r.request().url()) ? r.continue() : r.abort());
    const queue = [...pages];
    const visit = async p => {
      const pg = await ctx.newPage();
      pg.on('pageerror', e => fail('Script error', `${p} (${size}): ${e.message}`));
      pg.on('request', q => { const u = q.url(); if (/^https?:/.test(u) && !u.startsWith(base)) { const h = new URL(u).host; hosts.add(h); if (TRACKER.test(h)) fail('Tracking loads even when the visitor asks not to be tracked', `${p}: ${h}`); } });
      await pg.goto(base + p, { waitUntil: 'load' });
      if (size === 'desktop') await pg.evaluate(async () => { for (let y = 0; y < document.body.scrollHeight; y += 700) { scrollTo({ top: y, behavior: 'instant' }); await new Promise(r => setTimeout(r, 30)); } scrollTo({ top: 0, behavior: 'instant' }); });
      // Some sites start trackers a few seconds late, so wait longer on the home page.
      await pg.waitForTimeout(size === 'desktop' && p === '/' ? 6000 : 150);
      const i = await pg.evaluate(() => {
        const attr = (s, a) => document.querySelector(s)?.getAttribute(a) || '';
        const w = document.documentElement.clientWidth;
        const wide = document.documentElement.scrollWidth > w + 1 ? [...document.querySelectorAll('body *')].filter(e => { const b = e.getBoundingClientRect(); return b.width && b.right > w + 1 && getComputedStyle(e).position !== 'fixed'; }).slice(-1).map(e => e.tagName.toLowerCase() + (e.getAttribute('name') ? `[name=${e.getAttribute('name')}]` : e.className && typeof e.className === 'string' ? '.' + e.className.split(' ')[0] : ''))[0] || 'page' : '';
        const offscreen = [...document.querySelectorAll('input:not([type=hidden]),select,textarea,button')].filter(e => { const b = e.getBoundingClientRect(), hp = e.closest('.hp,[hidden]'); return b.width && !hp && b.left >= 0 && b.right > w + 1; }).map(e => e.getAttribute('name') || e.textContent.trim().slice(0, 30));
        return {
          title: document.title.trim(), desc: attr('meta[name=description]', 'content').trim(), canon: attr('link[rel=canonical]', 'href'), lang: document.documentElement.lang,
          noindex: /noindex/.test(attr('meta[name=robots]', 'content')), viewport: attr('meta[name=viewport]', 'content'), h1: document.querySelectorAll('h1').length, wide, offscreen,
          noalt: [...document.images].filter(x => !x.hasAttribute('alt')).map(x => x.getAttribute('src')),
          nolabel: [...document.querySelectorAll('form input:not([type=hidden]):not([type=submit]),form select,form textarea')].filter(e => !e.closest('.hp,[hidden]') && !e.labels?.length && !e.getAttribute('aria-label') && !e.getAttribute('aria-labelledby')).map(e => e.getAttribute('name') || e.type),
          links: [...document.querySelectorAll('a[href],img[src],link[href],script[src],source[src],form[action]')].map(e => e.getAttribute('href') || e.getAttribute('src') || e.getAttribute('action')),
          anchors: [...document.querySelectorAll('a[href^="#"]')].map(a => a.getAttribute('href')).filter(h => h.length > 1 && !document.getElementById(decodeURIComponent(h.slice(1)))),
          schema: [...document.querySelectorAll('script[type="application/ld+json"]')].map(s => { try { JSON.parse(s.textContent); return ''; } catch (e) { return e.message; } }).filter(Boolean),
          privacyLink: !!document.querySelector('a[href*="privacy"]'),
          forms: [...document.forms].map(f => ({ name: f.getAttribute('name') || '(no name)', hidden: f.hidden, near: !!f.querySelector('a[href*="privacy"]') || !!f.parentElement?.querySelector('a[href*="privacy"]'), fields: [...f.elements].filter(e => e.name && !['hidden', 'submit', 'button'].includes(e.type) && !e.closest('.hp')).map(e => e.name + (e.required ? ' (required)' : '')) })),
          text: document.querySelector('main')?.innerText || document.body.innerText, all: document.body.innerText,
        };
      });
      if (i.wide) fail('Page is wider than the screen', `${p} (${size}), at ${i.wide}`);
      if (i.offscreen.length) fail('Form fields run off the screen', `${p} (${size}): ${i.offscreen.join(', ')}`);
      if (size === 'phone' && opt.shots) { fs.mkdirSync(opt.shots, { recursive: true }); await pg.screenshot({ path: path.join(opt.shots, (p === '/' ? 'home' : p.slice(1).replace(/\//g, '-') || 'home') + '.png'), fullPage: true }); }
      if (size === 'desktop') {
        const notFound = /(^|\/)404$/.test(p);
        if (/privacy/.test(p.split('/').pop())) privacyText += i.text;
        if (!i.title) fail('No page title', p);
        if (!i.lang) fail('No page language set', p);
        if (!i.viewport) fail('No mobile viewport tag', p);
        if (!i.noindex && !notFound) {
          (titles[i.title] ??= []).push(p); if (i.desc) (descs[i.desc] ??= []).push(p); else fail('No meta description', p);
          if (i.h1 !== 1) fail('Needs exactly one main heading', `${p} has ${i.h1}`);
          if (!i.canon) fail('No canonical link', p);
          if (i.title.length > 70) warn('Long title, Google may cut it off', `${p} (${i.title.length} characters)`);
        }
        i.noalt.forEach(s => fail('Image has no alt text', `${p}: ${s}`));
        i.nolabel.forEach(s => fail('Form field has no label', `${p}: ${s}`));
        i.schema.forEach(s => fail('Structured data is broken', `${p}: ${s}`));
        i.anchors.forEach(h => fail('Link to a section that is not there', `${p} -> ${h}`));
        for (const h of i.links) {
          if (/^https?:/.test(h)) { outside.add(h); continue; }
          if (!h || /^(#|mailto:|tel:|sms:|data:|javascript:|\/\/|\/api\/|\/\.netlify\/)/.test(h)) continue;
          const u = new URL(h, base + (p.endsWith('/') ? p : p)); if (!resolves(u.pathname)) fail('Broken link', `${p} -> ${h}`);
          else if (u.hash.length > 1 && find(u.pathname) && u.pathname !== p) { const t = fs.readFileSync(find(u.pathname), 'utf8'), id = decodeURIComponent(u.hash.slice(1)); if (find(u.pathname).endsWith('.html') && !t.includes(`id="${id}"`)) fail('Link to a section that is not there', `${p} -> ${h}`); }
        }
        for (const f of i.forms) if (f.fields.length) {
          const k = f.name, was = forms.get(k); if (!was || was.fields.length < f.fields.length) forms.set(k, { ...f, page: p });
          if (!f.hidden && !i.noindex && !i.privacyLink) fail('Form page has no privacy policy link', `${p}: ${f.name}`);
          else if (!f.hidden && !i.noindex && !f.near) warn('Privacy link is only in the footer, not beside the form', `${p}: ${f.name}`);
        }
        for (const [re, label] of LEFTOVER) if (re.test(i.all)) fail('Leftover sample text', `${p}: ${label}`);
        if (/\bTBD\b/.test(i.text)) warn('Page still says TBD', p);
        const lines = i.text.split('\n').filter(l => CLAIMS.test(l)); if (lines.length && !i.noindex) lines.slice(0, 4).forEach(l => warn('Claim to match to a source in website-plan.md', `${p}: "${l.trim().slice(0, 110)}"`));
      }
      await pg.close();
    };
    await Promise.all([1, 2, 3].map(async () => { while (queue.length) await visit(queue.shift()); }));
    await ctx.close();
  }));
  for (const a of [fails, warns]) a.sort((x, y) => (x[0] + x[1]).localeCompare(y[0] + y[1]));
  await browser.close(); server.close();

  if (forms.size && !hasPrivacy) fail('The site has forms but no privacy policy page', [...forms.keys()].join(', '));
  for (const [t, ps] of Object.entries(titles)) if (ps.length > 1) fail('Same title on several pages', `${ps.join(', ')}: ${t}`);
  for (const ps of Object.values(descs)) if (ps.length > 1) fail('Same description on several pages', ps.join(', '));
  if (hasPrivacy) {
    const src = pages.map(p => fs.readFileSync(find(p), 'utf8')).join('\n');
    for (const [re, name] of [[/googletagmanager|google-analytics/, 'Google'], [/data-netlify|netlify-honeypot/, 'Netlify'], [/youtube(-nocookie)?\.com\/embed|ytimg/, 'YouTube'], [/connect\.facebook/, 'Facebook'], [/js\.stripe|buy\.stripe/, 'Stripe'], [/paypal\.com/, 'PayPal'], [/paperform/, 'Paperform'], [/calendly/, 'Calendly']])
      if (re.test(src) && !new RegExp(name, 'i').test(privacyText)) fail('Privacy policy leaves out a service the site uses', name);
  }
  const map = path.join(dist, 'sitemap.xml');
  if (!isFile(map)) fail('No sitemap.xml', ''); else for (const [, u] of fs.readFileSync(map, 'utf8').matchAll(/<loc>([^<]+)<\/loc>/g)) { const p = new URL(u).pathname; if (!find(p)) fail('Sitemap lists a missing page', p); }
  if (!isFile(path.join(dist, 'robots.txt'))) fail('No robots.txt', '');

  let outNote = `${outside.size} outside links were not checked (run again with --external where the network allows it).`;
  if (opt.external) {
    let ok = 0, blocked = 0;
    for (const u of outside) try { const r = await fetch(u, { redirect: 'follow', signal: AbortSignal.timeout(12000) }); if ([404, 410].includes(r.status)) fail('Outside link is dead', u); else if (r.ok) ok++; else { blocked++; warn('Outside link needs a look by hand', `${u} (${r.status})`); } } catch { blocked++; warn('Outside link could not be reached from here', u); }
    outNote = `${outside.size} outside links: ${ok} work, ${blocked} need a look by hand.`;
  }

  const uniq = a => [...new Set(a.map(x => JSON.stringify(x)))].map(x => JSON.parse(x)), F = uniq(fails), W = uniq(warns);
  let commit = '', dirty = false; try { const g = c => cp.execSync(c, { cwd: repo, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] }).trim(); commit = g('git rev-parse --short HEAD'); dirty = !!g("git status --porcelain -- . ':!website-plan.md' ':!docs'"); } catch {}
  const group = a => { const m = {}; a.forEach(([k, v]) => (m[k] ??= []).push(v)); return Object.entries(m).map(([k, v]) => `- **${k}**\n${v.map(x => '  - ' + (x || '(whole site)')).join('\n')}`).join('\n'); };
  const out = `# Website check\n\nResult: ${F.length ? 'FAIL' : 'PASS'}\nCommit: ${commit || 'unknown'}${dirty ? ' plus unsaved changes' : ''}\nDate: ${new Date().toISOString().slice(0, 10)}\nPages: ${pages.length}, each at 390px, 360px and 1280px wide\n\n## Must fix (${F.length})\n${group(F) || 'Nothing.'}\n\n## Look at by hand (${W.length})\n${group(W) || 'Nothing.'}\n\n## What each form collects\n${[...forms.values()].map(f => `- \`${f.name}\` on ${f.page}: ${f.fields.join(', ')}`).join('\n') || 'No forms.'}\n\n## Outside services the pages contact\n${[...hosts].map(h => '- ' + h).join('\n') || 'None seen.'}\n\n## Not covered here\n- ${outNote}\n- This uses a phone-size Chromium browser, not a real iPhone. Open the preview on a real phone too.\n- Forms were not submitted. Send one marked test through each on the preview.\n- Page speed (Lighthouse) is a separate check.\n`;
  if (opt.report) { const f = path.resolve(repo, opt.report); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, out); }
  console.log(out);
  process.exit(F.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
