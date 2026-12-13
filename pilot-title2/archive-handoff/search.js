const form = document.querySelector('form');
const status = document.querySelector('[role=status]');
const results = document.querySelector('#results');
const pin = document.querySelector('[data-manifest]').dataset.manifest;
let request = 0;
form.addEventListener('submit', async event => {
  event.preventDefault();
  const id = ++request;
  const title = form.querySelector('select').value;
  results.replaceChildren();
  status.textContent = 'Searching…';
  try {
    const response = await fetch('./manifest-' + pin + '.json');
    if (!response.ok) throw Error();
    const bytes = await response.arrayBuffer();
    const digest = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)), n => n.toString(16).padStart(2, '0')).join('');
    if (digest !== pin) throw Error();
    const manifest = JSON.parse(new TextDecoder().decode(bytes));
    if (manifest.edition !== 'PL119-154' || !manifest.indexes[title]) throw Error();
    const index = await import('../bundles/' + manifest.indexes[title] + '/pagefind.js');
    await index.options({baseUrl:'/us-code-tracker/'});
    const hits = await index.search(form.querySelector('input').value);
    const links = new Map(Object.entries(manifest.routes).filter(([key]) => key.startsWith(title + '/')).map(([,r]) => [r[0], r[1]]));
    const list = document.createDocumentFragment();
    for (const hit of hits.results) {
      const {url} = await hit.data();
      if (!links.has(url)) throw Error();
      const li = document.createElement('li');
      const a = document.createElement('a'); a.href = url; a.textContent = links.get(url);
      li.append(a); list.append(li);
    }
    if (request !== id) return;
    results.replaceChildren(list);
    status.textContent = hits.results.length + ' results in the selected title sample.';
  } catch {
    if (request === id) status.textContent = 'Search unavailable for this title. Browse or use the exact citation links.';
  }
});
