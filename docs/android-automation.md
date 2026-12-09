# Android automation research

The Android automation research workflow checks Android 14 (API 34, AOSP x86_64) on a standard GitHub-hosted Ubuntu runner with KVM. It runs Python regression tests, then boots a temporary headless emulator and uses ADB and one Appium UiAutomator2 session to navigate Android Settings. It validates distinct UI hierarchies and screenshots and checks that the session and processes shut down. CI uses the system Settings app and Appium's UiAutomator2 helper packages.

The workflow runs for PRs targeting `main` when Android research scripts or the Android workflow change. Maintainers can also select **Actions → Android automation research → Run workflow** on a trusted ref. There are no scheduled runs or Android runs on pushes. The workflow adds no paid service, larger runner, artifact upload, or Actions cache. GitHub retains normal job logs and summaries.

Run the regression tests from the repository root with:

```sh
python3 -B -m unittest discover -s .github/research -v
```

The smoke-test entry points are `.github/research/android_appium.py` for the full check and `.github/research/android_boot.py` for the ADB and UI Automator check. Run them on a disposable Ubuntu 24.04 x86_64 VM with KVM, a writable official Android SDK, accepted SDK licenses, Java, and the SDK command-line and platform tools. The full check also needs Node 24.15+ within the Node 24 release line and npm 10+. The scripts can use passwordless sudo to set the runner's KVM permissions and repair supported Ubuntu runtime dependencies. They use emulator port 5554, stop the ADB server during cleanup, and bind Appium to loopback port 4723. Use a dedicated VM without other ADB sessions.

## Test an authorized APK locally

Use an APK that you own or have explicit permission to test. Keep it outside the checkout. Use a dedicated test emulator and synthetic data. With the official Android SDK, create an Android 14 x86_64 AVD, start it with hardware acceleration, and select its serial using `adb devices`.

```sh
adb -s emulator-5554 install /absolute/private/path/to/app.apk
adb -s emulator-5554 shell am start -n com.example.app/.MainActivity
```

Replace the serial, path and component with your test app's values. For Appium, install Appium 4.0.2 and UiAutomator2 10.6.0 in a local test environment. Start Appium on `127.0.0.1:4723` and create an Android UiAutomator2 session using `appium:udid`, `appium:appPackage` and `appium:appActivity` for the installed app. Delete the session when finished and wipe the dedicated AVD after testing.

## Limitations

- The headless AOSP image has no Play Store or Google Play services. Hardware-backed features, sensors, device integrity, OEM behavior and rendering may differ from physical devices.
- Installation depends on Android compatibility, signing, supported native ABIs and packaging. A single APK can be installed directly. Split APKs require the complete matching set and `adb install-multiple`. ARM-only builds may require another device.
- Login can require MFA, CAPTCHA, device attestation, a browser or another device. Use approved test accounts on authorized environments and keep account login out of this CI workflow.
- External services can require credentials, network access or allowlisting. Use approved staging services or test doubles and keep production transactions out of smoke tests.

## Repository data policy

Never commit APKs, app bundles, other third-party binaries, credentials, or screenshots, UI dumps and logs containing personal information. Store authorized inputs and sensitive captures privately outside the checkout. Git ignore patterns cover common Android package extensions and the local research scratch directory. Before committing, inspect staged files for sensitive captures or binaries under other names. Never upload those inputs or captures as CI artifacts or include them in logs, job summaries or PRs.
