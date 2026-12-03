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
  const RECONNECT_POLL_MS = 1000;
  const RECONNECT_MIN_DELAY_MS = 50;
  const CONTACT_POLL_MS = 2000;
  const POLL_TIMEOUT_MS = 1500;

  const TEXT = {
    idleTitle: 'Koble til veiviseren',
    idleDetail:
      'Når kommandoen har åpnet denne siden, kan du koble til. Velg Tillat hvis nettleseren spør om tilgang til lokale apper.',
    idleAction: 'Koble til',
    checkingTitle: 'Kobler til …',
    checkingDetail: 'Ser etter veiviseren på maskinen. Velg Tillat hvis nettleseren spør.',
    checkingAction: 'Prøv igjen',
    contactTitle: 'Koblet til veiviseren',
    contactDetail:
      'Nettleseren og terminalen er koblet sammen. Trykk Neste for å velge tjenestene du bruker.',
    contactAction: 'Neste',
    incompatibleLegacyTitle: 'Åpne veiviseren lokalt',
    incompatibleLegacyDetail:
      'Veiviseren på maskinen er en eldre versjon. Åpne den lokalt i en ny fane, eller oppdater familiekilder-mcp.',
    incompatibleNewerTitle: 'Veiviseren er nyere enn denne siden',
    incompatibleNewerDetail: 'Last siden på nytt, eller åpne veiviseren lokalt i en ny fane.',
    incompatibleAction: 'Prøv igjen',
    noContactTitle: 'Får ikke kontakt med veiviseren',
    noContactDetail:
      'Start veiviseren med kommandoen over. Siden oppdateres automatisk når den svarer, eller velg Prøv igjen.',
    disconnectedDetail:
      'Veiviseren svarer ikke lenger. Start den igjen med kommandoen over i samme mappe, eller bruk «Har du installert før?» nederst. Siden oppdateres automatisk, eller velg Prøv igjen.',
    handshakeErrorTitle: 'Får kontakt, men kunne ikke åpne veiviseren her',
    handshakeErrorDetail: 'Prøv igjen, eller åpne veiviseren lokalt i en ny fane.',
    assetErrorTitle: 'Veiviseren kunne ikke lastes',
    assetErrorDetail: 'Last siden på nytt, eller åpne veiviseren direkte under.',
    embeddedTitle: 'Åpne siden i en egen fane',
    embeddedDetail: 'Siden kobler ikke til maskinen når den vises inne på et annet nettsted.',
    restartedNotice: 'Veiviseren startet på nytt. Sjekk datamappen nederst før du fortsetter.',
    noContactAction: 'Prøv igjen',
    deniedTitle: 'Kan ikke koble til fra denne siden',
    copiedFeedback: 'Kopiert.',
    selectedFeedback: 'Merket. Kopier med Ctrl+C eller Cmd+C.',
    copiedInstallFeedback: 'Kopiert.',
    selectedInstallFeedback: 'Merket. Kopier med Ctrl+C eller Cmd+C.',
  };

  function isEmbeddedInFrame() {
    try {
      if (typeof window === 'undefined' || !window) {
        return false;
      }
      if ('top' in window && 'self' in window && window.top !== window.self) {
        return true;
      }
      return Boolean(window.frameElement);
    } catch (_error) {
      return true;
    }
  }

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
  let pollEpoch = 0;
  let pollTimerId = null;
  let pollTimeoutId = null;
  let pollController = null;
  let pollMode = null;
  let pollAttemptEpoch = 0;
  let pollDisconnected = false;
  let pollInFlight = false;

  function canPollStatus(permissionStatus) {
    return Boolean(permissionStatus && permissionStatus.state === 'granted');
  }

  function stopReconnectPolling() {
    pollEpoch += 1;
    pollMode = null;
    pollInFlight = false;
    clearTimeoutSafe(pollTimerId);
    pollTimerId = null;
    clearTimeoutSafe(pollTimeoutId);
    pollTimeoutId = null;
    if (pollController) {
      pollController.abort();
      pollController = null;
    }
  }

  function scheduleReconnectPoll(epoch, delayMs) {
    clearTimeoutSafe(pollTimerId);
    pollTimerId = setTimeout(() => {
      pollTimerId = null;
      runReconnectPoll(epoch);
    }, delayMs);
  }

  function startReconnectPolling(mode, attemptEpoch, options = {}) {
    if (isEmbeddedInFrame()) {
      return;
    }
    stopReconnectPolling();
    pollMode = mode;
    pollAttemptEpoch = attemptEpoch;
    pollDisconnected = Boolean(options.disconnected);
    const epoch = pollEpoch;
    scheduleReconnectPoll(epoch, mode === 'contact' ? CONTACT_POLL_MS : RECONNECT_POLL_MS);
  }

  function stopPollingOnPermissionLoss(permissionStatus) {
    const isDenied = Boolean(permissionStatus && permissionStatus.state === 'denied');
    const wasDisconnected = pollDisconnected;
    const wasContact = pollMode === 'contact';
    stopReconnectPolling();
    if (isDenied || wasContact) {
      showView('connect');
      renderState('no-contact', { denied: isDenied, disconnected: wasDisconnected });
    }
  }

  async function runReconnectPoll(epoch) {
    if (
      epoch !== pollEpoch ||
      pollMode === null ||
      pollAttemptEpoch !== latestAttemptId ||
      isEmbeddedInFrame()
    ) {
      return;
    }
    pollInFlight = true;
    const startedAt = Date.now();
    let controller = null;
    let response = null;
    let payload = null;
    try {
      // Recheck permission before sending any background fetch so a revoked or reset
      // permission ('prompt' / 'denied' / unknown) never triggers an unsolicited prompt.
      const prePermission = await queryPermission();
      if (
        epoch !== pollEpoch ||
        pollMode === null ||
        pollAttemptEpoch !== latestAttemptId ||
        isEmbeddedInFrame()
      ) {
        return;
      }
      if (!canPollStatus(prePermission)) {
        stopPollingOnPermissionLoss(prePermission);
        return;
      }

      controller = typeof AbortController === 'function' ? new AbortController() : null;
      pollController = controller;
      clearTimeoutSafe(pollTimeoutId);
      pollTimeoutId = setTimeout(() => {
        pollTimeoutId = null;
        if (pollController === controller && controller) {
          controller.abort();
        }
      }, POLL_TIMEOUT_MS);

      const requestOptions = {
        method: 'GET',
        cache: 'no-store',
        credentials: 'omit',
        redirect: 'error',
      };
      if (controller) {
        requestOptions.signal = controller.signal;
      }

      try {
        response = await fetch(STATUS_URL, requestOptions);
        if (response && response.ok) {
          payload = await response.json();
        }
      } catch (_error) {
        response = null;
        payload = null;
      }
    } finally {
      clearTimeoutSafe(pollTimeoutId);
      pollTimeoutId = null;
      if (controller && pollController === controller) {
        pollController = null;
      }
      pollInFlight = false;
    }

    if (
      epoch !== pollEpoch ||
      pollMode === null ||
      pollAttemptEpoch !== latestAttemptId ||
      isEmbeddedInFrame()
    ) {
      return;
    }

    if (response && response.ok && isStatusEnvelope(payload)) {
      if (!SUPPORTED_PROTOCOLS.includes(payload.protocol)) {
        stopReconnectPolling();
        showView('connect');
        renderState('incompatible', { legacy: LEGACY_PROTOCOLS.includes(payload.protocol) });
        return;
      }
      if (pollMode !== 'contact') {
        pollMode = 'contact';
        showView('connect');
        renderState('contact');
      }
      scheduleReconnectPoll(epoch, CONTACT_POLL_MS);
      return;
    }

    const permissionStatus = await queryPermission();
    if (
      epoch !== pollEpoch ||
      pollMode === null ||
      pollAttemptEpoch !== latestAttemptId ||
      isEmbeddedInFrame()
    ) {
      return;
    }
    if (!canPollStatus(permissionStatus)) {
      stopPollingOnPermissionLoss(permissionStatus);
      return;
    }
    if (pollMode === 'contact') {
      pollMode = 'no-contact';
      showView('connect');
      renderState('no-contact', { denied: false, disconnected: pollDisconnected });
    }
    const elapsed = Math.max(0, Date.now() - startedAt);
    const retryDelay = Math.max(RECONNECT_MIN_DELAY_MS, RECONNECT_POLL_MS - elapsed);
    scheduleReconnectPoll(epoch, retryDelay);
  }

  function triggerReconnectPollNow() {
    if (
      pollMode === null ||
      pollInFlight ||
      pollTimerId === null ||
      pollAttemptEpoch !== latestAttemptId ||
      isEmbeddedInFrame()
    ) {
      return;
    }
    clearTimeoutSafe(pollTimerId);
    pollTimerId = null;
    runReconnectPoll(pollEpoch);
  }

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
    const localLabel = byId('local-label');
    const isWizard = view === 'wizard';
    const isClosed = view === 'closed';

    if (connectView) connectView.hidden = isWizard || isClosed;
    if (wizardView) wizardView.hidden = !isWizard;
    if (closedView) closedView.hidden = !isClosed;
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
    detail.hidden = false;
    // Show the direct local link when incompatible, blocked by the browser, or handshake failed.
    const showLocalFallback =
      state === 'incompatible' || Boolean(options.denied) || Boolean(options.handshakeFailed);
    continueLink.hidden = !showLocalFallback;
    otherAddress.hidden = !showLocalFallback;
    checkButton.hidden = state === 'embedded';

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
    } else if (state === 'contact') {
      title.textContent = TEXT.contactTitle;
      detail.textContent = TEXT.contactDetail;
      checkButton.textContent = TEXT.contactAction;
      checkButton.className = 'primary';
    } else if (state === 'incompatible') {
      const isLegacy = Boolean(options.legacy);
      title.textContent = isLegacy ? TEXT.incompatibleLegacyTitle : TEXT.incompatibleNewerTitle;
      detail.textContent = isLegacy ? TEXT.incompatibleLegacyDetail : TEXT.incompatibleNewerDetail;
      checkButton.textContent = TEXT.incompatibleAction;
      checkButton.className = 'secondary';
    } else if (state === 'embedded') {
      title.textContent = TEXT.embeddedTitle;
      detail.textContent = TEXT.embeddedDetail;
    } else if (state === 'no-contact') {
      title.textContent = options.assetError
        ? TEXT.assetErrorTitle
        : options.denied
          ? TEXT.deniedTitle
          : options.handshakeFailed
            ? TEXT.handshakeErrorTitle
            : TEXT.noContactTitle;
      detail.textContent = options.assetError
        ? TEXT.assetErrorDetail
        : options.handshakeFailed
          ? TEXT.handshakeErrorDetail
          : options.disconnected
            ? TEXT.disconnectedDetail
            : TEXT.noContactDetail;
      // The denied note says what to do; the general detail would point to the install command.
      detail.hidden = Boolean(options.denied) && !options.assetError && !options.handshakeFailed;
      checkButton.textContent = TEXT.noContactAction;
      checkButton.className = options.denied || options.handshakeFailed ? 'secondary' : 'primary';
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

  async function handleFailure(attempt, options = {}) {
    if (!isCurrent(attempt) || attempt.finished) {
      return;
    }
    attempt.finished = true;
    cleanupAttempt(attempt, false);
    const handshakeFailed = Boolean(options.handshakeFailed || attempt.handshakeStarted);
    const permissionStatus = await queryPermission();
    if (!isCurrent(attempt)) {
      return;
    }
    const isDenied = Boolean(permissionStatus && permissionStatus.state === 'denied');
    showView('connect');
    renderState('no-contact', { denied: isDenied, handshakeFailed });
    if (!handshakeFailed && canPollStatus(permissionStatus)) {
      startReconnectPolling('no-contact', attempt.id, { disconnected: false });
    }
  }

  function handleIncompatible(attempt, protocol) {
    if (!isCurrent(attempt) || attempt.finished) {
      return;
    }
    attempt.finished = true;
    cleanupAttempt(attempt, false);
    stopReconnectPolling();
    showView('connect');
    renderState('incompatible', { legacy: LEGACY_PROTOCOLS.includes(protocol) });
  }

  async function requestSession(signal) {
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
      return { status: 'failed' };
    }
    const payload = await response.json();
    if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
      return { status: 'failed' };
    }
    if (typeof payload.protocol !== 'number' || !Number.isInteger(payload.protocol)) {
      return { status: 'failed' };
    }
    if (!SUPPORTED_PROTOCOLS.includes(payload.protocol)) {
      return { status: 'incompatible', protocol: payload.protocol };
    }
    if (typeof payload.token !== 'string' || !payload.token) {
      return { status: 'failed' };
    }
    return { status: 'ok', token: payload.token, protocol: payload.protocol };
  }

  function focusWasInsideWizard() {
    const wizardView = byId('wizard-view');
    const activeElement = typeof document !== 'undefined' ? document.activeElement : null;
    return Boolean(
      wizardView &&
        activeElement &&
        typeof wizardView.contains === 'function' &&
        wizardView.contains(activeElement),
    );
  }

  async function handleWizardDisconnect() {
    const wizardHadFocus = focusWasInsideWizard();
    cancelSessionRefresh();
    stopReconnectPolling();
    latestAttemptId += 1;
    const disconnectId = latestAttemptId;
    if (activeAttempt) {
      cleanupAttempt(activeAttempt, true);
    }
    // Prepare the visual state before revealing connect-view so there is no green flash,
    // then update the live region text while visible so assistive tech announces it.
    byId('check-panel').dataset.state = 'no-contact';
    showView('connect');
    renderState('no-contact', { denied: false, disconnected: true });
    if (wizardHadFocus) {
      const checkButton = byId('check-button');
      if (checkButton && typeof checkButton.focus === 'function') {
        checkButton.focus();
      }
    }
    const permissionStatus = await queryPermission();
    if (disconnectId !== latestAttemptId) {
      return;
    }
    if (permissionStatus && permissionStatus.state === 'denied') {
      renderState('no-contact', { denied: true, disconnected: true });
    } else if (canPollStatus(permissionStatus)) {
      startReconnectPolling('no-contact', disconnectId, { disconnected: true });
    }
  }

  function handleWizardClosed() {
    cancelSessionRefresh();
    stopReconnectPolling();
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
    stopReconnectPolling();
    const wizardHadFocus = focusWasInsideWizard();
    const sessionEpoch = latestAttemptId;
    const controller = typeof AbortController === 'function' ? new AbortController() : null;
    refreshController = controller;
    const wizard = getWizardController();
    // Treat a changed process token as a new connection: close dialogs and drop stale consent at once.
    if (wizard && typeof wizard.disconnect === 'function') {
      wizard.disconnect();
    }
    refreshingSession = (async () => {
      const timerId = setTimeout(() => {
        if (controller) controller.abort();
      }, KNOWN_TIMEOUT_MS);
      let session = { status: 'failed' };
      try {
        session = await requestSession(controller ? controller.signal : undefined);
      } catch (_error) {
        session = { status: 'failed' };
      }
      if (sessionEpoch !== latestAttemptId) {
        clearTimeoutSafe(timerId);
        if (refreshController === controller) {
          refreshController = null;
        }
        refreshingSession = null;
        return false;
      }
      if (session.status === 'incompatible') {
        clearTimeoutSafe(timerId);
        if (refreshController === controller) {
          refreshController = null;
        }
        refreshingSession = null;
        byId('check-panel').dataset.state = 'incompatible';
        showView('connect');
        renderState('incompatible', { legacy: LEGACY_PROTOCOLS.includes(session.protocol) });
        if (wizardHadFocus) {
          const continueLink = byId('continue-link');
          if (continueLink && typeof continueLink.focus === 'function') {
            continueLink.focus();
          }
        }
        return false;
      }
      if (session.status === 'ok' && wizard && typeof wizard.connect === 'function') {
        try {
          const connected = await wizard.connect({
            origin: LOCAL_ORIGIN,
            token: session.token,
            signal: controller ? controller.signal : undefined,
            notice: TEXT.restartedNotice,
            onDisconnect: handleWizardDisconnect,
            onExpired: handleWizardExpired,
            onClosed: handleWizardClosed,
          });
          if (connected !== false && sessionEpoch === latestAttemptId) {
            renderState('connected');
            showView('wizard');
            if (typeof wizard.focusCurrentStep === 'function') {
              wizard.focusCurrentStep();
            }
            return true;
          }
        } catch (_error) {
          if (sessionEpoch === latestAttemptId && typeof wizard.disconnect === 'function') {
            wizard.disconnect();
          }
        } finally {
          clearTimeoutSafe(timerId);
          if (refreshController === controller) {
            refreshController = null;
          }
          refreshingSession = null;
        }
      } else {
        clearTimeoutSafe(timerId);
        if (refreshController === controller) {
          refreshController = null;
        }
        refreshingSession = null;
      }
      if (sessionEpoch !== latestAttemptId) {
        return false;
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
      showView('connect');
      renderState('no-contact', { assetError: true });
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
    stopReconnectPolling();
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
    if (isEmbeddedInFrame()) {
      stopReconnectPolling();
      showView('connect');
      renderState('embedded');
      return;
    }
    cancelSessionRefresh();
    stopReconnectPolling();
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
      handshakeStarted: false,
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
        attempt.handshakeStarted = true;
        detachPermissionListener(attempt);
        clearTimeoutSafe(attempt.promptHelpId);
        attempt.promptHelpId = null;
        byId('status-prompt-help').hidden = true;
        scheduleAbortTimeout(attempt, KNOWN_TIMEOUT_MS);
        let session;
        try {
          session = await requestSession(controller ? controller.signal : undefined);
        } catch (_error) {
          await handleFailure(attempt, { handshakeFailed: true });
          return;
        }
        if (!isCurrent(attempt) || attempt.finished) {
          return;
        }
        if (session.status === 'incompatible') {
          handleIncompatible(attempt, session.protocol);
          return;
        }
        if (session.status !== 'ok') {
          await handleFailure(attempt, { handshakeFailed: true });
          return;
        }
        await finishConnect(attempt, session.token);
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

  let selectedPlatform = 'unix';

  function detectDefaultPlatform() {
    if (typeof navigator === 'undefined' || !navigator) {
      return 'unix';
    }
    const platform = String(navigator.platform || navigator.userAgent || '');
    return /win/i.test(platform) ? 'windows' : 'unix';
  }

  function selectPlatform(platform, options = {}) {
    selectedPlatform = platform === 'windows' ? 'windows' : 'unix';
    const isWindows = selectedPlatform === 'windows';
    const unixTab = byId('platform-unix');
    const windowsTab = byId('platform-windows');
    const unixPanel = byId('install-panel-unix');
    const windowsPanel = byId('install-panel-windows');
    const feedbackNode = byId('copy-install-feedback');

    if (unixTab) {
      unixTab.className = isWindows ? 'platform-tab' : 'platform-tab active';
      unixTab.setAttribute('aria-selected', isWindows ? 'false' : 'true');
      unixTab.setAttribute('tabindex', isWindows ? '-1' : '0');
    }
    if (windowsTab) {
      windowsTab.className = isWindows ? 'platform-tab active' : 'platform-tab';
      windowsTab.setAttribute('aria-selected', isWindows ? 'true' : 'false');
      windowsTab.setAttribute('tabindex', isWindows ? '0' : '-1');
    }
    if (unixPanel) unixPanel.hidden = isWindows;
    if (windowsPanel) windowsPanel.hidden = !isWindows;
    if (feedbackNode) feedbackNode.hidden = true;
    if (options.focus) {
      const activeTab = isWindows ? windowsTab : unixTab;
      if (activeTab && typeof activeTab.focus === 'function') {
        activeTab.focus();
      }
    }
  }

  function onPlatformTabKeydown(event) {
    if (!event) {
      return;
    }
    let next = null;
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      next = selectedPlatform === 'windows' ? 'unix' : 'windows';
    } else if (event.key === 'Home') {
      next = 'unix';
    } else if (event.key === 'End') {
      next = 'windows';
    }
    if (next) {
      if (typeof event.preventDefault === 'function') {
        event.preventDefault();
      }
      selectPlatform(next, { focus: true });
    }
  }

  async function copyNodeText(node, feedbackNode, copiedText, selectedText) {
    const text = node.textContent;
    const clipboard = getClipboardApi();
    try {
      if (!clipboard || typeof clipboard.writeText !== 'function') {
        throw new Error('Clipboard API is unavailable');
      }
      await clipboard.writeText(text);
      feedbackNode.textContent = copiedText;
      feedbackNode.hidden = false;
    } catch (_error) {
      // Without clipboard access, select the text so the user can copy it manually.
      selectNodeContents(node);
      feedbackNode.textContent = selectedText;
      feedbackNode.hidden = false;
    }
  }

  async function copyInstallCommand() {
    const nodeId = selectedPlatform === 'windows' ? 'install-command-windows' : 'install-command-unix';
    const commandNode = byId(nodeId);
    const feedbackNode = byId('copy-install-feedback');
    if (!commandNode || !feedbackNode) {
      return;
    }
    await copyNodeText(
      commandNode,
      feedbackNode,
      TEXT.copiedInstallFeedback,
      TEXT.selectedInstallFeedback,
    );
  }

  async function copyAgentMessage() {
    const messageNode = byId('agent-message');
    const feedbackNode = byId('copy-feedback');
    await copyNodeText(messageNode, feedbackNode, TEXT.copiedFeedback, TEXT.selectedFeedback);
  }

  function reopenFromClosed() {
    stopReconnectPolling();
    showView('connect');
    renderState('idle');
    const checkButton = byId('check-button');
    if (checkButton && typeof checkButton.focus === 'function') {
      checkButton.focus();
    }
  }

  function init() {
    byId('check-panel').hidden = false;
    const installSection = byId('install-section');
    const platformTabs = byId('platform-tabs');
    const copyInstall = byId('copy-install');
    const unixTab = byId('platform-unix');
    const windowsTab = byId('platform-windows');
    if (installSection && platformTabs && unixTab && windowsTab) {
      installSection.dataset.tabs = 'ready';
      platformTabs.hidden = false;
      unixTab.addEventListener('click', () => selectPlatform('unix'));
      windowsTab.addEventListener('click', () => selectPlatform('windows'));
      unixTab.addEventListener('keydown', onPlatformTabKeydown);
      windowsTab.addEventListener('keydown', onPlatformTabKeydown);
      selectPlatform(detectDefaultPlatform());
    }
    if (copyInstall) {
      copyInstall.hidden = false;
      copyInstall.addEventListener('click', copyInstallCommand);
    }
    byId('copy-message').hidden = false;
    byId('copy-message').addEventListener('click', copyAgentMessage);
    if (isEmbeddedInFrame()) {
      showView('connect');
      renderState('embedded');
      return;
    }
    showView('connect');
    renderState('idle');
    byId('check-button').addEventListener('click', startCheck);
    const reopenButton = byId('reopen-button');
    if (reopenButton) {
      reopenButton.addEventListener('click', reopenFromClosed);
    }
    if (typeof document.addEventListener === 'function') {
      document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') {
          triggerReconnectPollNow();
        }
      });
    }
    if (typeof window !== 'undefined' && window && typeof window.addEventListener === 'function') {
      window.addEventListener('focus', triggerReconnectPollNow);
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
