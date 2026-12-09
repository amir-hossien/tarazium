# Research limitations

| Check | Classification | Result |
| --- | --- | --- |
| Private Drive connector | OBSERVED | Authenticated metadata lookup and creation of a short-lived private file reference succeeded. |
| Workspace download | BLOCKED | The workspace proxy returned HTTP 403 during connection to the reference host. The published Cloud environment configuration rejected a grant for that host. |
| GitHub runner transfer | BLOCKED | This GitHub integration returned HTTP 403 on the Actions secrets public-key endpoint, and no existing private runner transfer was established. |
| Workspace emulator | OBSERVED | The workspace had no `/dev/kvm`. The documented foundation uses a separate standard Ubuntu 24.04 GitHub-hosted runner. |
| Testing authorization | BLOCKED | App testing and transfer to a hosted runner require explicit authorization for this pilot. |
| App access conditions | NOT VERIFIED | App login, emulator compatibility, account prerequisites, external service dependencies, and subscription restrictions are unknown. |
| Execution and cleanup | OBSERVED | No APK bytes reached the workspace or runner. No captures, Appium process, emulator, or Android workflow run were created. |

## Resume the bounded pilot

1. Confirm explicit authorization for app testing and transfer of the build. The simplest zero-cost path for static verification is to attach the APK privately to the session or deliver it through an approved private workspace transfer. Keep it outside Git.
2. For the requested standard GitHub runner, arrange an approved short-lived download scoped to this file. Have a maintainer with Actions secrets access supply it as a masked temporary credential to the trusted manual run and remove it afterward. Keep the file private and keep the download credential out of dispatch inputs, output, and Git.
3. Compute the byte count and SHA-256, then inspect the manifest, signature, native ABIs, and split requirements. Run once on API 34 with KVM, ADB, Appium 4.0.2, and UiAutomator2 10.6.0. Verify installation, launch, foreground package, Appium session, UI source, and screenshot locally in the runner. Stop at boundaries that require access beyond the authorized scope.
4. Record sanitized findings. Clean up the Appium session, emulator, APK, and temporary captures. Build on the repository's existing Android data policy. [Android automation guide](../../../android-automation.md)
