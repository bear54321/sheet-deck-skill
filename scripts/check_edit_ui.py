#!/usr/bin/env python3
"""實際操作檢查：投影片上的文字能不能拖曳移動、刪除、找回，而且存得起來。

用 headless Chrome（看不見的瀏覽器）打開簡報，照真人操作的順序送滑鼠事件：
  1. 滑鼠移到第一段文字 → 左邊要出現 ⠿ 把手和 🗑
  2. 往 🗑 移動途中經過另一段文字 → 圖示不能跳走（曾發生過：圖示跑到別段文字旁，看起來像消失）
  3. 拖曳把手 → 文字要移動，位置要存進設定
  4. 按 🗑 → 文字要被刪除（藏起來），也要存進設定
  5. 重新載入 → 位置和刪除都還在
  6. 按「找回這一頁刪掉的文字與區塊」→ 回來
  7. 點另一段文字，右側「刪除這段文字」→ 要能刪
擋的是「改範本時不小心把拖曳／刪除改壞」。

Usage:
  python3 check_edit_ui.py deck/index.html [more.html ...]
Exit code 1 on any problem; each message says what broke, the rule, and how to fix it.
找不到 Chrome 時印出警告、不擋（其他電腦沒裝 Chrome 也能 commit），請在有 Chrome 的電腦上跑。
"""
import functools, http.server, json, os, re, shutil, subprocess, sys, tempfile, threading

RULE = '規則：投影片上每段文字都要能拖曳移動、刪除，而且存得起來（S.mv／S.hide）。'

HARNESS = r'''<!doctype html><meta charset="utf-8"><body style="margin:0">
<iframe id="f" src="deck.html" style="width:1600px;height:900px;border:0"></iframe>
<script>
const f=document.getElementById('f'),sleep=ms=>new Promise(r=>setTimeout(r,ms)),out=[];
const ok=(step,pass,info='')=>out.push({step,ok:!!pass,info:String(info)});
async function ready(){for(let i=0;i<200;i++){const d=f.contentDocument;if(d&&d.getElementById('mvGrip')&&d.querySelector('#stage > .slide.active'))break;await sleep(100)}await sleep(1500)}
const ev=(el,type,x,y,extra={})=>el.dispatchEvent(new (f.contentWindow.PointerEvent)(type,{bubbles:true,cancelable:true,clientX:x,clientY:y,pointerId:1,...extra}));
const mid=el=>{const r=el.getBoundingClientRect();return[r.left+r.width/2,r.top+r.height/2]};
const vis=el=>{const r=el.getBoundingClientRect();return r.width>0&&r.height>0&&f.contentWindow.getComputedStyle(el).visibility!=='hidden'};
const store=()=>{const ls=f.contentWindow.localStorage;const k=Object.keys(ls).find(k=>k.endsWith(':set'));return k?JSON.parse(ls.getItem(k)):{}};
(async()=>{try{
  f.onload=null;await ready();let d=f.contentDocument,w=f.contentWindow;
  const sl=d.querySelector('#stage > .slide.active');
  const eds=[...sl.querySelectorAll('[data-ed][data-mk]')].filter(vis);
  const A=eds[0],B=eds.find(e=>e!==A&&!e.contains(A)&&!A.contains(e));
  if(!A||!B){ok('找到兩段可編輯的文字',false,'第一頁看得到的 data-ed 文字不到兩段');throw 0}
  const grip=d.getElementById('mvGrip'),del=d.getElementById('mvDel'),mk=A.dataset.mk;
  // 1. 滑鼠移到文字上
  ev(A,'pointerover',...mid(A));await sleep(50);
  const disp=e=>w.getComputedStyle(e).display;
  ok('1 滑鼠移到文字上，出現 ⠿ 和 🗑',disp(grip)!=='none'&&disp(del)!=='none'&&A.classList.contains('mv-hot'),`grip=${disp(grip)} del=${disp(del)}`);
  // 2. 往 🗑 移動途中經過另一段文字
  const [dx,dy]=mid(del),before=del.getBoundingClientRect().top;
  ev(A,'pointerout',dx,dy,{relatedTarget:B});ev(B,'pointermove',dx,dy);ev(B,'pointerover',dx,dy);await sleep(500);
  ok('2 往 🗑 移動途中經過別段文字，圖示留在原處',A.classList.contains('mv-hot')&&disp(del)!=='none'&&Math.abs(del.getBoundingClientRect().top-before)<1,`hot=${(sl.querySelector('.mv-hot')||{}).dataset?.mk} del=${disp(del)}`);
  // 3. 拖曳把手
  ev(A,'pointerover',...mid(A));await sleep(50);
  const [gx,gy]=mid(grip);ev(grip,'pointerdown',gx,gy);ev(grip,'pointermove',gx+120,gy+60);ev(grip,'pointerup',gx+120,gy+60);await sleep(100);
  const mv=(store().mv||{})[mk];
  ok('3 拖曳後文字移動，位置存進 S.mv',A.style.translate&&mv&&(mv[0]||mv[1]),`translate="${A.style.translate}" S.mv=${JSON.stringify(mv)}`);
  // 4. 按 🗑
  ev(A,'pointerover',...mid(A));await sleep(50);del.dispatchEvent(new (w.MouseEvent)('click',{bubbles:true}));await sleep(100);
  ok('4 按 🗑 後文字被刪除，存進 S.hide',A.classList.contains('mv-gone')&&(store().hide||{})[mk],`class="${A.className}"`);
  // 5. 重新載入
  const oldDoc=d;let loaded=false;f.onload=()=>{loaded=true};w.location.reload();
  for(let i=0;i<300&&!(loaded&&f.contentDocument!==oldDoc);i++)await sleep(100);await ready();d=f.contentDocument;w=f.contentWindow;
  const A2=d.querySelector(`#stage [data-mk="${mk}"]`);
  ok('5 重新載入後，移動和刪除都還在',A2&&A2.classList.contains('mv-gone')&&A2.style.translate,A2?`class="${A2.className}" translate="${A2.style.translate}"`:'找不到同一段文字');
  // 6. 找回
  const rb=d.getElementById('mvRestore');if(rb)rb.click();await sleep(100);
  ok('6 按「找回這一頁刪掉的文字與區塊」後回來',rb&&A2&&!A2.classList.contains('mv-gone')&&!Object.keys(store().hide||{}).length,rb?`class="${A2&&A2.className}" S.hide=${JSON.stringify(store().hide)}`:'找不到 #mvRestore');
  // 7. 右側面板刪除
  const B2=d.querySelector(`#stage [data-mk="${B.dataset.mk}"]`);B2.dispatchEvent(new (w.FocusEvent)('focusin',{bubbles:true}));await sleep(100);
  const tb=d.getElementById('tDelBox');
  ok('7a 點文字後右側出現「刪除這段文字」',tb&&w.getComputedStyle(tb).display!=='none'&&/刪除這段文字/.test(tb.textContent),tb?`display=${w.getComputedStyle(tb).display} text=${tb.textContent}`:'找不到 #tDelBox');
  if(tb)tb.click();await sleep(100);
  ok('7b 按「刪除這段文字」後被刪除',B2.classList.contains('mv-gone'),`class="${B2.className}"`);
}catch(e){if(e!==0)ok('執行',false,e&&e.stack||e)}
document.body.innerHTML='<pre id="result">'+JSON.stringify(out).replace(/&/g,'&amp;').replace(/</g,'&lt;')+'</pre>'})();
</script>'''


def find_chrome():
    for c in ('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', shutil.which('google-chrome') or '', shutil.which('chromium') or ''):
        if c and os.path.exists(c):
            return c
    return None


def run_check(path, chrome):
    tmp = tempfile.mkdtemp()
    shutil.copy(path, os.path.join(tmp, 'deck.html'))
    open(os.path.join(tmp, 'harness.html'), 'w', encoding='utf-8').write(HARNESS)
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=tmp))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        out = subprocess.run([chrome, '--headless=new', '--disable-gpu', f'--user-data-dir={tmp}/profile', '--window-size=1700,1000',
                              '--virtual-time-budget=60000', '--dump-dom', f'http://127.0.0.1:{srv.server_address[1]}/harness.html'],
                             capture_output=True, text=True, timeout=180).stdout
    finally:
        srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
    m = re.search(r'<pre id="result">(.*?)</pre>', out, re.S)
    if not m:
        return [f'{path}：實測沒有跑完（headless Chrome 沒產生結果）。修法：用瀏覽器打開這份簡報看主控台有沒有錯誤。']
    errs = []
    for r in json.loads(m.group(1).replace('&lt;', '<').replace('&quot;', '"').replace('&amp;', '&')):
        if r['ok']:
            print(f'  ✓ {r["step"]}')
        else:
            errs.append(f'{path}：「{r["step"]}」失敗（{r["info"]}）。{RULE} 修法：對照 assets/template.html 裡「每段文字、每個區塊都能拖曳移動」與「刪除」那兩段程式（mvTag、mvHide、#mvGrip、#mvDel、inBand 通道），找出被改掉的地方。')
    return errs


def main(argv):
    files = [os.path.join(a, 'index.html') if os.path.isdir(a) else a for a in argv]
    if not files:
        print(__doc__); return 2
    chrome = find_chrome()
    if not chrome:
        print('⚠ 找不到 Chrome，略過拖曳／刪除的實際操作檢查（check_edit_ui.py）。請在有 Google Chrome 的電腦上執行。')
        return 0
    errs = []
    for f in files:
        h = open(f, encoding='utf-8').read()
        if 'function saveS' not in h:   # 不是有控制台的簡報
            continue
        print(f'檢查 {f}')
        errs += run_check(f, chrome)
    for e in errs:
        print('✗ ' + e)
    print('全部通過' if not errs else f'{len(errs)} 個問題')
    return 1 if errs else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
