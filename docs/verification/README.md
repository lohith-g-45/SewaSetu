# Verification output

Raw pytest output proving the black-box regression tests reproduce the bugs on
the untouched inherited code and pass on the fixed code.

- `inherited.txt` — `tests/blackbox` run against the first commit
  (`de92004`, untouched handout). **Expected: all FAIL.**
- `fixed.txt` — the same tests against `main`. **Expected: all PASS.**

Regenerate both:

```bash
./scripts/verify_against_inherited.sh
```

See the summary table in `INVESTIGATION.md` (“Black-box verification”).
