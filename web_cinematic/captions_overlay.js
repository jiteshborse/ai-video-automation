function roundRectPath(ctx, x, y, w, h, r) {
  const rr = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + rr, y);
  ctx.arcTo(x + w, y, x + w, y + h, rr);
  ctx.arcTo(x + w, y + h, x, y + h, rr);
  ctx.arcTo(x, y + h, x, y, rr);
  ctx.arcTo(x, y, x + w, y, rr);
  ctx.closePath();
}

export function renderCaptionsOverlay(canvas, timingPayload, showMeta, tSeconds, activeScene) {
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  // Subtle top cinematic style tag (kept in top safe area, below mobile status notch)
  if (showMeta && showMeta.title) {
    const tagText = `${showMeta.reference_channel || 'Cinematic 3D'}`.toUpperCase();
    ctx.save();
    const fontSize = Math.round(w * 0.024);
    ctx.font = `700 ${fontSize}px "Segoe UI", Arial, sans-serif`;
    const metrics = ctx.measureText(tagText);
    const padX = Math.round(w * 0.025);
    const pillW = metrics.width + padX * 2;
    const pillH = Math.round(fontSize * 1.9);
    const px = (w - pillW) / 2;
    const py = Math.round(h * 0.055);
    ctx.fillStyle = 'rgba(8, 13, 24, 0.62)';
    ctx.strokeStyle = 'rgba(255, 255, 255, 0.18)';
    ctx.lineWidth = Math.max(1, w * 0.002);
    roundRectPath(ctx, px, py, pillW, pillH, pillH / 2);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = '#e2e8f0';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(tagText, w / 2, py + pillH / 2 + 1);
    ctx.restore();
  }

  // Locate active karaoke chunk from Whisper/Kokoro timing payload
  const chunks = (timingPayload && Array.isArray(timingPayload.chunks)) ? timingPayload.chunks : [];
  let activeChunk = null;
  for (const chunk of chunks) {
    const words = chunk.words || [];
    if (!words.length) continue;
    const cStart = chunk.start ?? words[0].start;
    const cEnd = (chunk.end ?? words[words.length - 1].end) + 0.14;
    if (tSeconds >= cStart - 0.04 && tSeconds <= cEnd) {
      activeChunk = chunk;
      break;
    }
  }

  // Fallback to current scene's narration snippet if timing chunks haven't started
  if (!activeChunk && activeScene && activeScene.narration) {
    const snippetWords = activeScene.narration.split(/\s+/).slice(0, 4).map((word, idx) => ({
      word,
      active: idx === 0,
    }));
    drawWordLine(ctx, w, h, snippetWords);
    return;
  }

  if (!activeChunk) return;

  const words = (activeChunk.words || []).map((item) => {
    const wStart = Number(item.start || 0);
    const wEnd = Number(item.end || 0);
    return {
      word: String(item.word || item.text || '').trim(),
      active: tSeconds >= wStart - 0.02 && tSeconds <= wEnd + 0.05,
    };
  }).filter((item) => item.word.length > 0);

  if (!words.length) return;
  drawWordLine(ctx, w, h, words);
}

function drawWordLine(ctx, w, h, words) {
  ctx.save();
  const baseFont = Math.round(w * 0.064);
  const spaceW = Math.round(w * 0.030);

  ctx.font = `900 ${baseFont}px "Montserrat", "Arial Black", "Segoe UI", sans-serif`;
  ctx.textBaseline = 'middle';
  ctx.textAlign = 'left';

  // Wrap into 1-2 lines within mobile safe margin (82% width)
  const maxLineW = w * 0.80;
  const lines = [[]];
  let curLineW = 0;
  for (const item of words) {
    const tw = ctx.measureText(item.word.toUpperCase()).width;
    if (lines[lines.length - 1].length > 0 && curLineW + spaceW + tw > maxLineW) {
      lines.push([item]);
      curLineW = tw;
    } else {
      if (lines[lines.length - 1].length > 0) curLineW += spaceW;
      lines[lines.length - 1].push(item);
      curLineW += tw;
    }
  }

  const lineH = baseFont * 1.24;
  // Safe vertical placement: ~72% of 9:16 screen, safely above YouTube/IG lower UI overlays
  const startY = h * 0.72 - ((lines.length - 1) * lineH) / 2;

  lines.forEach((line, li) => {
    const upperTokens = line.map((wObj) => wObj.word.toUpperCase());
    const tokenWidths = upperTokens.map((tok) => ctx.measureText(tok).width);
    const totalW = tokenWidths.reduce((a, b) => a + b, 0) + spaceW * Math.max(0, line.length - 1);
    let cursorX = (w - totalW) / 2;
    const cy = startY + li * lineH;

    line.forEach((wObj, wi) => {
      const tok = upperTokens[wi];
      const scale = wObj.active ? 1.06 : 1.0;
      const cx = cursorX + tokenWidths[wi] / 2;

      ctx.save();
      ctx.translate(cx, cy);
      ctx.scale(scale, scale);

      ctx.lineJoin = 'round';
      ctx.miterLimit = 2;
      ctx.shadowColor = 'rgba(0, 0, 0, 0.85)';
      ctx.shadowBlur = Math.round(w * 0.014);
      ctx.shadowOffsetY = Math.round(w * 0.005);

      ctx.strokeStyle = '#070b14';
      ctx.lineWidth = Math.max(5, Math.round(baseFont * 0.22));
      ctx.strokeText(tok, -tokenWidths[wi] / 2, 0);

      ctx.fillStyle = wObj.active ? '#FFE600' : '#FFFFFF';
      ctx.fillText(tok, -tokenWidths[wi] / 2, 0);
      ctx.restore();

      cursorX += tokenWidths[wi] + spaceW;
    });
  });

  ctx.restore();
}
