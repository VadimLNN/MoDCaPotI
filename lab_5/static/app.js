const $ = id => document.getElementById(id);
const token = document.querySelector('meta[name="lab-token"]').content;
let variant = 'mail';
let busy = false;
function showError(message) { $('error').textContent = message; $('error').hidden = !message; }
async function post(path, data = {}) {
  const response = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Lab-Token': token}, body: JSON.stringify(data)});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Не удалось выполнить запрос.');
  return result;
}
document.querySelectorAll('input[name="variant"]').forEach(input => input.addEventListener('change', () => {
  variant = input.value;
  $('mail-options').hidden = variant !== 'mail';
  $('mailbox').required = variant === 'mail';
  $('product-info').hidden = variant !== 'products';
  $('limit').value = variant === 'mail' ? 10 : 20;
  $('start').textContent = variant === 'mail' ? 'Открыть почту' : 'Собрать товары';
}));
$('start-form').addEventListener('submit', async event => {
  event.preventDefault();
  if (busy) return;
  showError('');
  $('options').disabled = true;
  try {
    await post('/api/start', {variant, limit: Number($('limit').value), mailbox: variant === 'mail' ? $('mailbox').value : ''});
    await refresh();
  } catch (error) { showError(error.message); $('options').disabled = false; }
});
$('confirm').addEventListener('click', async () => {
  try { await post('/api/confirm'); showError(''); } catch (error) { showError(error.message); }
});
$('stop').addEventListener('click', async () => {
  try { await post('/api/stop'); await refresh(); } catch (error) { showError(error.message); }
});
async function refresh() {
  try {
    const response = await fetch('/api/status', {cache: 'no-store'});
    if (!response.ok) throw new Error('Нет соединения с приложением.');
    const job = await response.json();
    busy = job.running;
    $('options').disabled = busy;
    $('job').hidden = job.phase === 'idle';
    $('stop').hidden = !busy;
    $('stop').disabled = job.cancelling;
    const names = {idle: 'Готово к запуску', running: 'Выполняется сбор…', login: 'Войдите в почту', done: 'Сбор завершён', error: 'Сбор завершился с ошибкой', cancelled: 'Сбор остановлен'};
    $('status').textContent = job.cancelling ? 'Завершаем текущее действие…' : names[job.phase];
    for (const key of ['collected', 'inserted', 'updated', 'skipped']) $(key).textContent = job.stats[key];
    const text = job.logs.join('\n');
    if ($('logs').textContent !== text) { $('logs').textContent = text; $('logs').scrollTop = $('logs').scrollHeight; }
    const login = job.phase === 'login' && !job.cancelling;
    $('mail-screen').hidden = !login;
    if (login && !$('desktop').getAttribute('src')) $('desktop').src = '/desktop/vnc.html?autoconnect=true&resize=scale&path=websockify';
    if (!login && $('desktop').getAttribute('src')) $('desktop').removeAttribute('src');
  } catch (error) { showError('Нет соединения с приложением. Убедитесь, что docker compose up работает.'); }
}
async function poll() { await refresh(); setTimeout(poll, 1000); }
poll();
