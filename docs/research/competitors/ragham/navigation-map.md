# Navigation map

**OBSERVED** — Android resolved and launched `.navigation.presentation.AppActivity`. Appium captured the first-launch surface. Its only clickable node had no text or content description. The pilot stopped without triggering it. [Navigation run](https://github.com/amir-hossien/tarazium/actions/runs/48352130885)

```mermaid
flowchart TD
    A["OBSERVED · Android launched Ragham AppActivity"] --> B["OBSERVED · First-launch surface"]
    B --> C["OBSERVED · Enabled, unlabeled android.view.View"]
    C -.-> D["NOT VERIFIED · Control purpose and destination"]
```

**NOT VERIFIED** — Onboarding progression, menu hierarchy, authentication, subscriptions, and further navigation.
