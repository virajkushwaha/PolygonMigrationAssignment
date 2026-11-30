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
