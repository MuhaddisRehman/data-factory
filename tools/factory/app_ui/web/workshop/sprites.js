// Workshop sprites: every picture in the workshop, drawn as inline SVG strings.
// One agent rig serves every lane: colours come from CSS custom properties on the wrapper,
// and data-mood / data-pose on the wrapper decide which face and arm parts show (workshop.css).
"use strict";

const LANE_LOOKS = {
    claude: { body: "#f6a98a", accessory: "star" },
    codex: { body: "#8ec8ff", accessory: "cap" },
    gemini: { body: "#c6aaf6", accessory: "sparkles" },
    antigravity: { body: "#f7d06c", accessory: "propeller" },
};
const FALLBACK_BODIES = ["#9fd8a4", "#ffb3c7", "#86dcd3", "#f2b880"];
const FALLBACK_ACCESSORIES = ["leaf", "bow", "beanie"];

function hashText(text) {
    let hash = 0;
    for (const character of text) hash = (hash * 31 + character.charCodeAt(0)) >>> 0;
    return hash;
}

function laneLook(lane) {
    const known = Object.entries(LANE_LOOKS).find(([name]) => lane.toLowerCase().includes(name));
    if (known) return known[1];
    const hash = hashText(lane);
    return {
        body: FALLBACK_BODIES[hash % FALLBACK_BODIES.length],
        accessory: FALLBACK_ACCESSORIES[hash % FALLBACK_ACCESSORIES.length],
    };
}

function lookStyle(lane) {
    return `--body:${laneLook(lane).body}`;
}

const STAR_PATH = (cx, cy, outer, inner) => {
    const points = [];
    for (let index = 0; index < 10; index += 1) {
        const radius = index % 2 ? inner : outer;
        const angle = (Math.PI / 5) * index - Math.PI / 2;
        points.push(`${(cx + radius * Math.cos(angle)).toFixed(1)},${(cy + radius * Math.sin(angle)).toFixed(1)}`);
    }
    return `M${points.join("L")}Z`;
};

const TWINKLE_PATH = (cx, cy, size) =>
    `M${cx} ${cy - size} Q${cx + size * 0.18} ${cy - size * 0.18} ${cx + size} ${cy} ` +
    `Q${cx + size * 0.18} ${cy + size * 0.18} ${cx} ${cy + size} ` +
    `Q${cx - size * 0.18} ${cy + size * 0.18} ${cx - size} ${cy} ` +
    `Q${cx - size * 0.18} ${cy - size * 0.18} ${cx} ${cy - size}Z`;

const ACCESSORIES = {
    star: `<g class="acc acc-star">
        <path class="ink-line" d="M50 8 Q46 -4 51 -13"/>
        <path class="acc-gold" d="${STAR_PATH(51, -21, 11, 5)}"/>
      </g>`,
    cap: `<g class="acc acc-cap">
        <path class="acc-blue" d="M22 25 C22 2 78 2 78 25 Q50 19 22 25Z"/>
        <path class="acc-blue-dark" d="M70 22 Q92 18 99 27 Q84 31 70 27Z"/>
        <circle class="acc-blue-dark" cx="50" cy="5" r="3.5"/>
        <path class="acc-stitch" d="M50 6 L50 21"/>
      </g>`,
    sparkles: `<g class="acc acc-sparkles">
        <path class="acc-twinkle t1" d="${TWINKLE_PATH(24, -6, 10)}"/>
        <path class="acc-twinkle t2" d="${TWINKLE_PATH(79, -14, 7)}"/>
        <path class="acc-twinkle t3" d="${TWINKLE_PATH(58, -26, 5)}"/>
      </g>`,
    propeller: `<g class="acc acc-propeller">
        <path class="ink-line" d="M50 8 L50 -6"/>
        <g class="blades"><ellipse class="acc-red" cx="36" cy="-8" rx="14" ry="4"/><ellipse class="acc-teal" cx="64" cy="-8" rx="14" ry="4"/></g>
        <circle class="acc-gold" cx="50" cy="-8" r="4"/>
      </g>`,
    leaf: `<g class="acc acc-leaf">
        <path class="ink-line" d="M50 8 Q50 -2 54 -8"/>
        <path class="acc-green" d="M54 -8 C62 -22 82 -20 84 -14 C78 -4 62 -2 54 -8Z"/>
      </g>`,
    bow: `<g class="acc acc-bow">
        <path class="acc-pink" d="M50 12 L32 2 Q28 14 32 22 Z"/>
        <path class="acc-pink" d="M50 12 L68 2 Q72 14 68 22 Z"/>
        <circle class="acc-pink-dark" cx="50" cy="12" r="5"/>
      </g>`,
    beanie: `<g class="acc acc-beanie">
        <path class="acc-red" d="M20 27 C18 -2 82 -2 80 27 Q50 21 20 27Z"/>
        <path class="acc-cream" d="M19 22 Q50 15 81 22 L81 29 Q50 23 19 29Z"/>
        <circle class="acc-cream" cx="50" cy="-2" r="7"/>
      </g>`,
};

// The rig. viewBox is 130 × 160 user units drawn at 1:1; the feet touch (65, 154) of the box.
function agentSvg(lane) {
    const accessory = ACCESSORIES[laneLook(lane).accessory] || "";
    return `<svg class="agent-svg" viewBox="-15 -40 130 160" aria-hidden="true">
  <ellipse class="shadow" cx="50" cy="113" rx="30" ry="6"/>
  <g class="squash">
    <g class="flip">
      <g class="feet"><ellipse cx="35" cy="107" rx="12" ry="7"/><ellipse cx="65" cy="107" rx="12" ry="7"/></g>
      <path class="body" d="M50 6 C80 6 92 36 91 66 C90 96 74 110 50 110 C26 110 10 96 9 66 C8 36 20 6 50 6Z"/>
      <ellipse class="belly" cx="50" cy="84" rx="25" ry="19"/>
      <ellipse class="shine" cx="30" cy="27" rx="10" ry="5.5" transform="rotate(-35 30 27)"/>
      ${accessory}
      <g class="face">
        <g class="part eyes eyes-open"><circle cx="35" cy="54" r="7.5"/><circle cx="65" cy="54" r="7.5"/>
          <circle class="glint" cx="37.6" cy="51" r="2.7"/><circle class="glint" cx="67.6" cy="51" r="2.7"/>
          <circle class="glint" cx="33" cy="57" r="1.2"/><circle class="glint" cx="63" cy="57" r="1.2"/></g>
        <g class="part eyes eyes-focused"><path d="M27.5 53 A7.5 7.5 0 0 0 42.5 53 Z"/><path d="M57.5 53 A7.5 7.5 0 0 0 72.5 53 Z"/>
          <circle class="glint" cx="38" cy="55.5" r="1.8"/><circle class="glint" cx="68" cy="55.5" r="1.8"/></g>
        <g class="part eyes-line eyes-happy"><path d="M28 57 Q35 46 42 57"/><path d="M58 57 Q65 46 72 57"/></g>
        <g class="part eyes-line eyes-closed"><path d="M28 53 Q35 60 42 53"/><path d="M58 53 Q65 60 72 53"/></g>
        <g class="part brows brows-worried"><path d="M27 44 Q34 42 42 37"/><path d="M73 44 Q66 42 58 37"/></g>
        <g class="part brows brows-focused"><path d="M28 41 L42 44"/><path d="M72 41 L58 44"/></g>
        <g class="part blush"><ellipse cx="24" cy="66" rx="7" ry="4"/><ellipse cx="76" cy="66" rx="7" ry="4"/></g>
        <path class="part mouth-line m-smile" d="M43 67 Q50 74 57 67"/>
        <path class="part mouth-line m-flat" d="M45 69 L55 69"/>
        <path class="part mouth-line m-frown" d="M43 72 Q50 65 57 72"/>
        <path class="part mouth-line m-wobble" d="M41 70 q2.25 -3 4.5 0 t4.5 0 t4.5 0 t4.5 0"/>
        <g class="part m-grin"><path class="mouth-fill" d="M40 65 Q50 81 60 65 Z"/><ellipse class="tongue" cx="50" cy="73" rx="5" ry="3"/></g>
        <ellipse class="part mouth-fill m-o" cx="50" cy="70" rx="3.5" ry="4"/>
        <ellipse class="part mouth-fill m-yawn" cx="50" cy="71" rx="6" ry="8"/>
        <path class="part sweat" d="M86 24 C86 24 79 33 79 38 a7 7 0 0 0 14 0 C93 33 86 24 86 24Z"/>
        <path class="part tear" d="M33 63 C33 63 29 69 29 72 a4 4 0 0 0 8 0 C37 69 33 63 33 63Z"/>
      </g>
      <g class="clipboard">
        <rect class="clip-board" x="28" y="62" width="44" height="46" rx="5"/>
        <rect class="clip-paper" x="33" y="69" width="34" height="34" rx="2"/>
        <rect class="clip-clip" x="41" y="58" width="18" height="8" rx="3"/>
        <path class="clip-tick k1" d="M37 77 l3 3 6 -6"/><path class="clip-row" d="M50 77 H63"/>
        <path class="clip-tick k2" d="M37 87 l3 3 6 -6"/><path class="clip-row" d="M50 87 H63"/>
        <path class="clip-tick k3" d="M37 97 l3 3 6 -6"/><path class="clip-row" d="M50 97 H63"/>
      </g>
      <g class="arm arm-l"><ellipse cx="11" cy="74" rx="8" ry="12"/></g>
      <g class="arm arm-r"><ellipse cx="89" cy="74" rx="8" ry="12"/></g>
    </g>
  </g>
</svg>`;
}

// A head-only avatar for the storybook feed and the brand mark.
function avatarSvg(lane) {
    return `<svg class="avatar-svg" viewBox="-6 -30 112 100" aria-hidden="true" style="${lookStyle(lane)}">
  <g class="avatar-wrap" data-mood="happy">
    <path class="body" d="M50 6 C80 6 92 36 91 66 L9 66 C8 36 20 6 50 6Z"/>
    <ellipse class="shine" cx="30" cy="27" rx="10" ry="5.5" transform="rotate(-35 30 27)"/>
    ${ACCESSORIES[laneLook(lane).accessory] || ""}
    <circle class="eye-dot" cx="35" cy="48" r="7"/><circle class="eye-dot" cx="65" cy="48" r="7"/>
    <circle class="glint" cx="37.5" cy="45" r="2.5"/><circle class="glint" cx="67.5" cy="45" r="2.5"/>
    <ellipse class="blush-dot" cx="22" cy="58" rx="7" ry="4"/><ellipse class="blush-dot" cx="78" cy="58" rx="7" ry="4"/>
    <path class="mouth-line" d="M44 58 Q50 64 56 58"/>
  </g>
</svg>`;
}

// The desk, seen from the front: lamp on the left, laptop on the right, a mug, and the wooden
// front panel that holds the status screen (an HTML overlay, so its text stays crisp).
function deskSvg() {
    return `<svg class="desk-svg" viewBox="0 0 240 200" aria-hidden="true">
  <g class="desk-lamp">
    <ellipse class="lamp-base" cx="30" cy="72" rx="16" ry="5"/>
    <path class="lamp-arm" d="M30 70 L22 38 L44 20"/>
    <path class="lamp-head" d="M38 12 L62 24 L52 36 Z"/>
    <ellipse class="lamp-bulb" cx="54" cy="32" rx="5" ry="3"/>
  </g>
  <g class="laptop">
    <path class="laptop-lid" d="M176 22 L222 14 L226 66 L180 70 Z"/>
    <circle class="laptop-sticker" cx="201" cy="41" r="7"/>
    <path class="laptop-base" d="M158 70 L230 64 L236 72 L162 78 Z"/>
  </g>
  <g class="mug">
    <path class="mug-cup" d="M70 52 h18 v18 a4 4 0 0 1 -4 4 h-10 a4 4 0 0 1 -4 -4 Z"/>
    <path class="mug-handle" d="M88 56 q8 0 8 7 q0 7 -8 7"/>
    <path class="steam s1" d="M76 46 q-4 -6 0 -12 q4 -6 0 -12"/>
    <path class="steam s2" d="M83 46 q-4 -6 0 -12 q4 -6 0 -12"/>
  </g>
  <path class="desk-top" d="M4 74 H236 L232 92 H8 Z"/>
  <rect class="desk-front" x="10" y="92" width="220" height="100" rx="6"/>
  <rect class="desk-leg" x="14" y="186" width="16" height="12" rx="3"/>
  <rect class="desk-leg" x="210" y="186" width="16" height="12" rx="3"/>
</svg>`;
}

const PARTICLES = {
    heart: `<svg viewBox="0 0 24 24"><path fill="#ff6b8b" stroke="#3b2f3a" stroke-width="1.6" d="M12 21 C5 15 2 12 2 8 a5 5 0 0 1 10 -1 a5 5 0 0 1 10 1 c0 4 -3 7 -10 13Z"/></svg>`,
    sparkle: `<svg viewBox="0 0 24 24"><path fill="#ffd25e" stroke="#3b2f3a" stroke-width="1.4" d="${TWINKLE_PATH(12, 12, 10)}"/></svg>`,
    star: `<svg viewBox="0 0 24 24"><path fill="#ffe07a" stroke="#3b2f3a" stroke-width="1.4" d="${STAR_PATH(12, 12, 10, 4.5)}"/></svg>`,
};

const BELL_SVG = `<svg viewBox="0 0 60 64" aria-hidden="true">
  <rect x="8" y="52" width="44" height="8" rx="4" fill="#8a5a34" stroke="#3b2f3a" stroke-width="2.5"/>
  <g class="bell-body"><path d="M14 50 C14 22 22 12 30 12 C38 12 46 22 46 50 Z" fill="#ffd25e" stroke="#3b2f3a" stroke-width="2.5"/>
  <circle cx="30" cy="9" r="4" fill="#ffd25e" stroke="#3b2f3a" stroke-width="2.5"/>
  <path d="M21 26 Q23 20 27 18" stroke="#fff6c8" stroke-width="3" fill="none" stroke-linecap="round"/></g>
</svg>`;

const PLANT_SVG = `<svg viewBox="0 0 80 110" aria-hidden="true">
  <path d="M40 66 C20 50 10 30 18 12 C30 22 38 40 40 66Z" fill="#8fd19e" stroke="#3b2f3a" stroke-width="2.5"/>
  <path d="M40 66 C58 46 72 34 70 14 C54 22 44 40 40 66Z" fill="#6fbf86" stroke="#3b2f3a" stroke-width="2.5"/>
  <path d="M40 66 C36 44 40 24 44 6 C52 26 48 46 40 66Z" fill="#a6e0b0" stroke="#3b2f3a" stroke-width="2.5"/>
  <path d="M18 64 H62 L56 104 H24 Z" fill="#e58f6b" stroke="#3b2f3a" stroke-width="2.5" stroke-linejoin="round"/>
  <rect x="14" y="60" width="52" height="10" rx="4" fill="#f0a47f" stroke="#3b2f3a" stroke-width="2.5"/>
</svg>`;

const CONFETTI_COLOURS = ["#ff8fab", "#ffd25e", "#8ec8ff", "#9fd8a4", "#c6aaf6"];
