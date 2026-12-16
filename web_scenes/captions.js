// Animated karaoke-style captions in the mobile Shorts/Reels safe zone.
// Avoids bottom UI (y > 1500), top UI (y < 220), and right engagement icons (x > 910).

window.CaptionsFX = (() => {
  function drawCaptions(ctx, captionPayload, t, palette, W, H) {
    const chunks = Array.isArray(captionPayload)
      ? captionPayload
      : (captionPayload && captionPayload.chunks) || [];
    if (!chunks.length) return;

    let activeChunk = null;
    for (let i = 0; i < chunks.length; i++) {
      if (t >= chunks[i].start && t <= chunks[i].end) {
        activeChunk = chunks[i];
        break;
      }
    }
    if (!activeChunk || !activeChunk.words.length) return;

    const words = activeChunk.words;
    // Safe-zone anchor: clear of bottom 420px UI and right-side 170px icon rail
    const centerX = W * 0.46;
    const centerY = H * 0.672;
    const fontSize = 62;
    const gap = 30;
    const maxAllowedWidth = 740;

    // Smooth karaoke chunk entry pop (first 110ms)
    const entryElapsed = Math.max(0, t - activeChunk.start);
    const entryScale = entryElapsed < 0.11
      ? 0.90 + 0.14 * (entryElapsed / 0.11)
      : 1.0;

    ctx.save();
    ctx.translate(centerX, centerY);
    ctx.scale(entryScale, entryScale);
    ctx.translate(-centerX, -centerY);

    ctx.font = `900 ${fontSize}px "Segoe UI", "Arial Black", sans-serif`;
    ctx.textBaseline = "middle";
    ctx.textAlign = "left";

    const widths = words.map((w) => ctx.measureText(w.text).width);
    const totalW = widths.reduce((a, b) => a + b, 0) + gap * (words.length - 1);
    const textScale = totalW > maxAllowedWidth ? maxAllowedWidth / totalW : 1.0;
    const scaledTotalW = totalW * textScale;

    // Subtle frosted safe-zone backing pill
    const padX = 34;
    const padY = 22;
    const pillW = Math.min(maxAllowedWidth + padX * 2, scaledTotalW + padX * 2);
    const pillH = fontSize * textScale + padY * 2;
    ctx.fillStyle = "rgba(4, 7, 15, 0.74)";
    ctx.beginPath();
    ctx.roundRect(centerX - pillW / 2, centerY - pillH / 2, pillW, pillH, 22);
    ctx.fill();

    let cursorX = centerX - scaledTotalW / 2;
    for (let i = 0; i < words.length; i++) {
      const w = words[i];
      const isActive = t >= w.start && t <= w.end;
      const wWidth = widths[i] * textScale;

      ctx.save();
      ctx.translate(cursorX + wWidth / 2, centerY);
      const wordPop = isActive ? 1.10 : 1.0;
      ctx.scale(wordPop * textScale, wordPop * textScale);

      ctx.textAlign = "center";
      ctx.lineWidth = 12;
      ctx.lineJoin = "round";
      ctx.strokeStyle = "#000000";
      ctx.strokeText(w.text, 0, 0);

      // Active word in bright yellow; inactive words in bold white
      ctx.fillStyle = isActive ? "#FFE600" : "#FFFFFF";
      ctx.fillText(w.text, 0, 0);
      ctx.restore();

      cursorX += wWidth + gap * textScale;
    }

    ctx.restore();
  }

  return { drawCaptions };
})();
