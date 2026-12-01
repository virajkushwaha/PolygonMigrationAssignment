# Polygon Problem Migration — Documentation

---

## Workflow 1: User Login & Staff Access Control

#### User Action & UI Interaction

1. User navigates to `/users/login/` (or is automatically redirected there when accessing `/` unauthenticated).
2. User enters their registered email address and password into the login form.
3. User clicks the **Login** button.

#### Frontend Request & Payload

- **HTTP Method**: `POST`
- **URL**: `/users/login/`
- **Headers**: `Content-Type: application/x-www-form-urlencoded`
- **Payload**:
  - `csrfmiddlewaretoken`: Django CSRF token.
  - `email`: User's email string.
  - `password`: User's plaintext password.

#### Django URL & View Handling

- **Route**: `path('users/', include('users.urls'))` in `PolygonMigration/urls.py` → `path('login/', views.login_view, name='login')` in `users/urls.py`.
- **View**: `users.views.login_view`.

#### Backend Function Calls & Execution Sequence

1. `login_view(request)` checks `request.user.is_authenticated`. If already logged in, calls `logout(request)`.
2. Extracts `email` and `password` from `request.POST`.
3. Calls Django's `authenticate(request, username=email, email=email, password=password)`.
4. Django delegates to `users.backends.EmailBackend.authenticate()`:
   - Queries `User.objects.get(email=email)`.
   - Validates password hash via `user.check_password(password)` (PBKDF2 SHA-256).
   - Validates `self.user_can_authenticate(user)` (checks `is_active=True`).
5. `login_view` checks authorization: `if user.is_staff:`.
6. If staff, calls Django's `login(request, user)` to attach session state.
7. Returns `redirect('problems:index')`.

#### Database Reads & Writes

- **Read**: `users_user` (user account).
- **Write**: `django_session` (session).

#### Final UI Response & Error Behavior

- **Success**: HTTP 302 Redirect to `/` (Problem Dashboard).
- **Invalid Credentials**: Renders `users/login.html` with Bootstrap alert: `"Invalid email or password."`.
- **Non-Staff User**: Renders `users/login.html` with Bootstrap alert: `"You do not have staff access."`.

---

## Workflow 2: Fetching a Problem from Polygon

#### User Action & UI Interaction

1. Authenticated staff user visits `/`.
2. Enters a numeric Polygon Problem ID (e.g. `69933`) into the "Enter Polygon Problem ID" field.
3. Clicks **Fetch Problem**.
4. JavaScript displays a loading spinner modal: `"Fetching problem data and test cases (may take 3-4 minutes)..."`.

#### Frontend Request & Payload

- **HTTP Method**: `POST`
- **URL**: `/`
- **Headers**: `Content-Type: application/x-www-form-urlencoded`
- **Payload**:
  - `csrfmiddlewaretoken`: CSRF token.
  - `problem_id`: Polygon problem ID (e.g. `69933`).

#### Django URL & View Handling

- **Route**: `path('', include('problems.urls'))` → `path('', views.index, name='index')`.
- **Access Guard**: `@user_passes_test(lambda u: u.is_authenticated and u.is_staff, login_url='/users/login/')`.
- **View**: `problems.views.index`.

#### Backend Function Calls & Execution Sequence

1. Instantiates `PolygonAPI()`, reading `POLYGON_API_KEY` and `POLYGON_API_SECRET` from settings.
2. Checks PostgreSQL for existing problem record: `Problem.objects.filter(polygon_id=polygon_id).first()`.
3. Calls `api.get_problem_info(polygon_id)` → calls Polygon `problem.info`.
4. Calls `api.download_and_extract_package(polygon_id)`:
   - Queries `problem.packages` to find package ID of type `standard`.
   - Downloads binary package via `problem.package`.
   - Extracts ZIP to temporary directory (`tempfile.mkdtemp()`).
   - Reads `problem.html` and deletes temporary directory.
5. Calls `parse_problem_html(problem_html_content)`:
   - Uses `lxml.html` to extract `title`, `legend`, `input_format`, `output_format`, and `notes`.
6. For an ordinary fetch (without migration flags), calls `api.get_all_test_cases(polygon_id)` directly. This calls `problem.tests`, then `problem.testInput` and `problem.testAnswer` for each test. The fetched collection is cached with `api.store_test_cases_in_redis(polygon_id, all_test_cases, expiry_hours=0.5)`. For migration requests, the view checks Redis first and fetches from Polygon if the cache is missing.
7. Calls `api._make_request('problem.checker', ...)` and `api.get_custom_checker_info()`.
8. Calls `api._make_request('problem.solutions', ...)` and `api._make_plain_request('problem.viewSolution', ...)` to fetch main solution (`tag='MA'`).
9. Calls `generate_unique_slug(title, polygon_id)`.
10. Prepares truncated preview fields (`input_preview[:50]`, `output_preview[:50]`) for tabular rendering.
11. Renders `problems/index.html`.

#### External API Calls

- Polygon REST endpoints: `problem.info`, `problem.packages`, `problem.package`, `problem.tests`, `problem.testInput`, `problem.testAnswer`, `problem.checker`, `problem.solutions`, `problem.viewSolution`.

#### Database Reads & Writes

- **Read**: `problems_problem` (existing problem).
- **Read**: `problems_problemtag` (available tags).
- **Write**: None.

#### Final UI Response & Error Behavior

- **Success**: HTTP 200 rendering `index.html` with:
  - Problem title, time limit, memory limit, checker type.
  - HTML Problem statement, input format, output format, notes.
  - Test cases table with "View Full" modals.
  - Main correct solution with a "Copy" button.
  - Difficulty selection dropdown and tag management widget.
- **Error**: If Polygon credentials are invalid or problem ID does not exist, catches exception, sets `context['error'] = "Migration failed... Reason: {e}"`, and displays a red Bootstrap alert banner.

---

## Workflow 3: Migrating Problem Metadata to PostgreSQL

#### User Action & UI Interaction

1. From the problem preview, user selects a **Difficulty** (`Easy`, `Medium`, or `Hard`) from the dropdown.
2. Selects existing tags or types a new tag in the tag widget.
3. Clicks **Create/Update problem in Database**.

#### Frontend Request & Payload

- **HTTP Method**: `POST`
- **URL**: `/`
- **Headers**: `Content-Type: application/x-www-form-urlencoded`
- **Payload**:
  - `csrfmiddlewaretoken`: CSRF token.
  - `problem_id`: Polygon ID (e.g. `69933`).
  - `migrate_to_db`: `1`.
  - `difficulty`: String (`easy`, `medium`, or `hard`).
  - `tags`: Repeated form values (e.g. `tags=math&tags=dp`).
  - `new_tag`: Optional string for creating a new tag.

#### Django URL & View Handling

- **Route**: `path('', views.index, name='index')`.
- **View**: `problems.views.index`.

#### Backend Function Calls & Execution Sequence

1. Verifies `difficulty` is non-empty; raises exception if omitted.
2. Retrieves test cases from Redis cache (or Polygon fallback) and calls `validate_test_cases(test_cases)` *before* starting the transaction.
3. Enters atomic transaction: `with transaction.atomic():`:
   - Computes deterministic unique slug: `slug = generate_unique_slug(title, polygon_id)`.
     - Checks if base `slugify(title)` exists on a problem with a *different* Polygon ID.
     - If collision detected, appends `-{polygon_id}`.
   - Queries `Problem.objects.filter(polygon_id=polygon_id).first()`.
   - **If Existing**: Updates title, slug, difficulty, statement HTML, input/output specifications, time/memory limits, checker type, notes, and saves.
   - **If New**: Executes `Problem.objects.create(...)`.
   - Clears existing tags: `problem_obj.extra_tags.clear()`.
   - Associates tags: Loops `selected_tags` and `new_tag`, executing `ProblemTag.objects.get_or_create(tag_name=...)` and `problem_obj.extra_tags.add(tag)`.
   - Calls `sync_sample_test_cases(problem_obj, test_cases)`:
     - Synchronizes in-place all test cases where `is_sample=True` into `SampleTestCase`.
     - Prunes stale sample test cases.
4. Transaction commits.
5. Sets `context['db_success'] = "Problem '{title}' created/updated in database successfully."`.
6. Unlocks the "Migrate Test Cases to Google Drive / Azure" and "Migrate Test Description to Database" buttons.

#### External API Calls

- `problem.solutions` and `problem.viewSolution` (only if main solution is not already in context).

#### Database Reads & Writes

- **Read/Write**: `problems_problem` (create or update).
- **Read/Write**: `problems_problemtag` (lookup or create tags).
- **Write**: `problems_problem_extra_tags` (replace tag associations).
- **Read/Write `problems_sampletestcase`**: Updates/creates sample rows, executes `DELETE` for stale sample rows.

#### Redis Reads & Writes

- **Read**: `get_test_cases_from_redis(polygon_id)`. The Redis keys use the prefix `polygon_migration_test_cases_{polygon_id}` with `_count` and `_test_{idx}` suffixes. The normal expiry is 30 minutes.

#### Storage Operations

- None.

#### Final UI Response & Error Behavior

- **Success**: Renders `index.html` with green alert banner: `"Problem '{title}' created/updated in database successfully."`.
- **Validation Failure**: If difficulty is missing, alert displays: `"Please select a difficulty level before migrating to database."`.

---

## Workflow 4: Migrating Test Cases to PostgreSQL

#### User Action & UI Interaction

1. Precondition: The problem has already been migrated to the database (`db_problem` exists).
2. User clicks **Migrate Test Description to Database** below the test cases table.

#### Frontend Request & Payload

- **HTTP Method**: `POST`
- **URL**: `/`
- **Payload**:
  - `csrfmiddlewaretoken`: CSRF token.
  - `problem_id`: Polygon ID (e.g. `69933`).
  - `migrate_test_cases_to_db`: `1`.

#### Django URL & View Handling

- **Route**: `path('', views.index, name='index')`.
- **View**: `problems.views.index`.

#### Backend Function Calls & Execution Sequence

1. Checks that problem exists in DB: `problem_obj = Problem.objects.filter(polygon_id=polygon_id).first()`. If missing, raises exception.
2. Retrieves test cases from Redis: `api.get_test_cases_from_redis(polygon_id)`. On a cache miss, fetches them from Polygon and caches the result.
3. Validates complete collection: `validate_test_cases(test_cases)`:
   - Validates that test cases is a non-empty list.
   - Validates each item is a dictionary with non-None `input` and `output`.
4. Enters atomic transaction: `with transaction.atomic():`:
   - Calls `sync_problem_test_cases(problem_obj, test_cases)`:
     - Queries existing records: `ProblemTestCase.objects.filter(problem=problem_obj).order_by('order')`.
     - Preserves full input text (`str(test['input'])`) without character limits.
     - Preserves full output text (`str(test['output'])`) without character limits.
     - Preserves trailing whitespace and newlines without `.rstrip()`.
     - Preserves empty strings (`""`).
     - Updates existing records in-place by index to preserve primary keys.
     - Creates new `ProblemTestCase` records if test count increased.
     - **Synchronized Pruning**: Deletes obsolete records:
       ```python
       ProblemTestCase.objects.filter(problem=problem_obj).exclude(id__in=active_ids).delete()
       ```
     - Updates total test count: `problem_obj.test_case_count = len(test_cases)`.
   - Calls `sync_sample_test_cases(problem_obj, test_cases)` to keep samples in sync.
5. Transaction commits.
6. Sets success message: `Test cases migrated to database successfully ({synced_count} active, {pruned_count} stale removed).`.

#### External API Calls

- The test-case synchronization reads Redis first. On a cache miss, it calls `get_all_test_cases()` and stores the fetched tests in Redis. The view also fetches problem information and the package for display.

#### Database Reads & Writes

- **Read**: `problems_problem` (existing problem).
- **Read**: `problems_problemtestcase` (existing tests).
- **Write**: `problems_problemtestcase` (create/update tests).
- **Write**: Remove stale `problems_problemtestcase` rows.
- **Read/Write**: In-place sync and deletion on `problems_sampletestcase`.
- **Write**: Update `test_case_count` in `problems_problem`.

#### Redis Reads & Writes

- **Read**: `get_test_cases_from_redis(polygon_id)`. The Redis keys use the prefix `polygon_migration_test_cases_{polygon_id}` with `_count` and `_test_{idx}` suffixes. The normal expiry is 30 minutes.

#### Storage Operations

- None.

#### Final UI Response & Error Behavior

- **Success**: Renders `index.html` with green alert banner reporting exact count of synchronized and pruned test cases.
- **Missing Problem in DB**: Alert displays: `"Please migrate the problem to the database first."`.

---

## Workflow 5: Uploading Test Cases to Cloud Storage (Google Drive & Azure)

> Source-verified reference notes — explain this flow in your own words.

#### User action and request

- Click **Migrate Test Cases to Google Drive** (or Azure, depending on the selected provider).
- Endpoint: `POST /`; fields: `csrfmiddlewaretoken`, `problem_id`, `migrate_to_azure=1`.
- `index()` also accepts `migrate_to_storage` and `migrate_to_gdrive` as alternative action flags. The flag triggers migration; `STORAGE_PROVIDER` selects the provider.

#### Backend execution sequence

- `get_storage_provider()` creates the configured adapter; `is_authorized()` supplies the authorization status for the UI.
- `Problem.objects.filter(polygon_id=polygon_id).first()` reads the existing problem. Missing database record: show an error asking the user to migrate metadata first.
- `index()` calls `api.migrate_to_cloud_storage(polygon_id, db_problem_id=problem_obj.id, storage=storage)`.
- `migrate_to_cloud_storage()` delegates to `_migrate_with_storage()`.
- Read cached tests with `get_test_cases_from_redis()`; if it returns `None`, fetch tests with `get_all_test_cases()` and cache them for 30 minutes.
- `storage.delete_problem_files()` removes existing cloud files for that database problem ID before upload.
- For each test with non-None input and output, `storage.upload_test_case()` uploads two files. Empty strings are allowed; missing values are skipped.
- If custom-checker processing is enabled, `upload_custom_checker()` fetches the source and attempts compilation. Compilation failure falls back to uploading the source file.
- The view sets a provider-specific success message, then continues fetching information for the problem preview. External cloud writes are not part of a database transaction.

#### File paths and data access

- Input: `test_cases/{db_problem_id}/01`; output: `test_cases/{db_problem_id}/01.a` (number increases for each test).
- Custom checker: `custom_checker.exe` on Windows, `custom_checker` on other platforms, or `custom_checker.cpp` on compilation fallback, in the same problem directory.
- Database: reads `problems_problem` to obtain the internal ID. Cloud upload is separate from database test-case synchronization.
- Redis limitation: `delete_problem_test_case_cache()` is called with the database ID, but uses `oj_dev_with_redis_storage_test_cases_{db_problem_id}*`. The migration cache uses a different prefix and the Polygon ID, so this call does not reliably invalidate the active cache. Do not claim that the cloud action always uses fresh tests.

Source references: `views.py:289–305, 363–440`; `polygon_api.py:576–676, 745–794`; `templates/problems/index.html:270`.

---

## 6. Polygon API and Request Signing

> Source-verified reference notes — explain the signing sequence in your own words.

`PolygonAPI` loads `POLYGON_API_KEY` and `POLYGON_API_SECRET` from Django settings. `_generate_api_sig(method_name, params)` performs these operations:

1. Add `apiKey` and `time` (integer Unix timestamp in seconds) to the request parameters.
2. Sort the parameter pairs using `sorted(params.items())` and URL-encode them with `urlencode()`.
3. Generate a six-character random prefix from lowercase letters and digits.
4. Construct the exact string used for hashing:

   ```python
   to_hash = f"{rand_prefix}/{method_name}?{param_str}#{self.api_secret}"
   ```
5. Compute the SHA-512 hexadecimal digest of the UTF-8 encoded string.
6. Set `apiSig` to the random prefix followed by the digest. Return the signature and timestamp.
7. `_make_request()` adds `apiKey`, `apiSig` and the same `time` to the POST data, then calls `requests.post()` at `https://polygon.codeforces.com/api/{method_name}`. The secret is used in hashing, not sent as a separate parameter.

For JSON responses, `_make_request()` checks the Polygon status and returns the `result`; for plain-text requests, it returns the response text. HTTP errors raise an exception. Typical methods used: `problem.info`, `problem.packages`, `problem.package`, `problem.tests`, `problem.testInput`, `problem.testAnswer`, `problem.checker`, `problem.viewFile`, `problem.solutions` and `problem.viewSolution`.

Source references: `polygon_api.py:28–114`.

---

## 7. Storage Integration

> Source-verified reference notes — explain the interface and providers in your own words.

#### Common interface

- `StorageProvider` in `problems/storage.py` is an abstract base class. It defines provider names, `upload_test_case()`, `delete_problem_files()` and `upload_custom_checker()`. The default `is_authorized()` returns `True`; Google Drive overrides it.
- `GoogleDriveStorageAdapter` delegates to `GoogleDriveManager`. It uses `empty_problem_files()` for cleanup, `upload_test_case()` for test pairs, and `upload_file()` for custom checkers.
- `AzureStorageAdapter` delegates to `AzureBlobManager`. It uses `empty_blob()` for cleanup, `upload_test_case()` for test pairs, and a blob client for custom-checker uploads.
- `STORAGE_PROVIDERS` maps `gdrive` and `azure` to their adapter classes. `get_storage_provider()` selects an adapter using `settings.STORAGE_PROVIDER`; an unsupported name raises `ValueError`.
- The shared upload workflow uses the interface rather than selecting provider-specific operations in the view. A new provider can implement the same methods and be registered in the factory.

#### Authorization and configuration

- Google Drive: configure `GOOGLE_DRIVE_FOLDER_ID` and OAuth client settings. `/oauth/google/authorize/` starts OAuth, saves state and the PKCE verifier in the session, and redirects to Google's consent page. `/oauth2callback/` checks callback parameters, requires the verifier, and calls `exchange_code_for_credentials()` to persist tokens. Expired credentials can be refreshed when a refresh token is available.
- Azure: configure the account URL, tenant ID, client ID, username, password and container name. The adapter creates the Azure manager when required. It inherits the interface's default authorization status; this is not a live credential check.
- Both providers use the same logical input/output naming convention. Live Google Drive migration was reported tested by the author; live Azure upload remains unverified.

Source references: `storage.py:8–190`; `views.py:710–796`; `GoogleDriveStorage.py:107–189, 387–490`; `AzureTestcase.py:55–100`

# Polygon Problem Migration — Documentation

---

## Workflow 1: User Login & Staff Access Control

#### User Action & UI Interaction

1. User navigates to `/users/login/` (or is automatically redirected there when accessing `/` unauthenticated).
2. User enters their registered email address and password into the login form.
3. User clicks the **Login** button.

#### Frontend Request & Payload

- **HTTP Method**: `POST`
- **URL**: `/users/login/`
- **Headers**: `Content-Type: application/x-www-form-urlencoded`
- **Payload**:
  - `csrfmiddlewaretoken`: Django CSRF token.
  - `email`: User's email string.
  - `password`: User's plaintext password.

#### Django URL & View Handling

- **Route**: `path('users/', include('users.urls'))` in `PolygonMigration/urls.py` → `path('login/', views.login_view, name='login')` in `users/urls.py`.
- **View**: `users.views.login_view`.

#### Backend Function Calls & Execution Sequence

1. `login_view(request)` checks `request.user.is_authenticated`. If already logged in, calls `logout(request)`.
2. Extracts `email` and `password` from `request.POST`.
3. Calls Django's `authenticate(request, username=email, email=email, password=password)`.
4. Django delegates to `users.backends.EmailBackend.authenticate()`:
   - Queries `User.objects.get(email=email)`.
   - Validates password hash via `user.check_password(password)` (PBKDF2 SHA-256).
   - Validates `self.user_can_authenticate(user)` (checks `is_active=True`).
5. `login_view` checks authorization: `if user.is_staff:`.
6. If staff, calls Django's `login(request, user)` to attach session state.
7. Returns `redirect('problems:index')`.

#### Database Reads & Writes

- **Read**: `users_user` (user account).
- **Write**: `django_session` (session).

#### Final UI Response & Error Behavior

- **Success**: HTTP 302 Redirect to `/` (Problem Dashboard).
- **Invalid Credentials**: Renders `users/login.html` with Bootstrap alert: `"Invalid email or password."`.
- **Non-Staff User**: Renders `users/login.html` with Bootstrap alert: `"You do not have staff access."`.

---

## Workflow 2: Fetching a Problem from Polygon

#### User Action & UI Interaction

1. Authenticated staff user visits `/`.
2. Enters a numeric Polygon Problem ID (e.g. `69933`) into the "Enter Polygon Problem ID" field.
3. Clicks **Fetch Problem**.
4. JavaScript displays a loading spinner modal: `"Fetching problem data and test cases (may take 3-4 minutes)..."`.

#### Frontend Request & Payload

- **HTTP Method**: `POST`
- **URL**: `/`
- **Headers**: `Content-Type: application/x-www-form-urlencoded`
- **Payload**:
  - `csrfmiddlewaretoken`: CSRF token.
  - `problem_id`: Polygon problem ID (e.g. `69933`).

#### Django URL & View Handling

- **Route**: `path('', include('problems.urls'))` → `path('', views.index, name='index')`.
- **Access Guard**: `@user_passes_test(lambda u: u.is_authenticated and u.is_staff, login_url='/users/login/')`.
- **View**: `problems.views.index`.

#### Backend Function Calls & Execution Sequence

1. Instantiates `PolygonAPI()`, reading `POLYGON_API_KEY` and `POLYGON_API_SECRET` from settings.
2. Checks PostgreSQL for existing problem record: `Problem.objects.filter(polygon_id=polygon_id).first()`.
3. Calls `api.get_problem_info(polygon_id)` → calls Polygon `problem.info`.
4. Calls `api.download_and_extract_package(polygon_id)`:
   - Queries `problem.packages` to find package ID of type `standard`.
   - Downloads binary package via `problem.package`.
   - Extracts ZIP to temporary directory (`tempfile.mkdtemp()`).
   - Reads `problem.html` and deletes temporary directory.
5. Calls `parse_problem_html(problem_html_content)`:
   - Uses `lxml.html` to extract `title`, `legend`, `input_format`, `output_format`, and `notes`.
6. Checks Redis Cache: `api.get_test_cases_from_redis(polygon_id)`:
   - **Cache Hit**: Returns cached test-case array.
   - **Cache Miss**: Calls `api.get_all_test_cases(polygon_id)`:
     - Calls `problem.tests` to enumerate all test indices.
     - Loops each test: calls `problem.testInput` and `problem.testAnswer`.
     - Caches result in Redis: `api.store_test_cases_in_redis(polygon_id, all_test_cases, expiry_hours=0.5)`.
7. Calls `api._make_request('problem.checker', ...)` and `api.get_custom_checker_info()`.
8. Calls `api._make_request('problem.solutions', ...)` and `api._make_plain_request('problem.viewSolution', ...)` to fetch main solution (`tag='MA'`).
9. Calls `generate_unique_slug(title, polygon_id)`.
10. Prepares truncated preview fields (`input_preview[:50]`, `output_preview[:50]`) for tabular rendering.
11. Renders `problems/index.html`.

#### External API Calls

- Polygon REST endpoints: `problem.info`, `problem.packages`, `problem.package`, `problem.tests`, `problem.testInput`, `problem.testAnswer`, `problem.checker`, `problem.solutions`, `problem.viewSolution`.

#### Database Reads & Writes

- **Read**: `problems_problem` (existing problem).
- **Read**: `problems_problemtag` (available tags).
- **Write**: None.

#### Final UI Response & Error Behavior

- **Success**: HTTP 200 rendering `index.html` with:
  - Problem title, time limit, memory limit, checker type.
  - HTML Problem statement, input format, output format, notes.
  - Test cases table with "View Full" modals.
  - Main correct solution with a "Copy" button.
  - Difficulty selection dropdown and tag management widget.
- **Error**: If Polygon credentials are invalid or problem ID does not exist, catches exception, sets `context['error'] = "Migration failed... Reason: {e}"`, and displays a red Bootstrap alert banner.

---

## Workflow 3: Migrating Problem Metadata to PostgreSQL

#### User Action & UI Interaction

1. From the problem preview, user selects a **Difficulty** (`Easy`, `Medium`, or `Hard`) from the dropdown.
2. Selects existing tags or types a new tag in the tag widget.
3. Clicks **Create/Update problem in Database**.

#### Frontend Request & Payload

- **HTTP Method**: `POST`
- **URL**: `/`
- **Headers**: `Content-Type: application/x-www-form-urlencoded`
- **Payload**:
  - `csrfmiddlewaretoken`: CSRF token.
  - `problem_id`: Polygon ID (e.g. `69933`).
  - `migrate_to_db`: `1`.
  - `difficulty`: String (`easy`, `medium`, or `hard`).
  - `tags`: Repeated form values (e.g. `tags=math&tags=dp`).
  - `new_tag`: Optional string for creating a new tag.

#### Django URL & View Handling

- **Route**: `path('', views.index, name='index')`.
- **View**: `problems.views.index`.

#### Backend Function Calls & Execution Sequence

1. Verifies `difficulty` is non-empty; raises exception if omitted.
2. Retrieves test cases from Redis cache (or Polygon fallback) and calls `validate_test_cases(test_cases)` *before* starting the transaction.
3. Enters atomic transaction: `with transaction.atomic():`:
   - Computes deterministic unique slug: `slug = generate_unique_slug(title, polygon_id)`.
     - Checks if base `slugify(title)` exists on a problem with a *different* Polygon ID.
     - If collision detected, appends `-{polygon_id}`.
   - Queries `Problem.objects.filter(polygon_id=polygon_id).first()`.
   - **If Existing**: Updates title, slug, difficulty, statement HTML, input/output specifications, time/memory limits, checker type, notes, and saves.
   - **If New**: Executes `Problem.objects.create(...)`.
   - Clears existing tags: `problem_obj.extra_tags.clear()`.
   - Associates tags: Loops `selected_tags` and `new_tag`, executing `ProblemTag.objects.get_or_create(tag_name=...)` and `problem_obj.extra_tags.add(tag)`.
   - Calls `sync_sample_test_cases(problem_obj, test_cases)`:
     - Synchronizes in-place all test cases where `is_sample=True` into `SampleTestCase`.
     - Prunes stale sample test cases.
4. Transaction commits.
5. Sets `context['db_success'] = "Problem '{title}' created/updated in database successfully."`.
6. Unlocks the "Migrate Test Cases to Google Drive / Azure" and "Migrate Test Description to Database" buttons.

#### External API Calls

- `problem.solutions` and `problem.viewSolution` (only if main solution is not already in context).

#### Database Reads & Writes

- **Read/Write**: `problems_problem` (create or update).
- **Read/Write**: `problems_problemtag` (lookup or create tags).
- **Write**: `problems_problem_extra_tags` (replace tag associations).
- **Read/Write `problems_sampletestcase`**: Updates/creates sample rows, executes `DELETE` for stale sample rows.

#### Redis Reads & Writes

- **Read**: `get_test_cases_from_redis(polygon_id)` (confirm current key format).

#### Storage Operations

- None.

#### Final UI Response & Error Behavior

- **Success**: Renders `index.html` with green alert banner: `"Problem '{title}' created/updated in database successfully."`.
- **Validation Failure**: If difficulty is missing, alert displays: `"Please select a difficulty level before migrating to database."`.

---

## Workflow 4: Migrating Test Cases to PostgreSQL

#### User Action & UI Interaction

1. Precondition: The problem has already been migrated to the database (`db_problem` exists).
2. User clicks **Migrate Test Description to Database** below the test cases table.

#### Frontend Request & Payload

- **HTTP Method**: `POST`
- **URL**: `/`
- **Payload**:
  - `csrfmiddlewaretoken`: CSRF token.
  - `problem_id`: Polygon ID (e.g. `69933`).
  - `migrate_test_cases_to_db`: `1`.

#### Django URL & View Handling

- **Route**: `path('', views.index, name='index')`.
- **View**: `problems.views.index`.

#### Backend Function Calls & Execution Sequence

1. Checks that problem exists in DB: `problem_obj = Problem.objects.filter(polygon_id=polygon_id).first()`. If missing, raises exception.
2. Retrieves test cases from Redis: `api.get_test_cases_from_redis(polygon_id)`.
3. Validates complete collection: `validate_test_cases(test_cases)`:
   - Validates that test cases is a non-empty list.
   - Validates each item is a dictionary with non-None `input` and `output`.
4. Enters atomic transaction: `with transaction.atomic():`:
   - Calls `sync_problem_test_cases(problem_obj, test_cases)`:
     - Queries existing records: `ProblemTestCase.objects.filter(problem=problem_obj).order_by('order')`.
     - Preserves full input text (`str(test['input'])`) without character limits.
     - Preserves full output text (`str(test['output'])`) without character limits.
     - Preserves trailing whitespace and newlines without `.rstrip()`.
     - Preserves empty strings (`""`).
     - Updates existing records in-place by index to preserve primary keys.
     - Creates new `ProblemTestCase` records if test count increased.
     - **Synchronized Pruning**: Deletes obsolete records:
       ```python
       ProblemTestCase.objects.filter(problem=problem_obj).exclude(id__in=active_ids).delete()
       ```
     - Updates total test count: `problem_obj.test_case_count = len(test_cases)`.
   - Calls `sync_sample_test_cases(problem_obj, test_cases)` to keep samples in sync.
5. Transaction commits.
6. Sets success message: `Test cases migrated to database successfully ({synced_count} active, {pruned_count} stale removed).`.

#### External API Calls

- None on a cache hit; confirm fallback behavior in the current branch.

#### Database Reads & Writes

- **Read**: `problems_problem` (existing problem).
- **Read**: `problems_problemtestcase` (existing tests).
- **Write**: `problems_problemtestcase` (create/update tests).
- **Write**: Remove stale `problems_problemtestcase` rows.
- **Read/Write**: In-place sync and deletion on `problems_sampletestcase`.
- **Write**: Update `test_case_count` in `problems_problem`.

#### Redis Reads & Writes

- **Read**: `get_test_cases_from_redis(polygon_id)` (confirm current key format).

#### Storage Operations

- None.

#### Final UI Response & Error Behavior

- **Success**: Renders `index.html` with green alert banner reporting exact count of synchronized and pruned test cases.
- **Missing Problem in DB**: Alert displays: `"Please migrate the problem to the database first."`.

---

## Workflow 5: Uploading Test Cases to Cloud Storage (Google Drive & Azure)

#### Storage Provider Architecture

The application dynamically selects the active cloud storage provider via `settings.STORAGE_PROVIDER`:

- `'gdrive'`: Google Drive API v3 using OAuth 2.0 Web Application credentials.
- `'azure'`: Azure Blob Storage using `AzureBlobManager` and Azure Active Directory credentials.

#### Logical File Path Requirements

Both storage providers strictly enforce the assignment's required logical folder hierarchy:

- Input file: `test_cases/{problem_id}/{test_number:02d}` (e.g. `test_cases/1/01`)
- Output file: `test_cases/{problem_id}/{test_number:02d}.a` (e.g. `test_cases/1/01.a`)
- Custom checker: `test_cases/{problem_id}/custom_checker.exe` (or `custom_checker.cpp`)

#### Upload Execution (pre-refactor notes)

1. User clicks **Migrate Test Cases to Google Drive**.
2. Checks PostgreSQL: problem must already be migrated (`problem_obj.id` is used as `{problem_id}` in path).
3. Clears Redis cache for problem ID: `api.delete_problem_test_case_cache(problem_id)`.
4. Retrieves test cases from Redis (or Polygon API).
5. Initializes `GoogleDriveManager`:
   - Resolves `GOOGLE_DRIVE_FOLDER_ID`.
   - Locates or creates folder `test_cases/` under root.
   - Locates or creates folder `{db_problem_id}/` under `test_cases/`.
6. **Idempotent Deletion**: Calls `drive_manager.empty_problem_files(db_problem_id)` to delete all existing files in that folder.
7. Iterates test cases from $1$ to $N$:
   - Uploads input file: name=`f"{idx:02d}"`, mimetype=`text/plain`.
   - Uploads output file: name=`f"{idx:02d}.a"`, mimetype=`text/plain`.
8. **Custom Checker Upload**:
   - If `api.get_custom_checker_info()` detects custom checker:
   - Fetches source via `fetch_custom_checker_file()` (`problem.viewFile`).
   - Compiles via `compile_custom_checker()` (`g++ -std=gnu++17 -O2`).
   - Uploads binary (`custom_checker.exe` or `custom_checker`) or source (`custom_checker.cpp`).
