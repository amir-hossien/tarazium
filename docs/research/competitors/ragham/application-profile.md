# Application profile

| Item | Classification | Evidence |
| --- | --- | --- |
| Product and package identity | OBSERVED | Original user-supplied APK analyzed in a separate isolated ChatGPT runtime. Binary AndroidManifest.xml contains `net.ragham.booking`. This does not establish official publisher provenance. |
| Application version | OBSERVED | Binary manifest: `versionName=4.29.1`, `versionCode=211`. |
| APK size and independent SHA-256 | OBSERVED | Original APK is exactly `35310291` bytes; locally computed SHA-256: `cdfb41e67939f7bb1a00a434c544ab191d74d29a6d4aa049f726d2e3f08c656e`. Matches authenticated Google Drive metadata. ZIP integrity check passed. |
| Android API declarations | OBSERVED | Binary manifest: `minSdkVersion=26`, `targetSdkVersion=36`; installation on Android 14/API 34 is **not yet verified**. |
| Exported activity | OBSERVED | Manifest declares `net.ragham.booking.navigation.presentation.AppActivity` with `exported=true`; launcher resolution remains to be tested. |
| Native ABIs | OBSERVED | APK contains `lib/arm64-v8a/`, `lib/armeabi-v7a/`, `lib/x86/`, and `lib/x86_64/` native libraries (29 entries total). Presence alone does not prove emulator runtime compatibility. |
| Android permissions | OBSERVED | Manifest declares `INTERNET`, `READ_SMS`, `RECEIVE_SMS`, `POST_NOTIFICATIONS`, and `com.farsitel.bazaar.permission.PAY_THROUGH_BAZAAR` among others. These do **not** establish user-facing feature availability. |
| APK signature verification and signer provenance | NOT VERIFIED | APK signing block magic was observed but **no cryptographic APK signature check** or signer-source comparison was performed. |
| Source delivery to Cloud / GitHub runner | BLOCKED | The separate analysis runtime read the original attachment. The published Cloud configuration denied the private download host, and the authorized runner received an empty download secret. |
| Installation, launch, Appium and UI capture | BLOCKED | No target app installation or runtime exploration has occurred. |

The separate ChatGPT byte-level findings were reported on [PR #14](https://github.com/amir-hossien/tarazium/pull/14#issuecomment-7557421119). Do not conflate local static checks with runtime or Cloud-side verification.
