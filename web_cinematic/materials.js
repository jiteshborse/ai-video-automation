import * as THREE from 'three';

function makeCanvas(size = 512) {
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  return { canvas, ctx: canvas.getContext('2d') };
}

export function createGridTexture(baseHex = '#111827', lineHex = '#38bdf8', repeat = 10) {
  const { canvas, ctx } = makeCanvas(512);
  ctx.fillStyle = baseHex;
  ctx.fillRect(0, 0, 512, 512);

  // Subtle surface grain
  for (let i = 0; i < 1800; i += 1) {
    const x = (i * 73) % 512;
    const y = (i * 137) % 512;
    ctx.fillStyle = i % 2 === 0 ? 'rgba(255,255,255,0.025)' : 'rgba(0,0,0,0.06)';
    ctx.fillRect(x, y, 2, 2);
  }

  ctx.strokeStyle = lineHex;
  ctx.globalAlpha = 0.22;
  ctx.lineWidth = 2;
  const step = 64;
  for (let p = 0; p <= 512; p += step) {
    ctx.beginPath();
    ctx.moveTo(p, 0);
    ctx.lineTo(p, 512);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(0, p);
    ctx.lineTo(512, p);
    ctx.stroke();
  }
  ctx.globalAlpha = 1.0;

  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(repeat, repeat);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

export function createWoodPlankTexture(baseHex = '#4a2e1b', seamHex = '#1f1209') {
  const { canvas, ctx } = makeCanvas(512);
  ctx.fillStyle = baseHex;
  ctx.fillRect(0, 0, 512, 512);

  for (let row = 0; row < 8; row += 1) {
    const y = row * 64;
    ctx.fillStyle = row % 2 === 0 ? 'rgba(255,255,255,0.03)' : 'rgba(0,0,0,0.05)';
    ctx.fillRect(0, y, 512, 64);

    // Grain streaks
    ctx.strokeStyle = 'rgba(255,220,180,0.07)';
    ctx.lineWidth = 1.5;
    for (let g = 0; g < 6; g += 1) {
      ctx.beginPath();
      ctx.moveTo(0, y + 8 + g * 9);
      ctx.bezierCurveTo(160, y + 4 + g * 9, 340, y + 12 + g * 9, 512, y + 7 + g * 9);
      ctx.stroke();
    }

    ctx.fillStyle = seamHex;
    ctx.fillRect(0, y, 512, 3);
    const stagger = (row % 2) * 180 + 90;
    ctx.fillRect(stagger % 512, y, 3, 64);
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(4, 4);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

export function createWindowGridTexture(wallHex = '#0f172a', glowHex = '#38bdf8') {
  const { canvas, ctx } = makeCanvas(256);
  ctx.fillStyle = wallHex;
  ctx.fillRect(0, 0, 256, 256);

  for (let r = 0; r < 12; r += 1) {
    for (let c = 0; c < 6; c += 1) {
      const lit = ((r * 7 + c * 13) % 5) !== 0;
      ctx.fillStyle = lit ? glowHex : 'rgba(15, 23, 42, 0.9)';
      ctx.globalAlpha = lit ? (0.45 + ((r + c) % 3) * 0.18) : 0.9;
      ctx.fillRect(10 + c * 40, 8 + r * 20, 26, 12);
    }
  }
  ctx.globalAlpha = 1.0;

  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(1, 2);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

export function createSkyDome(topColor = '#070b16', horizonColor = '#1a2b45') {
  const geo = new THREE.SphereGeometry(85, 32, 20);
  const mat = new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    uniforms: {
      uTopColor: { value: new THREE.Color(topColor) },
      uHorizonColor: { value: new THREE.Color(horizonColor) },
    },
    vertexShader: `
      varying vec3 vWorldPos;
      void main() {
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vWorldPos = wp.xyz;
        gl_Position = projectionMatrix * viewMatrix * wp;
      }
    `,
    fragmentShader: `
      uniform vec3 uTopColor;
      uniform vec3 uHorizonColor;
      varying vec3 vWorldPos;
      void main() {
        float h = normalize(vWorldPos).y;
        float t = smoothstep(-0.15, 0.65, h);
        vec3 col = mix(uHorizonColor, uTopColor, t);
        gl_FragColor = vec4(col, 1.0);
      }
    `,
  });
  return new THREE.Mesh(geo, mat);
}
