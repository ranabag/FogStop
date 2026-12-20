"""Local browser regression suite. Needs Chrome, uses a disposable server and database."""
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

import app

HARNESS = r"""<!doctype html><title>FogStop tests</title>
<iframe id="r" width="390" height="1400" src="/?mode=replay&stop=3&walk=6&early=3&hi=0"></iframe>
<iframe id="d" width="1100" height="900" src="/?mode=replay&hi=0#dispatch"></iframe>
<pre id="result">pending</pre><script>
const results=[];
function check(label,condition){results.push([label,!!condition])}
async function until(fn){
 for(let i=0;i<200;i++){
   if(fn())return;
   await new Promise(resolve=>setTimeout(resolve,20))
 }
 throw Error('Timeout after '+JSON.stringify(results.at(-1)))
}
window.onload=async()=>{
 const r=document.getElementById('r').contentWindow,d=document.getElementById('d').contentWindow;
 const R=id=>r.document.getElementById(id),D=id=>d.document.getElementById(id);
 const text=()=>R('app').innerText;
 try{
  await until(()=>R('stop')&&D('send'));
  check('initial leave time',text().includes('07:45')&&text().includes('10 min more'));
  check('narrow screen',r.document.documentElement.scrollWidth<=390);
  const plus=r.document.querySelector('.steps button:last-child');
  plus.click();plus.click();plus.click();
  await r.refresh(true);
  check('three fast taps count separately',text().includes('9 min')&&text().includes('07:42'));
  r.edit('walk',6);await r.refresh(true);
  R('early').value='5';R('early').dispatchEvent(new r.Event('change'));await r.refresh(true);
  check('buffer change',text().includes('07:43'));
  r.edit('early',3);await r.refresh(true);
  D('delay').value='30';D('delay').dispatchEvent(new d.Event('input'));
  D('lang').click();
  check('language keeps draft',D('delay').value==='30'&&!D('send').disabled);
  D('lang').click();d.setDelay(30);
  check('operator preview before publish',D('preview').innerText.includes('08:10')&&text().includes('07:45'));
  r.explain();check('calculation visible',R('dialog').open&&R('detail').innerText.includes('07:45'));
  await d.send(false);await until(()=>text().includes('07:57'));
  check('second client receives update',text().includes('07:57')&&text().includes('22 min more'));
  check('no stale calculation after update',!R('dialog').open||!R('detail').innerText.includes('07:45'));
  R('dialog').close();
  R('lang').click();check('Hindi view',text().includes('मॉडल टाउन')&&text().includes('07:57'));
  R('lang').click();
  d.setDelay(45);
  const current=await (await fetch('/trip')).json();
  await fetch('/dispatch',{method:'POST',headers:{'X-FogStop':'demo','Content-Type':'application/json'},body:JSON.stringify({delay:24,reason:'traffic',version:current.version})});
  await d.refresh();
  check('operator sees concurrent change',!D('alert').hidden&&D('delay').value==='45');
  check('stale publish disabled',D('send').disabled);
  d.setDelay(60);
  check('editing a stale draft does not re-enable publish',D('send').disabled);
  await d.refresh(true);
  check('load latest',D('delay').value==='24'&&D('why').value==='traffic');
  D('why').value='cancel';d.preview(true);await d.send(false);await r.refresh();
  check('cancel hides forecasts',text().includes('Trip cancelled')&&!text().includes('07:57')&&r.document.querySelector('.estimate b').innerText==='—');
  await d.send(true);await r.refresh();
  check('reset shared state',text().includes('10 min more')&&D('delay').value==='18');
  r.edit('stop',1);await r.refresh(true);check('past stop',text().includes('Bus departed'));
  r.edit('stop',2);await r.refresh(true);check('leave now',text().includes('Leave now'));
  r.edit('walk',30);await r.refresh(true);check('walk too long',text().includes('You may miss it'));
  const old=r.fetch;r.fetch=async()=>{throw Error('offline')};await r.refresh();
  check('connection loss hides advice',!R('alert').hidden&&text()==='');
  r.fetch=old;await r.refresh();check('recovery',R('alert').hidden&&text().includes('You may miss it'));
  r.edit('walk',6);r.edit('stop',3);await r.refresh(true);
  const frozen=r.fetch;
  let calls=0;
  r.fetch=(_url,opt)=>new Promise((resolve,reject)=>{
    calls++;
    opt.signal.addEventListener('abort',()=>reject(Error('timeout')),{once:true});
  });
  await r.refresh();
  check('slow poll reaches timeout without overlap',calls===1&&!R('alert').hidden&&text()==='');
  r.fetch=frozen;await r.refresh(true);
  check('timeout recovery',!!R('stop')&&R('alert').hidden);
  await r.edit('walk',29);
  R('plus').click();R('plus').click();await r.refresh(true);
  check('walk ceiling',R('plus').disabled&&text().includes('30 min'));
  await r.edit('walk',1);
  check('walk floor',R('minus').disabled);
  await r.edit('walk',6);
  r.explain();D('why').value='cancel';d.preview(true);await d.send(false);
  await r.refresh();
  check('cancel dismisses active advice',!R('dialog').open&&text().includes('Trip cancelled'));
  await d.send(true);await r.refresh();
  r.inspectAPI();
  check('actual AWS runtime in UI',R('detail').innerText.includes('AWS Lambda Powertools')&&R('detail').innerText.includes('Local SQLite'));
  R('dialog').close();
  const original=await (await fetch('/trip')).json();
  const malformed=await fetch('/dispatch',{method:'POST',headers:{'X-FogStop':'demo','Content-Type':'application/json'},body:'{'});
  const after=await (await fetch('/trip')).json();
  check('malformed JSON does not mutate trip',malformed.status===400&&original.version===after.version);
  check('missing route returns 404',(await fetch('/missing')).status===404);
  check('invalid walking time returns 400',(await fetch('/trip?walk=-1')).status===400);
  R('timeMode').click();await r.refresh(true);
  const tm=new Date(r.Date.now()+330*60000);
  check('clock matches IST',R('ist').textContent.startsWith(tm.toISOString().slice(11,16)));
  const leave=new Date(r.Date.now()+340*60000).toISOString().slice(11,16);
  check('leave time follows actual clock',r.document.querySelector('.hero h2').innerText.startsWith(leave));
  const base=r.Date.now();r.Date.now=()=>base+60000;await r.refresh();
  check('one elapsed minute reduces wait',text().includes('9 min more'));
  r.Date.now=()=>base+25*60000;await r.refresh();
  check('elapsed pickup clears forecast',text().includes('Bus departed'));
  R('timeMode').click();await r.refresh(true);
  check('replay remains deterministic',text().includes('07:45')&&text().includes('10 min more'));
 }catch(e){results.push([String(e)+' '+e.stack,false])}
 document.getElementById('result').textContent=JSON.stringify(results)
}
</script>"""

class BrowserTestHandler(app.Local):
    def do_GET(self):
        if self.path != '/test':
            return super().do_GET()
        body = HARNESS.encode()
        self.send_response(200)
        self.send_header('Content-Type','text/html; charset=utf-8')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)

def main():
    chrome = (os.getenv("CHROME") or shutil.which("google-chrome") or shutil.which("chromium")
              or r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, patch.multiple(
            app, DB=str(Path(tmp)/'browser.sqlite'), TABLE=None):
        with app.ThreadingHTTPServer(('127.0.0.1',0),BrowserTestHandler) as server:
            threading.Thread(target=server.serve_forever,daemon=True).start()
            try:
                proc=subprocess.run([chrome,'--headless','--no-first-run','--disable-background-networking',
                    '--user-data-dir='+str(Path(tmp)/'profile'),'--virtual-time-budget=24000','--dump-dom',
                    f'http://127.0.0.1:{server.server_port}/test'],capture_output=True,timeout=55,check=True)
            finally:
                server.shutdown()
        raw=re.search('<pre id="result">(.*?)</pre>',proc.stdout.decode('utf-8'),re.S)
        if not raw or raw[1]=='pending':
            raise RuntimeError('Browser test did not complete. '+proc.stderr.decode(errors='replace')[-500:])
        results=json.loads(html.unescape(raw[1]))
        for label,ok in results:
            print("PASS" if ok else "FAIL",label)
        print(sum(ok for _,ok in results),'of',len(results),'passed')
        if not results or not all(ok for _,ok in results):
            raise SystemExit(1)

if __name__=='__main__':
    main()
