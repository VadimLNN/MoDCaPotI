'use strict';
const $ = id => document.getElementById(id);
const labels = {Russia:'Россия',RemoteRussia:'Удалённо из России',Foreign:'Вне российского рынка',Remote:'Удалённо', Hybrid:'Гибрид', Office:'Офис', Unknown:'Не указан', Intern:'Стажёр', Junior:'Junior', Middle:'Middle', Senior:'Senior', Lead:'Lead', Other:'Другое', gross:'До налогов', net:'На руки', unknown:'Налоговая база неизвестна'};
const label = x => labels[x] || x;
const number = x => Number(x).toLocaleString('ru-RU');
const when = x => x ? new Date(x).toLocaleString('ru-RU') : 'Ещё не было';
const demo = new URLSearchParams(typeof location==='undefined'?'':location.search).get('demo') === '1';
let data, visible = 30;
const charts = {};
function element(tag, text, cls) { const el = document.createElement(tag); if (text !== undefined) el.textContent = text; if (cls) el.className = cls; return el; }
function option(select, value, text) { const o = element('option', text); o.value = value; select.append(o); }
function safeURL(value) { try { const u = new URL(value); return u.protocol === 'https:' && !u.username && !u.password ? u.href : null; } catch { return null; } }
function chart(id, entries, type='bar', horizontal=false) {
  const summary = $(id+'-summary');
  summary.textContent = entries.length ? entries.map(([k,v])=>`${label(k)}: ${number(v)}`).join(' · ') : 'Нет данных для этого разреза.';
  if (!window.Chart) { summary.textContent += ' График недоступен; численные значения приведены выше.'; return; }
  if (charts[id]) charts[id].destroy();
  const color = getComputedStyle(document.body).getPropertyValue('--muted').trim();
  charts[id] = new Chart($(id+'-chart'), {type, data:{labels:entries.map(x=>label(x[0])), datasets:[{data:entries.map(x=>x[1]), borderColor:'#7585ed', backgroundColor:type==='doughnut'?['#6577e8','#53bca7','#e8b666','#91b3da','#a396cc','#c0c9d8']: '#7484ed', borderWidth:type==='line'?2:0, borderRadius:type==='bar'?4:0, tension:.3}]}, options:{responsive:true, maintainAspectRatio:false, indexAxis:horizontal?'y':'x', plugins:{legend:{display:type==='doughnut',position:'bottom',labels:{color,boxWidth:9,font:{size:10}}}}, scales:type==='doughnut'?{}:{x:{ticks:{color,font:{size:9}},grid:{display:false},beginAtZero:true},y:{ticks:{color,font:{size:9}},grid:{color:'#95a1b51a'},beginAtZero:true}}}});
}
function salaries() {
  const dimension = $('salary-dimension').value, currency = $('salary-currency').value, tax = $('salary-tax').value;
  const rows = data.analytics.salaries[dimension].filter(x=>x.currency===currency && x.tax_basis===tax);
  chart('salary', rows.map(x=>[`${label(x[dimension])} (n=${x.count})`,x.median]),'bar',true);
}
function overview() {
  const a=data.analytics;
  const salary = a.salaries.all.find(x=>x.currency===($('salary-currency').value || 'RUB') && x.tax_basis===$('salary-tax').value);
  const cards=[['Вакансий в выборке',number(a.total),`Россия подтверждена: ${(a.market?.Russia||0)+(a.market?.RemoteRussia||0)} · неизвестно: ${a.market?.Unknown||0}`],['Медианная зарплата',salary?`${number(salary.median)} ${salary.currency}`:'Нет данных',salary?`n=${salary.count} · ${label(salary.tax_basis)}`:'Выберите валюту и налоговую базу ниже'],['Удалённая работа',`${a.remote_share}%`,'От всей сохранённой выборки'],['Источников с данными',Object.keys(a.source).length,'Представлены в выборке'],['Дубликаты',a.duplicates,'Удалено в последнем запуске'],['Последнее обновление',when(a.last_success),'Успешное обновление источника']];
  $('metrics').replaceChildren();
  for(const [name,value,note] of cards) { const card=element('article',undefined,'metric');card.append(element('div',name,'metric-label'),element('div',value,'metric-value'+(String(value).length>18?' compact':'')),element('small',note));$('metrics').append(card); }
  for(const key of ['category','skills','grade','work_format']) chart(key,Object.entries(a[key]),['grade','work_format'].includes(key)?'doughnut':'bar',['category','skills'].includes(key));
  chart('history',data.history.map(x=>[x.date,x.total]),'line');
  $('pairs').replaceChildren();
  for(const [pair,count] of Object.entries(a.skill_pairs)){const row=element('div',undefined,'pair');row.append(element('span',pair),element('strong',number(count)));$('pairs').append(row);}
  salaries();
}
function salaryText(v) {if(v.salary_min===null && v.salary_max===null)return 'Зарплата не указана';return `${v.salary_min===null?'до '+number(v.salary_max):v.salary_max===null?'от '+number(v.salary_min):v.salary_min===v.salary_max?number(v.salary_min):number(v.salary_min)+' – '+number(v.salary_max)} ${v.currency||'валюта не указана'}`;}
function matches(v, f) {
  if(f.query && ![v.title,v.company,v.description,...v.skills].join(' ').toLocaleLowerCase().includes(f.query.toLocaleLowerCase()))return false;
  for(const key of ['category','grade','city','work_format','source','currency','market'])if(f[key] && v[key]!==f[key])return false;
  if(f.skills && !v.skills.includes(f.skills))return false;
  if(f.min && (!f.currency || Math.max(v.salary_min??-1,v.salary_max??-1)<f.min))return false;
  return true;
}
function vacancies() {
  const f={query:$('query').value.trim(),min:Number($('min-salary').value)};
  for(const key of ['category','grade','skills','city','work_format','source','currency','market'])f[key]=$('filter-'+key).value;
  let rows=data.vacancies.filter(v=>matches(v,f));
  const salarySort=$('sort').value==='salary';
  if(salarySort && f.currency)rows.sort((a,b)=>(b.salary_min??b.salary_max??-1)-(a.salary_min??a.salary_max??-1));
  else rows.sort((a,b)=>(b.published_at||b.collected_at).localeCompare(a.published_at||a.collected_at));
  $('results-count').textContent = f.min && !f.currency ? 'Выберите валюту для фильтра по зарплате.' : `Найдено: ${number(rows.length)}${salarySort&&!f.currency?' · Для сортировки зарплат выберите валюту; пока показаны новые.':''}`;
  $('vacancy-list').replaceChildren();
  for(const v of rows.slice(0,visible)) {
    const card=element('article',undefined,'panel vacancy');
    card.append(element('p',`${v.company||'Компания не указана'} · ${v.city||'Город не указан'}`,'muted'),element('h2',v.title),element('p',salaryText(v),'salary'));
    const tags=element('div',undefined,'tags');for(const text of [v.category,label(v.grade),label(v.work_format),v.market==='Unknown'?'География не подтверждена':label(v.market||'Unknown'),...v.skills])tags.append(element('span',text,'tag'));card.append(tags);
    const details=element('details');details.append(element('summary','Описание вакансии'),element('p',v.description,'description'));card.append(details);
    const bottom=element('div',undefined,'vacancy-bottom');bottom.append(element('span',`${v.source} · ${v.published_at?new Date(v.published_at).toLocaleDateString('ru-RU'):'Дата публикации неизвестна'}`));
    const url=safeURL(v.url);if(url&&!demo){const a=element('a','Открыть вакансию ↗');a.href=url;a.target='_blank';a.rel='noopener noreferrer';bottom.append(a);}else bottom.append(element('span','Тестовая запись'));card.append(bottom);$('vacancy-list').append(card);
  }
  if(!rows.length)$('vacancy-list').append(element('p','Подходящих вакансий нет. Измените условия поиска.','panel empty'));
  $('more').hidden=rows.length<=visible;
}
function sources() {
  $('source-list').replaceChildren();
  for(const s of data.sources){const card=element('article',undefined,'panel');card.append(element('h2',s.source),element('p',{ok:'Сбор завершён',partial:'Собрано частично',error:'Ошибка сбора',skipped:'Сбор пропущен'}[s.status],'pill'));
    const dl=element('dl');for(const [k,v] of [['Получено',s.received],['Принято',s.accepted],['Уникальных IT',s.unique_received],['Подтверждена Россия',s.russia_confirmed],['География неизвестна',s.geography_unknown],['Исключено зарубежных',s.foreign_rejected],['Отброшено',s.rejected],['Удалено дубликатов',s.duplicates],['Сохранено в выборке',s.stored],['Время сбора',`${s.seconds} с`],['Последний успех',when(s.last_success)],['Ошибки',(s.errors||[]).join(', ')||'Нет'],['Причина пропуска',s.reason||'—']])dl.append(element('dt',k),element('dd',String(v??'—')));card.append(dl);
    for(const c of s.channels||[]){const info=element('p',`${c.channel}: ${{ok:'успешно',partial:'частично',error:'ошибка',skipped:'пропущен'}[c.status]} · получено ${c.received} · последний успех ${when(c.last_success)}${c.errors.length?' · '+c.errors.join(', '):''}${c.retry_after_seconds?' · повтор не ранее чем через '+c.retry_after_seconds+' с':''}`,'muted');card.append(info);}
    $('source-list').append(card);}
}
function navigate() {const page=['overview','vacancies','sources'].includes(location.hash.slice(1))?location.hash.slice(1):'overview';document.querySelectorAll('.page').forEach(el=>el.hidden=el.id!==page);document.querySelectorAll('nav a').forEach(el=>{el.classList.toggle('active',el.dataset.page===page);if(el.dataset.page===page)el.setAttribute('aria-current','page');else el.removeAttribute('aria-current');});$('breadcrumb').textContent={overview:'Обзор',vacancies:'Вакансии',sources:'Источники'}[page];}
async function start() {
  try {document.body.classList.toggle('dark',localStorage.getItem('theme')==='dark');}catch{}
  $('theme').onclick=()=>{document.body.classList.toggle('dark');try{localStorage.setItem('theme',document.body.classList.contains('dark')?'dark':'light');}catch{}if(data)overview();};
  navigate();window.addEventListener('hashchange',navigate);
  $('mode-link').textContent=demo?'Реальные данные':'Демо';$('mode-link').href=demo?'?':'?demo=1';
  try {
    const response=await fetch(`${demo?'demo':'data'}/snapshot.json`,{cache:'no-store'});if(!response.ok)throw Error('HTTP '+response.status);data=await response.json();
    if(data.demo!==demo)throw Error('Несоответствие режима данных');
    $('status').classList.toggle('demo',demo);$('status').textContent=demo?'ДЕМОНСТРАЦИЯ · Все вакансии вымышлены. Данные не отражают рынок труда.':data.analytics.total?`Выборка обновляется по расписанию · ${data.sources.some(s=>['error','partial'].includes(s.status))?'Есть ошибки источников; показаны сохранённые данные.':'Подробности на странице «Источники». '}`:'Реальных данных пока нет. Выполните сбор или откройте «Демо».';
    for(const key of ['category','grade','skills','city','work_format','source','currency','market']){const select=$('filter-'+key);option(select,'','Все');const values=new Set(data.vacancies.flatMap(v=>key==='skills'?v.skills:[v[key]]).filter(Boolean));for(const value of [...values].sort())option(select,value,label(value));}
    const currencies=[...new Set(data.analytics.salaries.all.map(x=>x.currency))].sort();for(const c of currencies)option($('salary-currency'),c,c);if(currencies.includes('RUB'))$('salary-currency').value='RUB';
    const first=data.analytics.salaries.all.find(x=>x.currency===$('salary-currency').value);if(first)$('salary-tax').value=first.tax_basis;
    for(const id of ['salary-currency','salary-tax','salary-dimension'])$(id).onchange=overview;
    $('filters').onsubmit=e=>e.preventDefault();$('filters').oninput=()=>{visible=30;vacancies();};$('filters').onreset=()=>setTimeout(()=>{visible=30;vacancies();},0);$('more').onclick=()=>{visible+=30;vacancies();};
    overview();vacancies();sources();
  }catch(error){$('status').textContent='Не удалось загрузить данные. Запустите python -m http.server из docs, проверьте JSON или откройте деморежим. '+error.message;}
}
if(typeof document!=='undefined')start();
if(typeof module!=='undefined')module.exports={matches,safeURL,salaryText};
