'use strict';

const SETUP_PORT = 28417;
const PAGES_URL = 'https://familiekilder.github.io/familiekilder-mcp/oppsett/';
const POLL_TIMEOUT_MS = 5000;
const tokenMeta = document.querySelector('meta[name="setup-token"]');
const remoteMode = !tokenMeta;
const onFixedPort = !remoteMode && Number(window.location.port) === SETUP_PORT;
let apiOrigin = '';
let token = tokenMeta ? tokenMeta.content : '';
let active = !remoteMode;
let connectEpoch = 0;
let pollTimer = null;
let pollController = null;
let remoteCallbacks = null;
const byId = (id) => document.getElementById(id);
let currentState = null;
let selectedSource = null;
let polling = false;
let busy = false;
let closed = false;
let refreshErrorKind = null;
let renderedServices = '';
let municipalities = null;
let doctorReport = null;
let doctorRunning = false;
// The wizard registers with every AI app it finds once per page, without asking.
let clientsConnected = false;
let currentStep = 1;

function isCurrentEpoch(epoch) {
  return epoch === connectEpoch && active && !closed;
}

function stopPolling() {
  if (pollTimer !== null) {
    if (typeof clearInterval === 'function') {
      clearInterval(pollTimer);
    }
    pollTimer = null;
  }
  if (pollController) {
    pollController.abort();
    pollController = null;
  }
}

function closeOpenDialogs() {
  for (const id of ['login-dialog', 'token-dialog']) {
    const dialog = byId(id);
    if (dialog && dialog.open && typeof dialog.close === 'function') {
      dialog.close();
    }
  }
}

function clearDialogsAndSensitiveState() {
  closeOpenDialogs();
  for (const id of ['token', 'municipality']) {
    const input = byId(id);
    if (input) input.value = '';
  }
  for (const id of ['consent', 'replace', 'token-replace']) {
    const checkbox = byId(id);
    if (checkbox) checkbox.checked = false;
  }
  const tokenSubmit = byId('token-submit');
  if (tokenSubmit) tokenSubmit.disabled = false;
  selectedSource = null;
  tokenJob = null;
}

async function api(path, value, signal) {
  const options = { headers: { 'X-Setup-Token': token }, cache: 'no-store' };
  if (apiOrigin) {
    options.credentials = 'omit';
    options.redirect = 'error';
  }
  if (signal) {
    options.signal = signal;
  }
  if (value !== undefined) {
    options.method = 'POST';
    options.headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(value);
  }
  const url = apiOrigin ? `${apiOrigin}${path}` : path;
  const response = await fetch(url, options);
  let result = {};
  try {
    result = await response.json();
  } catch (_ignored) {
    result = {};
  }
  if (!response.ok) {
    const failure = new Error(result.error || 'Steget kunne ikke fullføres.');
    failure.status = response.status;
    throw failure;
  }
  return result;
}

function error(message) {
  refreshErrorKind = null;
  const box = byId('error');
  box.replaceChildren();
  box.textContent = message;
  box.hidden = !message;
  if (message) showInfo('');
}

function showErrorNodes(kind, nodes) {
  const box = byId('error');
  if (refreshErrorKind === kind && !box.hidden) return;
  refreshErrorKind = kind;
  box.replaceChildren(...nodes);
  box.hidden = false;
  showInfo('');
}

function showInfo(message) {
  byId('info').textContent = message;
  byId('info').hidden = !message;
}

function button(text, className, action) {
  const node = document.createElement('button');
  node.textContent = text;
  node.className = className;
  node.addEventListener('click', action);
  return node;
}

async function perform(path, value) {
  const epoch = connectEpoch;
  error('');
  showInfo('');
  try {
    await api(path, value);
    if (!isCurrentEpoch(epoch)) return;
    await refresh();
  } catch (exception) {
    if (!isCurrentEpoch(epoch)) return;
    if (remoteMode && remoteCallbacks) {
      if (exception && exception.status === 403 && remoteCallbacks.onExpired) {
        clearDialogsAndSensitiveState();
        await remoteCallbacks.onExpired();
        return;
      }
      if (!(exception && typeof exception.status === 'number') && remoteCallbacks.onDisconnect) {
        disconnectWizard();
        remoteCallbacks.onDisconnect();
        return;
      }
    }
    error(exception.message);
  }
}

function showStep(number, { focus = true } = {}) {
  currentStep = number;
  for (let index = 1; index <= 3; index += 1) {
    byId(`step-${index}`).hidden = index !== number;
  }
  document.querySelectorAll('.step').forEach((step) => {
    const isCurrent = Number(step.dataset.step) === number;
    step.classList.toggle('active', isCurrent);
    if (isCurrent) step.setAttribute('aria-current', 'step');
    else step.removeAttribute('aria-current');
  });
  if (focus) {
    byId(`title-${number}`).focus();
  }
  if (number >= 2) connectClients();
}

async function connectClients() {
  if (!active || closed || clientsConnected || busy) return;
  const epoch = connectEpoch;
  clientsConnected = true;
  try {
    // Fresh state: an app may have been installed since the last poll.
    const state = await api('/api/state');
    if (!isCurrentEpoch(epoch)) return;
    if (!state.clients.some((client) => client.detected && !client.configured)) return;
  } catch (exception) {
    if (epoch === connectEpoch) {
      clientsConnected = false;
    }
    if (
      isCurrentEpoch(epoch) &&
      remoteMode &&
      exception &&
      exception.status === 403 &&
      remoteCallbacks &&
      remoteCallbacks.onExpired
    ) {
      clearDialogsAndSensitiveState();
      remoteCallbacks.onExpired();
    }
    return;
  }
  if (!isCurrentEpoch(epoch)) return;
  await perform('/api/connect', {});
}

function loadMunicipalities() {
  if (!municipalities) {
    const epoch = connectEpoch;
    municipalities = api('/api/flyt-municipalities').then(
      (result) => {
        if (!isCurrentEpoch(epoch)) return [];
        const list = byId('municipalities');
        list.replaceChildren();
        // Two entries can share a name; the organisation number tells them apart.
        const counts = new Map();
        result.municipalities.forEach((item) => {
          counts.set(item.name, (counts.get(item.name) || 0) + 1);
        });
        const labelled = result.municipalities.map((item) => ({
          id: item.id,
          label: counts.get(item.name) > 1 ? `${item.name} (${item.id})` : item.name,
        }));
        labelled.forEach((municipality) => {
          const option = document.createElement('option');
          option.value = municipality.label;
          list.append(option);
        });
        return labelled;
      },
      (exception) => {
        if (epoch === connectEpoch) {
          municipalities = null;
        }
        if (
          isCurrentEpoch(epoch) &&
          remoteMode &&
          exception &&
          exception.status === 403 &&
          remoteCallbacks &&
          remoteCallbacks.onExpired
        ) {
          clearDialogsAndSensitiveState();
          remoteCallbacks.onExpired();
        }
        throw exception;
      },
    );
  }
  return municipalities;
}

function loginError(message) {
  byId('login-error').textContent = message;
  byId('login-error').hidden = !message;
}

// The municipality is chosen in the login dialog, also when logging in again.
function needsMunicipality(source) {
  return source.setup === 'municipality';
}

// The names the stored municipality can have in the field, in lower case.
function storedMunicipalityLabels(source) {
  const stored = source.municipality;
  if (!stored) return [];
  return [stored.name, `${stored.name} (${stored.id})`].map((label) =>
    label.toLocaleLowerCase('nb'),
  );
}

// A new municipality or a new built-in setup logs out of the stored login at
// once, so say so first.
function showMunicipalityWarning() {
  const source = selectedSource;
  const typed = byId('municipality').value.trim().toLocaleLowerCase('nb');
  const warn =
    !!source &&
    needsMunicipality(source) &&
    source.has_session &&
    !storedMunicipalityLabels(source).includes(typed);
  const renewal = !!source && !!source.renewal_pending;
  byId('municipality-warning').hidden = !warn;
  byId('renewal-warning').hidden = !renewal;
  byId('replace-when').hidden = warn || renewal;
}

function openLogin(source) {
  selectedSource = source;
  byId('login-title').textContent = `Koble til ${source.label}`;
  loginError('');
  const municipality = needsMunicipality(source);
  const stored = municipality ? source.municipality : null;
  byId('municipality-field').hidden = !municipality;
  byId('municipality').required = municipality;
  byId('municipality').value = stored ? stored.name : '';
  byId('municipality-hint').textContent = stored
    ? 'Kommunen som er lagret. Er den feil, velger du en annen fra listen før du logger inn.'
    : 'Skriv navnet på kommunen eller den som driver barnehagen, og velg fra listen.';
  if (municipality) {
    loadMunicipalities().then(
      (list) => {
        // Show the stored choice the way the list names it.
        const match = stored && list.find((item) => item.id === stored.id);
        if (match && byId('municipality').value === stored.name) {
          byId('municipality').value = match.label;
        }
        showMunicipalityWarning();
      },
      () =>
        loginError('Kommunelisten kunne ikke hentes. Kontroller nettforbindelsen og prøv igjen.'),
    );
  }
  byId('consent').checked = false;
  byId('replace-label').hidden = !source.has_session;
  byId('replace').checked = false;
  byId('replace').required = source.has_session;
  showMunicipalityWarning();
  byId('login-dialog').showModal();
}

// A source connected with a personal access token the user pastes (Hoopit).
// The job id of the token check this dialog started; its result is shown here.
let tokenJob = null;

function tokenMessage(text, isError) {
  byId('token-error').textContent = text;
  byId('token-error').hidden = !text;
  byId('token-error').classList.toggle('field-error', isError);
}

function openToken(source) {
  selectedSource = source;
  tokenJob = null;
  byId('token-submit').disabled = false;
  byId('token-title').textContent = `Koble til ${source.label}`;
  tokenMessage(source.state === 'connected' ? '' : source.detail || '', true);
  byId('token').value = '';
  byId('token-replace-label').hidden = !source.has_session;
  byId('token-replace').checked = false;
  byId('token-dialog').showModal();
  byId('token').focus();
}

function serviceAction(source) {
  if (source.state === 'connected' && source.enabled) {
    return {
      status: source.setup === 'token' ? 'Token lagret' : 'Innlogging lagret',
      label: 'Slå av',
      action: () => perform('/api/service', { source: source.id, enabled: false }),
    };
  }
  if (source.state === 'connected') {
    return {
      status: 'Klar til å aktiveres',
      label: 'Bruk tjenesten',
      action: () => perform('/api/service', { source: source.id, enabled: true }),
    };
  }
  if (source.setup === 'token' && source.state !== 'connected') {
    return {
      status: source.has_session ? 'Tokenet må fornyes' : 'Ikke koblet til',
      label: 'Koble til med token',
      action: () => openToken(source),
    };
  }
  if (source.state === 'moved') {
    return {
      status: 'Flyttet til verten',
      label: 'Logg inn',
      action: () => openLogin(source),
    };
  }
  if (source.state === 'setup_required' && source.setup === 'unavailable') {
    return { status: 'Ikke tilgjengelig i veiviseren ennå', label: null, action: null };
  }
  const statuses = {
    attention_required: 'Logg inn på nytt',
    unavailable: 'Status kunne ikke leses',
  };
  return {
    status: statuses[source.state] || 'Ikke logget inn',
    label: 'Logg inn',
    action: () => openLogin(source),
  };
}

function renderServices(state) {
  const signature = JSON.stringify([state.services, busy]);
  if (signature === renderedServices) return;
  renderedServices = signature;
  const container = byId('services');
  container.replaceChildren();
  state.services.forEach((source) => {
    const row = document.createElement('article');
    row.className = 'service';
    const top = document.createElement('div');
    top.className = 'service-top';
    const info = document.createElement('div');
    const heading = document.createElement('h2');
    heading.textContent = source.label;
    const description = document.createElement('p');
    description.className = 'service-description';
    description.textContent = source.description;
    info.append(heading, description);
    if (source.detail) {
      const detail = document.createElement('p');
      detail.className = 'service-description';
      detail.textContent = source.detail;
      info.append(detail);
    }
    const controls = document.createElement('div');
    controls.className = 'service-controls';
    const choice = serviceAction(source);
    const status = document.createElement('span');
    const ready = source.state === 'connected' && !source.enabled;
    status.className = `status ${ready ? 'ready' : source.state}`;
    status.textContent = choice.status;
    controls.append(status);
    if (choice.label) {
      const action = button(choice.label, 'secondary', choice.action);
      action.disabled = busy;
      controls.append(action);
    }
    if (source.has_session && source.setup === 'token' && source.state === 'connected') {
      const again = button('Bytt token', 'text-button', () => openToken(source));
      again.disabled = busy;
      controls.append(again);
    } else if (source.has_session && choice.label !== 'Logg inn' && source.setup !== 'token') {
      const again = button('Logg inn på nytt', 'text-button', () => openLogin(source));
      again.disabled = busy;
      controls.append(again);
    }
    top.append(info, controls);
    row.append(top);
    container.append(row);
  });
}

// While the dialog's check runs, show its progress and outcome in the dialog.
function renderTokenJob(state) {
  const job = state.job;
  if (!tokenJob || !job || job.id !== tokenJob || !byId('token-dialog').open) return;
  if (job.phase === 'working') {
    tokenMessage(job.message, false);
    return;
  }
  tokenJob = null;
  byId('token-submit').disabled = false;
  if (job.phase === 'done') {
    byId('token-dialog').close();
    showInfo(job.message);
  } else {
    tokenMessage(job.message, true);
    byId('token').focus();
  }
}

function render(state) {
  currentState = state;
  renderTokenJob(state);
  busy = !!state.job && ['working', 'waiting'].includes(state.job.phase);
  byId('version').textContent = `familiekilder-mcp ${state.version}`;
  byId('data-root').textContent = state.data_root ? `Datamappe: ${state.data_root}` : '';
  renderServices(state);
  const count = state.services.filter(
    (source) => source.enabled && source.state === 'connected',
  ).length;
  byId('connected-count').textContent =
    count === 1 ? '1 tjeneste er koblet til' : `${count} tjenester er koblet til`;
  const activeJob = state.job && !['cancelled'].includes(state.job.phase);
  byId('job').hidden = !activeJob;
  if (activeJob) {
    byId('job-message').textContent = state.job.message;
    byId('continue-job').hidden = state.job.phase !== 'waiting';
    byId('cancel-job').hidden = !busy;
    byId('job').classList.toggle('error', state.job.phase === 'error');
    byId('job').classList.toggle('active', busy);
  }
  const dependencies = byId('dependencies');
  dependencies.replaceChildren();
  renderBrowsers(state.browsers);
  [
    ['browser', 'Nettleser for innlogging'],
    ['pdf', 'PDF-lesing'],
    ['word', 'Word-lesing'],
  ].forEach(([key, name]) => {
    const item = document.createElement('li');
    item.textContent = `${name}: ${state.dependencies[key] ? 'klart' : 'ikke funnet'}`;
    dependencies.append(item);
  });
  for (const client of state.clients) {
    const status = byId(`${client.id}-status`);
    const node = document.querySelector(`[data-client="${client.id}"]`);
    if (client.configured) {
      status.textContent = 'Koblingen er lagt til.';
    } else if (client.error) {
      status.textContent = 'Konfigurasjonen må kontrolleres.';
    } else if (client.detected) {
      status.textContent = 'Ikke koblet til ennå.';
    } else {
      status.textContent = 'Ikke funnet på maskinen.';
    }
    status.classList.toggle('pending', !client.configured);
    node.hidden = client.configured;
    node.disabled = busy;
    node.textContent = client.detected ? 'Prøv igjen' : 'Legg til likevel';
  }
  byId('test').disabled = busy;
  byId('test-result').hidden = !state.tested;
  // Shown during a login: register once the login is done.
  if (currentStep >= 2) connectClients();
}

function renderBrowsers(browsers) {
  const select = byId('login-browser');
  const wanted = [['auto', 'Automatisk: den første av Brave, Chrome og Edge']].concat(
    browsers.installed.map((browser) => [browser.id, browser.name]),
  );
  if (browsers.chosen !== 'auto' && !browsers.installed.some((b) => b.id === browsers.chosen)) {
    wanted.push([browsers.chosen, `${browsers.chosen} (ikke funnet)`]);
  }
  const current = [...select.options].map((option) => `${option.value}:${option.text}`).join('|');
  if (current !== wanted.map(([id, name]) => `${id}:${name}`).join('|')) {
    select.replaceChildren(
      ...wanted.map(([id, name]) => {
        const option = document.createElement('option');
        option.value = id;
        option.text = name;
        return option;
      }),
    );
  }
  select.value = browsers.chosen;
  select.disabled = busy;
  const used = browsers.installed.find((browser) => browser.id === browsers.used);
  byId('login-browser-status').textContent = used
    ? 'Nettleseren kontrolleres før innlogging.'
    : 'Fant ingen av nettleserne. Installer Brave, Google Chrome eller Microsoft Edge.';
  renderBrowserChecks(browsers);
}

// The checked result from the pre-flight report, once it has run for the current choice.
function renderBrowserChecks(browsers) {
  const list = byId('login-browser-rejected');
  const checked = doctorReport && doctorReport.browsers;
  if (!checked || checked.choice !== browsers.chosen) {
    list.replaceChildren();
    list.hidden = true;
    return;
  }
  const selected = checked.items.find((item) => item.status === 'selected');
  const candidate = checked.items.find((item) => item.status === 'candidate');
  byId('login-browser-status').textContent = selected
    ? `Innloggingen åpnes i ${selected.name}.`
    : candidate
      ? `${candidate.name} er første kandidat. Signaturen sjekkes ved innlogging.`
      : checked.advice || 'Ingen nettleser kan brukes til innlogging.';
  const rejected = checked.items.filter((item) => item.status === 'rejected');
  list.replaceChildren(
    ...rejected.map((item) => {
      const node = document.createElement('li');
      node.textContent = `${item.name} er avvist: ${item.reason} ${item.advice}`;
      return node;
    }),
  );
  list.hidden = rejected.length === 0;
}

async function runDoctor() {
  if (!active || doctorRunning || closed) return;
  const epoch = connectEpoch;
  doctorRunning = true;
  byId('doctor-run').disabled = true;
  try {
    const result = await api('/api/doctor');
    if (!isCurrentEpoch(epoch)) return;
    doctorReport = result.report;
    byId('doctor-text').textContent = result.text;
    byId('doctor-copy').disabled = false;
    if (currentState) renderBrowsers(currentState.browsers);
  } catch (exception) {
    if (!isCurrentEpoch(epoch)) return;
    if (remoteMode && exception && exception.status === 403 && remoteCallbacks && remoteCallbacks.onExpired) {
      clearDialogsAndSensitiveState();
      remoteCallbacks.onExpired();
      return;
    }
    byId('doctor-text').textContent =
      'Forhåndssjekken kunne ikke kjøres her. Kjør familiekilder-mcp doctor i et terminalvindu.';
  } finally {
    if (epoch === connectEpoch) {
      doctorRunning = false;
      byId('doctor-run').disabled = false;
    }
  }
}

async function copyDoctor() {
  const text = byId('doctor-text').textContent;
  try {
    await navigator.clipboard.writeText(text);
    showInfo('Rapporten er kopiert.');
  } catch (exception) {
    // Without clipboard access the text is selected, so the user can copy it.
    const range = document.createRange();
    range.selectNodeContents(byId('doctor-text'));
    window.getSelection().removeAllRanges();
    window.getSelection().addRange(range);
    showInfo('Rapporten er merket. Kopier den med Ctrl+C eller Cmd+C.');
  }
}

function pagesLink(label) {
  const link = document.createElement('a');
  link.href = PAGES_URL;
  link.textContent = label;
  return link;
}

function codeNode(text) {
  const node = document.createElement('code');
  node.textContent = text;
  return node;
}

function disconnectWizard() {
  connectEpoch += 1;
  active = false;
  polling = false;
  doctorRunning = false;
  stopPolling();
  clearDialogsAndSensitiveState();
}

async function refresh() {
  if (!active || polling || closed) return;
  const epoch = connectEpoch;
  polling = true;
  const controller =
    typeof AbortController === 'function' && typeof setTimeout === 'function'
      ? new AbortController()
      : null;
  let timerId = null;
  if (controller) {
    pollController = controller;
    timerId = setTimeout(() => {
      controller.abort();
    }, POLL_TIMEOUT_MS);
  }
  try {
    const state = await api('/api/state', undefined, controller ? controller.signal : undefined);
    if (!isCurrentEpoch(epoch)) return;
    if (refreshErrorKind !== null) error('');
    render(state);
  } catch (exception) {
    if (!isCurrentEpoch(epoch)) return;
    if (exception && exception.status === 403) {
      if (remoteMode && remoteCallbacks && remoteCallbacks.onExpired) {
        clearDialogsAndSensitiveState();
        await remoteCallbacks.onExpired();
        return;
      }
      const message = document.createElement('p');
      message.textContent =
        'Oppsettsvinduet er utløpt. Last siden på nytt for å koble til på nytt.';
      const actions = document.createElement('div');
      actions.className = 'actions';
      actions.append(button('Last siden på nytt', 'secondary', () => window.location.reload()));
      showErrorNodes('expired', [message, actions]);
    } else if (exception && typeof exception.status === 'number') {
      const message = document.createElement('p');
      message.textContent = exception.message || 'Oppsettet svarer ikke akkurat nå.';
      showErrorNodes('http', [message]);
    } else if (remoteMode && remoteCallbacks && remoteCallbacks.onDisconnect) {
      disconnectWizard();
      remoteCallbacks.onDisconnect();
    } else if (onFixedPort) {
      const message = document.createElement('p');
      message.append(
        'Oppsettet svarer ikke lenger. Gå til ',
        pagesLink('oppsettssiden'),
        ' for å åpne det igjen.',
      );
      showErrorNodes('offline', [message]);
    } else {
      const message = document.createElement('p');
      message.append(
        'Oppsettet svarer ikke lenger. Åpne det igjen fra terminalen med ',
        codeNode('familiekilder-mcp setup'),
        '.',
      );
      showErrorNodes('offline', [message]);
    }
  } finally {
    if (timerId !== null && typeof clearTimeout === 'function') {
      clearTimeout(timerId);
    }
    if (pollController === controller) {
      pollController = null;
    }
    if (epoch === connectEpoch) {
      polling = false;
    }
  }
}

async function closeSetup() {
  if (busy && !window.confirm('Avbryte det pågående steget og avslutte oppsettet?')) return;
  const epoch = connectEpoch;
  try {
    await api('/api/close', {});
    if (!isCurrentEpoch(epoch)) return;
    closed = true;
    disconnectWizard();
    if (remoteMode && remoteCallbacks && remoteCallbacks.onClosed) {
      remoteCallbacks.onClosed();
      return;
    }
    byId('main').replaceChildren();
    const heading = document.createElement('h1');
    heading.textContent = 'Oppsettet er avsluttet.';
    const text = document.createElement('p');
    text.textContent = 'Du kan lukke fanen. AI-klienten starter MCP-serveren når du bruker den.';
    const reopen = document.createElement('p');
    if (onFixedPort) {
      reopen.append(
        'Vil du åpne oppsettet igjen senere, kan du gå til ',
        pagesLink('oppsettssiden'),
        ' eller kjøre ',
        codeNode('familiekilder-mcp setup'),
        ' i terminalen.',
      );
    } else {
      reopen.append(
        'Vil du åpne oppsettet igjen senere, kjører du ',
        codeNode('familiekilder-mcp setup'),
        ' i terminalen.',
      );
    }
    byId('main').append(heading, text, reopen);
    document.querySelectorAll('.sidebar button').forEach((node) => {
      node.disabled = true;
    });
  } catch (exception) {
    if (!isCurrentEpoch(epoch)) return;
    if (remoteMode && remoteCallbacks) {
      if (exception && exception.status === 403 && remoteCallbacks.onExpired) {
        clearDialogsAndSensitiveState();
        await remoteCallbacks.onExpired();
        return;
      }
      if (!(exception && typeof exception.status === 'number') && remoteCallbacks.onDisconnect) {
        disconnectWizard();
        remoteCallbacks.onDisconnect();
        return;
      }
    }
    error(exception.message);
  }
}

document
  .querySelectorAll('[data-step]')
  .forEach((node) => node.addEventListener('click', () => showStep(Number(node.dataset.step))));
document
  .querySelectorAll('[data-next]')
  .forEach((node) => node.addEventListener('click', () => showStep(Number(node.dataset.next))));
document
  .querySelectorAll('.connect')
  .forEach((node) =>
    node.addEventListener('click', () => perform('/api/connect', { client: node.dataset.client })),
  );
byId('test').addEventListener('click', () => perform('/api/start', { action: 'check' }));
byId('login-browser').addEventListener('change', async (event) => {
  const epoch = connectEpoch;
  await perform('/api/browser', { browser: event.target.value });
  if (isCurrentEpoch(epoch)) {
    runDoctor();
  }
});
byId('doctor-run').addEventListener('click', runDoctor);
byId('doctor-copy').addEventListener('click', copyDoctor);
byId('close').addEventListener('click', closeSetup);
byId('finish').addEventListener('click', closeSetup);
byId('dismiss-login').addEventListener('click', () => byId('login-dialog').close());
byId('municipality').addEventListener('input', showMunicipalityWarning);
byId('login-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const epoch = connectEpoch;
  if (!selectedSource) return;
  const request = {
    action: 'login',
    source: selectedSource.id,
    consent: byId('consent').checked,
    replace: byId('replace').checked,
  };
  const typed = byId('municipality').value.trim().toLocaleLowerCase('nb');
  if (
    needsMunicipality(selectedSource) &&
    storedMunicipalityLabels(selectedSource).includes(typed)
  ) {
    // Unchanged: the service keeps the stored municipality without a lookup.
    request.municipality = selectedSource.municipality.id;
  } else if (needsMunicipality(selectedSource)) {
    let list;
    try {
      list = await loadMunicipalities();
    } catch (exception) {
      if (!isCurrentEpoch(epoch)) return;
      loginError('Kommunelisten kunne ikke hentes. Kontroller nettforbindelsen og prøv igjen.');
      return;
    }
    if (!isCurrentEpoch(epoch)) return;
    const match = list.find((item) => item.label.toLocaleLowerCase('nb') === typed);
    if (!match) {
      loginError('Fant ikke kommunen. Velg en kommune fra listen.');
      byId('municipality').focus();
      return;
    }
    request.municipality = match.id;
  }
  byId('login-dialog').close();
  await perform('/api/start', request);
});
byId('dismiss-token').addEventListener('click', () => byId('token-dialog').close());
byId('token-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const epoch = connectEpoch;
  if (!selectedSource) return;
  const pastedToken = byId('token').value.trim();
  if (!pastedToken) {
    tokenMessage('Lim inn tokenet fra Hoopit.', true);
    return;
  }
  if (selectedSource.has_session && !byId('token-replace').checked) {
    tokenMessage('Kryss av for at tokenet som er lagret, kan erstattes.', true);
    return;
  }
  const request = {
    source: selectedSource.id,
    token: pastedToken,
    replace: byId('token-replace').checked,
  };
  // The field is cleared before sending, so the token is not left in the page.
  byId('token').value = '';
  byId('token-submit').disabled = true;
  tokenMessage('Kontrollerer tokenet hos Hoopit …', false);
  try {
    await api('/api/token', request);
    if (!isCurrentEpoch(epoch)) return;
    const state = await api('/api/state');
    if (!isCurrentEpoch(epoch)) return;
    tokenJob = state.job && state.job.id;
    render(state);
  } catch (exception) {
    if (!isCurrentEpoch(epoch)) return;
    byId('token-submit').disabled = false;
    if (remoteMode && remoteCallbacks) {
      if (exception && exception.status === 403 && remoteCallbacks.onExpired) {
        clearDialogsAndSensitiveState();
        await remoteCallbacks.onExpired();
        return;
      }
      if (!(exception && typeof exception.status === 'number') && remoteCallbacks.onDisconnect) {
        disconnectWizard();
        remoteCallbacks.onDisconnect();
        return;
      }
    }
    tokenMessage(exception.message, true);
  }
});
byId('continue-job').addEventListener('click', () =>
  perform('/api/job', { id: currentState.job.id, action: 'continue' }),
);
byId('cancel-job').addEventListener('click', () =>
  perform('/api/job', { id: currentState.job.id, action: 'cancel' }),
);

if (remoteMode) {
  window.FamiliekilderSetup = {
    async connect(options) {
      connectEpoch += 1;
      const epoch = connectEpoch;
      stopPolling();
      clearDialogsAndSensitiveState();
      apiOrigin = options.origin;
      token = options.token;
      remoteCallbacks = {
        onDisconnect: options.onDisconnect || null,
        onExpired: options.onExpired || null,
        onClosed: options.onClosed || null,
      };
      active = true;
      closed = false;
      polling = false;
      busy = false;
      currentState = null;
      currentStep = 1;
      refreshErrorKind = null;
      renderedServices = '';
      municipalities = null;
      doctorReport = null;
      doctorRunning = false;
      clientsConnected = false;
      error('');
      showInfo(options.notice || '');
      byId('doctor-text').textContent = 'Kjører forhåndssjekken …';
      byId('doctor-copy').disabled = true;
      document.querySelectorAll('.sidebar button').forEach((node) => {
        node.disabled = false;
      });
      const state = await api('/api/state', undefined, options.signal);
      if (!isCurrentEpoch(epoch)) return false;
      render(state);
      showStep(1, { focus: false });
      runDoctor();
      pollTimer = setInterval(refresh, 1200);
      return true;
    },
    focusCurrentStep() {
      const heading = byId(`title-${currentStep}`);
      if (heading && typeof heading.focus === 'function') {
        heading.focus();
      }
    },
    disconnect: disconnectWizard,
  };
} else {
  refresh();
  runDoctor();
  pollTimer = setInterval(refresh, 1200);
}
