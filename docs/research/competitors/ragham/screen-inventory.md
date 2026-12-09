# Screen inventory

| Screen | Classification | Evidence |
| --- | --- | --- |
| Ragham first-launch surface | OBSERVED | Appium confirmed Ragham in the foreground after launch through `.navigation.presentation.AppActivity`. The hierarchy had 17 app-owned nodes, one clickable node, and zero editable nodes. |
| Screen title and purpose | NOT VERIFIED | No hierarchy label matched the fixed research vocabulary. The run captured a screenshot but could not visually identify the surface. |
| Additional screens | NOT VERIFIED | The pilot made no clicks and reached no second screen. |

## Only clickable control

| Field | OBSERVED value |
| --- | --- |
| Class | `android.view.View` |
| Resource ID | Empty |
| Text | Empty |
| Content description | Empty |
| Bounds | `[0,231][1080,1794]` on a 1080 × 1920 viewport |
| State | Enabled and clickable |
| Parent hierarchy | Four nearest ancestors were full-screen `android.view.View` nodes with bounds `[0,0][1080,1920]`. All were enabled and non-clickable, with no resource ID, text, or content description. |
| Surrounding IDs | `android:id/content` and `net.ragham.booking:id/action_bar_root` |

**INFERRED · Uncertain** — The bounds and unlabeled class are consistent with a large tap-enabled surface. They do not establish what it does. No click was attempted. [Navigation run](https://github.com/amir-hossien/tarazium/actions/runs/48352130885)

**OBSERVED** — The verified 1080 × 1920 screenshot had SHA-256 `198e0b8d6690fd77bfe85ac86c7ae31dc5e97068d4ceb6220c72e7719dc3eace`. Local OCR was unavailable and the image and raw XML were deleted after the run. [Navigation run](https://github.com/amir-hossien/tarazium/actions/runs/48352130885)
