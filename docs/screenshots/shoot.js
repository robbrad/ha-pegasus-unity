// Onboards the throw-away Home Assistant, puts the sample card on a dashboard and takes the README screenshots.
const { chromium } = require('playwright');
const fs = require('fs');

const BASE = process.env.HA_URL;
const OUT = process.env.OUT_DIR;
const CLIENT = `${BASE}/`;

async function api(path, body, token, form) {
  const headers = token ? { Authorization: `Bearer ${token}` } : {};
  const init = { method: body === undefined && !form ? 'GET' : 'POST', headers };
  if (form) { init.body = new URLSearchParams(form); }
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(body); }
  const res = await fetch(BASE + path, init);
  if (!res.ok) throw new Error(`${path}: HTTP ${res.status} ${await res.text()}`);
  return res.json();
}

async function until(what, test, seconds = 120) {
  for (let i = 0; i < seconds; i++) {
    try { const v = await test(); if (v) return v; } catch (e) { /* not yet */ }
    await new Promise(r => setTimeout(r, 1000));
  }
  throw new Error(`gave up waiting for ${what}`);
}

(async () => {
  await until('Home Assistant', () => api('/api/onboarding'));
  const { auth_code } = await api('/api/onboarding/users', { client_id: CLIENT, name: 'Demo', username: 'demo', password: 'demo-password-not-secret', language: 'en' });
  const tokens = await api('/auth/token', undefined, null, { grant_type: 'authorization_code', code: auth_code, client_id: CLIENT });
  const t = tokens.access_token;
  await api('/api/onboarding/core_config', {}, t);
  await api('/api/onboarding/analytics', {}, t);
  await api('/api/onboarding/integration', { client_id: CLIENT, redirect_uri: `${BASE}/?auth_callback=1` }, t);
  await until('the demo devices', async () => (await api('/api/states', undefined, t)).some(s => s.entity_id === 'switch.gt81_12_v_outputs' && s.state === 'on'));

  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 2 });
  await page.goto(`${BASE}/onboarding.html`);
  await page.evaluate(([tokens, base, client]) => localStorage.setItem('hassTokens', JSON.stringify({
    ...tokens, hassUrl: base, clientId: client, expires: Date.now() + tokens.expires_in * 1000,
  })), [tokens, BASE, CLIENT]);
  await page.goto(`${BASE}/home`);
  await page.waitForFunction(() => document.querySelector('home-assistant')?.hass?.connected, null, { timeout: 60000 });
  const ws = (msg) => page.evaluate((m) => document.querySelector('home-assistant').hass.callWS(m), msg);

  const card = JSON.parse(fs.readFileSync('/work/card.json', 'utf8'));
  await ws({ type: 'lovelace/dashboards/create', url_path: 'observatory-power', title: 'Observatory', icon: 'mdi:telescope', mode: 'storage', show_in_sidebar: true });
  await ws({ type: 'lovelace/config/save', url_path: 'observatory-power', config: { views: [{ title: 'Power', path: 'power', cards: [card] }] } });
  await page.setViewportSize({ width: 460, height: 900 });
  await page.goto(`${BASE}/observatory-power/power`);
  await page.waitForTimeout(6000);
  const view = page.locator('hui-vertical-stack-card').first();
  await view.screenshot({ path: `${OUT}/card.png` });

  await page.setViewportSize({ width: 1280, height: 900 });
  const devices = await ws({ type: 'config/device_registry/list' });
  for (const [name, file] of [['GT81', 'device-ppba.png'], ['Imaging rig', 'device-upbv3.png']]) {
    const device = devices.find(d => d.name === name);
    await page.goto(`${BASE}/config/devices/device/${device.id}`);
    await page.waitForTimeout(5000);
    await page.screenshot({ path: `${OUT}/${file}` });
  }
  await page.goto(`${BASE}/config/integrations/integration/pegasus_unity`);
  await page.waitForTimeout(5000);
  await page.screenshot({ path: `${OUT}/integration.png` });
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
