(() => {
  const $ = id => document.getElementById(id);
  const start = $('start'), summary = $('connection-summary');
  const dirty = new Set();
  let ready = false, validating = false, checking = false;
  const open = () => window.openConnectionPage?.();
  const disable = () => { ready = false; start.disabled = true; };
  const field = name => $(name.toLowerCase() + '-key');
  const status = name => $(name.toLowerCase() + '-status');
  async function request(url, payload) {
    const response = await fetch(url, payload ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)} : {});
    const data = await response.json();
    return {ok:response.ok, data};
  }
  async function refresh() {
    if (checking) return;
    checking = true; disable();
    try {
      const {ok, data} = await request('/api/readiness');
      if (!ok) throw new Error('unavailable');
      for (const row of data.credentials) {
        if (!dirty.has(row.provider)) status(row.provider).textContent = row.message;
      }
      const checks = data.checks.filter(row => !row.optional || row.name === "grobid");
      const parser = checks.find(row => row.name === "grobid");
      const environment = checks.filter(row => row.name !== "grobid");
      const items = [];
      if (environment.length) items.push(environment.every(row => row.ok) ?
        "调查环境已就绪" : "调查环境缺少必要组件，请联系项目维护者。");
      if (parser) items.push(parser.ok ? "GROBID 全文解析已就绪" : "请启动 GROBID 全文解析服务。");
      if (!items.length && checks.length) items.push(checks.every(row => row.ok) ?
        "调查环境已就绪" : "请启动 GROBID 全文解析服务。");
      $('runtime-checks').replaceChildren(...items.map(message => {
        const p = document.createElement('p');
        p.textContent = message;
        return p;
      }));
      ready = data.ready && dirty.size === 0 && !validating;
      start.disabled = !ready;
      summary.textContent = ready ? '连接与环境已就绪，可以开始在线调查。' : '请完成两项模型连接验证，并处理运行环境中的待办项。';
    } catch (_) {
      summary.textContent = '连接服务暂不可用。请稍后重新检查，或直接浏览已保存的报告。';
    } finally { checking = false; }
  }
  document.querySelectorAll('[data-open-setup]').forEach(button => { button.onclick = open; });
  $('refresh-readiness').onclick = refresh;
  $('clear-connections').onclick = async () => {
    disable();
    try { await request('/api/disconnect', {}); dirty.clear(); await refresh(); }
    catch (_) { summary.textContent = '无法连接本机服务，请重试。'; }
  };
  for (const name of ['DEEPSEEK','EMBEDDING']) {
    field(name).addEventListener('input', () => { dirty.add(name); disable(); status(name).textContent = '密钥已更改，请重新验证。'; });
  }
  document.querySelectorAll('[data-verify]').forEach(button => button.onclick = async () => {
    if (validating) return;
    const name = button.dataset.verify, input = field(name);
    validating = true; disable();
    document.querySelectorAll('[data-verify]').forEach(b => b.disabled = true);
    $('clear-connections').disabled = true;
    status(name).textContent = '正在验证连接…';
    const value = input.value;
    input.value = '';
    input.disabled = true;
    try {
      const {data} = await request('/api/connection', {provider:name, key:value});
      status(name).textContent = data.message || data.error || '验证失败，请重试。';
      dirty.delete(name);
    } catch (_) { status(name).textContent = '连接本机服务失败，请重新输入后重试。'; dirty.add(name); }
    finally {
      validating = false; input.disabled = false;
      document.querySelectorAll('[data-verify]').forEach(b => b.disabled = false);
      $('clear-connections').disabled = false;
      await refresh();
    }
  });
  window.prepareOnlineInvestigation = async () => {
    await refresh();
    if (!ready) { open(); summary.scrollIntoView({block:'nearest'}); return false; }
    return true;
  };
  window.showConnectionSetup = message => { disable(); open(); summary.textContent = message; };
  refresh();
  setInterval(() => { if (!validating) refresh(); }, 60000);
})();
