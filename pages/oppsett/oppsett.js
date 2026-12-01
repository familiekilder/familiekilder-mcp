(() => {
  'use strict';

  const SETUP_PORT = 28417;
  const LOCAL_ORIGIN = `http://127.0.0.1:${SETUP_PORT}`;
  const STATUS_PATH = '/status';
  const SESSION_PATH = '/api/session';
  const STATUS_URL = `${LOCAL_ORIGIN}${STATUS_PATH}`;
  const SESSION_URL = `${LOCAL_ORIGIN}${SESSION_PATH}`;
  const STATUS_APP = 'familiekilder-mcp';
  const SUPPORTED_PROTOCOLS = [2];
  const LEGACY_PROTOCOLS = [1];

  const PERMISSION_NAMES = ['loopback-network', 'local-network-access'];
  const KNOWN_TIMEOUT_MS = 5000;
  const UNKNOWN_TIMEOUT_MS = 60000;
  const PROMPT_HELP_MS = 60000;

  const TEXT = {
    idleTitle: 'Koble til det lokale oppsettet',
    idleDetail:
      'Nettleseren kan spørre om tilgang til apper på denne enheten når du kobler til. Velg Tillat for å bruke veiviseren direkte her.',
    idleAction: 'Koble til oppsettet',
    checkingTitle: 'Kobler til oppsettet …',
    checkingDetail:
      'Spør det lokale oppsettet på denne maskinen. Hvis nettleseren spør om tilgang til apper på enheten, velg Tillat.',
    checkingAction: 'Prøv igjen',
    incompatibleLegacyTitle: 'Familiekilder kjører, men må åpnes lokalt',
    incompatibleLegacyDetail:
      'Denne versjonen av veiviseren på maskinen støtter ikke direkte tilkobling fra denne siden. Åpne den lokale veiviseren i en ny fane, eller oppdater familiekilder-mcp.',
    incompatibleNewerTitle: 'Familiekilder kjører med en nyere versjon',
    incompatibleNewerDetail:
      'Last siden på nytt, eller åpne den lokale veiviseren direkte i en ny fane.',
    incompatibleAction: 'Prøv igjen',
    noContactTitle: 'Vi får ikke kontakt med Familiekilder på denne maskinen',
    noContactDetail:
      'Du kan prøve igjen, åpne veiviseren direkte under, eller sende beskjeden under til AI-agenten.',
    disconnectedDetail:
      'Veiviseren på maskinen svarer ikke lenger. Send beskjeden under til AI-agenten for å starte den igjen, og klikk Prøv igjen.',
    noContactAction: 'Prøv igjen',
    copiedFeedback: 'Beskjeden er kopiert.',
    selectedFeedback: 'Beskjeden er merket. Kopier den med Ctrl+C eller Cmd+C.',
  };

  function byId(id) {
    return document.getElementById(id);
  }

  function getPermissionsApi() {
    if (typeof navigator !== 'undefined' && navigator && navigator.permissions) {
      return navigator.permissions;
    }
    return null;
  }

  function getClipboardApi() {
    if (typeof navigator !== 'undefined' && navigator && navigator.clipboard) {
      return navigator.clipboard;
    }
    return null;
  }

  function getSelectionObject() {
    if (typeof getSelection === 'function') {
      return getSelection();
    }
    if (typeof window !== 'undefined' && window && typeof window.getSelection === 'function') {
      return window.getSelection();
    }
    return null;
  }

  function getWizardController() {
    if (typeof window !== 'undefined' && window && window.FamiliekilderSetup) {
      return window.FamiliekilderSetup;
    }
    return null;
  }

  async function queryPermission() {
    const permissions = getPermissionsApi();
    if (!permissions || typeof permissions.query !== 'function') {
      return null;
    }
    for (const name of PERMISSION_NAMES) {
      try {
        const status = await permissions.query({ name });
        if (status && typeof status.state === 'string') {
          return status;
        }
      } catch (_error) {
        // Browser does not recognize this permission name; try the next one.
      }
    }
    return null;
  }

  function isStatusEnvelope(data) {
    return (
      data !== null &&
      typeof data === 'object' &&
      !Array.isArray(data) &&
      data.app === STATUS_APP &&
      typeof data.protocol === 'number' &&
      Number.isInteger(data.protocol)
    );
  }

  let latestAttemptId = 0;
  let activeAttempt = null;
  let refreshingSession = null;
  let refreshController = null;

  function cancelSessionRefresh() {
    if (refreshController) {
      refreshController.abort();
      refreshController = null;
    }
    refreshingSession = null;
  }

  function isCurrent(attempt) {
    return attempt.id === latestAttemptId;
  }

  function clearTimeoutSafe(timerId) {
    if (timerId !== null) {
      clearTimeout(timerId);
    }
  }

  function detachPermissionListener(attempt) {
    if (!attempt.permissionStatus || !attempt.permissionListener) {
      return;
    }
    if (typeof attempt.permissionStatus.removeEventListener === 'function') {
      attempt.permissionStatus.removeEventListener('change', attempt.permissionListener);
    } else if (attempt.permissionStatus.onchange === attempt.permissionListener) {
      attempt.permissionStatus.onchange = null;
    }
    attempt.permissionStatus = null;
    attempt.permissionListener = null;
  }

  function cleanupAttempt(attempt, abortRequest) {
    clearTimeoutSafe(attempt.timeoutId);
    attempt.timeoutId = null;
    clearTimeoutSafe(attempt.promptHelpId);
    attempt.promptHelpId = null;
    detachPermissionListener(attempt);
    if (abortRequest && !attempt.finished && attempt.controller) {
      attempt.controller.abort();
    }
    if (activeAttempt === attempt) {
      activeAttempt = null;
    }
  }

  function showView(view) {
    const connectView = byId('connect-view');
    const wizardView = byId('wizard-view');
    const closedView = byId('closed-view');
    const pageLabel = byId('page-label');
    const localLabel = byId('local-label');
    const isWizard = view === 'wizard';
    const isClosed = view === 'closed';

    if (connectView) connectView.hidden = isWizard || isClosed;
    if (wizardView) wizardView.hidden = !isWizard;
    if (closedView) closedView.hidden = !isClosed;
    if (pageLabel) pageLabel.hidden = isWizard;
    if (localLabel) localLabel.hidden = !isWizard;

    if (!isWizard) {
      const version = byId('version');
      const dataRoot = byId('data-root');
      if (version) version.textContent = STATUS_APP;
      if (dataRoot) dataRoot.textContent = '';
    }
  }

  function renderState(state, options = {}) {
    const panel = byId('check-panel');
    const title = byId('status-title');
    const detail = byId('status-detail');
    const promptHelp = byId('status-prompt-help');
    const denied = byId('status-denied');
    const continueLink = byId('continue-link');
    const checkButton = byId('check-button');
    const otherAddress = byId('other-address-note');

    panel.dataset.state = state;
    if (state === 'checking') {
      panel.setAttribute('aria-busy', 'true');
    } else {
      panel.removeAttribute('aria-busy');
    }

    promptHelp.hidden = !options.promptHelp;
    denied.hidden = !options.denied;
    continueLink.hidden = state !== 'incompatible';
    otherAddress.hidden = state !== 'incompatible';

    if (state === 'idle') {
      title.textContent = TEXT.idleTitle;
      detail.textContent = TEXT.idleDetail;
      checkButton.textContent = TEXT.idleAction;
      checkButton.className = 'primary';
    } else if (state === 'checking') {
      title.textContent = TEXT.checkingTitle;
      detail.textContent = TEXT.checkingDetail;
      checkButton.textContent = TEXT.checkingAction;
      checkButton.className = 'secondary';
    } else if (state === 'incompatible') {
      const isLegacy = Boolean(options.legacy);
      title.textContent = isLegacy ? TEXT.incompatibleLegacyTitle : TEXT.incompatibleNewerTitle;
      detail.textContent = isLegacy ? TEXT.incompatibleLegacyDetail : TEXT.incompatibleNewerDetail;
      checkButton.textContent = TEXT.incompatibleAction;
      checkButton.className = 'secondary';
    } else if (state === 'no-contact') {
      title.textContent = TEXT.noContactTitle;
      detail.textContent = options.disconnected ? TEXT.disconnectedDetail : TEXT.noContactDetail;
      checkButton.textContent = TEXT.noContactAction;
      checkButton.className = 'primary';
    }
  }

  function scheduleAbortTimeout(attempt, delayMs) {
    clearTimeoutSafe(attempt.timeoutId);
    attempt.timeoutId = setTimeout(() => {
      attempt.timeoutId = null;
      if (!isCurrent(attempt) || attempt.finished) {
        return;
      }
      if (attempt.controller) {
        attempt.controller.abort();
      }
      handleFailure(attempt);
    }, delayMs);
  }

  async function handleFailure(attempt) {
    if (!isCurrent(attempt) || attempt.finished) {
      return;
    }
    attempt.finished = true;
    cleanupAttempt(attempt, false);
    const permissionStatus = await queryPermission();
    if (!isCurrent(attempt)) {
      return;
    }
    const isDenied = Boolean(permissionStatus && permissionStatus.state === 'denied');
    showView('connect');
    renderState('no-contact', { denied: isDenied });
  }

  function handleIncompatible(attempt, protocol) {
    if (!isCurrent(attempt) || attempt.finished) {
      return;
    }
    attempt.finished = true;
    cleanupAttempt(attempt, false);
    showView('connect');
    renderState('incompatible', { legacy: LEGACY_PROTOCOLS.includes(protocol) });
  }

  async function requestSessionToken(signal) {
    const requestOptions = {
      method: 'POST',
      cache: 'no-store',
      credentials: 'omit',
      redirect: 'error',
      headers: { 'Content-Type': 'application/json' },
      body: '{}',
    };
    if (signal) {
      requestOptions.signal = signal;
    }
    const response = await fetch(SESSION_URL, requestOptions);
    if (!response || !response.ok) {
      return null;
    }
    const payload = await response.json();
    if (
      !payload ||
      typeof payload !== 'object' ||
      typeof payload.token !== 'string' ||
      !payload.token
    ) {
      return null;
    }
    return payload.token;
  }

  async function handleWizardDisconnect() {
    cancelSessionRefresh();
    latestAttemptId += 1;
    const disconnectId = latestAttemptId;
    if (activeAttempt) {
      cleanupAttempt(activeAttempt, true);
    }
    renderState('no-contact', { denied: false, disconnected: true });
    showView('connect');
    const permissionStatus = await queryPermission();
    if (disconnectId !== latestAttemptId) {
      return;
    }
    if (permissionStatus && permissionStatus.state === 'denied') {
      renderState('no-contact', { denied: true, disconnected: true });
    }
  }

  function handleWizardClosed() {
    cancelSessionRefresh();
    latestAttemptId += 1;
    if (activeAttempt) {
      cleanupAttempt(activeAttempt, true);
    }
    renderState('idle');
    showView('closed');
    const closedTitle = byId('closed-title');
    if (closedTitle && typeof closedTitle.focus === 'function') {
      closedTitle.focus();
    }
  }

  function handleWizardExpired() {
    if (refreshingSession) {
      return refreshingSession;
    }
    const sessionEpoch = latestAttemptId;
    const controller = typeof AbortController === 'function' ? new AbortController() : null;
    refreshController = controller;
    refreshingSession = (async () => {
      const timerId = setTimeout(() => {
        if (controller) controller.abort();
      }, KNOWN_TIMEOUT_MS);
      try {
        const nextToken = await requestSessionToken(controller ? controller.signal : undefined);
        if (sessionEpoch !== latestAttemptId) {
          return false;
        }
        const wizard = getWizardController();
        if (nextToken && wizard && typeof wizard.setToken === 'function') {
          wizard.setToken(nextToken);
          return true;
        }
      } catch (_error) {
        // Fall through to disconnect if still current.
      } finally {
        clearTimeoutSafe(timerId);
        if (refreshController === controller) {
          refreshController = null;
        }
        refreshingSession = null;
      }
      if (sessionEpoch !== latestAttemptId) {
        return false;
      }
      const wizard = getWizardController();
      if (wizard && typeof wizard.disconnect === 'function') {
        wizard.disconnect();
      }
      await handleWizardDisconnect();
      return false;
    })();
    return refreshingSession;
  }

  async function finishConnect(attempt, token) {
    const wizard = getWizardController();
    if (!wizard || typeof wizard.connect !== 'function') {
      if (!isCurrent(attempt) || attempt.finished) {
        return;
      }
      attempt.finished = true;
      cleanupAttempt(attempt, false);
      renderState('connected');
      showView('wizard');
      return;
    }
    let connected;
    try {
      connected = await wizard.connect({
        origin: LOCAL_ORIGIN,
        token,
        signal: attempt.controller ? attempt.controller.signal : undefined,
        onDisconnect: handleWizardDisconnect,
        onExpired: handleWizardExpired,
        onClosed: handleWizardClosed,
      });
    } catch (_error) {
      if (isCurrent(attempt) && typeof wizard.disconnect === 'function') {
        wizard.disconnect();
      }
      await handleFailure(attempt);
      return;
    }
    if (connected === false || !isCurrent(attempt) || attempt.finished) {
      if (isCurrent(attempt) && typeof wizard.disconnect === 'function') {
        wizard.disconnect();
      }
      return;
    }
    attempt.finished = true;
    cleanupAttempt(attempt, false);
    renderState('connected');
    showView('wizard');
    if (typeof wizard.focusCurrentStep === 'function') {
      wizard.focusCurrentStep();
    }
  }

  function attachPermissionTimers(attempt, permissionStatus) {
    if (!isCurrent(attempt) || attempt.finished) {
      return;
    }
    if (!permissionStatus) {
      scheduleAbortTimeout(attempt, UNKNOWN_TIMEOUT_MS);
      return;
    }
    if (permissionStatus.state !== 'prompt') {
      scheduleAbortTimeout(attempt, KNOWN_TIMEOUT_MS);
      return;
    }

    // In prompt state, show neutral help after 60 s without aborting the pending request.
    attempt.promptHelpId = setTimeout(() => {
      attempt.promptHelpId = null;
      if (!isCurrent(attempt) || attempt.finished) {
        return;
      }
      byId('status-prompt-help').hidden = false;
    }, PROMPT_HELP_MS);

    const onChange = () => {
      if (!isCurrent(attempt) || attempt.finished) {
        return;
      }
      if (permissionStatus.state === 'prompt') {
        return;
      }
      detachPermissionListener(attempt);
      clearTimeoutSafe(attempt.promptHelpId);
      attempt.promptHelpId = null;
      byId('status-prompt-help').hidden = true;
      scheduleAbortTimeout(attempt, KNOWN_TIMEOUT_MS);
    };

    attempt.permissionStatus = permissionStatus;
    attempt.permissionListener = onChange;
    if (typeof permissionStatus.addEventListener === 'function') {
      permissionStatus.addEventListener('change', onChange);
    } else {
      permissionStatus.onchange = onChange;
    }
  }

  function startCheck() {
    cancelSessionRefresh();
    if (activeAttempt) {
      cleanupAttempt(activeAttempt, true);
      activeAttempt = null;
    }
    const wizard = getWizardController();
    if (wizard && typeof wizard.disconnect === 'function') {
      wizard.disconnect();
    }

    latestAttemptId += 1;
    const controller = typeof AbortController === 'function' ? new AbortController() : null;
    const attempt = {
      id: latestAttemptId,
      controller,
      timeoutId: null,
      promptHelpId: null,
      permissionStatus: null,
      permissionListener: null,
      finished: false,
    };
    activeAttempt = attempt;

    renderState('checking');
    showView('connect');

    // Start the loopback request synchronously inside the click handler before querying permission.
    const requestOptions = {
      method: 'GET',
      cache: 'no-store',
      credentials: 'omit',
      redirect: 'error',
    };
    if (controller) {
      requestOptions.signal = controller.signal;
    }

    let fetchPromise;
    try {
      fetchPromise = fetch(STATUS_URL, requestOptions);
    } catch (_error) {
      handleFailure(attempt);
      return;
    }

    queryPermission().then((permissionStatus) => {
      attachPermissionTimers(attempt, permissionStatus);
    });

    Promise.resolve(fetchPromise).then(
      async (response) => {
        if (!isCurrent(attempt) || attempt.finished) {
          return;
        }
        if (!response || !response.ok) {
          await handleFailure(attempt);
          return;
        }
        let payload;
        try {
          payload = await response.json();
        } catch (_error) {
          await handleFailure(attempt);
          return;
        }
        if (!isCurrent(attempt) || attempt.finished) {
          return;
        }
        if (!isStatusEnvelope(payload)) {
          await handleFailure(attempt);
          return;
        }
        if (!SUPPORTED_PROTOCOLS.includes(payload.protocol)) {
          handleIncompatible(attempt, payload.protocol);
          return;
        }
        // Loopback access is now confirmed; give the session + initial state handshake a fresh 5 s budget.
        detachPermissionListener(attempt);
        clearTimeoutSafe(attempt.promptHelpId);
        attempt.promptHelpId = null;
        byId('status-prompt-help').hidden = true;
        scheduleAbortTimeout(attempt, KNOWN_TIMEOUT_MS);
        let token;
        try {
          token = await requestSessionToken(controller ? controller.signal : undefined);
        } catch (_error) {
          await handleFailure(attempt);
          return;
        }
        if (!isCurrent(attempt) || attempt.finished) {
          return;
        }
        if (!token) {
          await handleFailure(attempt);
          return;
        }
        await finishConnect(attempt, token);
      },
      () => {
        handleFailure(attempt);
      },
    );
  }

  function selectNodeContents(node) {
    if (typeof document.createRange !== 'function') {
      return;
    }
    const selection = getSelectionObject();
    if (!selection) {
      return;
    }
    const range = document.createRange();
    range.selectNodeContents(node);
    selection.removeAllRanges();
    selection.addRange(range);
  }

  async function copyAgentMessage() {
    const messageNode = byId('agent-message');
    const feedbackNode = byId('copy-feedback');
    const text = messageNode.textContent;
    const clipboard = getClipboardApi();
    try {
      if (!clipboard || typeof clipboard.writeText !== 'function') {
        throw new Error('Clipboard API is unavailable');
      }
      await clipboard.writeText(text);
      feedbackNode.textContent = TEXT.copiedFeedback;
      feedbackNode.hidden = false;
    } catch (_error) {
      // Without clipboard access, select the message so the user can copy it manually.
      selectNodeContents(messageNode);
      feedbackNode.textContent = TEXT.selectedFeedback;
      feedbackNode.hidden = false;
    }
  }

  function reopenFromClosed() {
    showView('connect');
    renderState('idle');
    const checkButton = byId('check-button');
    if (checkButton && typeof checkButton.focus === 'function') {
      checkButton.focus();
    }
  }

  function init() {
    byId('check-panel').hidden = false;
    byId('copy-message').hidden = false;
    showView('connect');
    renderState('idle');
    byId('check-button').addEventListener('click', startCheck);
    byId('copy-message').addEventListener('click', copyAgentMessage);
    const reopenButton = byId('reopen-button');
    if (reopenButton) {
      reopenButton.addEventListener('click', reopenFromClosed);
    }
    // If local access is already granted, connect immediately without an extra click.
    queryPermission().then((permissionStatus) => {
      if (latestAttemptId === 0 && permissionStatus && permissionStatus.state === 'granted') {
        startCheck();
      }
    });
  }

  if (document.readyState === 'loading' && typeof document.addEventListener === 'function') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
