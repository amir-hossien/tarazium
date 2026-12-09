# Research limitations

| Check | Classification | Result |
| --- | --- | --- |
| Initial runner transfer | OBSERVED | Attempt 1 received an empty download secret and stopped before downloading or booting. [Initial run](https://github.com/amir-hossien/tarazium/actions/runs/48346478962) |
| Authorized follow-up transfer | OBSERVED | The repository secret was present. The downloader completed the ordinary Google Drive confirmation flow and checked the exact byte count and SHA-256. [Successful run](https://github.com/amir-hossien/tarazium/actions/runs/48349990284) |
| Android and Appium | OBSERVED | Standard Ubuntu 24.04 runner, Android 14 API 34 x86_64 and KVM, Appium 4.0.2 and UiAutomator2 10.6.0. ADB installation, launcher start, Appium foreground package, source and screenshot passed. |
| Navigation boundary | OBSERVED | No unambiguous optional Skip control was identified in the first-launch hierarchy. The run ended there without clicks or input. |
| Authentication, subscriptions, and external services | NOT VERIFIED | The pilot neither reached nor identified an authentication or subscription gate. It did not use accounts or submit synthetic or real inputs. |
| Official signer provenance | NOT VERIFIED | API 34 signature verification passed. Independent publisher comparison was outside the observed evidence. |
| Execution and cleanup | OBSERVED | One follow-up dispatch at independently reviewed commit `5edc122c01788835d711fa492240fad83d4d4e3b`, attempt 1. All 18 regression tests passed. Appium session, Appium and emulator process groups, ADB server, APK, temporary AVD and captures were cleaned up. No artifacts were uploaded. The workflow was retired on the temporary branch. |

For a separately authorized follow-up, use an interactive private test environment or a preapproved navigation plan based on sanitized first-launch labels. That would let a researcher identify the lone clickable control before deciding whether it is appropriate to act. [Android automation guide](../../../android-automation.md)
