# Decision checklist — confirm before implementation

Copy your answers into a reply (e.g. `Wave 0: yes all`, `Wave 3: defer`).
I will not start coding until you confirm at least **Wave 0 scope**.

---

## 1. Strategic direction (pick one primary)

- [ ] **A — Personality-first (recommended):** Double down on self-host +
  explainability + hybrid; defer T-01–T-05 breadth until post-PH.
- [ ] **B — Breadth-first:** Pursue `analysis/` T-01–T-04 in parallel with UX
  (higher risk, longer calendar).
- [ ] **C — Enterprise-first:** Prioritize inbound webhooks, SAML hardening,
  collaborative review over PH.

**Your choice:** ___________

---

## 2. Wave approval

| Wave | Approve? | Notes / exclusions |
|------|----------|-------------------|
| **Wave 0** (trust & security, 9 items) | ☐ Yes ☐ No ☐ Partial | List skip IDs: _____ |
| **Wave 1** (personality finish, 8 items) | ☐ Yes ☐ No ☐ Partial | List skip IDs: _____ |
| **Wave 2** (launch mechanics, 6 items) | ☐ Yes ☐ No ☐ Partial | List skip IDs: _____ |
| **Wave 3** (T-01–T-06 optional pack) | ☐ Yes ☐ No ☐ Defer 30d | List include IDs: _____ |

---

## 3. Explicit deferrals (confirm defaults)

| Item | Default | Your override |
|------|---------|---------------|
| Mobile native (T-07) | Defer to v2 | |
| Omnichannel OTP (T-05) | Defer | |
| DevSecOps scanner (T-02) | Defer | |
| Next-gen intent healing | Defer | |
| CRA → Vite migration | Defer post-v1.0 | |

---

## 4. Go-to-market timing

| Milestone | Target date (optional) | Go / wait |
|-----------|------------------------|-----------|
| Private beta (10–20 users) | | ☐ |
| Public self-host docs | | ☐ |
| Cloud hosted by you | | ☐ |
| Product Hunt | | ☐ |
| Stripe commercial tier | | ☐ |

---

## 5. Implementation preferences

- **Parallelism:** ☐ One wave at a time ☐ Wave 0+1 overlap OK
- **PR style:** ☐ Small PRs per W0-ID ☐ One PR per wave
- **First code item after approval:** ☐ W0-1 deepcopy ☐ Other: _____

---

## 6. Open questions for you

1. **Hosting model for PH:** Self-host only, your cloud, or both?
2. **Demo target:** Keep dogfooding Greenlight or build stub app (W1-7)?
3. **Commercial:** Email-only OK for beta, or Stripe required before PH?
4. **Competitive story on PH:** Lead with vs Mabl, vs Playwright, or vs "QA cost"?

---

## Quick-reply template

```
Strategy: A
Wave 0: Yes (all)
Wave 1: Yes (all)
Wave 2: Partial — W2-1, W2-5 only; defer W2-2 webhooks
Wave 3: Defer
Mobile/omnichannel: Defer (confirm)
PH: After Wave 1, target YYYY-MM-DD
First fix: W0-1
Hosting: [self-host / cloud / both]
```