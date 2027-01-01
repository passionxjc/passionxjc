// Run with Node, playwright-core and Chrome: CHROME_PATH=/path/to/chrome node tools/check-audio.cjs
const assert = require('node:assert/strict');
const path = require('node:path');
const {chromium} = require('playwright-core');

async function check(browser, blocked, interaction) {
  const page = await browser.newPage({hasTouch:true});
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  try {
    // Use a fresh HTTPS origin per scenario; file: has different autoplay rules.
    const url = 'https://game.test/';
    await page.route(url, route => route.fulfill({
      path:path.join(__dirname, '../index.html'), contentType:'text/html'
    }));
    await page.addInitScript(() => {
      const connect = AudioNode.prototype.connect, start = AudioBufferSourceNode.prototype.start;
      const meters = [];
      const counts = {music:0, speech:0};
      AudioNode.prototype.connect = function(node,...rest) {
        if (node === this.context.destination) {
          const meter = this.context.createAnalyser();
          connect.call(this,meter);
          meters.push(meter);
        }
        return connect.call(this,node,...rest);
      };
      AudioBufferSourceNode.prototype.start = function(...args) {
        counts[this.loop ? 'music' : 'speech']++;
        return start.apply(this,args);
      };
      window.probe = () => {
        const samples = new Float32Array(2048);
        const audible = meters.some(m => {
          m.getFloatTimeDomainData(samples);
          return samples.some(v => Math.abs(v) > .0001);
        });
        return {...counts, audible, outputs:meters.length, status:meters[0]?.context.state,
          sound:document.querySelector('#sound').getAttribute('aria-pressed')};
      };
    });
    // Playwright's page.evaluate can grant transient activation; sample without it.
    const cdp = await page.context().newCDPSession(page);
    const read = async () => (await cdp.send('Runtime.evaluate',{
      expression:'probe()', userGesture:false, returnByValue:true
    })).result.value;
    const wait = async predicate => {
      for (let i=0; i<100; i++) {
        const sample=await read();
        if (predicate(sample)) return sample;
        await page.waitForTimeout(40);
      }
      assert.fail(JSON.stringify(await read()));
    };
    await page.goto(url);
    const first = await wait(s => blocked ? s.music && s.status==='suspended' : s.audible);
    assert.equal(first.sound,'true');
    assert.equal(first.audible,!blocked);
    assert.equal(first.speech,0);
    if (interaction==='mute') {
      await page.click('#sound');
    } else {
      if (interaction==='touch') await page.tap('#map');
      if (interaction==='click') await page.click('#map');
      if (interaction==='key') await page.keyboard.press('z');
      if (interaction==='move') await page.tap('[data-key="right"]');
      await wait(s => s.audible && s.status==='running');
      await page.keyboard.press('ArrowRight');
      await page.keyboard.press('Space');
      await page.click('#map');
      const active = await wait(s => s.audible && s.speech===1);
      assert.equal(active.outputs,1);
      assert.equal(active.music,1);
      await page.keyboard.press('m');
    }
    await wait(s => !s.audible && s.sound==='false');
    await page.reload();
    await page.tap('#map');
    await page.keyboard.press('ArrowRight');
    const muted=await read();
    assert.equal(muted.sound,'false');
    assert.equal(muted.outputs,0);
    await page.click('#sound');
    await wait(s => s.music===1 && s.speech===1 && s.audible);
    await page.reload();
    if (blocked) await page.click('#map');
    const renewed = await wait(s => s.music===1 && s.audible);
    assert.equal(renewed.speech,0);
    assert.equal(renewed.sound,'true');
    assert.deepEqual(errors,[]);
    console.log('PASS',blocked?'blocked':'allowed',interaction,'mute, unmute and reload');
  } finally { await page.close() }
}

(async () => {
  for (const blocked of [false,true]) {
    const policy=blocked?'document-user-activation-required':'no-user-gesture-required';
    const browser=await chromium.launch({
      executablePath:process.env.CHROME_PATH, args:['--autoplay-policy='+policy]
    });
    try {
      for(const entry of blocked?['key','touch','click','move','mute']:['load']) {
        await check(browser,blocked,entry);
      }
    } finally { await browser.close() }
  }
})().catch(e=>{console.error(e);process.exitCode=1});
