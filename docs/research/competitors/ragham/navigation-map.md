# Navigation map

**BLOCKED** — The pilot reached no application screens, so no navigation edges are verified. The diagram records the research dependencies rather than an app flow.

```mermaid
flowchart TD
    A["OBSERVED · Drive metadata matched"] --> B["BLOCKED · Runner received an empty download secret"]
    B --> C["NOT VERIFIED · Install and launch"]
    C --> D["NOT VERIFIED · Foreground package and Appium session"]
    D --> E["NOT VERIFIED · Accessible screens and transitions"]
```

**NOT VERIFIED** — Launcher destination, menu hierarchy, modal entry and exit, and Android Back behavior remain unknown.
