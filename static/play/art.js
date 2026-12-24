// The cat is one SVG with three figures: `side` (walks, runs, leaps, clings),
// `sit` and `sleep`. play.css shows the one that fits the pose and moves it.

const FACE = (blink = "") => `
  <path class="fur" d="M-16-6L-15-25L-4-15H4L15-25L16-6A17 15 0 1 1-16-6z"/>
  <path class="pink" d="M-13-12L-12.500-19L-7-14zM13-12L12.500-19L7-14z"/>
  <path class="stripe" d="M0-14v6M-5-13v4M5-13v4"/>
  <ellipse class="cream" cx="0" cy="5" rx="8" ry="5.500"/>
  <g class="eyes ${blink}"><ellipse class="white" cx="-7" cy="-3" rx="4.200" ry="4.600"/><ellipse class="white" cx="7" cy="-3" rx="4.200" ry="4.600"/>
  <g class="pupils"><ellipse class="ink" cx="-7" cy="-3" rx="2.300" ry="3.600"/><ellipse class="ink" cx="7" cy="-3" rx="2.300" ry="3.600"/></g></g>
  <path class="pink" d="M-2.500 1.500h5L0 4.500z"/>
  <path class="line" d="M0 4.500v1.500M0 6q-2 2.500-4 1M0 6q2 2.500 4 1M-10 3l-10-2M-10 6l-9 2M10 3l10-2M10 6l9 2"/>`;

export const CAT = `
<svg viewBox="0 0 120 96" width="120" height="96">
  <g class="side">
    <path class="tail" d="M26 52C10 50 14 30 4 24"/>
    <g class="leg far back"><path d="M38 58V84h4"/></g>
    <g class="leg far front"><path d="M82 58V84h4"/></g>
    <g class="trunk">
      <path class="fur" d="M24 54C22 38 36 38 52 40C70 42 84 34 94 42C100 52 94 66 82 67C64 72 48 70 36 69C28 68 25 62 24 54z"/>
      <path class="cream" d="M44 69.500C58 72 70 70 82 67C76 61 54 62 44 69.500z"/>
      <path class="stripe" d="M38 41v9M48 40v11M58 41v10M68 40v9"/>
    </g>
    <g class="leg near back"><path d="M32 58V86h4"/></g>
    <g class="leg near front"><path d="M88 58V86h4"/></g>
    <g class="head" transform="translate(98 38)"><g>${FACE()}</g></g>
  </g>
  <g class="sit">
    <path class="tail" d="M78 84C100 88 106 70 96 60"/>
    <path class="fur" d="M60 40C78 42 86 66 84 84Q83 90 74 90H46Q37 90 36 84C34 66 42 42 60 40z"/>
    <path class="cream" d="M60 50C68 52 70 66 68 76H52C50 66 52 52 60 50z"/>
    <path class="stripe" d="M80 62h-7M83 71h-8M40 62h7M37 71h8"/>
    <g class="leg"><path d="M53 68V86"/><path d="M67 68V86"/></g>
    <g class="head" transform="translate(60 34)"><g>${FACE("blink")}</g></g>
    <path class="wash" d="M76 62V82"/>
  </g>
</svg>`;

export const BED = `
<svg viewBox="0 0 72 60" width="72" height="60" aria-hidden="true">
  <ellipse class="bed-in" cx="36" cy="40" rx="30" ry="12"/>
  <g class="sleeper">
    <path class="fur" d="M12 40C10 22 26 16 40 18C56 20 62 32 60 42z"/>
    <path class="stripe" d="M34 19v7M42 19v7M50 22l-2 6"/>
    <g transform="translate(23 32) scale(.72)">
      <path class="fur" d="M-16-6L-15-25L-4-15H4L15-25L16-6A17 15 0 1 1-16-6z"/>
      <path class="pink" d="M-13-12L-12.500-19L-7-14zM13-12L12.500-19L7-14zM-2.500 1.500h5L0 4.500z"/>
      <path class="line" d="M-10-3q3 3 6 0M4-3q3 3 6 0"/>
    </g>
    <text x="44" y="14">z</text><text x="53" y="9">z</text>
  </g>
  <path class="bed-out" d="M4 38Q36 56 68 38L64 52Q62 58 54 58H18Q10 58 8 52z"/>
  <path class="bed-paw" d="M36 53.500c-3 0-4.500-1.200-4-2.700.4-1.300 2-2.600 4-2.600s3.600 1.300 4 2.600c.5 1.500-1 2.700-4 2.700z"/>
</svg>`;

export const BALL = (radius) => `
<svg viewBox="-20 -20 40 40" width="${radius * 2}" height="${radius * 2}">
  <circle class="yarn" r="19"/>
  <path class="strand" d="M-17-8Q0-20 16-9M-19 0Q0-13 19-2M-17 8Q2-5 18 6M-8 17Q-13 0-5-18M1 19Q-5 2 4-19M10 16Q5 4 13-14"/>
</svg>`;
