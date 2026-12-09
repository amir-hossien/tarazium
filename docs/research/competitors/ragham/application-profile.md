# Application profile

| Item | Classification | Evidence |
| --- | --- | --- |
| Product and expected manifest identity | DOCUMENTED | Research brief specifies Ragham, `net.ragham.booking`, version `4.29.1`. |
| Stored file type and size | OBSERVED | Authenticated Drive metadata returned `application/vnd.android.package-archive` and `35310291` bytes, matching the brief. |
| Stored file checksum | OBSERVED | Authenticated Drive metadata returned SHA-256 `cdfb41e67939f7bb1a00a434c544ab191d74d29a6d4aa049f726d2e3f08c656e`, matching the brief. |
| Independent checksum and byte count | BLOCKED | APK bytes were unavailable to the execution environment. |
| Manifest, signature and signer provenance | NOT VERIFIED | Inspect the package, version, launcher, SDK levels, and API 34 signature after private acquisition. Comparing the signer to an approved source is a separate provenance check. |
| ABI and split requirements | NOT VERIFIED | Inspect native libraries and manifest split metadata before deciding whether the APK can run on the AOSP x86_64 image. |
| Android 14 compatibility | NOT VERIFIED | Requires static checks and installation on the target image. |
