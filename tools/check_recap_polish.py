"""Browser regression for curated Recap identities, letter legends, images and chart geometry."""
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import sync_playwright, expect
from tools.theme import browser_open, folder_for


def main():
    theme = ROOT / 'templates/standard'
    # Theme IDs resolve to the published template even when a draft shares its name.
    assert folder_for('standard') == theme.resolve()
    draft = ROOT / 'templates/_workshop/standard'
    if (draft / 'manifest.json').is_file():
        assert folder_for(str(draft)) == draft.resolve()
    output = ROOT / 'tools/out/recap-polish'
    output.mkdir(parents=True, exist_ok=True)
    styles = '\n'.join((theme / f).read_text(encoding='utf8') for f in
                       ['style.css', 'personal.css', 'recap.css', 'recap-scenes.css', 'personal-recap.css'])
    scripts = '\n'.join((ROOT / f).read_text(encoding='utf8') for f in
                        ['templates/_shared/util.js', 'templates/standard/personal-recap.js',
                         'templates/standard/personal.js', 'templates/standard/recap.js'])
    with tempfile.TemporaryDirectory(prefix='recap-polish-') as directory, sync_playwright() as pw:
        target = Path(directory) / 'test.html'
        target.write_text('<html><head><meta charset="utf-8"><style>' + styles +
                          '</style></head><body><main id="deck"></main><script>' + scripts + '</script></body></html>', encoding='utf8')
        browser = browser_open(pw, '')
        page = browser.new_page(viewport={'width': 390, 'height': 844}, reduced_motion='reduce')
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(target.as_uri())
        page.evaluate('''() => {
            window.fixture={analysisId:'synthetic',privacy:{hide:[]},group:{name:'浏览器回归群'},
              roster:[{pid:'a',name:'应遮住的真实姓名',messages:300},{pid:'b',name:'成员B',messages:200}],
              reader:{outputs:{}},media:{images:{},personal:{}}};
            window.stage={avatarUrl:()=>'',layout:{scenes:[]},manifest:{modules:{}},goTo:()=>{}};
            QQ_RECAP.init(fixture,stage.manifest,stage);
            window.mount=(kind,payload,inputs={})=>{
              document.getElementById('deck').replaceChildren();
              const instance={module:'recap-'+kind,options:{title:'浏览器回归'},payload,inputs};
              stage.manifest.modules[instance.module]={options:{title:{default:'浏览器回归'}}};
              const scene={id:kind,index:0,no:'01',tier:'full',motion:{css:'none'},modules:[instance]};
              const node=QQ_RECAP.scene(scene,QQ_RECAP.render);node.dataset.entrance='ready';
              document.getElementById('deck').append(node);return node;
            };
            mount('habits',{rows:[{key:'a',name:'应遮住的真实姓名',words:['常用词','代表词'],wordDetails:[]}]});
        }''')
        assert page.locator('.rc-language-who img, .rc-language-who [data-recap-key]').count() == 0
        assert page.locator('.rc-language-who').inner_text() == '?\n身份已遮住'
        page.get_by_role('button', name='查看名片', exact=True).click()
        expect(page.locator('dialog')).not_to_contain_text('应遮住的真实姓名')
        page.locator('dialog button').click()
        page.get_by_role('button', name='遮住 / 揭晓名字', exact=True).click()
        expect(page.locator('.rc-language-who')).to_contain_text('应遮住的真实姓名')
        assert page.locator('.rc-language-who [data-recap-key]').count() == 1
        page.evaluate('''() => mount('links',{rows:[{key:'其他',label:'其他',value:200},{key:'bilibili',label:'bilibili',value:90},{key:'github',label:'github',value:12}]})''')
        assert page.locator('.rc-browser-domain').all_inner_texts() == ['bilibili', 'github', '其他']
        page.evaluate('''() => mount('calendar',{rows:[{key:'2026-01-01',value:3},{key:'2026-01-02',value:10},{key:'2026-01-03',value:5}]},{months:{podium:[{month:'2026-01',members:[{pid:'a',count:18}]}]}})''')
        chart = page.locator('.rc-line-chart')
        assert chart.get_attribute('preserveAspectRatio') == 'none'
        assert chart.locator('path').get_attribute('d').startswith('M0.0,')
        assert 'L640.0,' in chart.locator('path').get_attribute('d')
        # Pointer hit testing uses the same full-width coordinate space as curve and labels.
        chart.evaluate("el=>el.dispatchEvent(new PointerEvent('pointerdown',{pointerId:1,clientX:el.getBoundingClientRect().right-1,button:0}))")
        expect(page.locator('.rc-chart-readout')).to_contain_text('2026-01-03')
        assert page.locator('.rc-month-nav').evaluate("el=>getComputedStyle(el).borderTopWidth") == '0px'
        page.screenshot(path=str(output / 'calendar.png'))
        page.evaluate('''() => {
          const d=document.createElement('dialog');d.append(QQ_RECAP.mbtiLegend('INFJ'));document.body.append(d);d.showModal();
        }''')
        for phrase in ['外向 Extraversion', '直觉 Intuition', '情感 Feeling', '判断 Judging', '较高为 S', '不测量真实人格']:
            expect(page.locator('dialog[open]')).to_contain_text(phrase)
        page.locator('dialog[open]').evaluate('el=>el.remove()')
        page.evaluate('''() => {
          const source='data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="240" height="60"><rect width="240" height="60" rx="25" fill="#4255ed"/></svg>');
          fixture.media.images.wide=source;
          mount('stickers',{rows:[{key:'wide',md5:'wide',value:10,users:2}]});
        }''')
        image = page.locator('.rc-stickers img')
        expect(image).to_be_visible()
        page.wait_for_function("document.querySelector('.rc-stickers img').naturalWidth>0")
        bounds = image.bounding_box()
        assert image.evaluate('el=>Math.abs(parseFloat(getComputedStyle(el).width)/parseFloat(getComputedStyle(el).height)-4)<.05')
        assert image.evaluate('el=>getComputedStyle(el.parentElement).backgroundColor') == 'rgba(0, 0, 0, 0)'
        page.screenshot(path=str(output / 'sticker.png'))
        page.evaluate('''() => {
          fixture.privacy.hide=['personal_entry'];delete fixture.reader;
          STANDARD_PERSONAL.init(fixture,{manifest:stage.manifest,layout:{scenes:[]}});
          mount('cover',{});
          STANDARD_PERSONAL.openSelf();STANDARD_PERSONAL.findSelf();STANDARD_PERSONAL.open('a');
        }''')
        assert page.locator('.personal-entry,.rc-self-open,.personal-find-dialog').count() == 0
        assert page.evaluate("document.body.classList.contains('personal-route')") is False
        page.evaluate('''() => {
          fixture.privacy.hide=[];fixture.reader={};
          fixture.reader.outputs={
            'play.mbti::main':{rows:{a:{type:'INFJ'}}},
            'pack.top::personal':{rows:{a:{top:[{md5:'wide'}]}}}
          };
          fixture.media.personal.a=[{md5:'wide'}];
          const inst={module:'personal-recap.closing',inputs:{a:{personalSource:'play.mbti::main'},b:{personalSource:'pack.top::personal'}},options:{}};
          stage.manifest.modules[inst.module]={renderer:'personal-recap.closing'};
          QQ_PERSONAL_RECAP.init(fixture,{manifest:stage.manifest,avatar:({key,name})=>{let n=document.createElement('span');n.className='avatar';n.textContent=name[0];return n;}});
          document.getElementById('deck').replaceChildren(QQ_PERSONAL_RECAP.scene({id:'closing',no:'10',tier:'full',modules:[inst]},()=>QQ_PERSONAL_RECAP.render(inst,'a')));
          document.querySelector('[data-scene]').dataset.entrance='ready';
        }''')
        sticker = page.locator('.pr-closing-sticker')
        page.wait_for_function("document.querySelector('.pr-closing-sticker').naturalWidth>0")
        assert sticker.evaluate('el=>getComputedStyle(el).backgroundColor') == 'rgba(0, 0, 0, 0)'
        bounds = sticker.bounding_box()
        # Rotation changes the bounding box; CSS intrinsic sizing remains 4:1.
        assert sticker.evaluate('el=>Math.abs(parseFloat(getComputedStyle(el).width)/parseFloat(getComputedStyle(el).height)-4)<.05')
        page.get_by_role('button', name='读懂 INFJ ↗', exact=True).click()
        expect(page.locator('dialog[open]')).to_contain_text('INFJ 是上述四个位置各取一个字母')
        page.locator('dialog[open] button').click()
        page.screenshot(path=str(output / 'personal-closing.png'))
        for kind,payload in [('newcomers',{'value':3,'activePeople':2,'silentPeople':1,'messages':45,'unresolvedPeople':2}),('forward',{'value':18,'people':2,'containedMessages':200,'unexpanded':3})]:
            page.evaluate("arg=>mount(arg.kind,arg.payload,{people:{rows:[{key:'a',name:'成员A',value:20},{key:'b',name:'成员B',value:10},{key:'z',name:'未搬运的成员',value:0}]}})",{'kind':kind,'payload':payload})
            if kind == 'newcomers':
                expect(page.locator('[data-scene]')).to_contain_text('另有 2 条入群提示无法关联到具体群友，未推断人数或活跃度')
            else:
                expect(page.locator('[data-scene]')).not_to_contain_text('未搬运的成员')
            assert page.locator('[data-scene]').evaluate('el=>el.scrollHeight<=el.clientHeight+2')
            page.screenshot(path=str(output / (kind + '.png')))
        assert not errors, errors
        browser.close()
    print('Recap polish checks passed: concealed identity, letters, source order, transparent natural-size images, chart alignment, personal privacy guard')


if __name__ == '__main__':
    main()


