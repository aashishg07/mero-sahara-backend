# Mobile update: assistant qualifications & specialty tags

**Release note for the Flutter team.** Assistants now give their **qualifications** and **specialty tags** when they create an account. Operations use the tags to route each new service request to the right specialists. This document lists every API change, the screens to change, drop-in code, and a QA checklist.
Starter-kit files already updated: `starter/lib/src/models/models.dart`, `repos/repositories.dart`, new `ui/specialty_tags_field.dart`.

> ⚠ **Breaking change for assistant signup.** `POST /auth/signup/` with `user_type: "assistant"` now returns **400** unless `qualifications` and `specialties` are sent. Old app builds cannot register assistants any more → ship this update first, or enforce a minimum app version. Customer signup is unchanged.

---

## 1. API changes at a glance

| Endpoint | Change |
|---|---|
| `POST /auth/signup/` (assistant) | **New required fields:** `qualifications` (text ≤ 3000), `specialties` (list **or** comma-separated string, ≥ 1 tag). **New optional:** `years_of_experience` (0–70). Creates the assistant profile immediately. Response gains `assistant: {…}`. |
| `GET/PATCH /assistants/profile/` | New fields `qualifications`, `years_of_experience`, `specialties` (string), `specialty_tags` (array). All editable via PATCH. |
| `GET /assistants/profile/` → `missing_for_submission` | May now contain `"qualifications"` and `"at least one specialty tag"`. |
| `POST /assistants/submit/` | Refused (400, "Profile incomplete. Missing: …") without qualifications + a specialty. |
| `GET /services/`, `/services/{id}/` | New field `specialty_tags` (comma-separated string of keywords operations set per service). |
| `assistant_info` inside **task** payloads (family/parent view) | New: `qualifications`, `years_of_experience`, `specialty_tags[]`. |
| Admin web only | `GET /admin/assistants/?specialty=`, `GET /admin/requests/{id}/suggested-assistants/`, richer `eligible-assistants` rows. (No mobile work.) |

### How tags are stored (so you render them right)
One normalized text column: **lower-case, trimmed, de-duplicated, comma-separated**, ≤ 20 tags, each ≤ 40 characters.
You may send a list (`["Hospital Visits","hospital visits"]`) or a string (`"Hospital Visits, hospital visits"`); the server answers with both forms:
```json
{ "specialties": "hospital visits, elderly care", "specialty_tags": ["hospital visits", "elderly care"] }
```
**Render `specialty_tags`; send a list.** Don't re-implement the normalization — show whatever comes back. Over-long tag / too many tags → `400` with `errors.specialties`.

### Signup request / response
```jsonc
POST /api/v1/auth/signup/
{ "user_type": "assistant", "full_name": "Sita Helper", "phone_number": "9811122233", "password": "Str0ngPass!9",
  "preferred_language": "ne",
  "qualifications": "SLC; first-aid certificate; 3 years caring for elderly",
  "years_of_experience": 4,
  "specialties": ["Hospital visits", "Elderly care"] }

201
{ "user": { "id": 31, "user_type": "assistant", "full_name": "Sita Helper", "...": "..." },
  "access": "<jwt>", "refresh": "<jwt>",
  "assistant": { "id": 12, "verification_status": "draft",
                 "qualifications": "SLC; first-aid certificate; 3 years caring for elderly",
                 "years_of_experience": 4,
                 "specialties": "hospital visits, elderly care",
                 "specialty_tags": ["hospital visits", "elderly care"] } }

400  (missing fields)
{ "message": "Tell us about your qualifications and experience.", "code": 400,
  "errors": { "qualifications": ["Tell us about your qualifications and experience."],
              "specialties": ["Add at least one specialty (e.g. hospital visits)."] } }
```

---

## 2. Screens to change

### 2.1 Assistant sign-up — add a second step **"Your work"**
```
Step 1  Name · phone/email · password · language        (unchanged)
Step 2  Qualifications (multiline, required)
        Years of experience (number, optional)
        Specialties (tag input, ≥ 1, required)           <- SpecialtyTagsField
Step 3  Create account -> OTP verify
```
- Validate `qualifications` non-empty and ≥ 1 tag client-side for a good UX; the server is still the authority.
- Submit all of steps 1–2 in **one** call (`signupAssistant`). Map `ApiError.fieldErrors` back to the fields (`qualifications`, `specialties`, `phone_number`, `password`, …) and, if the error belongs to step 1, jump back to step 1.
- **Suggestions at signup:** `GET /services/` needs a login, so it can't be called before the account exists. Bundle a default list in the app (below) for step 2, and load live suggestions (`specialtySuggestions()`) later in profile edit.
```dart
const kDefaultSpecialties = [
  'hospital visits', 'elderly care', 'pharmacy & medicine pickup', 'government offices',
  'document submission', 'grocery shopping', 'local errands', 'accompanying to appointments',
];
```

### 2.2 Assistant profile / edit
Add a **"Qualifications & specialties"** section: the same two inputs plus years of experience. Save with `updateProfile(...)` (PATCH); replace local state with the returned `AssistantProfile`.

### 2.3 Onboarding checklist & verification screen
`AssistantProfile.missingForSubmission` can now include `"qualifications"` and `"at least one specialty tag"` — they are just more checklist rows; link each row to the field. Enable **Submit for verification** only when the list is empty (the server also enforces it).
Qualification proof: reuse document upload with `document_type: "certificate"` (training certificates etc.).

### 2.4 Family / parent app — "Your assistant" card
`task.assistantInfo` now carries `qualifications`, `yearsOfExperience`, `specialtyTags`. Show years + 2–3 tag chips under the name ("4 yrs · hospital visits · elderly care") and the qualifications text on tap. This builds trust at the moment of assignment.

### 2.5 No change needed
Customer signup, parent flows, payments, tasks, notifications.

---

## 3. Code

### 3.1 Repository (already in the starter)
```dart
final s = await app.auth.signupAssistant(
  fullName: name, password: pw, phoneNumber: phone, language: 'ne',
  qualifications: qualificationsCtrl.text.trim(),
  yearsOfExperience: int.tryParse(yearsCtrl.text),
  specialties: tags,                       // List<String>
);
// s.user -> Account, s.assistant -> AssistantProfile (normalized tags), tokens are already stored
```
```dart
final p = await app.assistant.updateProfile(
  qualifications: text, yearsOfExperience: years, specialties: tags,
);
final ideas = await app.assistant.specialtySuggestions();   // after login
```

### 3.2 Widget (already in the starter)
```dart
SpecialtyTagsField(
  initial: profile?.specialtyTags ?? const [],
  suggestions: ideas.isEmpty ? kDefaultSpecialties : ideas,
  errorText: error?.fieldErrors['specialties']?.first,
  onChanged: (tags) => setState(() => _tags = tags),
)
```
Chips are added on Enter, comma or the "+" button; free text is always allowed.

### 3.3 Signup form skeleton
```dart
class AssistantWorkStep extends StatefulWidget { /* ... */ }

Future<void> _submit() async {
  if (_qualifications.text.trim().isEmpty || _tags.isEmpty) {
    setState(() => _showLocalErrors = true);
    return;
  }
  try {
    final s = await app.auth.signupAssistant(/* … */);
    context.go('/auth/verify');                               // OTP step
  } on ApiError catch (e) {
    if (e.status == 400) {
      _fieldErrors = e.fieldErrors;                           // {'specialties': [...], 'qualifications': [...]}
      if (e.fieldErrors.keys.any(const {'full_name', 'phone_number', 'email', 'password'}.contains)) _goToStep(0);
      setState(() {});
    } else if (e.status == 409) {
      showSnack(e.message);                                   // phone/email already registered
    } else { showSnack(e.message); }
  }
}
```

### 3.3b Models you can now read
```dart
session.assistant?.specialtyTags          // signup / login response (assistants)
assistantProfile.missingForSubmission     // checklist rows
task.assistantInfo?.specialtyTags         // family view
service.specialtyTags                     // suggestion vocabulary
```

---

## 4. Localization strings to add (en / ne)
`assistantWork_title`, `qualifications_label` ("Qualifications & experience"), `qualifications_hint` ("Education, training, certificates, past work"), `years_label`, `specialties_label`, `specialties_hint`, `specialties_required`, `specialties_suggestions`, `tag_too_long`, `tag_limit`, `assistantCard_years` ("{n} yrs experience").
Tags are **user-typed text**: they are not translated. Operations' keywords are English; suggest Nepali + English pairs in your default list if assistants think in Nepali (the server matches on plain substrings, so both can coexist).

## 5. Existing assistants
Assistants who registered before this release have empty qualifications/specialties. On their next login, if `profile.missingForSubmission` contains these items **and** they are `draft` / `additional_info_required`, send them to the new section before they can resubmit. Verified assistants are not blocked, but show a gentle "Complete your profile" banner — specialties improve how often they are matched.

## 6. QA checklist
- [ ] Assistant signup without qualifications → field error under qualifications; without tags → under specialties
- [ ] Signup with `["Hospital Visits", "hospital visits"]` → one chip `hospital visits` after response
- [ ] 41-character tag and 21 tags → server error displayed under the tag field
- [ ] Customer signup unaffected (no extra fields sent)
- [ ] Signup 409 (duplicate phone) still handled
- [ ] Profile edit round-trips tags; chips match what the server returned
- [ ] Verification checklist shows/clears the two new rows as the profile is filled
- [ ] Family app shows assistant years + tag chips on the task detail
- [ ] Older builds: assistant signup now 400 → confirm minimum-version/force-update path
- [ ] Nepali + English labels; long qualification text scrolls, no overflow
