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
let stateGeneration = 0;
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
const CLIENT_LABELS = {
  claude: 'Claude Desktop',
  'claude-code': 'Claude Code',
  codex: 'ChatGPT / Codex',
};
let clientBusy = false;
// undefined until the first state, so a test finished before this page loaded is not announced.
let announcedCheckJob;
const CLIENT_REFRESH_TIMEOUT_MS = 10000;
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

function invalidateStalePolls() {
  stateGeneration += 1;
  polling = false;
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
    const failure = new Error(result.error || 'Noe gikk galt. Prøv igjen.');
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
    invalidateStalePolls();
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
}

async function performClientAction(path, clientId, successMessage) {
  if (!active || closed || busy || clientBusy) return;
  const epoch = connectEpoch;
  clientBusy = true;
  if (currentState) renderClients(currentState);
  error('');
  showInfo('');
  try {
    await api(path, { client: clientId });
  } catch (exception) {
    if (epoch === connectEpoch) {
      clientBusy = false;
      if (currentState) renderClients(currentState);
    }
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
    return;
  }
  if (!isCurrentEpoch(epoch)) return;
  invalidateStalePolls();
  const generation = stateGeneration;
  // The buttons stay disabled until this refresh ends, so a poll cannot start a second
  // action meanwhile. The action already succeeded: a failed refresh is left to the poll.
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), CLIENT_REFRESH_TIMEOUT_MS);
  let state = null;
  try {
    state = await api('/api/state', undefined, controller.signal);
  } catch (_ignored) {
    state = null;
  } finally {
    clearTimeout(timer);
  }
  if (!isCurrentEpoch(epoch)) return;
  clientBusy = false;
  if (state && generation === stateGeneration) {
    render(state);
  } else if (currentState) {
    renderClients(currentState);
  }
  if (successMessage) {
    showInfo(successMessage);
  }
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
    ? 'Lagret kommune. Velg en annen fra listen hvis den er feil.'
    : 'Skriv inn kommunen eller barnehageeieren og velg fra listen.';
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
      () => loginError('Kunne ikke hente kommunelisten. Sjekk nettet og prøv igjen.'),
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
      status: 'Koblet til',
      label: 'Slå av',
      action: () => perform('/api/service', { source: source.id, enabled: false }),
    };
  }
  if (source.state === 'connected') {
    return {
      status: 'Slått av',
      label: 'Slå på',
      action: () => perform('/api/service', { source: source.id, enabled: true }),
    };
  }
  if (source.setup === 'token' && source.state !== 'connected') {
    return {
      status: source.has_session ? 'Tokenet må byttes' : 'Ikke koblet til',
      label: 'Legg inn token',
      action: () => openToken(source),
    };
  }
  if (source.state === 'moved') {
    return {
      status: 'Flyttet til vert',
      label: 'Logg inn',
      action: () => openLogin(source),
    };
  }
  if (source.state === 'setup_required' && source.setup === 'unavailable') {
    return { status: 'Ikke tilgjengelig ennå', label: null, action: null };
  }
  const statuses = {
    attention_required: 'Logg inn på nytt',
    unavailable: 'Status utilgjengelig',
  };
  return {
    status: statuses[source.state] || 'Ikke koblet til',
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
    count === 1 ? '1 tjeneste koblet til' : `${count} tjenester koblet til`;
  // A finished connection test is shown in step 3 itself, so it needs no notice on top.
  const finishedCheck = state.job && state.job.phase === 'done' && !state.job.source;
  const activeJob = state.job && !['cancelled'].includes(state.job.phase) && !finishedCheck;
  byId('job').hidden = !activeJob;
  if (announcedCheckJob === undefined) {
    announcedCheckJob = finishedCheck ? state.job.id : null;
  } else if (finishedCheck && state.job.id && state.job.id !== announcedCheckJob) {
    announcedCheckJob = state.job.id;
    showInfo('Testen er ferdig.');
  }
  if (activeJob) {
    byId('job-message').textContent = state.job.message;
    byId('continue-job').hidden = state.job.phase !== 'waiting';
    byId('cancel-job').hidden = !busy;
    const jobActions = byId('job-actions');
    if (jobActions) jobActions.hidden = state.job.phase !== 'waiting' && !busy;
    byId('job').classList.toggle('error', state.job.phase === 'error');
    byId('job').classList.toggle('active', busy);
  }
  const dependencies = byId('dependencies');
  dependencies.replaceChildren();
  renderBrowsers(state.browsers);
  [
    ['browser', 'Nettleser'],
    ['pdf', 'PDF-vedlegg'],
    ['word', 'Word-vedlegg'],
  ].forEach(([key, name]) => {
    const item = document.createElement('li');
    item.textContent = `${name}: ${state.dependencies[key] ? 'OK' : 'ikke funnet'}`;
    dependencies.append(item);
  });
  renderClients(state);
  byId('test').disabled = busy;
  byId('test-result').hidden = !state.tested;
  // The test checks the server only; say what is still missing instead of promising more.
  const hasClient = state.clients.some((client) => client.configured);
  const missing = [];
  if (!count) missing.push('Ingen tjenester er koblet til i steg 1.');
  if (!hasClient) missing.push('Ingen AI-app er koblet til i steg 2.');
  const testMissing = byId('test-missing');
  if (testMissing) {
    testMissing.textContent = missing.join(' ');
    testMissing.hidden = !state.tested || !missing.length;
  }
  // Point to the first missing step; offer the finish only when nothing is missing.
  const complete = state.tested && !missing.length;
  const fix = byId('test-fix');
  if (fix) {
    fix.dataset.next = count ? '2' : '1';
    fix.textContent = count ? 'Koble til AI-app' : 'Koble til tjenester';
    fix.hidden = !state.tested || complete;
  }
  const testNext = byId('test-next');
  if (testNext) testNext.hidden = !complete;
  byId('test').className = state.tested ? 'secondary' : 'primary';
  byId('finish').className = complete ? 'primary' : 'secondary';
}

function renderClients(state) {
  const supportsDisconnect = Boolean(state.capabilities && state.capabilities.disconnect_client);
  for (const client of state.clients) {
    const card = document.querySelector(`[data-client-card="${client.id}"]`);
    const detectedLabel = byId(`${client.id}-detected-label`);
    const status = byId(`${client.id}-status`);
    const connectBtn = document.querySelector(`[data-client="${client.id}"]`);
    const removeBtn = document.querySelector(`[data-client-remove="${client.id}"]`);
    const label = CLIENT_LABELS[client.id] || client.id;
    const isDetected = !!client.detected;
    const isConfigured = !!client.configured;
    const isRegistered = !!client.registered;
    const isPresent = Boolean(client.present || client.registered);
    const hasError = !!client.error;

    if (card) {
      card.dataset.detected = isDetected ? 'true' : 'false';
    }
    if (detectedLabel) {
      detectedLabel.textContent = isDetected ? 'Funnet' : 'Ikke funnet';
    }

    if (isConfigured) {
      status.textContent = 'Koblet til';
    } else if (hasError) {
      status.textContent = 'Oppsettet må sjekkes';
    } else if (isRegistered) {
      status.textContent = 'Koblet til en annen installasjon';
    } else if (isPresent) {
      status.textContent = 'Slått av i appen';
    } else if (isDetected) {
      status.textContent = 'Ikke koblet til';
    } else {
      status.textContent = 'Installer og start appen én gang. Siden oppdaterer seg selv.';
    }
    status.classList.toggle('pending', !isConfigured && !hasError);
    status.classList.toggle('error', hasError);

    const canConnect = isDetected && !isConfigured;
    // On another installation's entry, «Koble fra» would remove that entry; offer only the switch.
    const canRemove = supportsDisconnect && isPresent && !hasError && !(isRegistered && !isConfigured);

    if (connectBtn) {
      connectBtn.hidden = !canConnect;
      connectBtn.disabled = busy || clientBusy;
      if (hasError) {
        connectBtn.textContent = 'Prøv igjen';
        connectBtn.setAttribute('aria-label', `Prøv igjen: ${label}`);
      } else if (isRegistered) {
        connectBtn.textContent = 'Bytt til denne';
        connectBtn.setAttribute('aria-label', `Bytt til denne: ${label}`);
      } else {
        connectBtn.textContent = 'Koble til';
        connectBtn.setAttribute('aria-label', `Koble til ${label}`);
      }
    }
    if (removeBtn) {
      removeBtn.hidden = !canRemove;
      removeBtn.disabled = busy || clientBusy;
      removeBtn.textContent = 'Koble fra';
      removeBtn.setAttribute('aria-label', `Koble fra ${label}`);
    }
  }
}

function renderBrowsers(browsers) {
  const select = byId('login-browser');
  const wanted = [['auto', 'Automatisk (Brave, Chrome eller Edge)']].concat(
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
    ? 'Sjekkes før innlogging.'
    : 'Fant ingen støttet nettleser. Installer Brave, Chrome eller Edge.';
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
    ? `Bruker ${selected.name}.`
    : candidate
      ? `Bruker ${candidate.name} (sjekkes ved innlogging).`
      : checked.advice || 'Ingen nettleser kan brukes.';
  const rejected = checked.items.filter((item) => item.status === 'rejected');
  list.replaceChildren(
    ...rejected.map((item) => {
      const node = document.createElement('li');
      node.textContent = `${item.name} kan ikke brukes: ${item.reason} ${item.advice}`;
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
    byId('doctor-text').textContent = 'Kunne ikke kjøre forhåndssjekken. Velg Kjør på nytt.';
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
    showInfo('Rapporten er merket. Kopier med Ctrl+C eller Cmd+C.');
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
  stateGeneration += 1;
  active = false;
  polling = false;
  clientBusy = false;
  doctorRunning = false;
  stopPolling();
  clearDialogsAndSensitiveState();
}

async function refresh() {
  if (!active || polling || closed) return;
  const epoch = connectEpoch;
  const generation = stateGeneration;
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
    if (!isCurrentEpoch(epoch) || generation !== stateGeneration) return;
    if (refreshErrorKind !== null) error('');
    render(state);
  } catch (exception) {
    if (!isCurrentEpoch(epoch) || generation !== stateGeneration) return;
    if (exception && exception.status === 403) {
      if (remoteMode && remoteCallbacks && remoteCallbacks.onExpired) {
        clearDialogsAndSensitiveState();
        await remoteCallbacks.onExpired();
        return;
      }
      const message = document.createElement('p');
      message.textContent = 'Økten er utløpt. Last siden på nytt.';
      const actions = document.createElement('div');
      actions.className = 'actions';
      actions.append(button('Last siden på nytt', 'secondary', () => window.location.reload()));
      showErrorNodes('expired', [message, actions]);
    } else if (exception && typeof exception.status === 'number') {
      const message = document.createElement('p');
      message.textContent = exception.message || 'Veiviseren svarer ikke akkurat nå.';
      showErrorNodes('http', [message]);
    } else if (remoteMode && remoteCallbacks && remoteCallbacks.onDisconnect) {
      disconnectWizard();
      remoteCallbacks.onDisconnect();
    } else if (onFixedPort) {
      const message = document.createElement('p');
      message.append(
        'Veiviseren svarer ikke lenger. Gå til ',
        pagesLink('oppsettssiden'),
        ' for å starte på nytt.',
      );
      showErrorNodes('offline', [message]);
    } else {
      const message = document.createElement('p');
      message.append(
        'Veiviseren svarer ikke lenger. Start den igjen med ',
        codeNode('familiekilder-mcp setup'),
        ' i terminalen.',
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
    if (epoch === connectEpoch && generation === stateGeneration) {
      polling = false;
    }
  }
}

async function closeSetup() {
  if (busy && !window.confirm('Avbryte det som pågår og avslutte veiviseren?')) return;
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
    heading.textContent = 'Veiviseren er avsluttet';
    const text = document.createElement('p');
    text.textContent = 'Du kan lukke fanen. Det du har satt opp, er lagret.';
    const reopen = document.createElement('p');
    if (onFixedPort) {
      reopen.append('Åpne ', pagesLink('oppsettssiden'), ' hvis du vil endre noe senere.');
    } else {
      reopen.append(
        'Vil du endre noe senere, kjør ',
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
const testFix = byId('test-fix');
if (testFix) {
  testFix.addEventListener('click', (event) => showStep(Number(event.target.dataset.next)));
}
document.querySelectorAll('.connect').forEach((node) =>
  node.addEventListener('click', () => {
    const clientId = node.dataset.client;
    const label = CLIENT_LABELS[clientId] || clientId;
    const existing = currentState && currentState.clients.find((item) => item.id === clientId);
    const message =
      existing && existing.registered && !existing.configured
        ? `${label} er oppdatert.`
        : `${label} er koblet til.`;
    performClientAction('/api/connect', clientId, message);
  }),
);
document.querySelectorAll('.disconnect').forEach((node) =>
  node.addEventListener('click', () => {
    const clientId = node.dataset.clientRemove;
    const label = CLIENT_LABELS[clientId] || clientId;
    performClientAction('/api/disconnect', clientId, `${label} er koblet fra.`);
  }),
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
  if (!byId('consent').checked) {
    loginError('Kryss av for at du vil bruke den uoffisielle koblingen.');
    byId('consent').focus();
    return;
  }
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
      loginError('Kunne ikke hente kommunelisten. Sjekk nettet og prøv igjen.');
      return;
    }
    if (!isCurrentEpoch(epoch)) return;
    const match = list.find((item) => item.label.toLocaleLowerCase('nb') === typed);
    if (!match) {
      loginError('Fant ikke kommunen. Velg fra listen.');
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
    tokenMessage('Kryss av for å erstatte det lagrede tokenet.', true);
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
  tokenMessage('Sjekker tokenet …', false);
  try {
    await api('/api/token', request);
    if (!isCurrentEpoch(epoch)) return;
    invalidateStalePolls();
    const generation = stateGeneration;
    const state = await api('/api/state');
    if (!isCurrentEpoch(epoch) || generation !== stateGeneration) return;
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
      stateGeneration += 1;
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
      clientBusy = false;
      announcedCheckJob = undefined;
      error('');
      showInfo(options.notice || '');
      byId('doctor-text').textContent = 'Sjekker maskinen …';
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
