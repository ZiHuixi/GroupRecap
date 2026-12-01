({index, height, instances}) => {
    const stage = window.QQ_STAGE;
    const root = document.documentElement;
    const scene = stage.deck.querySelectorAll(':scope > [data-scene]')[index];
    const frame = scene.getBoundingClientRect();
    const tolerance = 3;
    const issues = [];
    const widths = {scene: frame.width};
    const label = node => node.dataset.verifyRegion || node.dataset.mod || node.id ||
        `${node.localName}${node.classList.length ? '.' + node.classList[0] : ''}`;
    const add = (code, node, message) => {
        const element = typeof node === 'string' ? node : label(node);
        if (!issues.some(issue => issue.code === code && issue.element === element)) {
            issues.push({code, element, message});
        }
    };
    if (Math.abs(frame.height - height) > tolerance || Math.abs(frame.top) > tolerance || stage.current() !== index) {
        add('page-frame', scene, '屏高与可见区域不符或翻屏未对齐');
    }
    if (scene.scrollWidth > scene.clientWidth + tolerance && !/hidden|clip/.test(getComputedStyle(scene).overflowX)) {
        add('page-width', scene, '页面出现横向溢出');
    }

    const styles = new Map();
    function style(node) {
        if (!styles.has(node)) styles.set(node, getComputedStyle(node));
        return styles.get(node);
    }
    const visible = node => node.checkVisibility({opacityProperty: true, visibilityProperty: true}) &&
        Array.from(node.getClientRects()).some(rect => rect.width > 0 && rect.height > 0);
    const outside = (rect, bounds, inline = true) => rect.top < bounds.top - tolerance ||
        rect.bottom > bounds.bottom + tolerance || (inline &&
            (rect.left < bounds.left - tolerance || rect.right > bounds.right + tolerance));
    const boundsCache = new Map();
    function clipBounds(node) {
        if (node === scene) return frame;
        if (boundsCache.has(node)) return boundsCache.get(node);
        const parent = clipBounds(node.parentElement);
        const bounds = {left: parent.left, right: parent.right, top: parent.top, bottom: parent.bottom};
        const css = style(node);
        if (css.display !== 'contents' && css.display !== 'inline' && css.display !== 'none' &&
            (css.overflowX !== 'visible' || css.overflowY !== 'visible')) {
            const rect = node.getBoundingClientRect();
            // Client sizes exclude borders and scrollbars and are zero for some inline elements.
            if (node.clientWidth && node.clientHeight) {
                if (css.overflowX !== 'visible') {
                    bounds.left = Math.max(bounds.left, rect.left + node.clientLeft);
                    bounds.right = Math.min(bounds.right, rect.right - (parseFloat(css.borderRightWidth) || 0));
                }
                if (css.overflowY !== 'visible') {
                    bounds.top = Math.max(bounds.top, rect.top + node.clientTop);
                    bounds.bottom = Math.min(bounds.bottom, rect.bottom - (parseFloat(css.borderBottomWidth) || 0));
                }
            }
        }
        boundsCache.set(node, bounds);
        return bounds;
    }

    const regions = new Map(Array.from(scene.querySelectorAll('[data-verify-region]'),
        node => [node.dataset.verifyRegion, node]));
    const required = new Set([scene, ...scene.querySelectorAll('[data-verify-required]')]
        .flatMap(owner => (owner.dataset.verifyRequired || '').split(/\s+/).filter(Boolean)));
    for (const key of required) {
        const node = regions.get(key);
        if (!node || !visible(node)) add('required-region', key, '同屏必留区缺失或不可见');
        else if (outside(node.getBoundingClientRect(), clipBounds(node.parentElement))) {
            add('required-region-bounds', node, '同屏必留区越界或被裁切');
        }
    }
    for (const node of scene.querySelectorAll('[data-verify-width]')) {
        if (visible(node)) widths[`column:${node.dataset.verifyWidth}`] = node.getBoundingClientRect().width;
    }
    for (const probe of instances) {
        const owner = probe.slot === null ? scene : scene.querySelector(`[data-slot="${probe.slot}"]`);
        const candidates = owner?.querySelectorAll(`[data-mod="${CSS.escape(probe.module)}"]`) || [];
        if (!Array.from(candidates).some(visible)) add('missing-module', probe.module, '已编排模块未渲染或不可见');
    }

    // Resolve safe-area variables through layout since their values can contain env() or max().
    const safe = document.createElement('div');
    safe.style.cssText = 'position:absolute;visibility:hidden;pointer-events:none;' +
        'padding:var(--report-safe-top,0px) var(--report-safe-inline,0px) var(--report-safe-bottom,0px)';
    document.body.append(safe);
    const padding = getComputedStyle(safe);
    const safeBounds = {top: Math.max(frame.top, parseFloat(padding.paddingTop)),
        bottom: Math.min(frame.bottom, height - parseFloat(padding.paddingBottom)),
        left: Math.max(frame.left, parseFloat(padding.paddingLeft)),
        right: Math.min(frame.right, root.clientWidth - parseFloat(padding.paddingRight))};
    safe.remove();

    for (const node of scene.querySelectorAll('button,a[href],input,select,textarea,[role="button"],[role="tab"],summary')) {
        if (!visible(node) || node.matches(':disabled,[aria-disabled="true"]') ||
            node.closest('[aria-hidden="true"],dialog,[inert]')) continue;
        const rect = node.getBoundingClientRect();
        if (outside(rect, safeBounds) || outside(rect, clipBounds(node.parentElement))) {
            add('control-bounds', node, '操作控件超出安全区或被裁切');
            continue;
        }
        const hit = document.elementFromPoint((rect.left + rect.right) / 2, (rect.top + rect.bottom) / 2);
        if (!node.contains(hit)) add('control-covered', node, '操作控件中心被遮挡');
    }

    const walker = document.createTreeWalker(scene, NodeFilter.SHOW_TEXT);
    const range = document.createRange();
    while (walker.nextNode()) {
        const text = walker.currentNode;
        const node = text.parentElement;
        if (!text.data.trim() || node.closest('[aria-hidden="true"],svg,script,style,dialog,[data-verify-decoration]') ||
            !visible(node)) continue;
        // A deliberate line clamp or ellipsis controls the length of data-dependent labels.
        let inline = true;
        let clamped = false;
        for (let ancestor = node; ancestor !== scene; ancestor = ancestor.parentElement) {
            const css = style(ancestor);
            if (css.textOverflow === 'ellipsis') inline = false;
            if (parseInt(css.webkitLineClamp, 10) > 0 && css.overflowY !== 'visible') clamped = true;
        }
        if (clamped) continue;
        const bounds = clipBounds(node);
        range.selectNodeContents(text);
        const css = style(node);
        // Range boxes include font ascent and descent, which can exceed the CSS line box.
        const lineHeight = parseFloat(css.lineHeight) || 1.2 * parseFloat(css.fontSize);
        const clipped = Array.from(range.getClientRects()).some(rect => {
            if (!rect.width || !rect.height) return false;
            const leading = Math.max(0, (rect.height - lineHeight) / 2);
            return outside({left: rect.left, right: rect.right,
                top: rect.top + leading, bottom: rect.bottom - leading}, bounds, inline);
        });
        if (clipped) add('text-clipped', node, '正文超出屏边界或被容器裁切');
    }
    for (const node of scene.querySelectorAll('*')) {
        if (node.scrollHeight <= node.clientHeight + tolerance || !node.clientHeight ||
            !/^(auto|scroll)$/.test(style(node).overflowY) || !visible(node) ||
            node.closest('dialog,[aria-hidden="true"], [data-verify-decoration]')) continue;
        add('nested-scroll', node, '屏内出现纵向滚动');
    }
    return {issues, widths};
}
