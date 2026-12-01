"""Browser checks for the member picker and PNG download contract."""
import json
import re
from hashlib import sha256
from pathlib import Path

from PIL import Image


POSTER_WIDTH = 1080
MISSING_POSTER_SCOPES = '清单必须声明 posterScopes；没有 PNG 海报时使用 []。见开发套件 READER-UI.md'
MISSING_READER = '入口的 html 元素必须声明 data-report-reader。见开发套件 CONTRACT.md'

# Sizes are CSS viewports, independent of device pixel ratio.
READER_VIEWPORTS = (
    (360, 780), (390, 844), (430, 932), (667, 375), (768, 1024), (1440, 900),
)


def check_reader_layout(page, width, height, *, check_credit):
    return page.evaluate(r'''({width, height, checkCredit}) => {
      const root = document.documentElement;
      if (!root.hasAttribute('data-report-reader') || root.dataset.reportViewport !== 'deck')
        return ['共享阅读容器未启动'];
      const issues = [];
      const tolerance = 2;
      const deck = document.getElementById('deck');
      const scenes = [...deck.querySelectorAll(':scope > [data-scene]')];
      const portrait = width <= 600 && width < height;
      const available = root.clientWidth;
      if (root.scrollWidth > available + tolerance) issues.push('报告出现横向滚动');
      for (const scene of scenes) {
        const box = scene.getBoundingClientRect();
        const centered = Math.abs(box.left - (available - box.right)) <= tolerance;
        if (portrait && (Math.abs(box.width - available) > tolerance || Math.abs(box.left) > tolerance))
          issues.push(scene.dataset.scene + ' · 手机竖屏没有占满可用宽度');
        if (!portrait && (!centered || box.width < Math.min(320, available) - tolerance
            || available >= 768 && box.width >= available - tolerance))
          issues.push(scene.dataset.scene + ' · 宽屏没有居中留白，或矮屏将页面缩得过窄');
        if (box.height < root.clientHeight - tolerance)
          issues.push(scene.dataset.scene + ' · 页面低于可用视口高度');
      }
      if (checkCredit && scenes.length) {
        const finalScene = scenes.at(-1);
        const credit = finalScene.querySelector('[data-report-credit]');
        const project = credit?.querySelector('a[data-report-credit-project]');
        const linkBox = project?.getBoundingClientRect();
        const sceneBox = finalScene.getBoundingClientRect();
        const visibility = {opacityProperty: true, visibilityProperty: true};
        if (!project?.textContent.includes('GroupRecap') || !project.checkVisibility(visibility) ||
            !linkBox.width || linkBox.bottom > sceneBox.bottom + tolerance ||
            linkBox.top < sceneBox.top + sceneBox.height / 2 ||
            project.getAttribute('href') !== window.__REPORT_DATA__?.attribution?.project?.url)
          issues.push('最后一屏缺少可见的 GroupRecap 项目链接');
        const author = window.__REPORT_DATA__?.attribution?.author;
        const publicCredit = credit?.querySelector('[data-report-credit-author]');
        if (author && (!publicCredit?.textContent.includes(author.name) || !publicCredit.checkVisibility(visibility)))
          issues.push('最后一屏缺少已声明的公开主题作者');
      }
      const arrows = '[←↑→↓↖↗↘↙↔↕↩↪⬅⬆⬇➡]';
      const edgeArrow = new RegExp('^' + arrows + '(?:[\\uFE0E\\uFE0F])?(?:\\s|$)|\\s' + arrows + '(?:[\\uFE0E\\uFE0F])?$');
      const rawArrows = [...deck.querySelectorAll('button, a, summary')]
        .find(control => edgeArrow.test(control.textContent.trim()));
      if (rawArrows) issues.push('操作控件使用了字符箭头：' + rawArrows.textContent.trim().slice(0, 48));
      const unnamed = [...deck.querySelectorAll('button:has(.report-icon), a:has(.report-icon)')]
        .find(control => !control.textContent.trim() && !control.getAttribute('aria-label')
          && !control.getAttribute('aria-labelledby'));
      if (unnamed) issues.push('纯图标控件缺少可访问名称');
      return issues;
    }''', {'width': width, 'height': height, 'checkCredit': check_credit})


def show_paged_scene(locator):
    locator.evaluate("""element => {
        const stage = window.QQ_STAGE;
        if (stage?.driver !== 'paged') return;
        const scene = element.closest('[data-scene]');
        const scenes = [...stage.deck.querySelectorAll(':scope > [data-scene]')];
        const index = scenes.indexOf(scene);
        if (index >= 0) stage.goTo(index, {instant: true});
    }""")


def check_picker(page, roster, expect):
    opener = page.locator('[data-member-picker="open"]:visible').first
    dialog = page.locator('dialog[data-member-picker="dialog"][open]')
    show_paged_scene(opener)
    opener.click()
    search = dialog.locator('input[type="search"][data-member-picker="search"]')
    focus = dialog.locator('[autofocus]').first if dialog.locator('[autofocus]').count() else search
    expect(focus).to_be_focused()
    rows = dialog.locator('button[data-member-picker="option"]')
    expect(rows.first).to_be_visible()
    pid = rows.first.get_attribute('data-pid')
    names = {member['pid']: member['name'] for member in roster}
    if pid not in names:
        raise ValueError('选人名单包含发布名单之外的成员')

    query = '__grouprecap_no_match__'
    while any(query in name.casefold() for name in names.values()):
        query += '_'
    search.fill(query)
    expect(rows).to_have_count(0)
    status = dialog.locator('[data-member-picker="status"][role="status"]')
    expect(status).to_have_text(re.compile(r'\S'))
    page.keyboard.press('Escape')
    expect(dialog).to_have_count(0)
    expect(opener).to_be_focused()

    second = next((other for other in names if other != pid), None)
    for member in (pid, second) if second is not None else (pid,):
        opener.click()
        expect(focus).to_be_focused()
        search.fill(names[member])
        rows.and_(dialog.locator(f'[data-pid={json.dumps(member, ensure_ascii=False)}]')).click()
        expect(dialog).to_have_count(0)
        expect(page.locator(f'[data-reader-member={json.dumps(member, ensure_ascii=False)}]:visible')).to_have_count(1)

    page.locator('[data-member-picker="return"]:visible').first.click()
    expect(page.locator('[data-reader-member]:visible')).to_have_count(0)
    expect(opener).to_be_visible()


def check_poster(page, expect):
    opener = page.locator('[data-poster="open"]:visible').first
    dialog = page.locator('dialog[data-poster="dialog"][open]')
    downloads = []

    def record_download(download):
        downloads.append(download)

    page.on('download', record_download)
    try:
        show_paged_scene(opener)
        opener.click()
        preview = dialog.locator('img[data-poster="preview"]')
        save = dialog.locator('a[data-poster="save"][download]')
        expect(preview).to_be_visible()
        expect(save).to_be_visible()
        expected = preview.evaluate(r'''async image => {
            await image.decode();
            if (!/^(blob:|data:image\/png[;,])/i.test(image.currentSrc))
                throw new Error('海报预览必须使用浏览器生成的 PNG');
            const response = await fetch(image.currentSrc);
            const bytes = await response.arrayBuffer();
            const digest = await crypto.subtle.digest('SHA-256', bytes);
            return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
        }''')
        if downloads:
            raise ValueError('打开海报预览时已触发下载')
        with page.expect_download(timeout=7000) as event:
            save.click()
        download = event.value
        if not download.suggested_filename.lower().endswith('.png'):
            raise ValueError('海报下载文件名必须以 .png 结尾')
        path = Path(download.path())
        with Image.open(path) as image:
            image.load()
            if image.format != 'PNG' or image.width != POSTER_WIDTH or image.height <= 0:
                raise ValueError(f'海报必须是 {POSTER_WIDTH} px 宽的 PNG，实测 {image.format} {image.size}')
            size = list(image.size)
        if sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError('下载的 PNG 与可见预览不是同一份文件')
        page.keyboard.press('Escape')
        expect(dialog).to_have_count(0)
        expect(opener).to_be_focused()
        return size
    finally:
        page.remove_listener('download', record_download)


def verify_reader(page, manifest, snapshot, scope):
    from playwright.sync_api import Error, expect

    page.set_default_timeout(7000)
    hidden = 'personal_entry' in snapshot.get('privacy', {}).get('hide', [])
    roster = snapshot.get('roster', [])
    picker = scope == 'group' and roster and manifest.get('defaultPlan') and manifest.get('personalPlan')
    poster = scope in manifest['posterScopes'] and not (scope == 'person' and hidden)
    checks, errors = {}, []
    for feature, run, selector, check in (
        ('PNG 海报', poster, '[data-poster="open"]', lambda: check_poster(page, expect)),
        ('群员选择', picker and not hidden, '[data-member-picker="open"]',
         lambda: check_picker(page, roster, expect)),
    ):
        if feature == '群员选择' and scope == 'person' and not hidden:
            continue  # The group-to-person flow checks the switch in the same report.
        try:
            if run:
                result = check()
                checks[feature] = result if result is not None else '通过'
            else:
                expect(page.locator(selector + ':visible')).to_have_count(0)
        except (AssertionError, Error, ValueError, OSError) as error:
            errors.append(f'{feature}验收失败 · {str(error).strip()}')
            page.keyboard.press('Escape')
    return checks, errors
