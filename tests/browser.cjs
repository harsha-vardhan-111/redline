// Uses ChromeDriver and the built-in Node fetch API on the Ubuntu runner.
const assert = require("node:assert/strict");
const base = "http://127.0.0.1:9515/session";
async function request(path, method, body) {
  const res = await fetch(base+path, {method, body:JSON.stringify(body),
    headers:{"Content-Type":"application/json"}});
  const {value} = await res.json();
  if (!res.ok) throw Error(value.message);
  return value;
}
(async () => {
  const {sessionId} = await request("", "POST", {capabilities:{alwaysMatch:{
    browserName:"chrome", "goog:chromeOptions":{args:["--headless","--window-size=1200,900"]}
  }}});
  const call = (path, body) => request("/"+sessionId+path, "POST", body);
  try {
    await call("/url", {url:"http://127.0.0.1:8765/"});
    for (let n=2; n>=0; n--) {
      const status = await call("/execute/async", {args:[n], script:`
        const [count,done] = arguments;
        let tries = 100;
        function test() {
          const buttons = document.querySelectorAll("#rows button");
          if (!document.getElementById("result").hidden && buttons.length === count) {
            const title = document.getElementById("title").textContent;
            if (count) buttons[0].click();
            done(title);
          } else if (--tries) setTimeout(test,50);
          else done(document.body.innerText);
        }
        test();`});
      assert.equal(status,n ? "Changes detected" : "No automated findings");
    }
    await call("/window/rect",{width:390,height:844});
    assert.equal(await call("/execute/sync",{args:[],script:
      "return document.documentElement.scrollWidth <= innerWidth && document.getElementById('old').value === document.getElementById('new').value"}),true);
  } finally { await request("/"+sessionId,"DELETE"); }
})().catch(e=>{console.error(e);process.exitCode=1;});
