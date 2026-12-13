import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { homedir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const APP_DIR = process.env.APP_DIR;
if (!APP_DIR) throw new Error('APP_DIR must point at the app that depends on @playwright/test');
const { chromium } = createRequire(join(APP_DIR, 'noop.js'))('@playwright/test');

// This ffmpeg build has no libfreetype, so no drawtext filter. Rendering the
// cards in the browser also keeps their type identical to the captions.
// Subtitles say which ref is on screen, so they stay generic. Naming the
// specific change here is how a card from a previous video ends up in the next
// one; override per video if a name really helps.
const CARDS = [
  {
    card: 'before',
    file: 'card-before.png',
    title: process.env.CARD_BEFORE ?? 'Before the fix',
    sub: process.env.CARD_BEFORE_SUB ?? 'on main',
  },
  {
    card: 'after',
    file: 'card-after.png',
    title: process.env.CARD_AFTER ?? 'After the fix',
    sub: process.env.CARD_AFTER_SUB ?? 'on the fix branch',
  },
];

const outDir = join(here, 'cards');
mkdirSync(outDir, { recursive: true });

const themePath = () => {
  const explicit = process.env.CARD_THEME;
  if (explicit === 'default') return null;
  if (explicit) {
    if (!existsSync(explicit)) throw new Error(`CARD_THEME file not found: ${explicit}`);
    return explicit;
  }
  const shared = join(process.env.DONE_VIDEO_HOME || join(homedir(), '.done-video'), 'cards.css');
  return existsSync(shared) ? shared : null;
};
const theme = themePath();
const css = theme ? readFileSync(theme, 'utf8') : '';

const html = `<!doctype html>
<meta charset="utf-8">
<style>
  html,body { margin:0; height:100%; }
  body[data-card="before"] { --outcome:"❌"; }
  body[data-card="after"] { --outcome:"✅"; }
  body {
    --emoji-font:"Apple Color Emoji","Segoe UI Emoji","Noto Color Emoji",sans-serif;
    background:#111214;
    color:#fff;
    display:flex;
    flex-direction:column;
    align-items:center;
    justify-content:center;
    gap:18px;
    font-family:ui-sans-serif,system-ui,-apple-system,sans-serif;
  }
  h1 { margin:0; font-size:82px; font-weight:600; letter-spacing:-.02em; }
  p  { margin:0; font-size:34px; font-weight:400; color:#9aa0a6; }
  .rule { width:120px; height:4px; background:#ec4815; border-radius:2px; }
</style>
<div class="rule"></div>
<h1></h1>
<p></p>`;

function drawCursor() {
  const accent = getComputedStyle(document.querySelector('.rule'));
  const canvas = document.createElement('canvas');
  canvas.width = 80;
  canvas.height = 160;
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = '#ec4815';
  if (accent.backgroundColor !== 'rgba(0, 0, 0, 0)') ctx.fillStyle = accent.backgroundColor;
  ctx.fillStyle = accent.getPropertyValue('--cursor-color').trim();
  ctx.lineJoin = 'round';
  const arrow = new Path2D('M0 0 L0 39 L10 29 L18 47 L27 43 L19 26 L34 26 Z');

  // The two poses share a tip so the arrow stays on the target during a press.
  for (const pressed of [false, true]) {
    ctx.save();
    ctx.translate(24, pressed ? 104 : 24);
    if (pressed) {
      ctx.beginPath();
      ctx.arc(0, 0, 19, 0, Math.PI * 2);
      ctx.lineWidth = 6;
      ctx.strokeStyle = 'white';
      ctx.stroke();
      ctx.lineWidth = 3;
      ctx.strokeStyle = ctx.fillStyle;
      ctx.stroke();
      ctx.scale(.8, .8);
    }
    ctx.shadowColor = 'rgba(0,0,0,.65)';
    ctx.shadowOffsetY = 2;
    ctx.shadowBlur = 4;
    ctx.strokeStyle = 'white';
    ctx.lineWidth = 6;
    ctx.stroke(arrow);
    ctx.shadowColor = 'transparent';
    ctx.fill(arrow);
    ctx.restore();
  }
  return canvas.toDataURL().split(',')[1];
}

// A form submission can replace the whole document while its keycap is still visible.
async function renderKeycaps(page) {
  await page.setContent(`<!doctype html>
    <style>
      body { margin:0; }
      div { width:max-content; padding:24px; }
      kbd {
        display:block; padding:14px 28px; border-radius:16px;
        color:white; background:#202126; border:2px solid #ffffff66;
        box-shadow:0 5px 0 #101115, 0 9px 16px #0004;
        font:600 44px/1.12 system-ui, sans-serif;
      }
    </style>
    <div><kbd></kbd></div>`);
  for (const segment of ['intro', 'before', 'after']) {
    const path = join(here, 'clips', `${segment}.timeline.calibrated.json`);
    if (!existsSync(path)) continue;
    const { keycaps = [] } = JSON.parse(readFileSync(path, 'utf8'));
    for (const [index, { label }] of keycaps.entries()) {
      await page.locator('kbd').evaluate((el, text) => { el.textContent = text; }, label);
      await page.locator('div').screenshot({
        path: join(outDir, `keycap-${segment}-${index}.png`), omitBackground: true,
      });
    }
  }
}

const browser = await chromium.launch();
try {
  const context = await browser.newContext({ viewport: { width: 1920, height: 1080 }, offline: true });
  await context.route('**/*', (route) => route.abort());
  const page = await context.newPage();
  for (const card of CARDS) {
    await page.setContent(html);
    await page.evaluate(async ({ card, title, sub, css }) => {
      document.body.dataset.card = card;
      document.querySelector('h1').textContent = title;
      document.querySelector('p').textContent = sub;
      const style = document.createElement('style');
      style.textContent = css;
      document.head.append(style);
      await document.fonts.ready;
    }, { ...card, css });
    await page.screenshot({ path: join(outDir, card.file) });
    const cursor = await page.evaluate(drawCursor);
    writeFileSync(join(outDir, `cursor-${card.card}.png`), Buffer.from(cursor, 'base64'));
    console.log(`wrote cards/${card.file}`);
  }
  await renderKeycaps(page);
} finally {
  await browser.close();
}
