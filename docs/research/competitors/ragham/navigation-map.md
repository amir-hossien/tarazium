# Navigation map

**OBSERVED** — Android resolved and launched `.navigation.presentation.AppActivity`. A real Appium session verified the foreground package and captured the first-launch surface. No Skip control could be safely identified, so the pilot did not trigger a further transition. [Pilot evidence](https://github.com/amir-hossien/tarazium/actions/runs/48349990284)

```mermaid
flowchart TD
    A["OBSERVED · Android resolved Ragham launcher"] --> B["OBSERVED · Ragham first-launch surface"]
    B --> C["OBSERVED · 17 nodes, 1 clickable, 0 editable"]
    C --> D["NOT VERIFIED · Control action and further navigation"]
```

**NOT VERIFIED** — Menu hierarchy, onboarding transitions, modal behavior and Android Back behavior.
