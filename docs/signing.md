# Configure release signing

The release workflow supports optional signing for Windows and macOS. Until enabled,
Windows packages remain unsigned and macOS packages use ad-hoc signing. Once enabled,
missing credentials, failed signing, or failed verification stop the release.
Configure the GitHub environments under **Settings → Environments**. Restrict them
to release tags (`v*`) and limit who can change their secrets and variables.

## Windows

1. Create an Azure subscription and Microsoft Entra tenant. Follow the
   [Artifact Signing quickstart](https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart)
   to register `Microsoft.CodeSigning`, create an Artifact Signing account,
   complete public identity validation, and create a **Public Trust** certificate
   profile. Individual validation is available in the US and Canada. Check the
   quickstart for organization eligibility and billing requirements.
2. Create an Entra app registration and service principal. Add a GitHub Actions
   federated credential with issuer `https://token.actions.githubusercontent.com`,
   audience `api://AzureADTokenExchange`, and subject
   `repo:coreydwillis/nebula-gog:environment:windows-signing`.
3. Assign the service principal **Artifact Signing Certificate Profile Signer**
   on the certificate profile or signing account. See the
   [OIDC guide](https://github.com/Azure/artifact-signing-action/blob/v2.0.0/docs/OIDC.md).
4. Create the `windows-signing` GitHub environment and set these environment
   **variables** to the corresponding values.

   | Variable | Value |
   | --- | --- |
   | `AZURE_CLIENT_ID` | Entra application client ID |
   | `AZURE_TENANT_ID` | Entra tenant ID |
   | `AZURE_SUBSCRIPTION_ID` | Azure subscription ID |
   | `WINDOWS_SIGNING_ENDPOINT` | Regional endpoint shown on the signing account, such as `https://eus.codesigning.azure.net/` |
   | `WINDOWS_SIGNING_ACCOUNT` | Signing account name |
   | `WINDOWS_SIGNING_PROFILE` | Public Trust profile name |
   | `WINDOWS_PUBLISHER_NAME` | Exact certificate subject simple name for the verified publisher |
   | `WINDOWS_SIGNING_ENABLED` | `true` after the preceding setup is complete |

The workflow signs the Nebula executable and assembly before embedding them, signs
the final Setup executable, verifies timestamped signatures and publisher names,
and regenerates the checksum. OIDC avoids storing an Azure client secret.
If ineligible, a CA-issued Authenticode certificate requires a separate integration.

## macOS

1. Enroll in the [Apple Developer Program](https://developer.apple.com/programs/).
   Create a **Developer ID Application** certificate using the account or Xcode.
   Export the certificate **and private key** from Keychain Access as a
   password-protected `.p12`. See [Apple's certificate guide](https://developer.apple.com/help/account/certificates/create-developer-id-certificates/).
2. Enable two-factor authentication and generate an
   [app-specific password](https://support.apple.com/en-us/102654) for notarization.
   Find the team ID in the Apple Developer membership details.
3. Create the `macos-signing` GitHub environment. Set these environment **secrets**.

   | Secret | Value |
   | --- | --- |
   | `MACOS_CERTIFICATE_P12_BASE64` | Base64 of the entire password-protected P12 file |
   | `MACOS_CERTIFICATE_PASSWORD` | P12 export password |
   | `APPLE_ID` | Apple Account email used for notarization |
   | `APPLE_APP_SPECIFIC_PASSWORD` | Generated app-specific password |

4. Set these environment **variables**.

   | Variable | Value |
   | --- | --- |
   | `MACOS_SIGNING_IDENTITY` | Full `Developer ID Application: Name (TEAMID)` identity |
   | `APPLE_TEAM_ID` | Apple team ID |
   | `MACOS_SIGNING_ENABLED` | `true` after the preceding setup is complete |

The workflow imports the P12 into a temporary keychain, signs with hardened runtime,
submits the app and DMG to Apple, staples both tickets and verifies the app.
See [Apple's notarization guide](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution).
Store private material only in GitHub environment secrets. Never commit it or
paste it into chat. Rotate credentials if exposed. The workflow has not been
verified with real signing identities yet. Check the first signed release on
native machines before distributing it broadly.
