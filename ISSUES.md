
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

**Suggested Fix**:
I would improve the HTML rendering so that the output appears in a proper and readable format.


### [P2] No Confirmation Before Updating an Existing Problem

**Severity**: Medium

**Location**: `problems/views.py`, `problems/templates/problems/index.html`

**Description**:
While re-migrating the same Polygon problem, I noticed that the existing data gets updated directly without asking for confirmation.

**Impact**:

* Users may accidentally overwrite existing problem data.
* There is no confirmation before updating the problem.

**Suggested Fix**:
If the same Polygon ID already exists in the database, I would display the existing problem details and ask the user for confirmation before updating it.


---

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


---

## Code Issues

### [C1] Too Many Operations Inside the index() Function

**Severity**: High

**Location**: `problems/views.py:88-583`

**Description**:
The `index()` function contains multiple operations in a single function. If any operation fails, it becomes difficult to identify where the problem occurred and debug it.

**Impact**:

* Adding new features will increase the complexity of the function.
* Understanding and maintaining the code becomes difficult.
* It also creates difficulties when multiple developers are working on the same code

**Suggested Fix**:
I would divide the function into smaller functions according to their respective operations and call them from the index() function. This will make the code easier to understand, debug and maintain.


---

### [C2] Multiple Responsibilities in PolygonAPI Class

**Severity**: High

**Location**: `problems/polygon_api.py`

**Description**:
The `PolygonAPI` class is not only handling API requests but also handling Redis caching, cloud storage and checker compilation

**Impact**:

* It becomes difficult to maintain and debug individual operations.
* Adding a new storage provider like Google Drive or AWS S3 requires changes to the existing class.
* The class becomes more complex as new features are added.

**Suggested Fix**:
I would create separate classes for each operation, such as API requests, caching and storage. For storage providers, I would use a common interface with separate subclasses.



---

### [C3] Missing Validation at Model Level

**Severity**: High

**Location**: `problems/models.py`

**Description**:
If the database models do not enforce their own validation rules, incorrect or inconsistent data may get stored in the database. Validation in the view function alone is not sufficient because records can also be created from other parts of the application

**Impact**:

* Incorrect data may get stored in the database.
* Developers may need to repeat the same validation in multiple functions.
* Maintaining data consistency becomes difficult.

**Suggested Fix**:
I would add model-level validation and database constraints according to the requirements of each field.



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
