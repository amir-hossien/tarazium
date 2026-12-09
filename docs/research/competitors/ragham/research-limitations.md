# Research limitations

| Check | Classification | Result |
| --- | --- | --- |
| Private Drive connector | OBSERVED | Authenticated metadata lookup and creation of a short-lived private file reference succeeded. |
| Workspace download | BLOCKED | The workspace proxy returned HTTP 403 during connection to the reference host. The published Cloud environment configuration rejected a grant for that host. |
| GitHub runner transfer | BLOCKED | The Product Owner reported saving the secret, but the workflow log showed an empty `RAGHAM_APK_URL`. The job failed its HTTPS input check before download. The integration cannot inspect Actions secret settings. |
| Workspace emulator | OBSERVED | The workspace had no `/dev/kvm`. The documented foundation uses a separate standard Ubuntu 24.04 GitHub-hosted runner. |
| Testing authorization | OBSERVED | The Product Owner approved authorized testing, private Drive acquisition, the exact Cloud host grant, and one private transfer to a disposable runner. |
| App access conditions | NOT VERIFIED | App login, emulator compatibility, account prerequisites, external service dependencies, and subscription restrictions are unknown. |
| Execution and cleanup | OBSERVED | One manual GitHub run failed before download. It removed its temporary APK directory. No APK bytes reached the workspace or runner, no emulator or Appium process started, and no artifacts were uploaded. |

## Single authorized execution

**OBSERVED** — Workflow run `48346478962`, attempt 1, used runner branch `research/ragham-pilot-run` at independently reviewed commit `5703d32343e8143af145a056362b0c9aa15e74ce`. All 16 Android Python regression tests passed. The download step reported “An approved HTTPS download secret is required” and verified temporary directory cleanup. The run used a standard Ubuntu 24.04 runner. [Pilot run](https://github.com/amir-hossien/tarazium/actions/runs/48346478962)

**NOT VERIFIED** — The reason Actions supplied an empty secret is unknown. No cryptographic signing verification, split-package check, installation, Appium session, foreground check, screenshot, or runtime product observation occurred.

For a separately authorized follow-up, a maintainer should verify that the exact name `RAGHAM_APK_URL` is under **Repository secrets** in **Settings → Secrets and variables → Actions** for this repository. A secret stored under **Variables** or a GitHub **Environment** is unavailable to this workflow as configured. Confirm that the private URL produces the original APK without an interactive sign-in and remove the temporary secret after use. Keep the URL and raw captures out of Git, logs, and dispatch inputs. [Android automation guide](../../../android-automation.md)
