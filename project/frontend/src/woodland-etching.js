import './forest-interlude.css';

// A woodland variation on the Layered Peaks template (https://haikei.app/).
// Draw on transparent paper; the marketing page supplies the sky and the mist.
function ridge({ base, wave, phase, step, size, ink, depth }) {
  const ground = x => base + wave * Math.sin(x / 180 + phase) + 8 * Math.sin(x / 72 + phase);
  const points = [];
  const trees = [];
  for (let x = -100; x <= 1560; x += 8) points.push(`${x},${ground(x).toFixed(1)}`);
  for (let i = 0; i * step < 1660; i++) {
    const x = i * step - 100 + Math.sin(i * 17.1) * step * .38;
    const height = size * (.52 + .48 * Math.cos(i * 3.72 + phase) ** 2);
    trees.push(`<use href="#woodland-fir" transform="translate(${x.toFixed(1)} ${ground(x).toFixed(1)}) scale(${(height / 64).toFixed(3)})"/>`);
  }
  return `<g class="woodland-ridge" style="--travel:${depth}px" fill="${ink}"><polygon points="${points.join(' ')} 1560,360 -100,360"/>${trees.join('')}</g>`;
}

export function woodlandEtching() {
  return `<div class="forest-interlude" aria-hidden="true"><svg viewBox="0 0 1440 320" preserveAspectRatio="xMidYMid slice" focusable="false">
    <defs><g id="woodland-fir"><path d="M0 1l-.8-12-12 2 7-7-10 2 10-10-7 2 8-10-6 2 7-10-4 1 6-10-2 .7 3-15 2 14-1.5-.5 5 9-3-1 6 9-4-1 7 9-6-2 9 10-7-2 9 8-11-2L1 1Z"/></g></defs>
    <circle cx="894" cy="96" r="35" fill="#d9bb80" opacity=".46"/><circle cx="894" cy="96" r="45" fill="none" stroke="#bd9d5f" stroke-width=".65" opacity=".5"/>
    <path d="M-90 178Q160 76 350 147T748 133T1120 118T1530 147V330H-90Z" fill="#dbe2ce"/>
    ${ridge({base:175,wave:22,phase:.6,step:11,size:20,ink:'#bacbb7',depth:4})}
    ${ridge({base:212,wave:25,phase:2.9,step:15,size:39,ink:'#91ae98',depth:10})}
    ${ridge({base:278,wave:38,phase:4.4,step:21,size:84,ink:'#526f60',depth:20})}
    </svg></div>`;
}
