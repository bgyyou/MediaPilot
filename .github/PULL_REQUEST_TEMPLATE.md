## Summary

<!-- Describe what this PR changes and why. Keep PRs focused on a single cohesive milestone. -->

## Verification Checklist

- [ ] `python scripts/secret_guard.py` passes with `0 findings`
- [ ] `pytest backend/tests -v` passes 100%
- [ ] `cd frontend && npx tsc --noEmit && npm run build` passes with 0 errors
- [ ] No real `.env`, API keys, tokens, host absolute paths, or media binaries staged
- [ ] UI changes adhere strictly to `DESIGN.md` (A24 cinema editorial palette, 0 emojis, 0 neon gradients)

## Screenshots / Notes

<!-- Attach desktop (1440x900) and mobile (390x844) review notes if UI changed. -->
