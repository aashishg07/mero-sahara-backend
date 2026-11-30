# Flutter kit

| Path | What |
|---|---|
| `FLUTTER_IMPLEMENTATION_GUIDE.md` | The guide: architecture, auth, permissions, per-role screens → API calls, payments, uploads, push, emergency, i18n, testing, release checklist, endpoint cheat sheet |
| `ASSISTANT_SPECIALIZATION_MOBILE_UPDATE.md` | **Update note:** assistant qualifications + specialty tags (API changes, screens, code, QA) |
| `starter/` | Dart API layer: `ApiClient` (refresh, errors), models, repositories, `permissions.dart`, widgets (`AssistantTaskActions`, `PaymentFlow`, `EmergencyDisclaimer`) |
| `downloads/` | `Mero_Sahara_Flutter_Implementation_Guide.pdf`, `mero_sahara_flutter_kit.zip` (guide + PDF + starter) |

The starter is plain Dart (no build_runner) and has not been compiled in CI: run `flutter pub get && flutter analyze` first.
Backend contract: `../FRONTEND_INTEGRATION.md`.

Rebuild downloads: `python scripts/md_to_pdf.py …` (see the repo's scripts folder) and re-zip this folder.
