# Endringer

## Ikke utgitt

- README-en har fått avsnittet «Slik henger det sammen»: et diagram over flyten
  fra assistenten via familiekilder-mcp til hver tjeneste, og tre korte steg om
  innlogging, henting og hva som sendes til AI-leverandøren.
- README-en er kortet kraftig ned: støttede tjenester og krav står først,
  kodeagent-prompten og terminalkommandoen står samlet under «Kom i gang», ett
  kort spørreeksempel peker videre til [prompter som virker](docs/oppskrifter.md),
  begrensningene lenker til [alltid-på-oppsettet](docs/alltid-pa.md) på Fly.io,
  og et kort avsnitt forklarer hvorfor prosjektet er åpen kildekode. Detaljene
  er flyttet til [alltid-på-oppsettet](docs/alltid-pa.md),
  [oppsettsveiledningen](docs/kom-i-gang.md),
  [prompter som virker](docs/oppskrifter.md) og
  [arkitekturen](docs/arkitektur.md).
- I steg 2 viser veiviseren nå hvilke av Claude Desktop, Claude Code og
  ChatGPT / Codex som er funnet på maskinen (grønn eller rød prikk), uten å
  endre konfigurasjonen automatisk. På appene som er funnet, velger du selv
  «Koble til» (eller «Oppdater kobling») og kan bruke «Fjern kobling» for å
  fjerne MCP-koblingen igjen, også fra den faste oppsettssiden. Claude Code er
  nytt og registreres i `~/.claude.json`, som `claude mcp add --scope user`.
  `doctor` viser også Claude Code.
- Ny fast oppsettsside på
  `https://familiekilder.github.io/familiekilder-mcp/oppsett/` (publisert fra
  `pages/` med GitHub Pages) og fast lokal port `28417` som standard for
  `familiekilder-mcp setup`. Hele veiviseren kjører nå direkte på den faste
  oppsettssiden og snakker med den lokale prosessen på `http://127.0.0.1:28417`.
  Stopper prosessen, bytter samme fane sømløst til beskjeden som starter
  oppsettet på nytt uten `pip`, og oppdager automatisk når prosessen svarer
  igjen når lokal tilgang er gitt (grønn prikk både på oppsettssiden og i
  terminalen, med knappen «Neste» inn til tjenestene, og beste-innsats
  gjenbruk av den åpne fanen i stedet for nytt nettleservindu). Den lokale serveren gir fortsatt
  hele veiviseren lokalt på `http://127.0.0.1:28417/` som reserve for Safari,
  avslått lokal tilgang, `--local` og opptatt port.
  - Nye valg og oppførsel i `setup`: `--local` åpner veiviseren direkte lokalt
    og slår av CORS mot oppsettssiden på serveren; `--port N` krever valgt port
    (feil og kode 1 hvis opptatt, og slår av CORS når porten ikke er `28417`);
    `--port 0` velger ledig port og åpner lokalt. Uten `--port` prøves port
    `28417` (med opptil ti sekunders gjentak på Windows og
    `SO_EXCLUSIVEADDRUSE`), med automatisk fallback til ledig port og direkte
    lokal åpning hvis porten er opptatt.
  - Én kjørende veiviser per datamappe med lås (`setup`) og privat markør
    (`.private/setup-server.json`): en ny `setup`-kommando gjenbruker en
    kjørende veiviser av samme versjon og port, og varsler uten å drepe noen
    prosess ved annen versjon eller annen port.
  - Statusruten `GET /status` svarer `{"app": "familiekilder-mcp", "protocol": 2}`
    med eksakt `Origin`-sjekk; `OPTIONS`, `POST /api/session` og `/api/*` gir
    CORS utelukkende til `https://familiekilder.github.io` (med per-prosess
    `X-Setup-Token`, uten credentials). `GET /` beholder det avgrensede
    navigasjonsunntaket for direktelenken (med `Cross-Origin-Opener-Policy:
    same-origin`). Eldre lokale veivisere (`protocol: 1`) får direktelenke til
    lokal veiviser.
  - Veiviseren viser nå datamappen i bunnteksten, skiller utløpt token (403 med
    «Last siden på nytt») fra stoppet prosess (lenke til oppsettssiden på fast
    port), og sluttsiden sier hvordan oppsettet åpnes igjen.
  - Prøvd uten synlig vindu, med oppdiktet profil: Brave 156 og Chrome 157 på Mac,
    Brave 158 på Ubuntu, og Edge 158 og Chrome 158 på Windows. Ikke prøvd ennå: den
    synlige tillatelsesdialogen, Safari, Firefox og Edge på Mac, og bruk med ekte
    innlogging på Windows og Linux. Se
    [Kom tilbake til oppsettet](docs/kom-i-gang.md#kom-tilbake-til-oppsettet).
- Gmail er fjernet. Serveren brukes med Claude eller ChatGPT, og begge har
  allerede sin egen Gmail-tilkobling. Da trenger ikke serveren en til. Slå på
  Gmail i assistenten i stedet, så kan den bruke e-posten sammen med
  tjenestene her. Verktøyene `gmail_search`, `gmail_get_item` og
  `gmail_read_attachment`, kommandoene `auth gmail …` og valget av Google-fil
  i veiviseren er borte. Står Gmail i en lagret konfigurasjon, hoppes den over,
  så serveren starter som før. Har du logget inn i Gmail, ligger filene
  `gmail.json`, `gmail-client.json` og `gmail-traffic.json` igjen i
  `.private/credentials`; de brukes ikke lenger, og du kan slette dem.
  Tilgangen kan trekkes tilbake i Google-kontoen din.
- Spond-innloggingen fortsetter nå av seg selv når du er logget inn i
  nettleservinduet, både i veiviseren og med
  `familiekilder-mcp auth spond browser-bootstrap`. Programmet ser bare etter
  om innloggingen finnes, ikke på verdiene, før det leser den som før. Skjer det
  ikke noe, trykker du «Jeg er logget inn» i veiviseren eller Enter i
  terminalen. Meldingen med knappene blir nå stående synlig øverst i
  veiviseren mens du logger inn, også når du har rullet ned til tjenesten.
  Lukker du nettleservinduet før innloggingen er ferdig, sier veiviseren og
  terminalen fra om det.
- Hoopit kobles nå til med et personlig tilgangstoken og leses gjennom Hoopits
  offisielle API, i stedet for å bruke Hoopit-appens innlogging. Lag tokenet på
  https://id.hoopit.io/security/access-tokens/ med de tre boksene under «Dine»
  avkrysset, og lim det inn i veiviseren eller med
  `familiekilder-mcp auth hoopit token`. Tokenet kontrolleres hos Hoopit før det
  lagres, og statusen sier fra når det er utløpt, trukket tilbake eller mangler
  en tilgang. Hoopit-appens innlogging brukes ikke. API-et har ikke chatter, vedlegg,
  varsler, kontaktgrupper eller skriving av kommentarer, så verktøyene for dette
  er fjernet for Hoopit (`hoopit_list_chats`, `hoopit_get_chat`,
  `hoopit_search_chat`, `hoopit_chat_replies`, `hoopit_chat_groups`,
  `hoopit_chat_recipients`, `hoopit_reply_message`, `hoopit_reply_chat`,
  `hoopit_send_message` og `hoopit_read_attachment`).
  `hoopit_thread_context` tar nå `post_id`. Hoopits innebygde appoppsett er
  fjernet fra pakken. Se [Hoopit](docs/hoopit-ingestion.md).

- Den offentlige kontrollen (`Kontroller pakken`) kjører nå på Linux og
  Windows ved hver push og pull request. macOS kjøres når workflowen startes
  for hånd, fordi GitHub ofte ikke har ledige macOS-maskiner. Testene leser
  tekstfiler som UTF-8 også på Windows, der de feilet før.
- Oppsettet av alltid-på-verten på Fly.io leser og skriver tekst til og fra
  `flyctl` som UTF-8 også på Windows. Før ble systemets tegnsett brukt, og
  æøå i svarene fra Fly kunne bli feil. Testene feiler nå på alle systemer
  når programmet leser eller skriver tekst uten å oppgi tegnsettet.
- Innlogging kan nå også gjøres på Windows og Linux, og i Google Chrome og
  Microsoft Edge i tillegg til Brave. Uten valg brukes den første installerte
  av Brave, Chrome og Edge. Velg med `familiekilder-mcp browser`, med
  `--browser` på `auth … browser-login` og `auth … browser-bootstrap`, eller
  under «Nettleser for innlogging» i veiviseren. Mac med Brave virker som før.
  Det nye er maskinelt testet: testene kjører på macOS, Windows og Linux og
  starter hver nettleser mot en lokal testside. Det er ikke prøvd med ekte
  innlogging ennå. Se [nettleseren](docs/kom-i-gang.md#nettleseren).
- Innloggingen bruker bare en nettleser som er installert fra leverandøren, og
  kontrollerer signaturen eller pakken før hver start. På Windows må den være
  installert for alle brukere, under Program Files. På Linux må den komme fra
  leverandørens egen .deb- eller .rpm-pakke; Snap, Flatpak og Chromium støttes
  ikke, og innloggingen trenger et skrivebord med skjerm. Programmet styrer
  nettleseren gjennom en privat forbindelse, aldri en nettverksport.
- Lagrede passord bruker Legitimasjonsbehandling på Windows og Secret Service
  (GNOME Keyring eller KWallet) på Linux. Uten nøkkelring er passordhjelperen
  av, og du skriver passordet i nettleservinduet. Bare enhetstestet på Windows
  og Linux.
- Standard datarot er `%LOCALAPPDATA%\familiekilder-mcp` på Windows og
  `~/.local/share/familiekilder-mcp` på Linux. På Windows får `.private` en
  tilgangsliste bare for brukeren. Eierbindingen bruker `MachineGuid` på
  Windows.
- `scripts/setup.py` installerer og åpner veiviseren på macOS, Windows og
  Linux (`py scripts\setup.py` på Windows). Veiviseren registrerer Claude
  Desktop på riktig sted for hvert system.
- Meldinger og hjelpetekster sier «datamaskinen» i stedet for «Macen».

- Ny side med [prompter som virker](docs/oppskrifter.md), med promptene fra
  README-en og noen flere. Del egne prompter under Discussions eller med en
  pull request.
- README-en forklarer at Spond, Vigilo, Hoopit, Skolemelding, IST Home og
  Flyt ikke har et åpent API for foreldre, og at koblingene her er uoffisielle.
  Pakken har fått søkeord (`keywords`) for MCP og hver tjeneste. En test
  stopper en ny tjeneste i `sources.REGISTRY` som mangler i README-en, søkeordene
  eller promptsiden.
- README-en forklarer nå de to måtene å kjøre serveren på, på Macen eller på
  din egen konto hos Fly.io, med en tabell over forskjellene og oppsett for
  begge. Prisavsnittet i veiledningen er kontrollert på nytt.
- `familiekilder-mcp deploy fly --word` bygger verten med LibreOffice, så den
  kan lese Word-vedlegg, og gir maskinen 512 MB vekselminne (swap). Uten det
  drepte Linux LibreOffice på en ekte 256 MB-maskin. Bildet blir omtrent 2,5
  ganger så stort. Valget
  huskes ikke; ruller du ut uten `--word`, forsvinner Word-støtten. Kommandoen
  sier derfor ved hver utrulling om Word-vedlegg er på eller av. Word-lesing
  er prøvd på ekte vert med et oppdiktet dokument: det virker, men tar 20–30
  sekunder. Se
  [Word-vedlegg på verten](docs/alltid-pa.md#word-vedlegg-på-verten).
- LibreOffice legger nå sine midlertidige filer i vedleggets private
  arbeidsmappe, ikke i systemets felles mappe for midlertidige filer.
- Veiledningen sier også at Claude og ChatGPT på iPhone, en hel samtale i
  Claude på nett, en planlagt skykjøring fra Claude Code og en planlagt
  oppgave i ChatGPT er prøvd mot en ekte vert (18. november 2026).
- Veiledningen for [alltid-på-oppsettet](docs/alltid-pa.md) sier nå at
  ChatGPT på nett er prøvd mot en ekte vert (Pro-konto, 18. november 2026),
  og at kommandoene for tilbakekalling på Fly trenger en maskin som er i
  gang. Ingen kode er endret.
- Internt: et program som bygger på pakken, kan legge til egne tjenester med
  `sources.register`, og `Source` har fått feltene `listable`,
  `write_permissions`, `session_file`, `auth_journal` og `read_lock_wait`.
  Lister over tjenester i modulene leser nå registeret hver gang de brukes.
  Se [tjenester utenfor pakken](docs/adding-a-service.md#tjenester-utenfor-pakken-internt-api).

## 1.0.0rc3

- Prøveordning for egen Linux-vert, utenfor løftet for 1.0: lesende MCP over
  streamable HTTP med OAuth, eierkode, roterende refresh-token, kryptert
  flytting av innlogginger fra Mac og veiledet Fly.io-oppsett med
  `familiekilder-mcp deploy fly`. Lokal stdio er fortsatt standard. Prøvd
  17. november 2026 på en ekte Fly-vert: utrulling, stopp og start ved kall,
  flyttede innlogginger for Spond og Hoopit, lesing på verten og tilkobling fra
  Claude på nett og Codex CLI. ChatGPT på nett og Claude på mobil er ennå ikke
  prøvd, og heller ikke de andre kildene på verten. Se
  [alltid-på-oppsettet](docs/alltid-pa.md).
- Tre feil som den ekte prøven avdekket, er rettet. `deploy fly` fant ikke
  Dockerfile med `flyctl` v0.5.11, så bygget feilet. Når Fly stopper en ubrukt
  maskin, avslutter serveren nå rolig med status 0 uten traceback i loggen,
  også ved SIGTERM. Godkjenningssiden stoppet Brave og Chrome fra å sende
  svaret tilbake til assistenten etter «Godkjenn» eller «Avvis», så ingen
  tilkobling gjennom nettleseren kunne fullføres. Nå kan siden sende svaret til
  akkurat den adressen assistenten oppga, og ingen andre steder. Sender du
  skjemaet en gang til etter svaret, står det nå at forespørselen allerede er
  besvart, ikke at den er utløpt.
- Veiviseren logger inn med ett klikk. Vigilo, Skolemelding, Spond, Hoopit og
  IST Home har innebygd appidentitet fra leverandørens offisielle app, så
  «Logg inn» trenger ingen oppsettsfil. Flyt spør om kommune i
  innloggingsdialogen, og Gmail trenger fortsatt din egen Google-fil.
  «Legg til oppsett» og «Oppsett og innlogging» er fjernet fra veiviseren;
  andre oppsettsfiler importeres med kommandolinjen. Se
  [klientoppsett](docs/klientoppsett.md).
- I veiviseren kan du velge en annen kommune for Flyt og en annen Google-fil
  for Gmail før du logger inn. Med en lagret Flyt-innlogging bytter du kommune
  med «Logg inn på nytt»; da logges du ut av Flyt først.
- Et klientoppsett som veiviseren har lagt inn fra pakkens innebygde oppsett,
  byttes nå ut av seg selv når en nyere pakke har et nyere. Det skjer når
  veiviseren åpnes og når MCP-serveren starter. Oppsett du har importert eller
  endret selv, byttes aldri, og innloggingen slettes ikke. Et oppsett
  veiviseren la inn i 1.0.0rc1 eller 1.0.0rc2 (i praksis Spond), har ikke merke
  og behandles som ditt eget. Se
  [klientoppsett](docs/klientoppsett.md#nytt-innebygd-oppsett-etter-en-pakkeoppdatering).
- Flyt velger bare en kommune når navnet er likt navnet i Flyts kommuneliste
  («kommune» på slutten kan sløyfes) eller organisasjonsnummeret stemmer. Før
  kunne en del av et navn velge en annen kommune med et lignende navn. Nå får du
  i stedet forslag med organisasjonsnummer, og ingenting lagres.
- Forespørsler til tjenestene oppgir ikke lenger pakkens navn i User-Agent.
  Alle kilder sender samme User-Agent som Brave eller Chrome på maskinen, med
  Chromium-versjonen fra den installerte nettleseren.
- Pakkesjekken på GitHub kjører nå på Linux med Python 3.11 og 3.14.

## 1.0.0rc2

- Ny kilde: Flyt (Flyt Foresatt fra Visma) for barnehage. Leser beskjeder,
  dagbok, meldinger, kalender, fravær og inn- og utsjekk, med vedlegg og bilder.
  Bare lesing; ingenting merkes som lest. Velg kommune med en oppsettsfil som
  `{"municipality": "Kommunenavn"}`, og logg inn med `auth flyt browser-login`.
  Prøvd mot en ekte barnehagekonto. Skole og SFO kommer senere.
- Innlogging gjennom Android over ADB (`android-login` og `android-device`) er
  fjernet. Logg inn i Brave med `browser-login` eller `browser-bootstrap`.
  Pakken trenger ikke lenger `websocket-client`.
- Veiledningen for nye tjenester forklarer hvordan du kartlegger tjenesten,
  begrenser kallene til lesing, holder listen og `get_item` like og tester mot
  egen konto.

## 1.0.0rc1

Første lanseringskandidat for familiekilder-mcp.

- Lokal MCP-server og kommandolinje for å lese beskjeder, aktiviteter og vedlegg.
- Egen innlogging, private profiler og mellomlagring på maskinen din.
- `familiekilder-mcp --version` viser pakkens versjon uten å åpne profilen.
- MCP-serveren oppgir samme versjon som pakken.
- Kort norsk introduksjon og egen oppsettsveiledning.
- Lanseringssjekk som bygger pakken, installerer den separat og kjører testene
  mot den installerte pakken, inkludert en faktisk MCP-tilkobling.
- Lokal webveiviser for oppsettsfiler, innlogging og tilkobling til Claude
  Desktop og lokal ChatGPT / Codex. Start med `scripts/setup`.
- Spond klargjøres uten en oppsettsfil; IST Home kan hente oppsettet fra egen Mac-app.
- Den selvstendige serveren tilbyr bare lesing, også med eldre skriverettigheter.
- Den selvstendige CLI-en bruker egen datarot, `familiekilder-mcp`. Eldre profiler
  kan fortsatt brukes med en eksplisitt `--root`.

Før stabil 1.0 gjenstår oppsett og praktisk kontroll som beskrevet i
[lanseringsplanen](docs/release.md).
