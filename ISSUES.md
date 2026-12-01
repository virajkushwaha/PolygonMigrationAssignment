# Issues Analysis

## Summary

| Type           | Critical | High | Medium | Low | Total |
| -------------- | -------- | ---- | ------ | --- | ----- |
| Product Issues | 0        | 0    | 3      | 0   | 3     |
| Code Issues    | 0        | 3    | 0      | 0   | 3     |

---

## Product Issues

### [P1] Problem Output Is Not Rendered Properly

**Severity**: Medium

**Location**: `problems/templates/problems/index.html`

**Description**:
While testing the application, I was able to fetch the Polygon problem successfully, but the output was displayed in HTML format instead of a properly rendered format.

**Impact**:

* It becomes difficult for the user to read and understand the output.
* It affects the overall user experience.

**Evidence**:

screenshots\image.png

**Suggested Fix**:
I would improve the HTML rendering so that the output appears in a proper and readable format.

### [P2] Misleading Error Message During Problem Fetch

**Severity:** Medium

**Location:** `problems/views.py`,
`problems/templates/problems/index.html`

**Testing Evidence:**

- Polygon Problem ID: 999999999
- Action: Clicked on Fetch Problem
- HTTP Status: 400 Bad Request

**Actual Error Message:**

Migration failed and all changes have been rolled back.
Reason: HTTP Request Error: 400 Client Error: Bad Request
for url: https://polygon.codeforces.com/api/problem.info

**Description:**
I entered Polygon Problem ID 999999999 and clicked on Fetch Problem. The application returned a migration failure and rollback message, even though I had only requested to fetch the problem.

**Impact:**

- The message refers to a migration operation that
  the user did not request.
- The error does not provide clear recovery instructions.


**Severity Rationale:**

The error message is misleading and makes it difficult for the user to understand the actual problem. However, no data loss was observed during testing, so Medium severity is reasonable.

**Priority Rationale:**

P1 affects the readability of successfully fetched problems, whereas P2 affects error communication when a fetch request fails. This difference in scope supports ranking P2 after P1.

**Suggested Fix:**
Use separate error messages for problem fetching and
database migration failures.

**Verification:** Tested manually.

**Screenshot:**

`(screenshots\image copy.png)`

### [P3] No Progress Bar During Test Case Migration

**Severity**: Medium

**Location**: `problems/templates/problems/index.html`

**Description**:

While migrating test cases to Google Drive, I noticed that the application only shows a loading icon during the migration and a success message after completion. There is no information about how many test cases have been uploaded

**Impact**:

* Users cannot track the migration progress.
* If migration fails, it is difficult to identify how many test cases were uploaded.

**Suggested Fix**:
I would add a progress bar showing the total number of test cases and how many have been successfully uploaded.


**Severity Rationale**:

The missing progress information makes it difficult for users to monitor the upload. However, the migration functionality still works, so Medium severity is reasonable.

**Priority Rationale**:

Unlike P1 and P2, this issue mainly affects progress visibility during migration rather than problem readability or error communication.

**Testing Evidence**:

- Polygon Problem ID: 208585
- Action: Migrate Test Cases to Google Drive
- Expected Result: Upload progress with completed and total test-case counts.
- Actual Result: Only a loading icon is displayed during migration.

**ScreenShot**

`(screenshots\image copy 2.png)`

---

## Code Issues

### [C1] Too Many Operations Inside the index() Function

**Severity**: High

**Location**: `problems/views.py:88-583`

**Description**:

The index() function directly accesses Azure credentials at lines 200–205 and calls migrate_to_azure_blob() at lines 223–232.

If we want to replace Azure with Google Drive, we need to modify the main function. This makes the code difficult to maintain and more error-prone.

The same function also performs Polygon API and Redis operations after cloud migration at lines 248–273.

**Impact**:

* Difficult to modify individual operations.
* Changes in one operation may affect other operations.
* Independent testing becomes difficult.

**Severity Rationale:**

I consider this a high-severity issue because even after a successful cloud upload, subsequent operations may fail. Rolling back the database transaction does not automatically roll back the uploaded cloud files.

**Priority Rationale:**

I have given this first priority because improving the overall application structure will help us maintain the code in the future and resolve bugs quickly.

**Suggested Fix**:

I would divide the existing function into separate functions according to their responsibilities:

- fetch_problem()
- migrate_problem_to_db()
- migrate_test_cases_to_db()
- migrate_to_cloud_storage()

---

### [C2] Multiple Responsibilities in PolygonAPI Class

**Severity**: High

**Location**: `problems/polygon_api.py`

**Description**:
The `PolygonAPI` class is not only handling API requests but also handling Redis caching, cloud storage and checker compilation.

Code Evidence:

- _make_request() : Line 70
- compile_custom_checker() :  Line 491
- migrate_to_azure_blob() : Line 734
- store_test_cases_in_redis() : Line 841
- get_test_cases_from_redis() : Line 888

**Impact**:

* Debugging becomes difficult because API requests, Redis operations, compilation and storage are handled in the same class.
* During testing, we need to mock multiple dependencies, which makes testing more complex.
* Adding more functions to the same class increases complexity and creates maintainability issues.
* This structure violates the Single Responsibility Principle.

**Suggested Fix**:

I would divide the responsibilities into separate classes:

- PolygonAPI -> API requests.
- CacheManager -> Redis caching.
- CheckerCompiler -> Checker compilation.
- StorageProvider -> Cloud storage.

**Severity Rationale:**

I consider this a high-severity issue because adding more functionality to the same class will increase its complexity. Separating these responsibilities now will make it easier to maintain, test and troubleshoot the application across development, UAT and production environments.

### [C3] Missing Validation at Model Level

**Severity**: High

**Location**: `problems/models.py`

**Description**:

The `Meta` class in the `ProblemTestCase` model defines the sorting order but does not prevent duplicate order values for the same problem. This can lead to redundant and inconsistent data in the database.

**Code Evidence:**

```
class Meta:    ordering = ['problem', 'order']
```

**Impact**:

* Test cases with duplicate order values may be stored in the database.
* The test-case sequence may become ambiguous.
* Identifying and modifying a specific test case becomes difficul

**Suggested Fix**:
Add a `UniqueConstraint` on the combination of `problem` and `order` fields to prevent duplicate order values for the same problem at the database level.

**Severity Rationale:**
Duplicate order values can affect database consistency and make test-case identification and modification difficult. This is a data integrity risk, not just a code readability issue.

**Priority Rationale:**

I have given this third priority because I consider improving the application structure and separating responsibilities, as discussed in C1 and C2, more important.

---

## Edge Case Analysis

### Q1

> A Polygon problem has 0 sample test cases but 15 regular test cases. What happens when you migrate this problem?

views.py:452–477 only filters and saves sample test cases. Since there are no samples, no new sample records are created.

views.py:530–563 processes all 15 regular test cases during the separate test-case migration.

If every test has non-empty input and output, all 15 are saved with is_sample=False. Otherwise, empty cases are skipped.

---

### Q2

> A problem is migrated with 20 test cases. Later, the problem setter removes 8 test cases on Polygon (now 12 remain). The problem is re-migrated. What happens?

If Redis still contains the previous 20 test cases, the application may reuse the old data.

Even if the application fetches the latest 12 test cases, it updates the first 12 existing records without deleting the remaining 8.

Therefore, the database can still contain 20 records.

---

### Q3

> Two different Polygon problems have the exact same title: "Two Sum". You migrate the first one successfully. Then you try to migrate the second one. What happens?

Both problems generate the same slug, two-sum, using slugify(title).

The slug field has a unique constraint in the database.

Even though their Polygon IDs are different, the second migration fails due to the duplicate slug.

---

### Q4

> When test cases are saved to the database via "Migrate Test Cases to DB", some data is intentionally discarded. What data is lost? Why might this cause problems?

[Write your answer after checking original `views.py:532–563`, `polygon_api.py:373–378, 874–880`, and `models.py:132–142`.]
