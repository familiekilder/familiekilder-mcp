# familiekilder-mcp

[![Kontroll](https://github.com/familiekilder/familiekilder-mcp/actions/workflows/check.yml/badge.svg)](https://github.com/familiekilder/familiekilder-mcp/actions/workflows/check.yml)

en MCPserver som lar Claude eller ChatGPT lese beskjeder aktiviteter og vedlegg fra skole, barnehage og fritidsaktiviteter

<!-- Tjenestelisten er hentet fra sources.REGISTRY. -->
Støtter Vigilo, Skolemelding, Spond, Hoopit, IST Home og Flyt. Noen jobber med støtte for MyKid.

<!-- Tjenestene i eksemplet kontrolleres mot sources.REGISTRY av en test. -->
```text
Du: Hva må vi huske resten av uka?

Claude:
  Fredag
  - Regntøy i barnehagen (Vigilo)
  - Gymtøy, 4B (Skolemelding)
  - Signer turskjemaet (Skolemelding)

  Lørdag
  - Kamp G10 kl. 10, oppmøte 09.30 (Spond)
```

## Slik henger det sammen

<!-- Tjenestene i diagrammet kontrolleres mot sources.REGISTRY av en test. -->
```mermaid
flowchart TD
    du(["Du"]) --> ai["Claude eller ChatGPT"]
    ai --> fk["familiekilder-mcp<br/>på datamaskinen din"]
    fk --> vigilo["Vigilo"]
    fk --> skolemelding["Skolemelding"]
    fk --> spond["Spond"]
    fk --> hoopit["Hoopit"]
    fk --> ist["IST Home"]
    fk --> flyt["Flyt"]
```

1. **Først:** du kobler til tjenestene du bruker. Veiviseren åpner et nettleservindu der du logger inn, med BankID der tjenesten krever det. For Hoopit lager du et tilgangstoken selv. Innloggingene lagres på datamaskinen din. De varer ikke evig, så av og til må du logge inn på nytt.
2. **Når du spør:** assistenten ber familiekilder-mcp om beskjeder, aktiviteter eller vedlegg. Serveren henter dem fra tjenestene med innloggingen din, bare når assistenten ber om det. På egen hånd henter den ingenting.
3. **Svaret:** det serveren henter, sendes til AI-leverandøren du bruker (Anthropic eller OpenAI) som en del av samtalen, og assistenten svarer deg. Serveren har bare leseverktøy: den kan ikke sende, svare eller melde på.

Vil du bruke Claude eller ChatGPT i nettleseren eller på mobilen, må serveren kjøre der assistenten kan nå den over nettet, for eksempel på [din egen server hos Fly.io](docs/alltid-pa.md). Da flyttes innloggingene dit. Fly.io-oppsettet er en prøveordning og koster litt. Mer om valgene bak: [arkitektur](docs/arkitektur.md).

## Kom i gang

**[Installer nå](https://familiekilder.github.io/familiekilder-mcp/oppsett/)**

Foretrekker du å installere manuelt eller med en kodeagent, se [oppsettsveiledningen](docs/kom-i-gang.md) og [agentoppsett](docs/agentoppsett.md).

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

## Personvern

- Vær bevisst på hvilken AI-leverandør du velger å koble familiekildene til.
- Sjekk selv hos leverandøren at du har slått av trening på samtalene dine. Da er eksponeringen på nivå med å bruke andre tjenester som Google og iCloud.

## Hvorfor åpen kildekode

Mange foreldre som programmerer, har laget dette selv, så det er bedre å vedlikeholde én åpen løsning der alle kan lese koden for innlogginger og personopplysninger. Målet er at tjenestene selv tilbyr foreldre skikkelig innlogging og datautveksling. Har du laget din egen løsning eller vil [bidra](CONTRIBUTING.md), er du velkommen.

## Leter du etter et Spond API eller Vigilo API?

Eller Skolemelding API, IST Home API eller Flyt API? Så vidt vi vet har de ikke åpent API for foreldre. Dette er en uoffisiell MCP-server.

[Hva tjenestene støtter](docs/service-capabilities.md) · [Arkitektur](docs/arkitektur.md) · [Sikkerhet](SECURITY.md) · [Apache-2.0](LICENSE)
