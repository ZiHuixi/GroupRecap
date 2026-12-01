(function () {
  'use strict';

  const stage = window.QQ_STAGE;
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const settle = 'cubic-bezier(.18,.75,.24,1)';
  const spring = 'cubic-bezier(.2,.75,.31,1.28)';
  // Individual transform properties keep each sticker's authored angle and placement.
  const effects = {
    fade: { duration: 270, frames: [{ opacity: .3 }, { opacity: 1 }] },
    lift: { duration: 290, frames: [{ opacity: .22, translate: '0 14px' }, { opacity: 1, translate: '0 0' }] },
    left: { duration: 310, frames: [{ opacity: .24, translate: '-20px 0' }, { opacity: 1, translate: '0 0' }] },
    right: { duration: 310, frames: [{ opacity: .24, translate: '20px 0' }, { opacity: 1, translate: '0 0' }] },
    pop: { duration: 340, easing: spring, frames: [{ opacity: .25, scale: '.76', rotate: '9deg' }, { opacity: 1, scale: '1', rotate: '0deg' }] },
    stamp: { duration: 330, easing: spring, frames: [{ opacity: .25, scale: '1.27', rotate: '-8deg' }, { opacity: 1, scale: '1', rotate: '0deg' }] },
    drop: { duration: 370, easing: spring, frames: [{ opacity: .25, translate: '0 -18px', rotate: '-6deg' }, { opacity: 1, translate: '0 0', rotate: '0deg' }] },
    print: { duration: 420, frames: [{ opacity: .32, translate: '0 -9px', scale: '1 .86', transformOrigin: 'top center' }, { opacity: 1, translate: '0 0', scale: '1 1', transformOrigin: 'top center' }] },
    plot: { duration: 460, frames: [{ opacity: .24, translate: '-12px 0', scale: '.96 1' }, { opacity: 1, translate: '0 0', scale: '1 1' }] },
    meter: { duration: 440, frames: [{ transformOrigin: 'left center', scale: '0 1' }, { transformOrigin: 'left center', scale: '1 1' }] },
    rise: { duration: 330, frames: [{ opacity: .27, transformOrigin: 'center bottom', scale: '1 .65' }, { opacity: 1, transformOrigin: 'center bottom', scale: '1 1' }] },
    step: { duration: 390, easing: spring, frames: [{ opacity: .22, translate: '0 27px', scale: '1 .91' }, { opacity: 1, translate: '0 0', scale: '1 1' }] },
    wave: { duration: 520, frames: [{ scale: '.78', rotate: '-17deg' }, { scale: '1', rotate: '9deg', offset: .45 }, { rotate: '-5deg', offset: .73 }, { scale: '1', rotate: '0deg' }] }
  };

  // A cue names the artwork or data it animates, then its effect, delay, and interval between items.
  const scenes = {
    cover: [
      ['.cover-stage-copy', 'lift', 0], ['.cover-face', 'pop', 20], ['.electric-cover-bolt', 'stamp', 105],
      ['.cover-exchange .pop-bubble:first-child', 'left', 105], ['.cover-exchange .pop-bubble:last-child', 'right', 156],
      ['.cover-answer-text', 'lift', 172], ['.cover-info', 'fade', 180]
    ],
    volume: [
      ['.pop-main-count', 'stamp', 36], ['.pop-bubble-orange', 'left', 115], ['.pop-bubble-blue', 'right', 65],
      ['.pop-bubble-green', 'lift', 165], ['.pop-edge-left,.pop-edge-right', 'pop', 145, 65]
    ],
    ranking: [
      ['.podium-trophy', 'pop', 20], ['.podium-card[data-rank="3"]', 'step', 50],
      ['.podium-card[data-rank="2"]', 'step', 108], ['.podium-card[data-rank="1"]', 'step', 170],
      ['.ranking-list:not(.ranking-probe) .ranking-row', 'lift', 165, 27]
    ],
    stickers: [
      ['.sticker-wall > .poster-counter', 'left', 0], ['.sticker-print', 'drop', 40, 27]
    ],
    hours: [
      ['.mountain-svg', 'plot', 25], ['.mountain-dot', 'pop', 290], ['.clock-readout-line', 'lift', 55],
      ['.hours-period-cell', 'step', 115, 32], ['.hours-mood-emoji', 'stamp', 105]
    ],
    cloud: [
      ['.word-board-art', 'left', 0], ['.word-token', 'pop', 25, 13],
      ['.word-evidence-head', 'stamp', 110], ['.word-sample,.word-no-sample', 'left', 145, 34]
    ],
    'long-memes': [
      ['.long-meme-card', 'drop', 24, 29], ['.long-meme-art > .emoji', 'pop', 95, 55]
    ],
    repeat: [
      ['.electric-repeat-entry blockquote', 'print', 45, 60], ['.repeat-duration-track > i', 'meter', 145, 35],
      ['.electric-repeat-face', 'pop', 100], ['.story-list-row', 'lift', 95, 26]
    ],
    names: [
      ['.name-sticker,.name-plate', 'drop', 30, 48], ['.name-message-track > i', 'meter', 150, 22]
    ],
    habits: [
      ['.habit-bubble', 'drop', 24, 44], ['.habit-identity', 'lift', 105, 26],
      ['.punctuation-member', 'lift', 145, 33]
    ],
    pairs: [
      ['.pair-shush,.pair-person-left', 'left', 25, 32], ['.pair-laugh,.pair-person-right', 'right', 42, 32],
      ['.pair-speech,.pair-count', 'stamp', 145, 35], ['.pair-choice', 'lift', 130, 27]
    ],
    inventory: [
      ['.electric-inventory-crowd .emoji', 'pop', 24, 24], ['.electric-rank-row', 'left', 105, 35]
    ],
    actions: [
      ['.action-breakdown-track', 'meter', 20], ['.gesture-strip > .emoji', 'pop', 44, 31],
      ['.action-pair-track > i', 'meter', 120, 36], ['.story-list-row', 'left', 80, 27]
    ],
    calendar: [
      ['.calendar-grid', 'plot', 30], ['.calendar-reading strong', 'stamp', 75], ['.calendar-peak', 'stamp', 295],
      ['.calendar-leader', 'rise', 140, 40]
    ],
    memes: [
      ['.expression-banner > .emoji', 'pop', 15, 42], ['.expression-entry', 'drop', 80, 29],
      ['.expression-favorite', 'left', 55, 27]
    ],
    newcomers: [
      ['.welcome-banner', 'left', 12], ['.welcome-banner > .emoji', 'wave', 85],
      ['.admission-ticket', 'stamp', 70, 45]
    ],
    map: [
      ['.map-quadrants', 'lift', 20], ['.map-mark', 'pop', 8],
      ['.behavior-dot', 'pop', 65, 19], ['.map-reader-name,.map-reader-values', 'lift', 140]
    ],
    surge: [
      ['.surge-wire', 'drop', 25, 35], ['.surge-count-track > i', 'meter', 120, 25],
      ['.story-list-row', 'left', 85, 28]
    ],
    numeric: [
      ['.subtitle-clapper', 'stamp', 10], ['.subtitle-number', 'step', 45], ['.subtitle-excerpt > span', 'print', 80, 52],
      ['.subtitle-notes .story-tab', 'drop', 100, 28]
    ],
    replies: [
      ['.talk-channel h3', 'left', 12, 68], ['.talk-channel-head > .emoji', 'pop', 24, 58],
      ['.talk-voice,.relay-example', 'left', 75, 27], ['.relay-examples + .story-batch', 'lift', 160]
    ],
    lengths: [
      ['.length-distribution', 'left', 48], ['.length-fill', 'meter', 75, 29],
      ['.poster-counter-copy', 'lift', 0]
    ],
    shared: [
      ['.shared-camera,.shared-reaction', 'pop', 30, 55], ['.shared-ticket', 'left', 60, 52],
      ['.shared-frame', 'stamp', 156, 29]
    ],
    links: [
      ['.link-featured-source', 'print', 40], ['.link-featured-track > i,.link-category-fill', 'meter', 138, 32],
      ['.link-ticket', 'drop', 108, 32]
    ],
    faces: [
      ['.face-key > :is(img,span)', 'pop', 24, 28]
    ],
    longreads: [
      ['.letter-cutout', 'left', 30, 65], ['.letter-cutout blockquote', 'print', 120, 50],
      ['.story-list-row', 'lift', 60, 33]
    ],
    oldreplies: [
      ['.old-ticket:first-child', 'left', 28], ['.old-timeline-gap', 'stamp', 128],
      ['.old-ticket:last-child', 'right', 212], ['.old-choices .story-tab', 'lift', 45, 28]
    ],
    forward: [
      ['.dispatch-parcel', 'step', 20, 42], ['.dispatch-voucher-track > i', 'meter', 126, 22],
      ['.dispatch-reaction', 'pop', 108]
    ],
    'details-language': [
      ['.summary-card', 'fade', 25, 37], ['.language-rhythm-bar', 'meter', 145],
      ['.language-rhythm-group', 'drop', 155, 30]
    ],
    'details-social': [
      ['.summary-card:nth-child(odd)', 'left', 25, 52], ['.summary-card:nth-child(even)', 'right', 67, 52]
    ],
    'details-media': [
      ['.summary-card', 'drop', 28, 39], ['.summary-card-with-image .story-image', 'plot', 130]
    ],
    ending: [
      ['.ending-wave', 'wave', 20], ['.ending-dates', 'left', 63],
      ['.ending-metric', 'step', 70, 38], ['.ending-reaction', 'pop', 170]
    ],
    'my-identity': [
      ['.pop-person-avatar,.pop-person-mood', 'pop', 12, 45], ['.pop-person-count', 'stamp', 64],
      ['.pop-person-bubbles > *', 'lift', 82, 37], ['.personal-fact-panel,.pop-person-tags', 'left', 118, 33]
    ],
    'my-gallery': [
      ['.personal-photo-mount > *', 'drop', 18], ['.personal-photo-readout', 'stamp', 65],
      ['.gallery-edge-reaction', 'pop', 78], ['.gallery-chip', 'lift', 90, 40],
      ['.personal-gallery-usage-bar,.personal-glyph-usage-track > i', 'meter', 145]
    ],
    'my-expressions': [
      ['.personal-word-lead', 'stamp', 24], ['.personal-word-reaction', 'pop', 80],
      ['.personal-expression-register .record-sheet blockquote', 'print', 76, 35], ['.personal-word-extra', 'left', 135, 24]
    ],
    'my-rhythm': [
      ['.mountain-svg', 'plot', 16], ['.mountain-dot', 'pop', 220],
      ['.personal-clock-readout', 'lift', 38], ['.personal-vu-owl', 'pop', 82]
    ],
    'my-connections': [
      ['.personal-hub-bar', 'left', 14], ['.personal-network-handshake', 'pop', 75],
      ['.personal-partner', 'right', 75, 28], ['.personal-interaction-table tbody tr', 'lift', 110, 25]
    ],
    'my-lengths': [
      ['.personal-length-value', 'stamp', 23], ['.personal-length-mood,.personal-length-edge', 'pop', 85, 40],
      ['.personal-length-split,.personal-length-ruler', 'plot', 80], ['.personal-length-distribution .personal-length-legend', 'lift', 145]
    ],
    'my-repetition': [
      ['.personal-echo-tally > *', 'step', 25, 46], ['.personal-echo-quote', 'print', 74, 37],
      ['.personal-echo-stamp', 'stamp', 145], ['.personal-echo-empty', 'left', 60]
    ],
    'my-records': [
      ['.record-sheet', 'lift', 18, 45], ['.record-sheet blockquote', 'print', 86, 37],
      ['.personal-fact-panel', 'left', 122, 32]
    ],
    'my-extras': [
      ['.electric-ledger-hero', 'print', 12], ['.electric-ledger-signals .emoji', 'pop', 90, 37],
      ['.personal-ledger-line', 'right', 95, 34]
    ],
    'my-closing': [
      ['.personal-id', 'stamp', 20], ['.closing-portrait-art .emoji', 'wave', 75], ['.personal-keepsake-details', 'lift', 110],
      ['.personal-keepsake-readings', 'left', 145], ['.ending-photos .story-image', 'drop', 175, 35]
    ]
  };

  const playing = new Map();
  const entered = new Set();

  function sceneKey(scene) {
    const layout = stage.layout;
    return JSON.stringify([layout.scope, layout.member || '', scene.dataset.scene]);
  }
  let activeScene = null;
  let preparedScene = null;

  function clear() {
    for (const animation of playing.values()) animation.cancel();
    playing.clear();
    preparedScene = null;
  }

  function animate(target, name, delay, refresh) {
    playing.get(target)?.cancel();
    const { frames, duration, easing = settle } = effects[name];
    const animation = target.animate(frames, {
      duration: refresh ? Math.min(duration, 340) : duration,
      delay,
      easing,
      fill: 'backwards'
    });
    animation.id = 'emoji-pop-' + name;
    playing.set(target, animation);
    const release = () => {
      if (playing.get(target) === animation) playing.delete(target);
    };
    animation.onfinish = release;
    animation.oncancel = release;
  }

  function play(root, scene, refresh = false, entranceDelay = 0) {
    if (!scene || !root?.isConnected || window.QQ_STAGE.layout?.viewport === 'flat' ||
        reducedMotion.matches || typeof Element.prototype.animate !== 'function') return;
    const cues = scenes[scene.dataset.renderer] || [];
    const animated = new Set();
    for (const [selector, effect, start, interval = 0] of cues) {
      const targets = [...root.querySelectorAll(selector)];
      if (root.matches(selector)) targets.unshift(root);
      targets.forEach((target, index) => {
        if (animated.has(target) || target.closest('[hidden]')) return;
        const delay = refresh
          ? Math.min(start * .35 + index * interval, 108)
          : Math.round(Math.min(start + index * interval, Math.max(start, 275)) * .52);
        animate(target, effect, entranceDelay + delay, refresh);
        animated.add(target);
      });
    }
    if (!animated.size) {
      const fallback = refresh ? root.matches('.story-pane') && root : root.querySelector('.story :is(h1,h2)');
      if (fallback) animate(fallback, 'lift', entranceDelay, refresh);
    }
  }

  stage.onBeforePageChange(({ toEl, slideDuration = 0 }) => {
    if (stage.driver !== 'paged' || !toEl || entered.has(sceneKey(toEl)) || reducedMotion.matches) return;
    // Hold the first frame until the slide eases into its last fifth of travel.
    // Both animations share the document timeline, including on slower devices.
    clear();
    preparedScene = toEl;
    play(toEl, toEl, false, Math.round(slideDuration * .72));
  });
  stage.onSceneEnter(scene => {
    activeScene = scene;
    if (!scene) return;
    const key = sceneKey(scene);
    if (preparedScene === scene) {
      preparedScene = null;
      if (!reducedMotion.matches) entered.add(key);
      return;
    }
    clear();
    if (entered.has(key) || reducedMotion.matches) return;
    entered.add(key);
    play(scene, scene);
  });
  reducedMotion.addEventListener?.('change', () => { if (reducedMotion.matches) clear(); });
  window.addEventListener('beforeprint', clear);

  window.QQ_POP_MOTION = {
    refresh(root) {
      if (preparedScene || root.closest('.sc') !== activeScene || !activeScene) return;
      for (const [target, animation] of playing) {
        if (!target.isConnected) animation.cancel();
      }
      play(root, activeScene, true);
    },
    clear
  };
})();
