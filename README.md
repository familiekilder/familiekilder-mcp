# familiekilder-mcp

[![Kontroll](https://github.com/familiekilder/familiekilder-mcp/actions/workflows/check.yml/badge.svg)](https://github.com/familiekilder/familiekilder-mcp/actions/workflows/check.yml)

en MCPserver som lar Claude eller ChatGPT lese beskjeder aktiviteter og vedlegg fra skole, barnehage og fritidsaktiviteter

<!-- Tjenestelisten er hentet fra sources.REGISTRY. -->
Støtter Vigilo, Skolemelding, Spond, Hoopit, IST Home og Flyt. Noen jobber med støtte for MyKid.

<!-- Verktøynavnene i eksemplet kontrolleres mot serveren av en test. -->
```text
Du: Hva må vi huske resten av uka?

  family_connections
  vigilo_list_items
  skolemelding_list_items
  skolemelding_read_attachment
  spond_list_items

Claude:
  Fredag
  - Regntøy i barnehagen (Vigilo)
  - Gymtøy, 4B (Skolemelding)
  - Frist for signert turskjema
    (Skolemelding, vedlegg)

  Lørdag
  - Kamp G10 kl. 10, oppmøte 09.30
    (Spond)
```

Oppdiktet eksempel med ekte verktøynavn.

## Slik henger det sammen

<!-- Tjenestene i diagrammet kontrolleres mot sources.REGISTRY av en test. -->
```mermaid
flowchart LR
    du(["Du spør"]) --> ai["Claude eller ChatGPT"]
    ai -- "bare lesing" --> fk["familiekilder-mcp<br/>på datamaskinen din"]
    fk --> vigilo["Vigilo<br/>barnehage og skole"]
    fk --> skolemelding["Skolemelding<br/>Osloskolen"]
    fk --> spond["Spond<br/>aktiviteter og lag"]
    fk --> hoopit["Hoopit<br/>klubb og lag"]
    fk --> ist["IST Home<br/>barnehage"]
    fk --> flyt["Flyt<br/>barnehage"]
```

1. **Først:** du kobler til tjenestene du bruker. Veiviseren åpner et nettleservindu der du logger inn, med BankID der tjenesten krever det. For Hoopit lager du et tilgangstoken selv. Innloggingene lagres på datamaskinen din. De varer ikke evig, så av og til må du logge inn på nytt.
2. **Når du spør:** assistenten ber familiekilder-mcp om beskjeder, aktiviteter eller vedlegg. Serveren henter dem fra tjenestene med innloggingen din, bare når assistenten ber om det. På egen hånd henter den ingenting.
3. **Svaret:** det serveren henter, sendes til AI-leverandøren du bruker (Anthropic eller OpenAI) som en del av samtalen, og assistenten svarer deg. Serveren har bare leseverktøy: den kan ikke sende, svare eller melde på.

Vil du bruke Claude eller ChatGPT i nettleseren eller på mobilen, må serveren kjøre der assistenten kan nå den over nettet, for eksempel på [din egen server hos Fly.io](docs/alltid-pa.md). Da flyttes innloggingene dit. Fly.io-oppsettet er en prøveordning og koster litt. Mer om valgene bak: [arkitektur](docs/arkitektur.md).

## Kom i gang

Installer med en lokal kodeagent, eller gjør det selv i terminalen. Så åpner veiviseren i nettleseren, der du logger inn og kobler til tjenestene dine.

Lim inn i Claude Code, Claude Desktop (Code) eller ChatGPT/Codex:

> Installer familiekilder-mcp fra https://github.com/familiekilder/familiekilder-mcp i ~/familiekilder-mcp. Prosjektet krever Python 3.11+ og Brave, Google Chrome eller Microsoft Edge, på macOS, Windows eller Linux. Kjør scripts/setup.py med Python i bakgrunnen. Det åpner den faste oppsettssiden https://familiekilder.github.io/familiekilder-mcp/oppsett/, som kobler til den lokale veiviseren på http://127.0.0.1:28417. Innlogging og resten av oppsettet gjør jeg selv der.

Manuelt: kjør `python3 scripts/setup.py` (`py scripts\setup.py` på Windows). Se [oppsettsveiledningen](docs/kom-i-gang.md).

Si gjerne fra under [Discussions](https://github.com/familiekilder/familiekilder-mcp/discussions) hvordan det gikk, også når det virker.

## Hva du trenger

- Python 3.11+
- Brave, Chrome eller Edge
- macOS, Windows eller Linux
- Claude eller ChatGPT på datamaskinen

## Hva du kan spørre om

> Finn den nyeste beskjeden fra barnehagen med vedlegg. Les vedlegget og fortell kort hva det handler om, og om vi må gjøre noe.

Flere eksempler: [prompter som virker](docs/oppskrifter.md).

## Begrensninger

- Bare lesing: kan ikke sende, svare eller melde på.
- Du kjører serveren selv, lokalt eller på [Fly.io](docs/alltid-pa.md).
- Alle koblinger unntatt [Hoopit](docs/hoopit-ingestion.md) er uoffisielle og kan slutte å virke.

## Hvorfor åpen kildekode

Mange foreldre som programmerer, har laget dette selv, så det er bedre å vedlikeholde én åpen løsning der alle kan lese koden for innlogginger og personopplysninger. Målet er at tjenestene selv tilbyr foreldre skikkelig innlogging og datautveksling. Har du laget din egen løsning eller vil [bidra](CONTRIBUTING.md), er du velkommen.

## Leter du etter et Spond API eller Vigilo API?

Eller Skolemelding API, IST Home API eller Flyt API? Så vidt vi vet har de ikke åpent API for foreldre. Dette er en uoffisiell MCP-server.

[Hva tjenestene støtter](docs/service-capabilities.md) · [Arkitektur](docs/arkitektur.md) · [Sikkerhet](SECURITY.md) · [Apache-2.0](LICENSE)
