# Application profile

| Item | Classification | Evidence |
| --- | --- | --- |
| Product and package identity | OBSERVED | Original user-supplied APK analyzed in a separate isolated ChatGPT runtime. Binary AndroidManifest.xml contains `net.ragham.booking`. This does not establish official publisher provenance. |
| Application version | OBSERVED | Binary manifest: `versionName=4.29.1`, `versionCode=211`. |
| APK size and SHA-256 | OBSERVED | The runner downloaded exactly `35310291` bytes and matched SHA-256 `cdfb41e67939f7bb1a00a434c544ab191d74d29a6d4aa049f726d2e3f08c656e`. A separate APK analysis also matched both and passed ZIP integrity. |
| Android API declarations and emulator compatibility | OBSERVED | Manifest `minSdkVersion=26`, `targetSdkVersion=36`. Installation, activity launch and first-screen automation passed on Android 14 API 34 AOSP x86_64 with KVM. |
| Resolved launcher | OBSERVED | Android package manager resolved and launched `net.ragham.booking/.navigation.presentation.AppActivity`. |
| Native ABIs and split requirements | OBSERVED | Badging listed `arm64-v8a`, `armeabi-v7a`, `x86` and `x86_64`. It reported no split declaration or `uses-split` dependency, and installing this APK alone succeeded. |
| Android permissions | OBSERVED | Manifest declares `INTERNET`, `READ_SMS`, `RECEIVE_SMS`, `POST_NOTIFICATIONS`, and `com.farsitel.bazaar.permission.PAY_THROUGH_BAZAAR` among others. These do **not** establish user-facing feature availability. |
| API 34 APK signature | OBSERVED | `apksigner verify` passed for API 34. Signer certificate SHA-256 `40f0cd4935063e4f6aa05a724f10a024dee023c28caa0bd9d7c217f444bb55a2`. |
| Official signer provenance | NOT VERIFIED | The signer certificate fingerprint was not compared with an independent trusted publisher source. |
| Source delivery to the runner | OBSERVED | GitHub supplied the masked repository secret and the downloader followed the normal Google Drive confirmation form. |
| Installation, launch, Appium and UI capture | OBSERVED | ADB installation and launcher start, Appium 4.0.2 / UiAutomator2 10.6.0 session creation, foreground package, Appium hierarchy and PNG capture all passed. |

The separate ChatGPT byte-level findings were reported on [PR #14](https://github.com/amir-hossien/tarazium/pull/14#issuecomment-7557421119). Do not conflate local static checks with runtime or Cloud-side verification.

Runner evidence is recorded in the [successful pilot run](https://github.com/amir-hossien/tarazium/actions/runs/48349990284).
