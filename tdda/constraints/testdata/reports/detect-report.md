# TDDA FAILURES REPORT:
## FIELDS:

### Field: age
 * **Constraint:** `min`: `18`
   * **Failures:** 1 / 6 (16.67%)
      * `5: 17`

 * **Constraint:** `max`: `80`
   * **Failures:** 1 / 6 (16.67%)
      * `3: 95`

### Field: email
 * **Constraint:** `rex`: `^[^@]+@[^@]+\.[^@]+$`
   * **Failures:** 1 / 6 (16.67%)
      * `3: "invalid-email"`

### Field: plan
 * **Constraint:** `allowed_values`: `"basic", "current", "premium"`
   * **Failures:** 1 / 6 (16.67%)
      * `3: "gold"`
